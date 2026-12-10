from unittest.mock import patch
from datetime import date
from types import SimpleNamespace
from pathlib import Path
import tempfile

import numpy as np
import rasterio
from rasterio.transform import from_origin

from django.contrib.auth.models import User
from django.test import TestCase

from .models import Farm, Plot, WeatherDay
from .serializers import FarmCreateSerializer
from .soil import SoilData
from .soil_simulation import SoilChanges, apply_soil_changes
from .weather_engine import get_daily_weather
from .weather_climate import sample_climate_map


class FarmSoilProfileCreationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="soil-profile-test",
            password="test-password",
        )

    @patch("game.weather_engine.get_current_weather")
    @patch("game.farm_environment.get_default_climate_profile")
    @patch("game.farm_environment.get_soil_data")
    @patch("game.farm_environment.get_weather_location_data")
    @patch("game.farm_environment.get_location_data")
    def test_initial_soil_profile_is_saved_and_copied_to_first_plot(
        self,
        mock_location,
        mock_weather,
        mock_soil,
        mock_climate,
        mock_current_weather,
    ):
        mock_location.return_value = {
            "country": "Ukraine",
            "region": "Test region",
        }
        mock_weather.return_value = {
            "timezone": "Europe/Kyiv",
            "elevation": 150.0,
            "utc_offset_seconds": 7200,
        }
        mock_climate.return_value = SimpleNamespace(
            source="synthetic_climate_v1",
            to_dict=lambda latitude, longitude: {
                "latitude": latitude,
                "longitude": longitude,
                "source": "synthetic_climate_v1",
                "monthly": {
                    str(month): {
                        "temperature": 10.0,
                        "min_temperature": 5.0,
                        "max_temperature": 15.0,
                        "precipitation": 2.0,
                        "humidity": 65.0,
                        "cloud_cover": 50.0,
                        "wind_speed": 12.0,
                    }
                    for month in range(1, 13)
                },
            },
        )
        mock_current_weather.return_value = {
            "temperature": 8.0,
            "humidity": 80.0,
            "precipitation": 1.2,
            "rainfall_mm": 1.2,
            "weather_code": 61,
            "wind_speed": 10.0,
            "wind_direction": 240,
            "cloud_cover": 90.0,
        }
        mock_soil.return_value = SoilData(
            soil_type="loam",
            ph=6.49,
            nitrogen=56.69,
            phosphorus=61.98,
            potassium=64.69,
            organic_matter=65.28,
            fertility=61.92,
            moisture=50.0,
            source="synthetic_global_raster_v2",
            nitrogen_g_kg=2.834,
            soc_g_kg=26.111,
            clay_pct=27.878,
            sand_pct=36.377,
            silt_pct=35.745,
            cec=19.374,
            water_holding=0.178,
        )

        serializer = FarmCreateSerializer(data={
            "name": "Soil profile test farm",
            "latitude": 48.0,
            "longitude": 31.0,
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)

        farm = serializer.save(owner=self.user)
        farm.refresh_from_db()

        self.assertEqual(farm.natural_soil_type, "loam")
        self.assertAlmostEqual(farm.natural_soil_ph, 6.49)
        self.assertAlmostEqual(farm.natural_nitrogen, 56.69)
        self.assertAlmostEqual(farm.natural_phosphorus, 61.98)
        self.assertAlmostEqual(farm.natural_potassium, 64.69)
        self.assertAlmostEqual(farm.natural_soil_organic_matter, 65.28)
        self.assertAlmostEqual(farm.natural_soil_fertility, 61.92)
        self.assertEqual(farm.soil_data_source, "synthetic_global_raster_v2")
        self.assertEqual(farm.climate_data_source, "synthetic_climate_v1")
        self.assertEqual(farm.climate_profile["monthly"]["1"]["temperature"], 10.0)
        initial_weather = WeatherDay.objects.get(farm=farm)
        self.assertEqual(initial_weather.weather_data["temperature"], 8.0)
        self.assertEqual(initial_weather.weather_data["source"], "initial_observation")

        expected_profile = {
            "natural_nitrogen_g_kg": 2.834,
            "natural_soc_g_kg": 26.111,
            "natural_clay_pct": 27.878,
            "natural_sand_pct": 36.377,
            "natural_silt_pct": 35.745,
            "natural_cec": 19.374,
            "natural_water_holding": 0.178,
        }
        for field, expected in expected_profile.items():
            with self.subTest(field=field):
                self.assertAlmostEqual(getattr(farm, field), expected)

        plot = Plot.objects.get(farm=farm)
        self.assertEqual(plot.soil_type, farm.natural_soil_type)
        self.assertAlmostEqual(plot.ph, farm.natural_soil_ph)
        self.assertAlmostEqual(plot.nitrogen, farm.natural_nitrogen)
        self.assertAlmostEqual(plot.phosphorus, farm.natural_phosphorus)
        self.assertAlmostEqual(plot.potassium, farm.natural_potassium)
        self.assertAlmostEqual(
            plot.organic_matter,
            farm.natural_soil_organic_matter,
        )
        self.assertAlmostEqual(plot.moisture, farm.natural_soil_moisture)
        self.assertAlmostEqual(plot.fertility, farm.natural_soil_fertility)

        mock_soil.assert_called_once_with(48.0, 31.0, farm.climate_zone)

    def test_natural_potassium_is_read_only_in_farm_serializer(self):
        serializer = FarmCreateSerializer()
        self.assertTrue(serializer.fields["natural_potassium"].read_only)



class PlotSoilSimulationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="plot-soil-test",
            password="test-password",
        )
        self.farm = Farm.objects.create(
            owner=self.user,
            name="Baseline farm",
            latitude=48.0,
            longitude=31.0,
            natural_soil_type="loam",
            natural_soil_ph=6.4,
            natural_soil_fertility=62.0,
            natural_soil_moisture=50.0,
            natural_nitrogen=55.0,
            natural_phosphorus=60.0,
            natural_potassium=65.0,
            natural_soil_organic_matter=58.0,
            natural_clay_pct=27.8,
            natural_sand_pct=36.4,
            natural_silt_pct=35.8,
            natural_cec=19.3,
            natural_water_holding=0.178,
        )
        self.plot_one = Plot.objects.create(
            farm=self.farm,
            name="Plot one",
            soil_type="loam",
            ph=6.4,
            nitrogen=55.0,
            phosphorus=60.0,
            potassium=65.0,
            organic_matter=58.0,
            moisture=50.0,
            fertility=62.0,
        )
        self.plot_two = Plot.objects.create(
            farm=self.farm,
            name="Plot two",
            soil_type="loam",
            ph=6.4,
            nitrogen=55.0,
            phosphorus=60.0,
            potassium=65.0,
            organic_matter=58.0,
            moisture=50.0,
            fertility=62.0,
        )

    def test_changes_affect_only_the_selected_plot_and_not_farm_baseline(self):
        baseline = {
            "natural_soil_ph": self.farm.natural_soil_ph,
            "natural_nitrogen": self.farm.natural_nitrogen,
            "natural_phosphorus": self.farm.natural_phosphorus,
            "natural_potassium": self.farm.natural_potassium,
            "natural_soil_organic_matter": self.farm.natural_soil_organic_matter,
            "natural_soil_fertility": self.farm.natural_soil_fertility,
            "natural_clay_pct": self.farm.natural_clay_pct,
            "natural_sand_pct": self.farm.natural_sand_pct,
            "natural_silt_pct": self.farm.natural_silt_pct,
            "natural_cec": self.farm.natural_cec,
            "natural_water_holding": self.farm.natural_water_holding,
        }

        apply_soil_changes(
            self.plot_one,
            SoilChanges(
                nitrogen_added=4.0,
                nitrogen_uptake=1.0,
                phosphorus_uptake=2.0,
                organic_matter_added=1.5,
                organic_matter_decomposed=0.5,
                ph_change=-0.1,
                moisture_gain=12.0,
                moisture_loss=3.0,
            ),
        )

        self.plot_one.refresh_from_db()
        self.plot_two.refresh_from_db()
        self.farm.refresh_from_db()

        self.assertAlmostEqual(self.plot_one.nitrogen, 58.0)
        self.assertAlmostEqual(self.plot_one.phosphorus, 58.0)
        self.assertAlmostEqual(self.plot_one.organic_matter, 59.0)
        self.assertAlmostEqual(self.plot_one.ph, 6.3)
        self.assertAlmostEqual(self.plot_one.moisture, 59.0)

        # The second plot retains its own untouched state.
        self.assertAlmostEqual(self.plot_two.nitrogen, 55.0)
        self.assertAlmostEqual(self.plot_two.phosphorus, 60.0)
        self.assertAlmostEqual(self.plot_two.moisture, 50.0)

        # The geographical baseline remains immutable.
        for field, expected in baseline.items():
            with self.subTest(field=field):
                self.assertAlmostEqual(getattr(self.farm, field), expected)

    def test_soil_values_are_bounded_and_fertility_is_recalculated(self):
        apply_soil_changes(
            self.plot_one,
            SoilChanges(
                nitrogen_added=100.0,
                phosphorus_added=100.0,
                potassium_added=100.0,
                organic_matter_added=100.0,
                ph_change=20.0,
                moisture_gain=100.0,
            ),
        )
        self.plot_one.refresh_from_db()

        self.assertEqual(self.plot_one.nitrogen, 100.0)
        self.assertEqual(self.plot_one.phosphorus, 100.0)
        self.assertEqual(self.plot_one.potassium, 100.0)
        self.assertEqual(self.plot_one.organic_matter, 100.0)
        self.assertEqual(self.plot_one.ph, 9.5)
        self.assertEqual(self.plot_one.moisture, 100.0)
        self.assertGreaterEqual(self.plot_one.fertility, 0.0)
        self.assertLessEqual(self.plot_one.fertility, 100.0)



class WeatherSimulationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="weather-simulation-test",
            password="test-password",
        )
        monthly = {
            str(month): {
                "temperature": 12.0 + month,
                "min_temperature": 7.0 + month,
                "max_temperature": 17.0 + month,
                "precipitation": 2.5,
                "humidity": 68.0,
                "cloud_cover": 48.0,
                "wind_speed": 11.0,
            }
            for month in range(1, 13)
        }
        self.farm = Farm.objects.create(
            owner=self.user,
            name="Weather farm",
            latitude=48.0,
            longitude=31.0,
            climate_profile={"monthly": monthly},
            climate_data_source="synthetic_climate_v1",
        )
        first_day = date(2026, 6, 1)
        WeatherDay.objects.create(
            farm=self.farm,
            date=first_day,
            weather_data={
                "date": first_day.isoformat(),
                "temperature": 24.0,
                "humidity": 65.0,
                "cloud_cover": 40.0,
                "wind_speed": 10.0,
                "precipitation": 0.0,
                "rainfall_mm": 0.0,
                "weather_code": 1,
            },
        )

    def test_weather_is_generated_sequentially_and_is_repeatable(self):
        target = date(2026, 6, 3)
        first = get_daily_weather(self.farm, target, world_seed=12345)
        second = get_daily_weather(self.farm, target, world_seed=12345)

        self.assertEqual(first, second)
        self.assertEqual(first["source"], "simulation")
        self.assertEqual(
            WeatherDay.objects.filter(
                farm=self.farm,
                date__in=[date(2026, 6, 2), date(2026, 6, 3)],
            ).count(),
            2,
        )
        self.assertGreaterEqual(first["humidity"], 20.0)
        self.assertLessEqual(first["humidity"], 100.0)



class ClimateMapSamplingTests(TestCase):
    def test_samples_all_monthly_bands_from_the_coordinate_cell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "climate.tif"
            profile = {
                "driver": "GTiff",
                "height": 2,
                "width": 2,
                "count": 84,
                "dtype": "float32",
                "crs": "EPSG:4326",
                "transform": from_origin(0.0, 1.0, 0.5, 0.5),
            }
            with rasterio.open(path, "w", **profile) as dataset:
                for band in range(1, 85):
                    dataset.write(
                        np.full((2, 2), float(band), dtype=np.float32),
                        band,
                    )
                dataset.update_tags(source="test_climate_map")

            sample = sample_climate_map(0.75, 0.25, path=path)

        self.assertEqual(sample.source, "test_climate_map")
        self.assertEqual(sample.monthly[1]["temperature"], 1.0)
        self.assertEqual(sample.monthly[1]["min_temperature"], 2.0)
        self.assertEqual(sample.monthly[1]["max_temperature"], 3.0)
        self.assertEqual(sample.monthly[1]["precipitation"], 4.0)
        self.assertEqual(sample.monthly[12]["wind_speed"], 84.0)
