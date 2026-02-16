from django.views.decorators.http import require_POST
import os
import subprocess
import json
import logging
import time
from django.shortcuts import render
from django.conf import settings
from .forms import SheetMapForm, OldWardsForm
from .models import OldWards, SheetMap
from pdf2image import convert_from_path
from PIL import Image
from .utils import calculate_pixel_size, write_tfw, get_centroid_utm_coords, get_geotiff_corners, convert_tif_to_png
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from osgeo import osr, gdal

from django.contrib.gis.geos import GEOSGeometry
from .models import CadastralFeature

logger = logging.getLogger(__name__)

# AJAX endpoint: handle initial file upload, create PNG, return PNG URL
@csrf_exempt
@require_POST
def update_sheetno(request):
    """
    AJAX endpoint to update the sheetno of a SheetMap record, given identifying info from the selected tile.
    Expects JSON body: { district, vdc, ward, old_sheetno, new_sheetno }
    """
    try:
        data = json.loads(request.body.decode('utf-8'))
        district = data.get('district')
        vdc = data.get('vdc_name')
        ward = data.get('ward_no')
        old_sheetno = data.get('old_sheetno')
        new_sheetno = data.get('new_sheetno')
        logger.info(f"Updating sheetno for {district}, {vdc}, {ward} from {old_sheetno} to {new_sheetno}")
        if not (district and vdc and ward and old_sheetno and new_sheetno):
            return JsonResponse({'success': False, 'error': 'Missing required fields.'}, status=400)
        try:
            sheet = SheetMap.objects.get(district__iexact=district, vdc_name__iexact=vdc, ward_no=ward, sheetno__iexact=old_sheetno)
        except SheetMap.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Sheet not found.'}, status=404)
        sheet.sheetno = new_sheetno
        sheet.save()
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

@csrf_exempt
@require_POST
def upload_and_preview_png(request):
    uploaded_file = request.FILES.get('file')
    if not uploaded_file:
        return JsonResponse({'success': False, 'error': 'No file uploaded.'})
    base_name, ext = os.path.splitext(os.path.basename(uploaded_file.name))
    ext = ext.lower()
    output_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
    os.makedirs(output_dir, exist_ok=True)
    temp_path = os.path.join(output_dir, f"{base_name}_upload{ext}")
    with open(temp_path, 'wb+') as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)
    tif_path = os.path.join(output_dir, f"{base_name}.tif")
    
    try:
        if ext == '.pdf':
            images = convert_from_path(temp_path, dpi=300)
            images[0].save(tif_path, "TIFF")
        elif ext in ['.tif', '.tiff']:
            with Image.open(temp_path) as img:
                img.save(tif_path, "TIFF")
        else:
            os.remove(temp_path)
            return JsonResponse({'success': False, 'error': f"Unsupported file type: {ext}"})
        try:
            os.remove(temp_path)
        except OSError as e:
            logger.warning(f"Could not remove temp file {temp_path}: {e}")

        png_path = convert_tif_to_png(tif_path)
        png_url = settings.MEDIA_URL + 'georeferenced/' + os.path.basename(png_path)
        return JsonResponse({'success': True, 'png_url': png_url, 'tif_name': os.path.basename(tif_path)})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})

from django.contrib.gis.db.models.functions import Centroid
from django.contrib.gis.db.models import Func
from django.db.models import FloatField

class X(Func):
    function = 'ST_X'
    output_field = FloatField()

class Y(Func):
    function = 'ST_Y'
    output_field = FloatField()

