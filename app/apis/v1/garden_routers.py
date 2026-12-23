from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.dependencies.security import get_request_user
from app.dtos.garden_weather import GardenWeatherResponse
from app.dtos.gardens import FruitResponse, FruitSaveRequest, GardenSaveRequest, PartnerGardensResponse
from app.models.users import Region, User
from app.services.garden_weather import GardenWeatherService
from app.services.gardens import GardenService

garden_router = APIRouter(prefix="/garden", tags=["garden"], dependencies=[Depends(get_request_user)])


@garden_router.get("/weather")
async def get_garden_weather(
    region: Region, service: Annotated[GardenWeatherService, Depends(GardenWeatherService)]
) -> GardenWeatherResponse:
    return await service.read(region)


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
    """8-14 짝꿍 정원 (닉네임, 나무 단계, 펫, 비밀 열매)."""
    return await service.list_partners(user)


@garden_router.put("/partners/{partner_id}/fruit")
async def save_garden_fruit(
    partner_id: int,
    data: FruitSaveRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> FruitResponse:
    """8-15 짝꿍에게 비밀 열매 숨기기, 선물과 벌칙 방식 바꾸기."""
    return await service.save_fruit(user, partner_id, data)
