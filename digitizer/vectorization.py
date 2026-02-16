# vectorizer/utils.py
import os
import cv2
import numpy as np
from shapely.geometry import Point, mapping
from django.conf import settings
from osgeo import gdal, ogr, osr
from PIL import Image as PILImage
import rasterio
import tempfile
import json

def vectorize_raster(image_path, save_intermediates=True, output_dir=None):
    # Read image in grayscale
    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)

    if img is None:
        # Fallback: try reading with rasterio (handles COGs/GeoTIFFs better)
        try:
            with rasterio.open(image_path) as src:
                data = src.read(1)
                # Normalize to 8-bit for OpenCV
                if data.dtype != 'uint8':
                    img = cv2.normalize(data, None, 0, 255, cv2.NORM_MINMAX, dtype=cv2.CV_8U)
                else:
                    img = data
        except Exception as e:
            # If both fail, we can't proceed
            pass
            
    if img is None:
        raise ValueError(f"Could not read image data from {image_path}")

    # Prepare output directory
    if output_dir is None:
        output_dir = os.path.join(settings.MEDIA_ROOT, "digitization")
    os.makedirs(output_dir, exist_ok=True)

    # Save input image as PNG
    png_path = os.path.join(output_dir, os.path.splitext(os.path.basename(image_path))[0] + ".png")
    PILImage.fromarray(img).save(png_path)

    # Binary thresholding
    _, binary = cv2.threshold(img, 220, 255, cv2.THRESH_BINARY_INV)

    # Morphological operations to clean text
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    cleaned = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    binary = cv2.subtract(binary, cleaned)

    if save_intermediates:
        cv2.imwrite(os.path.join(output_dir, "binary_cleaned.png"), binary)

    # Detect contours
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Filter contours
    min_length = 1000
    filtered = [cnt for cnt in contours if cv2.arcLength(cnt, True) > min_length]

    # Approximate to bending points
    all_points = []
    for cnt in filtered:
        epsilon = 2.0  # tuning: smaller = more points
        approx = cv2.approxPolyDP(cnt, epsilon, True)
        for pt in approx:
            all_points.append(tuple(pt[0]))

    # Convert image coordinates to geographic coordinates
    features = []
    with rasterio.open(image_path) as src:
        transform = src.transform  # Extract the Affine transform
        crs = src.crs.to_string() if src.crs else None

        # Define the target CRS (EPSG:4326)
        target_crs = osr.SpatialReference()
        target_crs.ImportFromEPSG(4326)

        if not src.crs:
             # Fallback or error if no CRS
             # Ideally we should handle GCPs here, but for now just fail gracefully
             raise ValueError("Image does not have a defined CRS. Ensure it is georeferenced.")
        
        # Define the source CRS from the raster file
        source_crs = osr.SpatialReference()
        source_crs.ImportFromWkt(src.crs.to_wkt())

        # Create a coordinate transformation
        coord_transform = osr.CoordinateTransformation(source_crs, target_crs)

        for x, y in all_points:
            # Convert pixel coordinates to geographic coordinates
            lon, lat = rasterio.transform.xy(transform, y, x, offset='center')

            # Transform coordinates to EPSG:4326
            point = ogr.Geometry(ogr.wkbPoint)
            point.AddPoint(lon, lat)
            point.Transform(coord_transform)
            lon, lat = point.GetX(), point.GetY()

            # Create GeoJSON feature
            features.append({
                "type": "Feature",
                "geometry": mapping(Point(lat, lon)),
                "properties": {}
            })

    feature_collection = {
        "type": "FeatureCollection",
        "features": features
    }
    if crs:
        feature_collection["crs"] = {
            "type": "name",
            "properties": {"name": "EPSG:4326"}
        }

    return feature_collection



def gdal_polygonize_to_geojson(tif_path):
    """
    Polygonizes a binary TIFF and returns GeoJSON FeatureCollection.
    """
    src_ds = gdal.Open(tif_path)
    if src_ds is None:
        raise FileNotFoundError(f"Could not open raster file: {tif_path}")

    band = src_ds.GetRasterBand(1)
    if band is None:
        raise ValueError("Raster band not found for polygonization")

    # Create temporary GeoJSON file
    with tempfile.NamedTemporaryFile(delete=False, suffix=".geojson") as tmpfile:
        tmp_geojson = tmpfile.name

    driver = ogr.GetDriverByName("GeoJSON")
    if os.path.exists(tmp_geojson):
        driver.DeleteDataSource(tmp_geojson)

    out_ds = driver.CreateDataSource(tmp_geojson)

    # Spatial reference
    spatial_ref = osr.SpatialReference()
    spatial_ref.ImportFromWkt(src_ds.GetProjection())

    out_layer = out_ds.CreateLayer("polygonized", srs=spatial_ref, geom_type=ogr.wkbPolygon)
    out_layer.CreateField(ogr.FieldDefn("value", ogr.OFTInteger))

    # Perform polygonization
    gdal.Polygonize(band, None, out_layer, 0, [], callback=None)

    # Read GeoJSON output
    with open(tmp_geojson, "r", encoding="utf-8") as f:
        geojson_data = json.load(f)

    # Cleanup
    out_ds = None
    src_ds = None
    os.remove(tmp_geojson)

    return geojson_data
