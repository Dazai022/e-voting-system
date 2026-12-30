"""
Integrated VC-MFA + Blockchain E-Voting System
Flask web application — the single entry point for voters and admins.

Flow:
  1. /register  → Voter registers, gets VC Share 2 to download
  2. /login     → Voter authenticates with password + Share 2 (VC-MFA)
  3. /vote      → Authenticated voter selects candidate, vote recorded
  4. /results   → Live tally

Admin Flow:
  1. /admin/setup  → First-run admin VC share generation
  2. /admin/login  → Admin authenticates with password + Share 2 (VC-MFA)
  3. /admin        → Dashboard to create elections, manage phases
"""
import os
import sys
import secrets
from datetime import datetime

src_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, src_root)
from dotenv import load_dotenv
load_dotenv(os.path.join(src_root, ".env"))

from flask import (Flask, render_template, request, redirect,
                   url_for, session, flash, jsonify)
from werkzeug.utils import secure_filename

from src.vc_mfa.enroll import enroll_voter
from src.vc_mfa.authenticate import authenticate_voter, validate_token
from src.vc_mfa.blockchain_bridge import BlockchainBridge
from src.auth.elections_db import (
    get_elections,
    get_election,
    create_election,
    advance_phase, cast_vote,
    has_voted, get_results, delete_election,
    get_blockchain_status,
)
from src.auth.db import get_voter, get_all_voters

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY')
if not app.secret_key or len(app.secret_key) < 32:
    raise RuntimeError('Set FLASK_SECRET_KEY to a random value of at least 32 characters.')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5 MB

bridge = BlockchainBridge()

# Server-side stores (avoids cookie size limits)
_pending_shares: dict = {}
_user_data: dict = {}  # stores reconstruction images per user

