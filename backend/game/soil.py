


from dataclasses import dataclass
from pathlib import Path

import rasterio


SOIL_MAP_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "farm_game_soils_geographic_zones_0.1deg.tif"
)


@dataclass(frozen=True)
class SoilData:
    soil_type: str
    ph: float
    nitrogen: float
    phosphorus: float
    potassium: float
    organic_matter: float
    fertility: float
    moisture: float
    source: str
    nitrogen_g_kg: float
    soc_g_kg: float
    clay_pct: float
    sand_pct: float
    silt_pct: float
    cec: float
    water_holding: float


def clamp(value, minimum=0.0, maximum=100.0):
    return max(minimum, min(float(value), maximum))


def calculate_fertility(
    nitrogen,
    phosphorus,
    potassium,
    organic_matter,
):
    return round(
        nitrogen * 0.30
        + phosphorus * 0.20
        + potassium * 0.20
        + organic_matter * 0.30,
        2,
    )


def classify_soil(clay, sand):
    if clay >= 40:
        return "clay"

    if sand >= 65:
        return "sandy"

    if sand >= 50 and clay < 20:
        return "sandy_loam"

    return "loam"


def get_soil_data(
    latitude,
    longitude,
    climate_zone="temperate",
):
    """
    Отримує характеристики ґрунту
    з глобальної синтетичної карти.
    """

    latitude = float(latitude)
    longitude = float(longitude)

    if not -90 <= latitude <= 90:
        raise ValueError("Invalid latitude")

    if not -180 <= longitude <= 180:
        raise ValueError("Invalid longitude")

    if not SOIL_MAP_PATH.exists():
        raise FileNotFoundError(
            f"Soil map not found: {SOIL_MAP_PATH}"
        )

    with rasterio.open(SOIL_MAP_PATH) as dataset:

        values = next(
            dataset.sample([(longitude, latitude)])
        )

        if values[0] == dataset.nodata:
            raise ValueError(
                "Selected coordinates are outside "
                "the land area of the soil map."
            )

    (
        ph,
        nitrogen_gkg,
        phosphorus_index,
        potassium_index,
        organic_carbon_gkg,
        clay,
        sand,
        silt,
        cec,
        water_holding,
    ) = map(float, values)

    # Переведення азоту з г/кг у ігрову шкалу 0–100.
    nitrogen = clamp(
        nitrogen_gkg / 5.0 * 100
    )

    # P і K вже записані як ігрові індекси 0–100.
    phosphorus = clamp(phosphorus_index)
    potassium = clamp(potassium_index)

    # SOC переводимо в нормалізований ігровий індекс.
    organic_matter = clamp(
        organic_carbon_gkg / 40.0 * 100
    )

    soil_type = classify_soil(clay, sand)

    fertility = calculate_fertility(
        nitrogen,
        phosphorus,
        potassium,
        organic_matter,
    )

    # Це початкова ігрова вологість.
    # Вона не є значенням водоутримання з карти.
    moisture = 50.0

    return SoilData(
        soil_type=soil_type,
        ph=round(ph, 2),
        nitrogen=round(nitrogen, 2),
        phosphorus=round(phosphorus, 2),
        potassium=round(potassium, 2),
        organic_matter=round(organic_matter, 2),
        fertility=fertility,
        moisture=moisture,
        source="synthetic_global_raster_v2",
        nitrogen_g_kg=round(nitrogen_gkg, 3),
        soc_g_kg=round(organic_carbon_gkg, 3),
        clay_pct=round(clay, 3),
        sand_pct=round(sand, 3),
        silt_pct=round(silt, 3),
        cec=round(cec, 3),
        water_holding=round(water_holding, 3),
    )
