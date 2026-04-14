from PIL import Image, ImageFilter, ImageOps
import sys
import os

def enhance_vc_image(input_path, output_path=None):
    """
    Applies image processing transformations to 'clean up' a Visual Cryptography reconstruction.
    
    The reconstruction has:
    - Secret Black regions: 100% Black pixels.
    - Secret White regions: ~50% Black / 50% White pixels (random noise).
    
    To recover the clean image:
    1. Apply Gaussian Blur to average the high-frequency 50% noise into a uniform grey.
    2. Apply Thresholding to separate the Dark Black (Secret) from the Grey (Background).
    """
    print(f"Enhancing: {input_path}")
    
    img = Image.open(input_path).convert("L")
    
    # 1. Multiple Transformations Pipeline
    
    # Step A: Gaussian Blur
    # Radius depends on the pixel size. For 1x1 pixels, radius 1-2 is usually good.
    # This turns the "salt and pepper" noise of background into a flat grey.
    blurred = img.filter(ImageFilter.GaussianBlur(radius=2))
    
    # Step B: Thresholding (Binarization)
    # Background (White regions) is now roughly grey (~127).
    # Foreground (Black regions) is still black (~0).
    # We set a threshold between 0 and 127. Let's pick 80.
    threshold_val = 90
    
    # Pixels darker than threshold -> 0 (Black)
    # Pixels lighter than threshold -> 255 (White)
    cleaned = blurred.point(lambda p: 0 if p < threshold_val else 255)
    
    # Step C: Optional Morphological cleanup (not always needed but helps with edges)
    # Using Min/Max filter to remove remaining specks if any
    # cleaned = cleaned.filter(ImageFilter.MinFilter(3)) 
    
    if output_path is None:
        name, ext = os.path.splitext(input_path)
        output_path = f"{name}_enhanced{ext}"
        
    cleaned.save(output_path)
    print(f"Complete. Saved to: {output_path}")
    return output_path

if __name__ == "__main__":
    if len(sys.argv) > 1:
        enhance_vc_image(sys.argv[1])
    else:
        print("Usage: python src/crypto/enhance.py <image_file>")
