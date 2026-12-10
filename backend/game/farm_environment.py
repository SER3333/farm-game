import requests
from datetime import datetime
from zoneinfo import ZoneInfo
from django.utils import timezone

from .soil import get_soil_data
from .climate import get_default_climate_profile
from .models import GameWorld
from .weather_engine import initialize_farm_weather

NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def get_location_data(latitude, longitude):
    """Отримує країну та адміністративний регіон за координатами."""
    response = requests.get(
        NOMINATIM_URL,
        params={
            "lat": latitude,
            "lon": longitude,
            "format": "json",
            "zoom": 10,
            "addressdetails": 1,
        },
        headers={"User-Agent": "FarmGame/1.0"},
        timeout=10,
    )
    response.raise_for_status()
    address = response.json().get("address", {})
    return {
        "country": address.get("country", ""),
        "region": (
            address.get("state")
            or address.get("region")
            or address.get("province")
            or ""
        ),
    }


def get_weather_location_data(latitude, longitude):
    """Отримує timezone та висоту над рівнем моря через Open-Meteo."""
    response = requests.get(
        OPEN_METEO_URL,
        params={
            "latitude": latitude,
            "longitude": longitude,
            "timezone": "auto",
        },
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()
    return {
        "timezone": data.get("timezone", ""),
        "elevation": data.get("elevation"),
        "utc_offset_seconds": data.get("utc_offset_seconds"),
    }


def get_elevation(latitude, longitude):
    return get_weather_location_data(latitude, longitude)["elevation"]


def get_timezone(latitude, longitude):
    return get_weather_location_data(latitude, longitude)["timezone"]


def initialize_farm_environment(farm):
    """
    Зберігає незмінні початкові карти ґрунту й клімату,
    після чого створює перший погодний запис на дату ігрового світу.
    """
    latitude = float(farm.latitude)
    longitude = float(farm.longitude)

    location = get_location_data(latitude, longitude)
    weather_location = get_weather_location_data(latitude, longitude)
    soil = get_soil_data(latitude, longitude, farm.climate_zone)
    climate = get_default_climate_profile(latitude, longitude)

    farm.country = location["country"]
    farm.region = location["region"]
    farm.timezone = weather_location["timezone"]
    farm.elevation = weather_location["elevation"]

    farm.natural_soil_type = soil.soil_type
    farm.natural_soil_ph = soil.ph
    farm.natural_soil_fertility = soil.fertility
    farm.natural_soil_organic_matter = soil.organic_matter
    farm.natural_soil_moisture = soil.moisture
    farm.natural_nitrogen = soil.nitrogen
    farm.natural_phosphorus = soil.phosphorus
    farm.natural_potassium = soil.potassium
    farm.soil_data_source = soil.source

    farm.natural_nitrogen_g_kg = soil.nitrogen_g_kg
    farm.natural_soc_g_kg = soil.soc_g_kg
    farm.natural_clay_pct = soil.clay_pct
    farm.natural_sand_pct = soil.sand_pct
    farm.natural_silt_pct = soil.silt_pct
    farm.natural_cec = soil.cec
    farm.natural_water_holding = soil.water_holding

    farm.climate_profile = climate.to_dict(latitude, longitude)
    farm.climate_data_source = climate.source

    farm.save(update_fields=[
        "country", "region", "timezone", "elevation",
        "natural_soil_type", "natural_soil_ph",
        "natural_soil_fertility", "natural_soil_moisture",
        "natural_nitrogen", "natural_phosphorus", "natural_potassium",
        "soil_data_source", "natural_soil_organic_matter",
        "natural_nitrogen_g_kg", "natural_soc_g_kg",
        "natural_clay_pct", "natural_sand_pct", "natural_silt_pct",
        "natural_cec", "natural_water_holding",
        "climate_profile", "climate_data_source",
    ])

    world = GameWorld.objects.first()
    if world:
        game_date = world.current_date
    else:
        try:
            game_date = datetime.now(ZoneInfo(farm.timezone)).date()
        except (KeyError, ValueError, TypeError):
            game_date = timezone.localdate()

    initialize_farm_weather(farm, game_date)
    return farm
