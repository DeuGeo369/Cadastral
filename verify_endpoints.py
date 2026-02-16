
import os
import io
import json
import django
from django.conf import settings
from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'CMS.settings')
django.setup()

from digitizer.models import SheetMap, OldWards, CadastralFeature

def verify():
    client = Client()
    print("Starting verification...")

    # 1. Test Upload
    print("\n--- Testing Upload ---")
    with open('sample_map.tif', 'rb') as f:
        tif_content = f.read()
    
    # Create a dummy ward if needed (already verified existence, but safety first)
    if not OldWards.objects.exists():
        OldWards.objects.create(district="Achham", vdc_name="TestVDC", ward_no="1", geometry="MULTIPOLYGON(((0 0, 0 1, 1 1, 1 0, 0 0)))")

    # Get a valid ward
    ward = OldWards.objects.first()
    
    data = {
        'file': SimpleUploadedFile('sample_map_v2.tif', tif_content, content_type='image/tiff'),
        'district': ward.district,
        'vdc_name': ward.vdc_name,
        'ward_no': ward.ward_no,
        'sheetno': 'TEST-SCRIPT-01',
        # png_path is optional
    }
    
    # The upload view logic is split: 
    # AJAX POST to upload_and_preview_png (for preview) 
    # OR Form POST to upload_cadastral_map (for final save)
    # The form in `map_view.html` submits to `/digitizer/upload/` which maps to `upload_cadastral_map`.
    # But wait, `upload_cadastral_map` in `views.py` expects `tif_name` (string) in POST, not FILE, 
    # implying the file was already uploaded via `upload_and_preview_png`? 
    # Let's check `views.py`: 
    # `if request.method == 'POST': ... tif_name = request.POST.get('file') ...` 
    # It seems the "New workflow" expects the file to be PRE-UPLOADED.
    
    # Let's try the `upload_and_preview_png` first.
    response = client.post('/digitizer/upload_and_preview_png/', {'file': data['file']})
    print(f"Upload Preview Response: {response.status_code}")
    if response.status_code != 200:
        print(f"Error: {response.content}")
        return

    json_resp = response.json()
    if not json_resp.get('success'):
        print(f"Upload failed: {json_resp.get('error')}")
        return
        
    tif_name = json_resp['tif_name']
    png_url = json_resp['png_url']
    print(f"File uploaded as: {tif_name}")

    # Now verify the final save via `upload_cadastral_map`
    save_data = {
        'file': tif_name,
        'png_path': png_url,
        'district': ward.district,
        'vdc_name': ward.vdc_name,
        'ward_no': ward.ward_no,
        'sheetno': 'TEST-SCRIPT-01'
    }
    response = client.post('/digitizer/upload/', save_data)
    print(f"Save Map Response: {response.status_code}")
    
    if response.status_code != 200:
        print(f"Error Content: {response.content[:500]}")

    if SheetMap.objects.filter(sheetno='TEST-SCRIPT-01').exists():
        print("PASS: SheetMap saved successfully.")
    else:
        print("FAIL: SheetMap not found in DB.")

    # 2. Test Georeference Update
    print("\n--- Testing Georeference Update ---")
    data = {
        'tifName': tif_name,
        'corners': [
            {'lat': 28.0, 'lng': 84.0},
            {'lat': 28.0, 'lng': 85.0},
            {'lat': 27.0, 'lng': 84.0},
            {'lat': 27.0, 'lng': 85.0} # Incorrect order for simple rect but valid for function execution
        ],
        'rotation': 0
    }
    response = client.post('/digitizer/save-transformed-image/', 
                          data=json.dumps(data), 
                          content_type='application/json')
    print(f"Georeference Response: {response.status_code}")
    if response.status_code == 200:
        print("PASS: Georeference updated.")
    else:
        print(f"FAIL: {response.content}")

    # 3. Test Vectorization
    print("\n--- Testing Vectorization ---")
    response = client.get(f'/digitizer/vectorize-image/?tif={tif_name}')
    print(f"Vectorize Response: {response.status_code}")
    
    if response.status_code == 200:
        geojson = response.json()
        if geojson.get('type') == 'FeatureCollection':
            print(f"PASS: Returned {len(geojson.get('features', []))} features.")
        else:
            print(f"FAIL: unexpected response format: {geojson.keys()}")
    else:
        print(f"FAIL: {response.content}")

    # 4. Test Save Feature
    print("\n--- Testing Save Feature ---")
    feature_data = {
        'name': 'Test Feature',
        'parcel_no': '999',
        'geometry': '{ "type": "Polygon", "coordinates": [ [ [ 84.0, 28.0 ], [ 84.1, 28.0 ], [ 84.1, 28.1 ], [ 84.0, 28.1 ], [ 84.0, 28.0 ] ] ] }',
        'district': 'Achham', # Dummy
        # other fields optional
    }
    response = client.post('/digitizer/save_feature/', feature_data)
    print(f"Save Feature Response: {response.status_code}")
    if response.status_code == 200 and response.json().get('success'):
         print("PASS: Feature saved.")
         if CadastralFeature.objects.filter(parcel_no='999').exists():
             feat = CadastralFeature.objects.get(parcel_no='999')
             print(f"Saved Area: {feat.area_sq_msq} sq.m")
         else:
             print("FAIL: Feature not in DB.")
    else:
        print(f"FAIL: {response.content}")

if __name__ == "__main__":
    verify()
