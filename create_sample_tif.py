
import numpy as np
from PIL import Image, ImageDraw
import os
from osgeo import gdal, osr

def create_sample_tif(filename="sample_map.tif"):
    width, height = 500, 500
    
    # Create an image with a white background
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    
    # Draw some random shapes (rectangles and circles) to simulate parcels
    draw.rectangle([50, 50, 150, 150], outline=0, width=3)
    draw.rectangle([200, 50, 300, 150], outline=0, width=3)
    draw.ellipse([50, 200, 150, 300], outline=0, width=3)
    draw.polygon([(250, 200), (300, 300), (200, 300)], outline=0, width=3)
    
    # Save as TIFF
    image.save(filename)
    print(f"Created {filename}")

if __name__ == "__main__":
    current_dir = os.getcwd()
    file_path = os.path.join(current_dir, "sample_map.tif")
    create_sample_tif(file_path)
