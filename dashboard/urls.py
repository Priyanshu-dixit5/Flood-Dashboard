from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('refresh_tree/', views.refresh_tree, name='refresh_tree'),
    path('action/', views.handle_action, name='action'),
    path('calculate_index/', views.calculate_index_view, name='calculate_index'),
    path('download_copernicus/', views.download_copernicus, name='download_copernicus'),
    path('download_copernicus_range/', views.download_copernicus_range, name='download_range'),
    path('download_gee/', views.download_gee_data, name='download_gee_data'),
    path('load_raster_bounds/', views.load_raster_bounds, name='load_raster_bounds'),
    path('load_vector_layer/', views.load_vector_layer, name='load_vector_layer'),
    path('upload_layer/', views.upload_layer, name='upload_layer'),
    path('load_map/<str:layer_name>/', views.load_map, name='load_map'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('temporal_layers/', views.temporal_layers, name='temporal_layers'),
    path('convert_layer/', views.convert_layer, name='convert_layer'),
]
