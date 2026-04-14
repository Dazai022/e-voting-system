import numpy as np
from PIL import Image
import os
import sys

# Allow import from local src directory
try:
    from src.core.drbg import ExDRBG
except ImportError:
    try:
        from ..core.drbg import ExDRBG
    except (ImportError, ValueError):
        pass  # DRBG will be injected at runtime

class VisualCrypto:
    """
    Implements (2,2) Visual Cryptography Scheme.
    Uses Ex-DRBG for randomness.
    """
    def __init__(self, drbg_instance=None):
        """
        Initialize with a DRBG instance.
        If None, creates a default ExDRBG.
        """
        if drbg_instance:
            self.drbg = drbg_instance
        else:
            self.drbg = ExDRBG()

    def generate_shares(self, image_path_or_obj):
        """
        Generates two shares from a secret image.
        
        :param image_path_or_obj: Path to image or PIL Image object
        :return: (share1, share2) as PIL Images
        """
        # 1. Load and process image
        if isinstance(image_path_or_obj, str):
            img = Image.open(image_path_or_obj)
        else:
            img = image_path_or_obj

        # Convert to 1-bit binary (L mode then threshold, or '1' mode)
        # We treat pixel < 128 as BLACK (1) and >= 128 as WHITE (0)
        # Standard VC convention: 1 = Ink (Black), 0 = Paper (White)
        img_gray = img.convert('L')
        img_arr = np.array(img_gray)
        
        # Create binary matrix: 1 for black, 0 for white
        # Pixels < 128 become 1 (black)
        secret_bin = (img_arr < 128).astype(np.uint8)
        
        h, w = secret_bin.shape
        
        # 2. Get randomness from DRBG
        # We need 1 random bit per pixel to select the basis matrix row permutation
        total_pixels = h * w
        random_bits = self.drbg.generate_bits(total_pixels)
        
        # 3. Construct Shares
        # Each pixel expands to 1x2 block
        # share1 and share2 will have size (h, 2*w)
        s1 = np.zeros((h, 2*w), dtype=np.uint8)
        s2 = np.zeros((h, 2*w), dtype=np.uint8)
        
        # Reshape random bits to match image grid for easier vectorized processing
        r_grid = random_bits.reshape((h, w))
        
        # Vectorized implementation for speed
        # We can construct the 2 columns for all pixels at once
        
        # Define the two subpixel columns
        # Column 0 and Column 1 for Share 1 (S1_0, S1_1)
        # Column 0 and Column 1 for Share 2 (S2_0, S2_1)
        
        # Matrices for Subpixels (h, w)
        s1_0 = np.zeros((h, w), dtype=np.uint8)
        s1_1 = np.zeros((h, w), dtype=np.uint8)
        s2_0 = np.zeros((h, w), dtype=np.uint8)
        s2_1 = np.zeros((h, w), dtype=np.uint8)
        
        # Logic:
        # WHITE (secret=0): Shares are Same.
        #   r=0: S1=[1,0], S2=[1,0]
        #   r=1: S1=[0,1], S2=[0,1]
        # BLACK (secret=1): Shares are Complementary.
        #   r=0: S1=[1,0], S2=[0,1]
        #   r=1: S1=[0,1], S2=[1,0]
        
        # Let's break it down:
        # Base pattern for S1 is determined purely by r:
        #   r=0 -> [1, 0]
        #   r=1 -> [0, 1]
        # This holds true for BOTH black and white pixels for Share 1.
        
        # S1 Left Pixel (col 0): 1 if r=0 else 0
        s1_0 = (r_grid == 0).astype(np.uint8)
        # S1 Right Pixel (col 1): 1 if r=1 else 0  (= inverse of s1_0)
        s1_1 = (r_grid == 1).astype(np.uint8)
        
        # Base pattern for S2 depends on Secret Pixel (P):
        #   If P=0 (White): S2 = S1
        #   If P=1 (Black): S2 = Inverse(S1)
        
        s2_0 = np.where(secret_bin == 0, s1_0, 1 - s1_0)
        s2_1 = np.where(secret_bin == 0, s1_1, 1 - s1_1)
        
        # Interleave columns to form final (h, 2w) arrays
        # s1 columns: 0, 2, 4... = s1_0
        # s1 columns: 1, 3, 5... = s1_1
        s1[:, 0::2] = s1_0
        s1[:, 1::2] = s1_1
        
        s2[:, 0::2] = s2_0
        s2[:, 1::2] = s2_1
        
        return self._to_image(s1), self._to_image(s2)

    def _to_image(self, bin_arr):
        """Helper to convert 0/1 (white/black) array back to PIL Image (0=black, 255=white)"""
        # Input: 1=Black, 0=White
        # Output Image: 0=Black, 255=White
        # So we need to map 1 -> 0 and 0 -> 255
        pixel_vals = ((1 - bin_arr) * 255).astype(np.uint8)
        return Image.fromarray(pixel_vals, mode='L')

    @staticmethod
    def overlay(share1, share2):
        """
        Simulate superimposing two shares.
        Visual Cryptography relies on OR operation (black + white = black).
        Since we treat 0 as black in PIL images usually, but mapped differently above.
        Let's work with the PIL objects directly.
        """
        # Convert to arrays where 0=Black, 255=White
        a1 = np.array(share1)
        a2 = np.array(share2)
        
        # In physical transparency:
        # Black (ink) blocks light. White (transparent) passes light.
        # Result is Black if EITHER is Black.
        # In our 0-255 scale (0=Black):
        # Result = MIN(pixel1, pixel2) corresponds to logical AND of "Light Passing"
        # Or logical OR of "Ink Presence".
        
        recon_arr = np.minimum(a1, a2)
        return Image.fromarray(recon_arr, mode='L')

if __name__ == "__main__":
    # Test Block
    print("--- Visual Cryptography Test ---")
    
    # 1. Create a dummy secret image (Checkboard pattern)
    w, h = 50, 50
    secret_np = np.zeros((h, w), dtype=np.uint8)
    # Checkboard
    secret_np[::10, :] = 1 # Horizontal lines (Black=1)
    secret_np[:, ::10] = 1 # Vertical lines
    
    # Convert manually to "Image" format (0=Black, 255=White) for the input function expectation
    # Our array has 1=Black. So input image should have 0 where array is 1.
    input_img_arr = ((1 - secret_np) * 255).astype(np.uint8)
    input_img = Image.fromarray(input_img_arr, mode='L')
    input_img.save("vc_test_secret.png")
    
    # 2. Initialize System
    drbg = ExDRBG(n=1024, degree=8, seed=999)
    vc = VisualCrypto(drbg)
    
    # 3. Generate Shares
    print("Generating shares...")
    s1, s2 = vc.generate_shares(input_img)
    s1.save("vc_test_s1.png")
    s2.save("vc_test_s2.png")
    
    # 4. Reconstruct
    print("Reconstructing...")
    recon = VisualCrypto.overlay(s1, s2)
    recon.save("vc_test_recon.png")
    print("Test Complete. Created vc_test_*.png files.")
