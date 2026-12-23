from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core import config
from app.dependencies.security import get_request_user
from app.dtos.garden_weather import GardenWeatherResponse
from app.dtos.gardens import GardenSaveRequest, PartnerGardensResponse
from app.models.users import Region, User
from app.services.garden_weather import read_garden_scene
from app.services.gardens import GardenService

garden_router = APIRouter(prefix="/garden", tags=["garden"], dependencies=[Depends(get_request_user)])


@garden_router.get("/weather")
async def get_garden_weather(region: Region) -> GardenWeatherResponse:
    service_key = config.DATA_GO_KR_SERVICE_KEY.get_secret_value()
    return GardenWeatherResponse(scene=await read_garden_scene(region, service_key))


@garden_router.put("/me", status_code=status.HTTP_204_NO_CONTENT)
async def save_my_garden(
    data: GardenSaveRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> None:
    """8-14 짝꿍에게 보여 줄 내 나무 단계와 펫."""
    await service.save(user, data)


@garden_router.get("/partners")
async def list_partner_gardens(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> PartnerGardensResponse:
    """8-14 짝꿍 정원 (닉네임, 나무 단계, 펫만)."""
    return await service.list_partners(user)