def upload_cadastral_map(request):
    # Annotate with centroid coordinates for valid geometries
    wards_qs = OldWards.objects.filter(geometry__isnull=False).annotate(
        centroid=Centroid('geometry')
    ).annotate(
        lon=X('centroid'),
        lat=Y('centroid')
    ).values('district', 'vdc_name', 'ward_no', 'lon', 'lat')
    
    ward_data = list(wards_qs)
    ward_data_json = json.dumps(ward_data)
    sheet_maps = SheetMap.objects.all().order_by('-created_at')


    if request.method == 'POST':
        # New workflow: get data from hidden form
        tif_name = request.POST.get('file')
        png_path = request.POST.get('png_path')
        district = request.POST.get('district')
        vdc_name = request.POST.get('vdc_name')
        ward_no = request.POST.get('ward_no')
        sheetno = request.POST.get('sheetno')

        if not (tif_name and district and vdc_name and ward_no and sheetno):
            return render(request, 'upload.html', {
                'form': SheetMapForm(),
                'wardform': OldWardsForm(),
                'ward_data_json': ward_data_json,
                'sheet_maps': sheet_maps,
                'error': 'Missing required fields.'
            })

        output_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
        tif_path = os.path.join(output_dir, tif_name)
        
        # Robustly handle png_path: extract filename and ensure it's relative to MEDIA_ROOT
        # Because png_path comes from a URL (forward slashes), os.path.basename on Windows might fail to split it.
        if png_path:
            filename = png_path.replace('\\', '/').split('/')[-1]
            png_rel_path = f"georeferenced/{filename}"
        else:
            png_rel_path = ''

        # Georeference using selected ward
        try:
            warddata = OldWards.objects.get(district=district, vdc_name=vdc_name, ward_no=ward_no)
        except OldWards.DoesNotExist:
            return render(request, 'upload.html', {
                'form': SheetMapForm(),
                'wardform': OldWardsForm(),
                'ward_data_json': ward_data_json,
                'sheet_maps': sheet_maps,
                'error': 'Selected ward not found.'
            })

        # Use default scale/dpi for now (or you can add fields to the form)
        scale = 2500
        dpi = 300
        width, height = Image.open(tif_path).size
        centroid_x, centroid_y, epsg = get_centroid_utm_coords(warddata.geometry)
        pixel_size = calculate_pixel_size(scale, dpi)
        try:
            write_tfw(tif_path, pixel_size, width, height, centroid_x, centroid_y, epsg)
        except Exception as e:
            return render(request, 'upload.html', {
                'form': SheetMapForm(),
                'wardform': OldWardsForm(),
                'ward_data_json': ward_data_json,
                'sheet_maps': sheet_maps,
                'error': f'Error writing georeference info: {e}'
            })

        # Create Cloud Optimized GeoTIFF (COG)
        cog_path = tif_path.replace('.tif', '_cog.tif')
        try:
            subprocess.run([
                "gdal_translate",
                "-of", "COG",
                tif_path,
                cog_path
            ], check=True)
        except subprocess.CalledProcessError as e:
            logger.error(f"GDAL COG creation error: {e}")
            cog_path = tif_path

        # Save SheetMap model
        relative_path = os.path.relpath(cog_path, settings.MEDIA_ROOT)
        sheetmap = SheetMap(
            png_path=png_rel_path,
            district=district,
            vdc_name=vdc_name,
            ward_no=ward_no,
            sheetno=sheetno,
            dpi=dpi,
            scale=scale
        )
        sheetmap.file.name = relative_path.replace('\\', '/')
        sheetmap.save()

        # Refresh sheet_maps after save
        sheet_maps = SheetMap.objects.all().order_by('-created_at')
        return render(request, 'upload.html', {
            'form': SheetMapForm(),
            'wardform': OldWardsForm(),
            'ward_data_json': ward_data_json,
            'sheet_maps': sheet_maps,
            'success': 'Map saved successfully!'
        })
    else:
        form = SheetMapForm()
        wardform = OldWardsForm()
        return render(request, 'upload.html', {
            'form': form,
            'wardform': wardform,
            'ward_data_json': ward_data_json,
            'sheet_maps': sheet_maps
        })



