"""Generate the deterministic global climate baseline GeoTIFF used by Farm Game.

The generated map is an explicitly synthetic game baseline, not observed weather
or a scientific climate product. Replace it with a licensed gridded climatology
when one is integrated into the asset pipeline.
"""
import math
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from django.core.management.base import BaseCommand


WIDTH = 720
HEIGHT = 360
RESOLUTION = 0.5
BANDS = (
    "mean_temperature_c",
    "min_temperature_c",
    "max_temperature_c",
    "mean_daily_precipitation_mm",
    "relative_humidity_pct",
    "cloud_cover_pct",
    "wind_speed_m_s",
)


def build_climate_arrays():
    """Build 12 monthly layers on a 0.5-degree global grid."""
    latitudes = 90.0 - (np.arange(HEIGHT, dtype=np.float32) + 0.5) * RESOLUTION
    longitudes = -180.0 + (np.arange(WIDTH, dtype=np.float32) + 0.5) * RESOLUTION
    lat = np.broadcast_to(latitudes[:, None], (HEIGHT, WIDTH))
    lon = np.broadcast_to(longitudes[None, :], (HEIGHT, WIDTH))
    abs_lat = np.abs(lat)

    # Smooth spatial variation prevents the fallback map from being a set of
    # identical latitude bands while keeping the result deterministic.
    spatial = (
        2.2 * np.sin(np.radians(lon * 1.7)) * np.cos(np.radians(lat))
        + 1.1 * np.cos(np.radians(lon * 0.65 + lat * 1.3))
    )
    base_temp = 29.0 - 0.55 * abs_lat + spatial
    seasonal_amplitude = np.clip(1.5 + abs_lat * 0.24, 1.5, 19.0)
    continentality = 1.0 + 0.18 * np.sin(np.radians(lon * 2.0))

    for month in range(1, 13):
        north_phase = math.cos(2.0 * math.pi * (month - 7) / 12.0)
        phase = np.where(lat >= 0, north_phase, -north_phase)
        mean_temp = base_temp + seasonal_amplitude * phase * continentality

        # Broad tropical rainfall maximum and latitude/longitude-dependent
        # seasonal wetness. Values represent a long-term daily average.
        tropical_rain = 2.8 * np.exp(-((abs_lat - 7.0) / 18.0) ** 2)
        midlatitude_rain = 1.4 * np.exp(-((abs_lat - 48.0) / 17.0) ** 2)
        monsoon = 1.0 + 0.55 * np.sin(
            2.0 * math.pi * (month - 4) / 12.0 + np.radians(lon * 0.35)
        ) * np.exp(-((abs_lat - 18.0) / 18.0) ** 2)
        precipitation = np.clip(
            (0.45 + tropical_rain + midlatitude_rain) * monsoon,
            0.05,
            12.0,
        )

        humidity = np.clip(
            82.0 - abs_lat * 0.34 + precipitation * 1.25
            + 5.0 * np.sin(np.radians(lon * 0.8 + month * 12)),
            22.0,
            98.0,
        )
        cloud = np.clip(
            18.0 + humidity * 0.58 + precipitation * 1.8,
            5.0,
            100.0,
        )
        wind = np.clip(
            4.0 + abs_lat * 0.13
            + 2.5 * np.abs(np.sin(np.radians(lon + month * 19)))
            + 1.2 * np.cos(np.radians(lat * 2.0)),
            0.5,
            30.0,
        )
        daily_range = np.clip(5.0 + abs_lat * 0.09, 5.0, 15.0)

        yield np.stack(
            [
                mean_temp,
                mean_temp - daily_range / 2.0,
                mean_temp + daily_range / 2.0,
                precipitation,
                humidity,
                cloud,
                wind,
            ],
            axis=0,
        ).astype(np.float32)


class Command(BaseCommand):
    help = "Generate the global 0.5-degree synthetic weather/climate GeoTIFF."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default=None,
            help="Optional output path (default: backend/data/farm_game_weather_climate_0.5deg.tif)",
        )

    def handle(self, *args, **options):
        backend_dir = Path(__file__).resolve().parents[3]
        output = Path(options["output"]) if options["output"] else (
            backend_dir / "data" / "farm_game_weather_climate_0.5deg.tif"
        )
        output.parent.mkdir(parents=True, exist_ok=True)

        profile = {
            "driver": "GTiff",
            "height": HEIGHT,
            "width": WIDTH,
            "count": 12 * len(BANDS),
            "dtype": "float32",
            "crs": "EPSG:4326",
            "transform": from_origin(-180.0, 90.0, RESOLUTION, RESOLUTION),
            "compress": "deflate",
            "predictor": 3,
            "tiled": True,
            "nodata": -9999.0,
        }

        with rasterio.open(output, "w", **profile) as dataset:
            for month, monthly_data in enumerate(build_climate_arrays(), start=1):
                for variable_index, band_name in enumerate(BANDS):
                    band = (month - 1) * len(BANDS) + variable_index + 1
                    dataset.write(monthly_data[variable_index], band)
                    dataset.set_band_description(band, f"{month:02d}_{band_name}")
            dataset.update_tags(
                title="Farm Game synthetic global monthly climate baseline",
                source="synthetic_climate_v1",
                resolution_degrees="0.5",
                temporal_profile="12 monthly long-term game baselines",
                disclaimer="Synthetic game data; not measured observations or scientific climatology.",
                variables=", ".join(BANDS),
            )

        self.stdout.write(self.style.SUCCESS(f"Climate map generated: {output}"))
