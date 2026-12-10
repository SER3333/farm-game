from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("game", "0006_farm_natural_soil_profile"),
    ]

    operations = [
        migrations.AddField(
            model_name="farm",
            name="climate_profile",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="farm",
            name="climate_data_source",
            field=models.CharField(blank=True, max_length=50),
        ),
    ]
