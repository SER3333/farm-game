from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from .serializers import FarmCreateSerializer, GameWorldSerializer, WeatherDaySerializer
from .models import GameWorld, Farm, WeatherDay
from .weather_engine import get_daily_weather
from django.utils import timezone



@api_view(['GET'])
def world_detail(request):
    world = GameWorld.objects.first()

    if not world:
        return Response(
            {
                'error': 'Game world does not exist.'
            },
            status=404
        )

    serializer = GameWorldSerializer(world)

    return Response(serializer.data)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def farm_create(request):
    if Farm.objects.filter(owner=request.user).exists():
        return Response(
            {"error": "You already have a farm."},
            status=status.HTTP_409_CONFLICT,
        )

    serializer = FarmCreateSerializer(data=request.data)

    if serializer.is_valid():
        farm = serializer.save(owner=request.user)

        return Response(
            FarmCreateSerializer(farm).data,
            status=status.HTTP_201_CREATED,
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def weather_current(request):
    """Повертає погоду ферми на поточну дату ігрового світу."""
    try:
        farm = request.user.farm
    except Farm.DoesNotExist:
        return Response(
            {"error": "You need to create a farm first."},
            status=status.HTTP_404_NOT_FOUND,
        )

    world = GameWorld.objects.first()
    target_date = world.current_date if world else timezone.localdate()
    latest = WeatherDay.objects.filter(farm=farm).order_by("-date").first()
    if latest and latest.date > target_date:
        target_date = latest.date

    weather_data = get_daily_weather(
        farm,
        target_date,
        world_seed=world.world_seed if world else 20260930,
    )
    return Response({
        "date": target_date,
        "weather_data": weather_data,
    })
