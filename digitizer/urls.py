from django.urls import path
from . import views
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path

urlpatterns = [
    path('upload/', views.upload_cadastral_map, name='upload'),
    path('map/<str:layer_name>/', views.map_view, name='map_view'),
    path('save-transformed-image/', views.save_transformed_image, name='save_transformed_image'),
    path('vectorize-image/', views.vectorize_image, name='vectorize_image'),
    path('upload_and_preview_png/', views.upload_and_preview_png, name='upload_and_preview_png'),
    path('update_sheetno/', views.update_sheetno, name='update_sheetno'),
    path('save_feature/', views.save_feature, name='save_feature'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)