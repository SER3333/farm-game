"""Read the global monthly climate baseline for a farm coordinate."""
from dataclasses import asdict, dataclass
from pathlib import Path

import rasterio
from django.conf import settings


MAP_PATH = (
    Path(settings.BASE_DIR)
    / "data"
    / "farm_game_weather_climate_0.5deg.tif"
)
VARIABLES = (
    "temperature",
    "min_temperature",
    "max_temperature",
    "precipitation",
    "humidity",
    "cloud_cover",
    "wind_speed",
)
BANDS_PER_MONTH = len(VARIABLES)


@dataclass
class ClimateMapSample:
    latitude: float
    longitude: float
    resolution_degrees: float
    source: str
    monthly: dict

    def to_profile(self):
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "resolution_degrees": self.resolution_degrees,
            "source": self.source,
            "monthly": self.monthly,
        }


def sample_climate_map(latitude, longitude, path=None):
    """Sample the nearest 0.5-degree cell and return all 12 monthly normals."""
    latitude = float(latitude)
    longitude = float(longitude)
    if not -90.0 <= latitude <= 90.0:
        raise ValueError("Latitude must be between -90 and 90.")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError("Longitude must be between -180 and 180.")

    raster_path = Path(path) if path else MAP_PATH
    if not raster_path.is_file():
        return None

    with rasterio.open(raster_path) as dataset:
        row, column = dataset.index(longitude, latitude)
        row = min(max(row, 0), dataset.height - 1)
        column = min(max(column, 0), dataset.width - 1)
        values = dataset.read(
            list(range(1, dataset.count + 1)),
            window=((row, row + 1), (column, column + 1)),
        )[:, 0, 0]
        source = dataset.tags().get("source", "unknown")

    monthly = {}
    for month in range(1, 13):
        offset = (month - 1) * BANDS_PER_MONTH
        monthly[month] = {
            key: round(float(values[offset + index]), 3)
            for index, key in enumerate(VARIABLES)
        }

    return ClimateMapSample(
        latitude=latitude,
        longitude=longitude,
        resolution_degrees=0.5,
        source=source,
        monthly=monthly,
    )
