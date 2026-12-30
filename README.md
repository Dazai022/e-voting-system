# VC-MFA + Blockchain E-Voting — Integrated System

A secure e-voting system that combines **Visual Cryptography MFA** with **Blockchain** technology. Voters authenticate using visual secret shares before their votes reach the blockchain — ensuring both identity security and vote integrity.

---

## Architecture Overview

```
Voter Browser
     │
     ▼
┌─────────────────────────────────┐
│  Flask App  (port 5000)         │   ← VC-MFA auth + web UI (Python)
│  app.py                         │
│  ┌─────────────────────────┐   │
│  │  src/vc_mfa/            │   │
│  │   enroll.py             │   │   ← Share generation (Ex-DRBG + VC)
│  │   authenticate.py       │   │   ← Share overlay + token issuance
│  │   blockchain_bridge.py  │   │   ← Calls NestJS API
│  └─────────────────────────┘   │
└────────────┬────────────────────┘
             │ HTTP (with X-VC-Auth-Token)
             ▼
┌─────────────────────────────────┐
│  NestJS API  (port 3000)        │   ← Blockchain backend (TypeScript)
│  ┌──────────────────────────┐  │
│  │  VcMfaGuard              │  │   ← Validates VC token on vote endpoints
│  │  VcMfaService            │  │   ← Calls back to Flask /api/validate-token
│  │  BallotController        │  │   ← Requires JWT + VC-MFA guard
│  │  ElectionsService        │  │
│  └──────────────────────────┘  │
│  Prisma ORM → PostgreSQL        │
└────────────┬────────────────────┘
             │ ethers.js
             ▼
┌─────────────────────────────────┐
│  Hardhat / Ethereum Node        │   ← Smart contracts (Solidity)
│  contracts/                     │
│   VoterRegistry.sol             │
│   ElectionManager.sol           │
│   BallotBox.sol                 │
└─────────────────────────────────┘
```

---

## Integration Points

### What's new (integration layer)

| File | Purpose |
|------|---------|
| `src/vc_mfa/enroll.py` | VC share generation during voter registration |
| `src/vc_mfa/authenticate.py` | VC-MFA login — overlays shares, issues auth token |
| `src/vc_mfa/blockchain_bridge.py` | Python → NestJS API bridge with VC token |
| `src/auth/db.py` | Voter DB extended with `eth_address` + `vc_share2_hash` |
| `app.py` | Unified Flask entry point + `/api/validate-token` endpoint |
| `apps/api/src/shared/guards/vc-mfa.guard.ts` | NestJS guard blocking votes without VC token |
| `apps/api/src/shared/services/vc-mfa.service.ts` | NestJS → Flask token validation |
| `apps/api/src/shared/vc-mfa.module.ts` | NestJS module wiring |
| `apps/api/src/modules/ballot/ballot.controller.ts` | Ballot controller with dual-guard (JWT + VC-MFA) |
| `apps/api/prisma/schema.prisma` | Schema updated with `ethAddress`, `vcShare2Hash`, `vcEnrolled` |

### How the token flow works

```
1. Voter uploads Share 2 on /login
2. Flask overlays S1 (server) + S2 (voter) → reconstructed image
3. Flask issues a one-time auth_token (stored in memory)
4. Voter's browser gets the token in their session
5. When casting a vote, Flask sends X-VC-Auth-Token to NestJS
6. NestJS VcMfaGuard calls Flask /api/validate-token
7. Flask marks token as used (one-time only)
8. NestJS proceeds with blockchain vote commit
```

---

## Setup & Running

### 1. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 2. Install Node dependencies (NestJS)
```bash
cd apps/api
npm install
```

### 3. Configure environment
```bash
cp .env.example .env
# Set FLASK_SECRET_KEY to a fresh random value before starting Flask.
# Keep .env, voter records, generated shares, and node_modules out of Git.
```

The Flask service refuses to start without a stable `FLASK_SECRET_KEY` of at least 32 characters. `data/voters.json` is created locally on first use and is intentionally excluded from version control. Existing voter records should be backed up securely before changing deployments; do not place them in the repository.

### 4. Run database migrations
```bash
cd apps/api
npx prisma migrate dev
```

### 5. Deploy smart contracts (Hardhat)
```bash
# In the project root
npx hardhat node          # Start local blockchain
npx hardhat run scripts/deploy.ts --network localhost
# Copy contract addresses to .env
```

### 6. Start NestJS API
```bash
cd apps/api
npm run start:dev
```

### 7. Start Flask app
```bash
# In project root
python app.py
```

### 8. Open the app
Visit **http://localhost:5000**

---

## Voter Flow

1. **Register** at `/register` → fills form, gets Share 2 PNG to download
2. **Login** at `/login` → uploads Share 2 + password → sees reconstructed secret image
3. **Vote** at `/vote` → selects candidate → vote committed to blockchain (requires VC token)
4. **Reveal** during reveal phase → vote revealed on-chain
5. **Results** at `/results` → live on-chain tally

---

## Security Properties

| Property | Mechanism |
|----------|-----------|
| Identity | Visual Cryptography — neither share alone reveals identity |
| One-time votes | Blockchain nullifier + one-time VC token |
| Vote secrecy | Commit-reveal scheme on blockchain |
| Tamper detection | Share 2 hash stored at enrollment |
| Audit trail | All events logged to `AuditLog` with tx hashes |

---

## Project Structure

```
vc-voting/
├── app.py                    # Main Flask entry point
├── requirements.txt
├── .env.example
├── src/
│   ├── core/
│   │   ├── drbg.py           # Ex-DRBG (from VC-MFA project)
│   │   └── graph.py
│   ├── crypto/
│   │   ├── vc.py             # Visual Cryptography (from VC-MFA project)
│   │   └── enhance.py
│   ├── auth/
│   │   ├── db.py             # Voter database
│   │   └── utils.py          # Secret image generation
│   └── vc_mfa/
│       ├── enroll.py         # ← INTEGRATION: enrollment
│       ├── authenticate.py   # ← INTEGRATION: VC-MFA auth + token
│       └── blockchain_bridge.py  # ← INTEGRATION: NestJS bridge
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── register.html
│   ├── download_share.html
│   ├── login.html
│   ├── vote_dashboard.html
│   ├── cast_vote.html
│   └── results.html
├── contracts/                # Solidity (from E-Voting project)
│   ├── VoterRegistry.sol
│   ├── ElectionManager.sol
│   └── BallotBox.sol
└── apps/
    └── api/                  # NestJS (from E-Voting project)
        ├── prisma/
        │   └── schema.prisma # ← UPDATED with VC-MFA fields
        └── src/
            ├── app.module.ts # ← UPDATED to import VcMfaModule
            ├── shared/
            │   ├── vc-mfa.module.ts      # ← NEW
            │   ├── guards/
            │   │   └── vc-mfa.guard.ts   # ← NEW
            │   └── services/
            │       └── vc-mfa.service.ts # ← NEW
            └── modules/
                └── ballot/
                    ├── ballot.controller.ts # ← UPDATED (dual guard)
                    └── ballot.module.ts     # ← UPDATED (imports VcMfaModule)
```
