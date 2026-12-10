from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from .models import Farm, Plot
from .serializers import FarmCreateSerializer
from .soil import SoilData
from .soil_simulation import SoilChanges, apply_soil_changes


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
