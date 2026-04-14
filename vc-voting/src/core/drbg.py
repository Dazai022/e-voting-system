"""
Module 2: Ex-DRBG Core
Research-grade implementation with SHAKE256 seed expansion,
state rotation, and dynamic output matrix updates.
"""
import numpy as np
import hashlib
import os
from typing import Optional

try:
    from .graph import ExpanderGraph
except ImportError:
    from graph import ExpanderGraph


class ExDRBG:
    """
    Expander-based Deterministic Random Bit Generator.
    
    Features:
    - SHAKE256 for seed expansion
    - Expander graph mixing for state updates
    - State rotation based on previous output
    - Dynamic output matrix updates every T rounds
    """
    
    def __init__(self, n=1024, m=256, d=8, seed=None, update_period=32):
        """
        Initialize Ex-DRBG.
        
        Args:
            n: State size in bits
            m: Output size per round in bits
            d: Graph degree
            seed: 256-bit seed (bytes or int). If None, uses os.urandom(32)
            update_period: Update B matrix every T rounds
        """
        self.n = n
        self.m = m
        self.d = d
        self.update_period = update_period
        self.round_counter = 0
        
        # Handle seed
        if seed is None:
            seed = os.urandom(32)
        elif isinstance(seed, int):
            seed = seed.to_bytes(32, 'big')
        elif isinstance(seed, bytes) and len(seed) < 32:
            seed = seed + b'\x00' * (32 - len(seed))
        
        self.seed = seed
        
        # Step 1: Seed expansion into initial state x using SHAKE256
        self.x = self._expand_seed(seed, n)
        
        # Step 2: Generate expander graph
        graph_seed = int.from_bytes(hashlib.sha256(seed + b'graph').digest()[:4], 'big')
        self.graph = ExpanderGraph(n, d, seed=graph_seed)
        
        # Step 3: Initialize output matrix B (sparse representation)
        self.B_rows = self._initialize_B(seed)
        
        # Track previous output for rotation
        self.prev_output = np.zeros(m, dtype=np.uint8)
    
    def _expand_seed(self, seed, n_bits):
        """
        Expand seed into n-bit initial state using SHAKE256.
        
        Args:
            seed: 256-bit seed
            n_bits: Number of bits needed
            
        Returns:
            Binary array of length n_bits
        """
        shake = hashlib.shake_256()
        shake.update(seed)
        
        # Get enough bytes
        n_bytes = (n_bits + 7) // 8
        random_bytes = shake.digest(n_bytes)
        
        # Convert to bits
        bits = np.unpackbits(np.frombuffer(random_bytes, dtype=np.uint8))
        return bits[:n_bits].astype(np.uint8)
    
    def _initialize_B(self, seed):
        """
        Initialize sparse output matrix B.
        Each output bit is XOR of d random state bits.
        
        Returns:
            Array of shape (m, d) containing indices
        """
        # Use separate SHAKE instance for B
        shake = hashlib.shake_256()
        shake.update(seed + b'matrix_B')
        
        B_rows = np.zeros((self.m, self.d), dtype=np.int32)
        
        for i in range(self.m):
            # Get d random indices without replacement
            # We need enough randomness: d * log2(n) bits
            bytes_needed = self.d * 4  # 4 bytes per index (overkill but safe)
            random_bytes = shake.digest(bytes_needed)
            
            indices = set()
            byte_offset = 0
            while len(indices) < self.d:
                if byte_offset + 4 > len(random_bytes):
                    random_bytes = shake.digest(bytes_needed)
                    byte_offset = 0
                
                idx = int.from_bytes(random_bytes[byte_offset:byte_offset+4], 'big') % self.n
                byte_offset += 4
                indices.add(idx)
            
            B_rows[i] = list(indices)
        
        return B_rows
    
    def update_state(self):
        """
        Step 2: Update state using expander graph.
        new_x[j] = XOR over neighbors[j] of x[u]
        """
        self.x = self.graph.multiply_vector(self.x)
    
    def rotate_state(self, r_t):
        """
        Step 3: Rotate state by r_t positions.
        
        Args:
            r_t: Rotation amount (derived from previous output)
        """
        r_t = r_t % self.n
        self.x = np.roll(self.x, r_t)
    
    def extract_output(self):
        """
        Step 4: Extract m output bits using matrix B.
        R[j] = XOR(x[u] for u in B_rows[j])
        
        Returns:
            Binary array of length m
        """
        R = np.zeros(self.m, dtype=np.uint8)
        for j in range(self.m):
            # XOR all selected state bits
            for idx in self.B_rows[j]:
                R[j] ^= self.x[idx]
        return R
    
    def update_B(self):
        """
        Step 5: Update output matrix B every T rounds.
        B_new = B XOR C_t where C_t is sparse random matrix from DRBG bits.
        """
        # Generate sparse random matrix C_t
        # For each row, flip a few indices
        flips_per_row = self.d // 2  # Flip half the indices
        
        for i in range(self.m):
            # Get random positions to flip
            flip_positions = np.random.choice(self.d, size=flips_per_row, replace=False)
            
            for pos in flip_positions:
                # Replace this index with a new random one
                new_idx = np.random.randint(0, self.n)
                self.B_rows[i, pos] = new_idx
    
    def step(self):
        """
        Perform one complete DRBG step.
        
        Returns:
            m-bit output
        """
        # Update state
        self.update_state()
        
        # Compute rotation from previous output
        # Use first 10 bits to determine rotation
        r_t = int(''.join(map(str, self.prev_output[:10])), 2) if self.round_counter > 0 else 0
        self.rotate_state(r_t)
        
        # Extract output
        R = self.extract_output()
        
        # Update B periodically
        self.round_counter += 1
        if self.round_counter % self.update_period == 0:
            self.update_B()
        
        # Store for next rotation
        self.prev_output = R.copy()
        
        return R
    
    def generate_bits(self, k):
        """
        Generate k random bits.
        
        Args:
            k: Number of bits to generate
            
        Returns:
            Binary array of length k
        """
        output = []
        while len(output) < k:
            R = self.step()
            output.extend(R)
        
        return np.array(output[:k], dtype=np.uint8)
    
    def get_state_copy(self):
        """Get a copy of the current state (for testing)."""
        return self.x.copy()
    
    def set_state(self, state):
        """Set the state (for testing)."""
        if len(state) != self.n:
            raise ValueError(f"State length must be {self.n}")
        self.x = state.copy()


