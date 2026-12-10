from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from .models import Farm, Plot
from .serializers import FarmCreateSerializer
from .soil import SoilData


class FarmSoilProfileCreationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="soil-profile-test",
            password="test-password",
        )

    @patch("game.farm_environment.get_soil_data")
    @patch("game.farm_environment.get_weather_location_data")
    @patch("game.farm_environment.get_location_data")
    def test_initial_soil_profile_is_saved_and_copied_to_first_plot(
        self,
        mock_location,
        mock_weather,
        mock_soil,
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
