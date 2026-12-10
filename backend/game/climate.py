"""Climate-zone helpers and immutable monthly climate profiles."""
from dataclasses import dataclass
from datetime import date
import hashlib

import requests
from django.core.cache import cache

from .weather_climate import sample_climate_map


ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def get_hemisphere(latitude):
    return "northern" if float(latitude) >= 0 else "southern"


def get_climate_zone(latitude, longitude=None):
    latitude = abs(float(latitude))
    if latitude < 23.5:
        return "tropical"
    if latitude < 35:
        return "subtropical"
    if latitude < 55:
        return "temperate"
    if latitude < 66.5:
        return "subpolar"
    return "polar"


def get_season(latitude, month):
    if get_hemisphere(latitude) == "southern":
        month = ((month + 5) % 12) + 1
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


@dataclass
class ClimateProfile:
    climate_zone: str
    hemisphere: str
    monthly_temperature: dict
    monthly_precipitation: dict
    monthly_humidity: dict
    monthly_cloud_cover: dict
    monthly_wind_speed: dict
    monthly_min_temperature: dict
    monthly_max_temperature: dict
    source: str

    def to_dict(self, latitude=None, longitude=None):
        monthly = {}
        for month in range(1, 13):
            monthly[str(month)] = {
                "temperature": self.monthly_temperature[month],
                "min_temperature": self.monthly_min_temperature[month],
                "max_temperature": self.monthly_max_temperature[month],
                "precipitation": self.monthly_precipitation[month],
                "humidity": self.monthly_humidity[month],
                "cloud_cover": self.monthly_cloud_cover[month],
                "wind_speed": self.monthly_wind_speed[month],
            }
        return {
            "climate_zone": self.climate_zone,
            "hemisphere": self.hemisphere,
            "source": self.source,
            "latitude": float(latitude) if latitude is not None else None,
            "longitude": float(longitude) if longitude is not None else None,
            "monthly": monthly,
        }



