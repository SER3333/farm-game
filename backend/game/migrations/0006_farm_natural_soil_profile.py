from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('game', '0005_farm_natural_soil_organic_matter'),
    ]

    operations = [
        migrations.AddField(
            model_name='farm',
            name='natural_nitrogen_g_kg',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_soc_g_kg',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_clay_pct',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_sand_pct',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_silt_pct',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_cec',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='farm',
            name='natural_water_holding',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
