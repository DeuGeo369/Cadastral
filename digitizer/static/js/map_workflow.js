// static/js/map_workflow.js
alert('✅ map_workflow.js is executing!');

document.addEventListener('DOMContentLoaded', function () {
  alert('✅ DOM fully loaded');
  
  // Debug Leaflet availability
  if (!window.L) {
    alert('❌ Leaflet not loaded! Check script loading order');
    return;
  }
  console.log('Leaflet version:', L.version);

  // --- Panel switching logic ---
  function toggleSection(sectionId) {
    const sections = ['uploadSection', 'georefSection', 'digitizeSection', 'viewSection'];
    sections.forEach(id => {
      const section = document.getElementById(id);
      if (section) section.style.display = id === sectionId ? 'block' : 'none';
    });
    
    // Enable draw control only for digitize section
    if (sectionId === 'digitizeSection') {
      initDrawControls();
    }
  }
  window.toggleSection = toggleSection;

  // --- Map initialization ---
  const map = L.map('map').setView([28.5, 84], 12);
  const tifUrl = window.tifUrl;
  const pngUrl = window.pngUrl;

  // Base maps
  const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { 
    maxZoom: 19 
  }).addTo(map);
  
  const satellite = L.tileLayer('https://{s}.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', {
    subdomains: ['mt0','mt1','mt2','mt3'], 
    maxZoom: 19
  });
  
  const baseLayers = { 
    "OpenStreetMap": osm, 
    "Satellite": satellite 
  };
  
  // Add layer control
  const layerControl = L.control.layers(baseLayers).addTo(map);

  // --- Draw Controls Initialization ---
  let drawControl, drawnItems;
  
  function initDrawControls() {
    console.log('Initializing draw controls...');
    
    // Feature group for drawn items
    drawnItems = new L.FeatureGroup();
    map.addLayer(drawnItems);

    // Draw control configuration
    drawControl = new L.Control.Draw({
      position: 'topright',
      draw: {
        polygon: {
          allowIntersection: false,
          showArea: true,
          metric: true,
          shapeOptions: {
            color: '#3388ff',
            weight: 4,
            opacity: 0.5,
            fillOpacity: 0.2
          }
        },
        polyline: false,
        rectangle: false,
        circle: false,
        marker: false,
        circlemarker: false
      },
      edit: {
        featureGroup: drawnItems,
        edit: true,
        remove: true
      }
    });

    // Add to map
    map.addControl(drawControl);
    console.log('Draw control added to map');

    // Event handlers
    map.on(L.Draw.Event.CREATED, function (e) {
      const layer = e.layer;
      drawnItems.addLayer(layer);
      console.log('New layer created:', layer);
      
      if (e.layerType === 'polygon') {
        const geoJSON = layer.toGeoJSON();
        document.getElementById('geometry').value = JSON.stringify(geoJSON.geometry);
      }
    });

    map.on(L.Draw.Event.EDITED, function (e) {
      console.log('Layer edited:', e.layers);
      e.layers.eachLayer(function(layer) {
        if (layer instanceof L.Polygon) {
          const geoJSON = layer.toGeoJSON();
          document.getElementById('geometry').value = JSON.stringify(geoJSON.geometry);
        }
      });
    });

    map.on(L.Draw.Event.DELETED, function (e) {
      console.log('Layers deleted:', e.layers);
      document.getElementById('geometry').value = '';
    });

    // Debugging checks
    setTimeout(() => {
      const drawToolbar = document.querySelector('.leaflet-draw-toolbar-top');
      console.log('Draw toolbar exists:', !!drawToolbar);
      if (drawToolbar) {
        console.log('Draw toolbar styles:', window.getComputedStyle(drawToolbar));
        drawToolbar.style.zIndex = 1000; // Force z-index if needed
      }
    }, 500);
  }

  // --- Distortable Image for georeferencing ---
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
        actions: [L.DragAction, L.RotateAction, L.OpacityAction, L.LockAction],
        editable: false,
      }).addTo(map);
      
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

  // --- Digitization logic ---
  let digitizeLayer = null;
  const addVerticesBtn = document.querySelector('#digitizeSection .btn.btn-primary');
  
  if (addVerticesBtn) {
    addVerticesBtn.addEventListener('click', function () {
      fetch('/digitizer/vectorize-image/')
        .then(response => response.json())
        .then(geojson => {
          if (digitizeLayer) {
            map.removeLayer(digitizeLayer);
          }
          
          digitizeLayer = L.geoJSON(geojson, {
            pointToLayer: function (_unused, latlng) {
              return L.circleMarker(latlng, {
                radius: 1,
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
        
      if (tifUrl) {
        fetch(tifUrl)
          .then(response => response.arrayBuffer())
          .then(arrayBuffer => parseGeoraster(arrayBuffer))
          .then(georaster => {
            const overlayLayer = new GeoRasterLayer({
              georaster: georaster,
              opacity: 1,
              resolution: 256
            });
            overlayLayer.addTo(map);
            layerControl.addOverlay(overlayLayer, 'Georeferenced Overlay');
            map.fitBounds(overlayLayer.getBounds());
          })
          .catch(error => {
            console.error("Error loading GeoTIFF:", error);
          });
      }
    });
  }
});