def map_view(request, layer_name=None):
    # Handle upload form POST
    wards_qs = OldWards.objects.all().values('district', 'vdc_name', 'ward_no')
    ward_data = list(wards_qs)
    ward_data_json = json.dumps(ward_data)
    sheet_maps = SheetMap.objects.all().order_by('-created_at')
    if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        form = SheetMapForm(request.POST, request.FILES)
        wardform = OldWardsForm(request.POST)

        if form.is_valid() and wardform.is_valid():
            cadastral_map = form.save(commit=False)
            uploaded_file = request.FILES['file']
            scale = form.cleaned_data['scale']
            dpi = form.cleaned_data['dpi']

            ward_no = wardform.cleaned_data['ward_no']
            district = wardform.cleaned_data['district']
            vdc_name = wardform.cleaned_data['vdc_name']

            try:
                warddata = OldWards.objects.get(district=district, vdc_name=vdc_name, ward_no=ward_no)
            except OldWards.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'Selected ward not found.'})

            output_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
            os.makedirs(output_dir, exist_ok=True)

            base_name, ext = os.path.splitext(os.path.basename(uploaded_file.name))
            ext = ext.lower()
            tif_path = os.path.join(output_dir, f"{base_name}.tif")

            temp_path = os.path.join(output_dir, f"{base_name}_upload{ext}")
            with open(temp_path, 'wb+') as destination:
                for chunk in uploaded_file.chunks():
                    destination.write(chunk)

            if ext == '.pdf':
                images = convert_from_path(temp_path, dpi=dpi)
                images[0].save(tif_path, "TIFF")
            elif ext in ['.tif', '.tiff']:
                img = Image.open(temp_path)
                img.save(tif_path, "TIFF")
            else:
                os.remove(temp_path)
                return JsonResponse({'success': False, 'error': f"Unsupported file type: {ext}"})

            os.remove(temp_path)
            png_path = convert_tif_to_png(tif_path)

            width, height = Image.open(tif_path).size
            centroid_x, centroid_y, epsg = get_centroid_utm_coords(warddata.geometry)
            pixel_size = calculate_pixel_size(scale, dpi)

            try:
                write_tfw(tif_path, pixel_size, width, height, centroid_x, centroid_y, epsg)
            except Exception as e:
                return JsonResponse({'success': False, 'error': f"Error writing georeference info: {e}"})

            cog_path = tif_path.replace('.tif', '_cog.tif')
            try:
                subprocess.run([
                    "gdal_translate",
                    "-of", "COG",
                    tif_path,
                    cog_path
                ], check=True)
            except subprocess.CalledProcessError as e:
                logger.error(f"GDAL COG creation error: {e}")
                cog_path = tif_path

            relative_path = os.path.relpath(cog_path, settings.MEDIA_ROOT)
            cadastral_map.file.name = relative_path.replace('\\', '/')
            cadastral_map.save()

            # Success response for AJAX
            return JsonResponse({'success': True})
        else:
            # Form errors
            errors = form.errors.as_json() + wardform.errors.as_json()
            return JsonResponse({'success': False, 'error': errors})

    # GET: show map and upload form
    form = SheetMapForm()
    wardform = OldWardsForm()

    tif_url = png_url = top_left = top_right = bottom_left = None
    if layer_name:
        georef_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
        cog_tif_name = f"{layer_name}_cog.tif"
        cog_tif_path = os.path.join(georef_dir, cog_tif_name)
        orig_tif_path = os.path.join(georef_dir, f"{layer_name}.tif")
        png_name = f"{layer_name}.png"
        png_path = os.path.join(georef_dir, png_name)

        tif_path = None
        if os.path.exists(cog_tif_path):
            tif_path = cog_tif_path
            tif_url = settings.MEDIA_URL + 'georeferenced/' + cog_tif_name
        elif os.path.exists(orig_tif_path):
            tif_path = orig_tif_path
            tif_url = settings.MEDIA_URL + 'georeferenced/' + f"{layer_name}.tif"
        if os.path.exists(png_path):
            png_url = settings.MEDIA_URL + 'georeferenced/' + png_name
        
        # FIX: Use whichever tif_path is available for corner extraction
        if tif_path:
            try:
                top_left, top_right, bottom_left = get_geotiff_corners(tif_path)
            except Exception as e:
                return render(request, 'error.html', {'message': f"Error reading GeoTIFF corners: {e}"})

    return render(request, 'map_view.html', {
        'tif_url': tif_url,
        'png_url': png_url,
        'top_left': top_left,
        'top_right': top_right,
        'bottom_left': bottom_left,
        'form': form,
        'wardform': wardform,
        'ward_data_json': ward_data_json,
        'sheet_maps': sheet_maps,
    })