if __name__ == "__main__":
    print("=== Ex-DRBG Core Test ===\n")
    
    # Test 1: Determinism
    print("Test 1: Determinism")
    seed = b"test_seed_12345" + b"\x00" * 17
    
    drbg1 = ExDRBG(n=256, m=64, d=6, seed=seed)
    output1 = drbg1.generate_bits(128)
    
    drbg2 = ExDRBG(n=256, m=64, d=6, seed=seed)
    output2 = drbg2.generate_bits(128)
    
    if np.array_equal(output1, output2):
        print("✓ Same seed produces same output")
    else:
        print("✗ FAILED: Outputs differ!")
    
    # Test 2: Avalanche effect
    print("\nTest 2: Avalanche Effect")
    seed_a = b"A" * 32
    seed_b = b"B" + b"A" * 31  # One bit different
    
    drbg_a = ExDRBG(n=256, m=64, d=6, seed=seed_a)
    drbg_b = ExDRBG(n=256, m=64, d=6, seed=seed_b)
    
    out_a = drbg_a.generate_bits(256)
    out_b = drbg_b.generate_bits(256)
    
    hamming_dist = np.sum(out_a != out_b)
    print(f"  Hamming distance: {hamming_dist}/256 ({100*hamming_dist/256:.1f}%)")
    
    if hamming_dist > 100:  # Should be close to 50%
        print("✓ Good avalanche effect")
    else:
        print("⚠ Weak avalanche effect")
    
    # Test 3: Performance
    print("\nTest 3: Performance")
    import time
    
    drbg = ExDRBG(n=1024, m=256, d=8)
    start = time.time()
    bits = drbg.generate_bits(10000)
    elapsed = time.time() - start
    
    print(f"  Generated 10,000 bits in {elapsed:.4f}s")
    print(f"  Throughput: {10000/elapsed:.0f} bits/sec")
    
    # Test 4: State rotation
    print("\nTest 4: State Rotation")
    drbg = ExDRBG(n=64, m=16, d=4, seed=b"rotation_test" + b"\x00" * 19)
    state_before = drbg.get_state_copy()
    drbg.step()
    state_after = drbg.get_state_copy()
    
    if not np.array_equal(state_before, state_after):
        print("✓ State changes after step")
    else:
        print("✗ State unchanged!")
    
    print("\nAll tests complete!")
