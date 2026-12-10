# Weather climate baseline

The game uses a global monthly climate raster at 0.5-degree resolution.

Generate it inside the backend container:

```powershell
docker compose exec backend python manage.py generate_weather_climate_map
```

This creates:

`backend/data/farm_game_weather_climate_0.5deg.tif`

The raster has 84 Float32 bands: seven monthly baseline variables for each
calendar month, in this order:

1. Mean temperature (°C)
2. Mean daily minimum temperature (°C)
3. Mean daily maximum temperature (°C)
4. Mean daily precipitation (mm/day)
5. Relative humidity (%)
6. Cloud cover (%)
7. Wind speed (m/s)

**Data status:** the initial map generator creates a deterministic synthetic
game baseline. It is not measured weather and must not be presented as a
scientific climate dataset. If the raster is absent, farm creation attempts to
build a 1991–2020 monthly profile from the Open-Meteo historical archive; if
that service is unavailable, it uses a coarse emergency fallback.

When a farm is created, its sampled monthly profile is copied into the Farm
record and remains unchanged. Current Open-Meteo conditions seed its first
WeatherDay record. Later days are generated sequentially and stored in
WeatherDay, using the farm's monthly baseline, the previous day's weather, and
the world seed.

The authenticated endpoint `GET /api/weather/current/` advances missing days
to the current GameWorld date and returns the stored weather for that date.
