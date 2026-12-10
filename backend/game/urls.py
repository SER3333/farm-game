from django.urls import path

from .views import world_detail, farm_create, weather_current


urlpatterns = [
    path('world/', world_detail, name='world-detail'),
    path("farms/", farm_create, name="farm-create"),
    path("weather/current/", weather_current, name="weather-current"),
]