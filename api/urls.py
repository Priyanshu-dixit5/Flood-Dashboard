from django.urls import path
from . import views

urlpatterns = [
    path('health/', views.health_check, name='api_health'),
    path('ndvi/', views.get_ndvi, name='api_ndvi'),
    path('ndwi/', views.get_ndwi, name='api_ndwi'),
]
