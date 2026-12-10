"""Deterministic day-by-day local weather simulation for each farm."""
from datetime import datetime, timedelta
import hashlib
import random
from zoneinfo import ZoneInfo

from django.utils import timezone

from .models import WeatherDay


def _daily_seed(farm_id, day, world_seed):
    raw = f"{world_seed}:{farm_id}:{day.isoformat()}".encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16)


def _month_profile(farm, day):
    profile = farm.climate_profile or {}
    monthly = profile.get("monthly", {})
    return monthly.get(str(day.month)) or monthly.get(day.month) or {
        "temperature": 15.0,
        "min_temperature": 10.0,
        "max_temperature": 20.0,
        "precipitation": 2.0,
        "humidity": 65.0,
        "cloud_cover": 50.0,
        "wind_speed": 12.0,
    }


def _clamp(value, lower, upper):
    return max(lower, min(upper, value))


def _initial_state(observation, day, profile, climate_data_source):
    """Seed the sequence with current observations when available."""
    observation = observation or {}
    if observation:
        return {
            "temperature": float(observation.get("temperature", profile["temperature"])),
            "humidity": float(observation.get("humidity", profile["humidity"])),
            "cloud_cover": float(observation.get("cloud_cover", profile["cloud_cover"])),
            "wind_speed": float(observation.get("wind_speed", profile["wind_speed"])),
            "wind_direction": int(observation.get("wind_direction", 0)),
            "precipitation": float(observation.get("precipitation", 0.0)),
            "rainfall_mm": float(observation.get("rainfall_mm", observation.get("precipitation", 0.0))),
            "weather_code": int(observation.get("weather_code", 0)),
            "source": observation.get("source", "open_meteo_current"),
            "date": day.isoformat(),
        }
    return {
        "temperature": float(profile["temperature"]),
        "humidity": float(profile["humidity"]),
        "cloud_cover": float(profile["cloud_cover"]),
        "wind_speed": float(profile["wind_speed"]),
        "wind_direction": 0,
        "precipitation": 0.0,
        "rainfall_mm": 0.0,
        "weather_code": 0,
        "source": climate_data_source or "climate_baseline",
        "date": day.isoformat(),
    }


def _simulate_from_previous(previous, profile, day, rng):
    baseline = float(profile["temperature"])
    min_temp = float(profile.get("min_temperature", baseline - 5.0))
    max_temp = float(profile.get("max_temperature", baseline + 5.0))
    previous_anomaly = float(previous["temperature"]) - baseline
    temperature = baseline + 0.72 * previous_anomaly + rng.gauss(0.0, 1.8)
    temperature = _clamp(temperature, min_temp - 5.0, max_temp + 5.0)

    average_rain = max(0.0, float(profile["precipitation"]))
    rain_probability = _clamp(0.08 + average_rain / 14.0, 0.08, 0.78)
    rainfall = 0.0
    if rng.random() < rain_probability:
        conditional_mean = max(0.5, average_rain / rain_probability)
        rainfall = min(80.0, rng.expovariate(1.0 / conditional_mean))

    humidity = _clamp(
        float(profile["humidity"])
        + 0.35 * (float(previous["humidity"]) - float(profile["humidity"]))
        + (8.0 if rainfall > 0 else -2.0)
        + rng.gauss(0.0, 5.0),
        15.0,
        100.0,
    )
    cloud = _clamp(
        float(profile["cloud_cover"])
        + 0.3 * (float(previous["cloud_cover"]) - float(profile["cloud_cover"]))
        + (22.0 if rainfall > 0 else -8.0)
        + rng.gauss(0.0, 10.0),
        0.0,
        100.0,
    )
    wind = _clamp(
        float(profile["wind_speed"])
        + 0.45 * (float(previous["wind_speed"]) - float(profile["wind_speed"]))
        + rng.gauss(0.0, 2.2),
        0.0,
        45.0,
    )
    direction = int(rng.randrange(0, 360))

    if rainfall >= 10:
        code = 63
    elif rainfall > 0:
        code = 61
    elif cloud >= 85:
        code = 3
    elif cloud >= 55:
        code = 2
    elif cloud >= 20:
        code = 1
    else:
        code = 0

    return {
        "date": day.isoformat(),
        "temperature": round(temperature, 2),
        "humidity": round(humidity, 1),
        "cloud_cover": round(cloud, 1),
        "wind_speed": round(wind, 2),
        "wind_direction": direction,
        "precipitation": round(rainfall, 2),
        "rainfall_mm": round(rainfall, 2),
        "weather_code": code,
        "source": "simulated_from_climate_baseline",
    }


def seed_initial_weather(farm, observed_weather=None, day=None):
    """Create the first persisted weather state for a new farm."""
    if day is None:
        try:
            day = datetime.now(ZoneInfo(farm.timezone)).date()
        except (KeyError, ValueError, TypeError):
            day = timezone.localdate()
    profile = _month_profile(farm, day)
    observed_weather = observed_weather or {}
    state = _initial_state(
        observed_weather,
        day,
        profile,
        farm.climate_data_source,
    )
    state["date"] = day.isoformat()
    record, _ = WeatherDay.objects.get_or_create(
        farm=farm,
        date=day,
        defaults={"weather_data": state},
    )
    return record


def simulate_weather_day(farm, day, world_seed=20260930):
    """Create exactly one weather record, continuing from the previous day."""
    existing = WeatherDay.objects.filter(farm=farm, date=day).first()
    if existing:
        return existing

    previous_record = WeatherDay.objects.filter(
        farm=farm,
        date=day - timedelta(days=1),
    ).first()
    if previous_record is None:
        raise ValueError(
            f"Cannot simulate {day}: previous day's weather is missing. "
            "Generate weather sequentially or seed the initial day first."
        )

    profile = _month_profile(farm, day)
    rng = random.Random(_daily_seed(farm.pk, day, world_seed))
    state = _simulate_from_previous(
        previous_record.weather_data,
        profile,
        day,
        rng,
    )
    record, _ = WeatherDay.objects.get_or_create(
        farm=farm,
        date=day,
        defaults={"weather_data": state},
    )
    return record


def advance_weather_to_date(farm, target_date, world_seed=20260930):
    """Fill every missing day in order; repeated calls are idempotent."""
    latest = WeatherDay.objects.filter(farm=farm).order_by("-date").first()
    if latest is None:
        seed_initial_weather(farm, day=target_date)
        return WeatherDay.objects.get(farm=farm, date=target_date)

    if target_date <= latest.date:
        return latest

    current = latest.date + timedelta(days=1)
    while current <= target_date:
        simulate_weather_day(farm, current, world_seed=world_seed)
        current += timedelta(days=1)

    return WeatherDay.objects.get(farm=farm, date=target_date)
