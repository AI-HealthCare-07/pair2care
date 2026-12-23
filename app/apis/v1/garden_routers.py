from fastapi import APIRouter, Depends

from app.core import config
from app.dependencies.security import get_request_user
from app.dtos.garden_weather import GardenWeatherResponse
from app.models.users import Region
from app.services.garden_weather import read_garden_scene

garden_router = APIRouter(prefix="/garden", tags=["garden"], dependencies=[Depends(get_request_user)])


@garden_router.get("/weather")
async def get_garden_weather(region: Region) -> GardenWeatherResponse:
    service_key = config.DATA_GO_KR_SERVICE_KEY.get_secret_value()
    return GardenWeatherResponse(scene=await read_garden_scene(region, service_key))
