// static/js/map_workflow.js

// Handles UI logic for left panel and map for cadastral workflow

document.addEventListener('DOMContentLoaded', function () {
  // --- Panel switching logic ---
  function toggleSection(sectionId) {
    const sections = ['uploadSection', 'georefSection', 'digitizeSection', 'viewSection'];
    sections.forEach(id => {
      const section = document.getElementById(id);
      if (section) section.style.display = id === sectionId ? 'block' : 'none';
    });
  }
  window.toggleSection = toggleSection;

  // --- Map logic ---
  const map = L.map('map').setView([28.5, 84], 9);
  const tifUrl = window.tifUrl;
  const pngUrl = window.pngUrl;

  // Base maps
  const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19 }).addTo(map);
  const satellite = L.tileLayer('https://{s}.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', {
    subdomains: ['mt0','mt1','mt2','mt3'], maxZoom: 19
  });
  const baseLayers = { "OpenStreetMap": osm, "Satellite": satellite };
  
  //add layer control to variable
  const layerControl = L.control.layers(baseLayers).addTo(map);

  // Add Distortable Image for georeferencing
  if (pngUrl) {
    try {
      const img = L.distortableImageOverlay(pngUrl, {
        corners: [
          L.latLng(Top, Left),
          L.latLng(Top, Right),
          L.latLng(Bottom, Left),
          L.latLng(Bottom, Right)
        ],
        suppressToolbar: false,
        actions: [L.DragAction , L.RotateAction,L.OpacityAction, L.LockAction],
        editable: false,
      }).addTo(map);
      // Add layer to control
      layerControl.addOverlay(img, 'Georeferenced Image');
      if (img) {
        const editToggle = document.getElementById('editToggle');
        if (editToggle) {
          editToggle.addEventListener('change', () => {
            if (editToggle.checked) {
              img.editing.enable();
              console.log('Editing enabled');
            } else {
              img.editing.disable();
                console.log('Editing disabled');
            }
          });
        }
        const completeButton = document.getElementById('completeButton');
        if (completeButton) {
          completeButton.addEventListener('click', () => {
            const corners = img.getCorners();
            const rotation = img.getAngle();
            const tifName = tifUrl ? tifUrl.split('/').pop() : '';
            fetch('/digitizer/save-transformed-image/', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ corners, rotation, tifName }),
            })
            .then(response => response.json())
            .then(data => console.log('Server Response:', data))
            .catch(error => console.error('Error saving transformed image:', error));
          });
        }
      }
    } catch (error) {
      console.error("Error adding Distortable Image Overlay:", error);
    }
  }

  // --- Digitization logic: Fetch and display GeoJSON on Add Vertices ---
  let digitizeLayer = null;
  const addVerticesBtn = document.querySelector('#digitizeSection .btn.btn-primary');
  if (addVerticesBtn) {
    addVerticesBtn.addEventListener('click', function () {
      fetch('/digitizer/vectorize-image/')
        .then(response => response.json())
        .then(geojson => {
          // Remove previous layer if exists
          if (digitizeLayer) {
            map.removeLayer(digitizeLayer);
          }
          console.log('Fetched GeoJSON:', geojson);
            digitizeLayer = L.geoJSON(geojson, {
            pointToLayer: function (_unused, latlng) {
              // Draw a circle marker at the point location
              return L.circleMarker(latlng, {
                radius: 1, // pixels
                color: '#ffffff',
                fillColor: '#ffffff',
                fillOpacity: 0.8,
                weight: 2
              });
            },
            style: { color: '#e67e22', weight: 2, fillOpacity: 0.2 }
            }).addTo(map);
          if (digitizeLayer.getBounds && digitizeLayer.getBounds().isValid()) {
            map.fitBounds(digitizeLayer.getBounds(), { maxZoom: 21 });
          }
        })
        .catch(err => {
          alert('Failed to fetch vectorized data.');
          console.error(err);
        });
      fetch(tifUrl)
        .then(response => response.arrayBuffer())
        .then(arrayBuffer => parseGeoraster(arrayBuffer))
        .then(georaster => {
          const overlayLayer = new GeoRasterLayer({
            georaster: georaster,
            opacity: 1,
            resolution: 256 // Increase resolution (tile size in pixels)
          });
    
          // Add overlay above base layers
          overlayLayer.addTo(map);
          layerControl.addOverlay(overlayLayer, 'Georeferenced Overlay');
          map.fitBounds(overlayLayer.getBounds());
        })
        .catch(error => {
          console.error("Error loading GeoTIFF:", error);
        });
  });
  }
});