def climate_profile_from_dict(payload):
    """Rebuild a ClimateProfile from the immutable JSON snapshot on a Farm."""
    if not payload or not isinstance(payload.get("monthly"), dict):
        return None
    monthly = payload["monthly"]
    try:
        values = {
            month: monthly.get(str(month), monthly.get(month))
            for month in range(1, 13)
        }
        if any(value is None for value in values.values()):
            return None
        return ClimateProfile(
            climate_zone=payload.get("climate_zone", "temperate"),
            hemisphere=payload.get("hemisphere", "northern"),
            monthly_temperature={m: values[m]["temperature"] for m in values},
            monthly_min_temperature={m: values[m]["min_temperature"] for m in values},
            monthly_max_temperature={m: values[m]["max_temperature"] for m in values},
            monthly_precipitation={m: values[m]["precipitation"] for m in values},
            monthly_humidity={m: values[m]["humidity"] for m in values},
            monthly_cloud_cover={m: values[m]["cloud_cover"] for m in values},
            monthly_wind_speed={m: values[m]["wind_speed"] for m in values},
            source=payload.get("source", "stored_farm_climate_profile"),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _profile_from_map(latitude, longitude):
    sample = sample_climate_map(latitude, longitude)
    if sample is None:
        return None
    monthly = sample.monthly
    return ClimateProfile(
        climate_zone=get_climate_zone(latitude, longitude),
        hemisphere=get_hemisphere(latitude),
        monthly_temperature={m: monthly[m]["temperature"] for m in monthly},
        monthly_min_temperature={m: monthly[m]["min_temperature"] for m in monthly},
        monthly_max_temperature={m: monthly[m]["max_temperature"] for m in monthly},
        monthly_precipitation={m: monthly[m]["precipitation"] for m in monthly},
        monthly_humidity={m: monthly[m]["humidity"] for m in monthly},
        monthly_cloud_cover={m: monthly[m]["cloud_cover"] for m in monthly},
        monthly_wind_speed={m: monthly[m]["wind_speed"] for m in monthly},
        source=sample.source,
    )


def _fallback_profile(latitude, longitude):
    """Last-resort profile used only when both the raster and archive fail."""
    import math

    latitude = float(latitude)
    abs_lat = abs(latitude)
    if abs_lat < 23.5:
        base_temp, amplitude = 26.0, 3.0
    elif abs_lat < 35:
        base_temp, amplitude = 18.0, 10.0
    elif abs_lat < 55:
        base_temp, amplitude = 10.0, 15.0
    elif abs_lat < 66.5:
        base_temp, amplitude = 2.0, 18.0
    else:
        base_temp, amplitude = -10.0, 15.0

    values = {key: {} for key in (
        "temperature", "min_temperature", "max_temperature",
        "precipitation", "humidity", "cloud", "wind",
    )}
    for month in range(1, 13):
        seasonal = math.cos(2 * math.pi * (month - 7) / 12)
        if latitude < 0:
            seasonal *= -1
        temperature = base_temp + amplitude / 2 * seasonal
        values["temperature"][month] = temperature
        values["min_temperature"][month] = temperature - 5
        values["max_temperature"][month] = temperature + 5
        values["precipitation"][month] = 2.0
        values["humidity"][month] = 65.0
        values["cloud"][month] = 50.0
        values["wind"][month] = 15.0

    return ClimateProfile(
        climate_zone=get_climate_zone(latitude, longitude),
        hemisphere=get_hemisphere(latitude),
        monthly_temperature=values["temperature"],
        monthly_min_temperature=values["min_temperature"],
        monthly_max_temperature=values["max_temperature"],
        monthly_precipitation=values["precipitation"],
        monthly_humidity=values["humidity"],
        monthly_cloud_cover=values["cloud"],
        monthly_wind_speed=values["wind"],
        source="synthetic_emergency_fallback",
    )


def get_default_climate_profile(latitude, longitude):
    """
    Resolve climate in this order:
    1. local global raster (fast, repeatable, no API call);
    2. Open-Meteo historical archive (1991-2020) if the raster is absent;
    3. coarse emergency fallback if the network is unavailable.
    """
    latitude = round(float(latitude), 3)
    longitude = round(float(longitude), 3)

    map_profile = _profile_from_map(latitude, longitude)
    if map_profile is not None:
        return map_profile

    cache_key = "climate_profile_v2_" + hashlib.sha256(
        f"{latitude}:{longitude}".encode("utf-8")
    ).hexdigest()[:24]
    cached = cache.get(cache_key)
    if cached:
        return ClimateProfile(**cached)

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": "1991-01-01",
        "end_date": "2020-12-31",
        "daily": (
            "temperature_2m_mean,temperature_2m_min,temperature_2m_max,"
            "precipitation_sum,relative_humidity_2m_mean,"
            "cloud_cover_mean,wind_speed_10m_max"
        ),
        "timezone": "auto",
    }

    try:
        response = requests.get(ARCHIVE_URL, params=params, timeout=25)
        response.raise_for_status()
        daily = response.json()["daily"]
        monthly_values = {
            month: {key: [] for key in (
                "temperature", "min_temperature", "max_temperature",
                "precipitation", "humidity", "cloud", "wind",
            )}
            for month in range(1, 13)
        }
        source_keys = {
            "temperature": "temperature_2m_mean",
            "min_temperature": "temperature_2m_min",
            "max_temperature": "temperature_2m_max",
            "precipitation": "precipitation_sum",
            "humidity": "relative_humidity_2m_mean",
            "cloud": "cloud_cover_mean",
            "wind": "wind_speed_10m_max",
        }
        for index, day_text in enumerate(daily["time"]):
            month = date.fromisoformat(day_text).month
            for target, source_key in source_keys.items():
                value = daily.get(source_key, [None] * len(daily["time"]))[index]
                if value is not None:
                    monthly_values[month][target].append(float(value))

        defaults = {
            "temperature": 15.0, "min_temperature": 10.0,
            "max_temperature": 20.0, "precipitation": 2.0,
            "humidity": 65.0, "cloud": 50.0, "wind": 15.0,
        }
        averaged = {
            key: {
                month: (
                    sum(monthly_values[month][key]) / len(monthly_values[month][key])
                    if monthly_values[month][key] else defaults[key]
                )
                for month in range(1, 13)
            }
            for key in defaults
        }
        profile = ClimateProfile(
            climate_zone=get_climate_zone(latitude, longitude),
            hemisphere=get_hemisphere(latitude),
            monthly_temperature=averaged["temperature"],
            monthly_min_temperature=averaged["min_temperature"],
            monthly_max_temperature=averaged["max_temperature"],
            monthly_precipitation=averaged["precipitation"],
            monthly_humidity=averaged["humidity"],
            monthly_cloud_cover=averaged["cloud"],
            monthly_wind_speed=averaged["wind"],
            source="open_meteo_archive_1991_2020",
        )
        cache.set(cache_key, {
            "climate_zone": profile.climate_zone,
            "hemisphere": profile.hemisphere,
            "monthly_temperature": profile.monthly_temperature,
            "monthly_min_temperature": profile.monthly_min_temperature,
            "monthly_max_temperature": profile.monthly_max_temperature,
            "monthly_precipitation": profile.monthly_precipitation,
            "monthly_humidity": profile.monthly_humidity,
            "monthly_cloud_cover": profile.monthly_cloud_cover,
            "monthly_wind_speed": profile.monthly_wind_speed,
            "source": profile.source,
        }, 60 * 60 * 24 * 30)
        return profile
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return _fallback_profile(latitude, longitude)
