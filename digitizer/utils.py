from django.contrib.gis.geos import GEOSGeometry
from django.contrib.gis.gdal import CoordTransform, SpatialReference
from osgeo import gdal, osr
from PIL import Image
import logging

logger = logging.getLogger(__name__)


def calculate_pixel_size(scale, dpi):
    """
    Calculate pixel size in map units (meters) per pixel
    scale: map scale denominator (e.g. 2500 for 1:2500)
    dpi: dots per inch of scanned image
    """
    return (scale * 0.0254) / dpi  # 0.0254 meters per inch


def write_tfw(tif_path, pixel_size, width, height, centroid_x, centroid_y, epsg):
    """
    Write geotransform and projection into GeoTIFF (no separate TFW file needed).
    """
    try:
        src_ds = gdal.Open(tif_path, gdal.GA_Update)

        # Calculate top-left corner from centroid
        origin_x = centroid_x - (width / 2.0) * pixel_size
        origin_y = centroid_y + (height / 2.0) * pixel_size

        # Set geotransform: [top-left x, pixel width, 0, top-left y, 0, -pixel height]
        geotransform = [origin_x, pixel_size, 0, origin_y, 0, -pixel_size]
        logger.info(f"Geotransform: {geotransform}")
        src_ds.SetGeoTransform(geotransform)

        # Set projection (e.g., UTM Zone 44N or 45N)
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(epsg)
        src_ds.SetProjection(srs.ExportToWkt())

        src_ds.FlushCache()
        src_ds = None  # Close the file
    except Exception as e:
        logger.error(f"Error writing geotransform/projection: {e}")
        raise e


def get_centroid_utm_coords(geom):
    """
    Convert centroid of input geometry to appropriate UTM zone and return coords + EPSG code.
    """
    centroid = geom.centroid
    lon = centroid.x
    # Nepal roughly splits between UTM zones 44N and 45N
    if lon < 84:
        epsg = 32644
    else:
        epsg = 32645

    source = SpatialReference(4326)
    target = SpatialReference(epsg)
    ct = CoordTransform(source, target)
    centroid.transform(ct)
    return centroid.x, centroid.y, epsg


def convert_tif_to_png(tif_path):
    """
    Convert a TIFF image to PNG format.
    """
    png_path = tif_path.replace('.tif', '.png')
    with Image.open(tif_path) as im:
        im.convert('RGB').save(png_path, 'PNG')
    return png_path


def get_geotiff_corners(tif_path):
    """
    Get the geographic coordinates (lat, lon) of top-left, top-right, and bottom-left corners of the GeoTIFF.
    Returns tuples in (lat, lon) order for use in Leaflet.
    """
    ds = gdal.Open(tif_path)
    if not ds:
        raise RuntimeError("Failed to open GeoTIFF")

    gt = ds.GetGeoTransform()
    width = ds.RasterXSize
    height = ds.RasterYSize

    def px_to_proj(x, y):
        proj_x = gt[0] + x * gt[1] + y * gt[2]
        proj_y = gt[3] + x * gt[4] + y * gt[5]
        return proj_x, proj_y

    # Projected coordinates of corners
    tl_proj = px_to_proj(0, 0)
    tr_proj = px_to_proj(width, 0)
    bl_proj = px_to_proj(0, height)

    # Set up coordinate transform to WGS84 lat/lon
    source_sr = osr.SpatialReference(wkt=ds.GetProjection())
    target_sr = osr.SpatialReference()
    target_sr.ImportFromEPSG(4326)  # WGS84 lat/lon
    transform = osr.CoordinateTransformation(source_sr, target_sr)

    tl_lon, tl_lat, _ = transform.TransformPoint(*tl_proj)
    tr_lon, tr_lat, _ = transform.TransformPoint(*tr_proj)
    bl_lon, bl_lat, _ = transform.TransformPoint(*bl_proj)

    # Return in (lat, lon) order for Leaflet
    return (tl_lat, tl_lon), (tr_lat, tr_lon), (bl_lat, bl_lon)