ADMIN_USERNAME = "admin"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def require_login(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'username' not in session or not session.get('vc_authenticated'):
            flash('Please complete VC-MFA authentication first.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def require_admin(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('is_admin'):
            flash('Admin authentication required.', 'error')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html')


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        email = request.form.get('email', '').strip()
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()

        if not username or not password or not email:
            flash('Username, email and password are required.', 'error')
            return redirect(url_for('register'))

        # 1. Register on NestJS API (creates DB record + optional on-chain setup)
        eth_address = None
        try:
            api_result = bridge.register(
                email=email,
                username=username,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
            eth_address = api_result.get('user', {}).get('ethAddress')
        except Exception:
            pass

        # 2. VC-MFA enrollment (generates shares)
        try:
            enroll_result = enroll_voter(username, password, eth_address=eth_address)
        except ValueError as e:
            flash(str(e), 'error')
            return redirect(url_for('register'))
        except Exception as e:
            flash(f'Enrollment error: {e}', 'error')
            return redirect(url_for('register'))

        # Store share data server-side (base64 image is too large for session cookies)
        download_token = secrets.token_hex(16)
        _pending_shares[download_token] = {
            'share2_b64': enroll_result['share2_b64'],
            'username': username,
            'secret_code': enroll_result['secret_code'],
        }
        session['download_token'] = download_token

        flash('Registration successful! Download your Share 2 — you need it to log in.', 'success')
        return redirect(url_for('download_share'))

    return render_template('register.html')


@app.route('/download-share')
def download_share():
    token = session.get('download_token')
    pending = _pending_shares.get(token) if token else None
    if not pending:
        flash('No share available.', 'error')
        return redirect(url_for('index'))
    return render_template(
        'download_share.html',
        share_data=pending['share2_b64'],
        username=pending['username'],
        secret_code=pending['secret_code'],
    )


# ---------------------------------------------------------------------------
# Login — VC-MFA authentication
# ---------------------------------------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        if 'share_file' not in request.files or request.files['share_file'].filename == '':
            flash('You must upload your Share 2 file.', 'error')
            return redirect(url_for('login'))

        share_file = request.files['share_file']
        result = authenticate_voter(username, password, share_file)

        if not result['success']:
            flash(f"Authentication failed: {result['message']}", 'error')
            return redirect(url_for('login'))

        # Store auth state in session (only small values — no base64 images)
        session['username'] = username
        session['vc_token'] = result['auth_token']
        session['vc_authenticated'] = True
        session['eth_address'] = result.get('eth_address')

        # Store reconstruction image server-side (too large for cookie)
        _user_data[username] = {
            'reconstruction': result['reconstruction_b64'],
        }

        flash('VC-MFA authentication successful! You may now cast your vote.', 'success')
        return redirect(url_for('vote_dashboard'))

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out.', 'info')
    return redirect(url_for('index'))


# ---------------------------------------------------------------------------
# Voting dashboard — uses local elections
# ---------------------------------------------------------------------------
@app.route('/vote')
@require_login
def vote_dashboard():
    elections = get_elections()
    return render_template(
        'vote_dashboard.html',
        username=session['username'],
        reconstruction=_user_data.get(session['username'], {}).get('reconstruction'),
        elections=elections,
    )


@app.route('/vote/<election_id>', methods=['GET', 'POST'])
@require_login
def handle_cast_vote(election_id):
    election = get_election(election_id)
    if not election:
        flash('Election not found.', 'error')
        return redirect(url_for('vote_dashboard'))

    voted = has_voted(election_id, session['username'])
    vote_status = {"hasCommitted": voted}

    if request.method == 'POST':
        choice = request.form.get('choice')
        if not choice:
            flash('Please select a candidate.', 'error')
            return redirect(url_for('handle_cast_vote', election_id=election_id))

        result = cast_vote(election_id, session['username'], int(choice))

        if not result['success']:
            flash(f"Vote failed: {result['message']}", 'error')
        else:
            flash('Vote recorded successfully! ✅', 'success')
            return redirect(url_for('vote_dashboard'))

    return render_template(
        'cast_vote.html',
        election=election,
        vote_status=vote_status,
        username=session['username'],
    )


@app.route('/vote/<election_id>/reveal', methods=['POST'])
@require_login
def reveal_vote(election_id):
    flash('Votes are automatically counted in this system.', 'info')
    return redirect(url_for('vote_dashboard'))


# Results — uses local elections
# ---------------------------------------------------------------------------
@app.route('/results')
def results():
    elections = get_elections()
    election_results = {}
    for e in elections:
        election_results[e['id']] = get_results(e['id'])
    return render_template(
        'results.html',
        elections=elections,
        election_results=election_results
    )


# ---------------------------------------------------------------------------
# Admin — VC-MFA authentication + election management
# ---------------------------------------------------------------------------

@app.route('/admin/setup', methods=['GET', 'POST'])
def admin_setup():
    # Check if admin is already registered
    existing_admin = get_voter(ADMIN_USERNAME)
    if existing_admin:
        return render_template('admin_setup.html', already_exists=True, existing_admin=existing_admin)
        
    if request.method == 'POST':
        password = request.form.get('password', '').strip()
        confirm = request.form.get('confirm_password', '').strip()
        
        if not password or len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
            return redirect(url_for('admin_setup'))
            
        if password != confirm:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('admin_setup'))
            
        try:
            enroll_result = enroll_voter(ADMIN_USERNAME, password, is_admin=True)
            return render_template(
                'admin_setup.html',
                already_exists=False,
                share_data=enroll_result['share2_b64'],
                secret_code=enroll_result['secret_code']
            )
        except Exception as e:
            flash(f'Admin setup failed: {e}', 'error')
            return redirect(url_for('admin_setup'))
            
    return render_template('admin_setup.html', already_exists=False)


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        if not username or not password:
            flash('Username and password are required.', 'error')
            return redirect(url_for('admin_login'))

        if 'share_file' not in request.files or request.files['share_file'].filename == '':
            flash('You must upload your Admin Share 2 file.', 'error')
            return redirect(url_for('admin_login'))

        share_file = request.files['share_file']
        result = authenticate_voter(username, password, share_file)

        if not result['success']:
            flash(f"Admin authentication failed: {result['message']}", 'error')
            return redirect(url_for('admin_login'))

        # Verify user has admin role
        voter_data = get_voter(username)
        if not voter_data or 'ADMIN' not in voter_data.get('roles', []):
            flash('Access denied. User does not have admin privileges.', 'error')
            return redirect(url_for('admin_login'))

        session['is_admin'] = True
        session['admin_user'] = username

        # Store reconstruction server-side
        _user_data[username] = {
            'reconstruction': result['reconstruction_b64'],
        }

        flash('Admin VC-MFA authentication successful!', 'success')
        return redirect(url_for('admin_dashboard'))

    return render_template('admin_login.html')


@app.route('/admin')
@require_admin
def admin_dashboard():
    elections = get_elections()
    election_results = {}
    for e in elections:
        election_results[e['id']] = get_results(e['id'])
    return render_template('admin_dashboard.html', elections=elections, results=election_results)


@app.route('/admin/election/new', methods=['GET', 'POST'])
@require_admin
def admin_create_election():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        commit_duration = int(request.form.get('commit_duration', '86400'))  # Default 24 hours
        reveal_duration = int(request.form.get('reveal_duration', '86400'))  # Default 24 hours
        candidate_names = request.form.getlist('candidates[]')

        if not name:
            flash('Election name is required.', 'error')
            return redirect(url_for('admin_create_election'))

        # Process candidates
        candidates = []
        for cname in candidate_names:
            cname = cname.strip()
            if cname:
                candidates.append({"name": cname, "description": ""})

        if len(candidates) < 2:
            flash('At least 2 candidates are required.', 'error')
            return redirect(url_for('admin_create_election'))

        # Create election with duration settings
        try:
            create_election(name, description, candidates, commit_duration, reveal_duration)
            flash(f'Election "{name}" created successfully! It will start in REGISTRATION phase.', 'success')
        except Exception as e:
            flash(f'Error creating election: {e}', 'error')
            return redirect(url_for('admin_create_election'))

        return redirect(url_for('admin_dashboard'))

    return render_template('admin_create_election.html', now=datetime.now())


@app.route('/admin/election/<eid>/phase', methods=['POST'])
@require_admin
def admin_advance_phase(eid):
    new_phase = advance_phase(eid)
    if new_phase:
        flash(f'Election advanced to {new_phase} phase.', 'success')
    else:
        flash('Cannot advance phase further.', 'error')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/election/<eid>/delete', methods=['POST'])
@require_admin
def admin_delete_election(eid):
    if delete_election(eid):
        flash('Election deleted.', 'info')
    else:
        flash('Election not found.', 'error')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin', None)
    session.pop('admin_user', None)
    flash('Admin logged out.', 'info')
    return redirect(url_for('index'))


# ---------------------------------------------------------------------------
# API — Blockchain status (used by admin dashboard)
# ---------------------------------------------------------------------------
@app.route('/api/blockchain-status')
def api_blockchain_status():
    status = get_blockchain_status()
    return jsonify(status)


# ---------------------------------------------------------------------------
# API — VC Token validation endpoint (called by NestJS VcMfaService)
# ---------------------------------------------------------------------------
@app.route('/api/validate-token', methods=['POST'])
def api_validate_token():
    data = request.get_json(force=True)
    token = data.get('token', '')
    result = validate_token(token)
    return jsonify({
        'valid': result['valid'],
        'username': result.get('username'),
        'eth_address': result.get('eth_address'),
        'message': result.get('message', ''),
    })


# ---------------------------------------------------------------------------
if __name__ == '__main__':
    print("\n" + "="*60)
    print("VC-MFA + Blockchain E-Voting System")
    print("="*60)
    print("\nFlask server:   http://127.0.0.1:5000")
    print("Admin panel:    http://127.0.0.1:5000/admin/login")
    print("Admin setup:    http://127.0.0.1:5000/admin/setup  (first run)\n")
    app.run(debug=True, host='127.0.0.1', port=5000)