@csrf_exempt
def save_transformed_image(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            corners = data.get('corners', [])
            rotation = data.get('rotation', 0)
            layer_name = data.get('tifName', '')

            # 1. Input Validation
            if not layer_name:
                return JsonResponse({'error': 'Missing layer_name'}, status=400)

            if not corners or len(corners) != 4:
                return JsonResponse({'error': f'Invalid corners data. Expected 4 points, got {len(corners)}'}, status=400)

            # Validate coordinate types and ranges
            geo_corners = []
            try:
                for c in corners:
                    lng = float(c['lng'])
                    lat = float(c['lat'])
                    if not (-180 <= lng <= 180) or not (-90 <= lat <= 90):
                        raise ValueError(f"Coordinates out of bounds: lat={lat}, lng={lng}")
                    geo_corners.append((lng, lat))
            except (ValueError, KeyError) as e:
                return JsonResponse({'error': f'Invalid coordinate values: {str(e)}'}, status=400)

            logger.info(f'Received valid corners for {layer_name}')

            georef_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
            
            # Resolve file paths
            target_tif_name = layer_name
            if layer_name.endswith('_cog.tif'):
                target_tif_name = layer_name.replace('_cog.tif', '.tif')
            
            tif_path = os.path.join(georef_dir, target_tif_name)
            
            # Fallback for naming mismatch
            if not os.path.exists(tif_path):
                tif_path = os.path.join(georef_dir, layer_name)
                
            if not os.path.exists(tif_path):
                return JsonResponse({'error': f'TIFF file not found: {os.path.basename(tif_path)}'}, status=404)

            # 2. Update Georeference with Retry Logic (for Windows file locking)
            max_retries = 3
            retry_delay = 1 # seconds
            
            import time
            from osgeo import osr, gdal

            for attempt in range(max_retries):
                try:
                    # Open TIFF
                    ds = gdal.Open(tif_path, gdal.GA_Update)
                    if ds is None:
                        raise IOError("Failed to open TIFF file")

                    width = ds.RasterXSize
                    height = ds.RasterYSize
                    px_corners = [(0,0), (width,0), (0,height), (width,height)]

                    # Build GCPs
                    gcps = []
                    for (px, py), (lng, lat) in zip(px_corners, geo_corners):
                        gcps.append(gdal.GCP(lng, lat, 0.0, float(px), float(py)))

                    # Set correct SRS using WKT (EPSG:4326)
                    srs = osr.SpatialReference()
                    srs.ImportFromEPSG(4326)
                    ds.SetGCPs(gcps, srs.ExportToWkt())
                    ds.FlushCache()
                    ds = None # Close dataset
                    
                    logger.info(f"Successfully updated georeference for {tif_path}")
                    break # Success, exit loop
                except Exception as e:
                    logger.warning(f"Attempt {attempt+1}/{max_retries} failed to update {tif_path}: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(retry_delay)
                    else:
                        return JsonResponse({'error': f'Failed to update TIFF georeference after {max_retries} attempts. File might be locked. Error: {str(e)}'}, status=500)

            # 3. Regenerate COG
            cog_path = tif_path.replace('.tif', '_cog.tif')
            if tif_path != cog_path:
                logger.info(f"Regenerating COG at {cog_path}")
                try:
                    # Use a separate thread or just subprocess to avoid blocking too long, 
                    # but here we wait to ensure consistency.
                    subprocess.run([
                        "gdal_translate",
                        "-of", "COG",
                        tif_path,
                        cog_path
                    ], check=True)
                except subprocess.CalledProcessError as e:
                    logger.error(f"GDAL COG regeneration error: {e}")
                    # We return success for the georeference even if COG gen fails, 
                    # but warn the client.
                    return JsonResponse({'message': 'Transformed saved, but COG generation failed.', 'warning': str(e)})

            return JsonResponse({'message': 'Transformed image data saved and TIFF updated successfully'})

        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON data'}, status=400)
        except Exception as e:
            logger.exception("Unexpected error in save_transformed_image")
            return JsonResponse({'error': f"Internal Server Error: {str(e)}"}, status=500)
    else:
        return JsonResponse({'error': 'Invalid request method'}, status=405)
    
from .vectorization import vectorize_raster, gdal_polygonize_to_geojson

def vectorize_image(request):
    tif_name = request.GET.get('tif')  # ?tif=layer_name.tif
    if not tif_name:
        return JsonResponse({'error': 'Missing TIFF filename parameter (tif)'}, status=400)

    georef_dir = os.path.join(settings.MEDIA_ROOT, 'georeferenced')
    path = os.path.join(georef_dir, tif_name)

    if not os.path.exists(path):
        # Try checking for COG if original not found, or vice versa
        if '_cog' not in tif_name:
             path_cog = os.path.join(georef_dir, tif_name.replace('.tif', '_cog.tif'))
             if os.path.exists(path_cog):
                 path = path_cog
        
    if not os.path.exists(path):
        return JsonResponse({'error': f'TIFF file not found: {tif_name}'}, status=404)

    try:
        # Use the imported vectorize_raster function
        geojson = vectorize_raster(path, output_dir=os.path.join(settings.MEDIA_ROOT, "digitization"))
        return JsonResponse(geojson)
    except Exception as e:
        return JsonResponse({'error': f"Vectorization failed: {str(e)}"}, status=500)

def save_feature(request):        
    if request.method == "POST":
        try:
            # Get the form data
            geometry_json = request.POST.get('geometry')
            if not geometry_json:
                 return JsonResponse({'success': False, 'error': 'No geometry provided'})

            geom = GEOSGeometry(geometry_json)
            
            # Determine correct EPSG for accurate area calculation (UTM zone)
            # Use the centroid logic from utils
            _, _, epsg = get_centroid_utm_coords(geom)

            # Transform to UTM for accurate area calculation
            geom.transform(epsg)
            area_sq_m = geom.area  # Area in square meters
            
            # Convert to Ropani system
            ropani = area_sq_m / 508.74
            remaining = ropani
            
            # Break down into Ropani-Ana-Paisa-Dam
            ropani_int = int(remaining)
            remaining = (remaining - ropani_int) * 16
            ana_int = int(remaining)
            remaining = (remaining - ana_int) * 4
            paisa_int = int(remaining)
            remaining = (remaining - paisa_int) * 4
            dam_int = int(round(remaining))
            
            # Format as traditional measurement
            area_rapd = f"{ropani_int}-{ana_int}-{paisa_int}-{dam_int}"
            
            # Create and save the feature with EXACT field names
            feature = CadastralFeature(
                name=request.POST.get('name'),
                parcel_no=request.POST.get('parcel_no'),
                ward_no=request.POST.get('ward_no', ''),
                vdc_name=request.POST.get('vdc_name', ''),
                district=request.POST.get('district', ''),
                province=request.POST.get('province', 'Province 3'),  # Default if not provided
                owner=request.POST.get('owner', ''),
                area_sq_msq=area_sq_m,
                area_Lalpurga_msq=area_sq_m,  # Assuming same unless you have different calculation
                area_sq_rapd=area_rapd,
                geometry=GEOSGeometry(geometry_json) # Save as original 4326

            )
            feature.save()
            
            return JsonResponse({'success': True})
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
            
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})