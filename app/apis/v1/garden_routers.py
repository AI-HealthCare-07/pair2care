from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.dependencies.security import get_request_user
from app.dtos.garden_weather import GardenWeatherResponse
from app.dtos.gardens import (
    FruitResponse,
    FruitSaveRequest,
    GardenPetRequest,
    GardenSpendRequest,
    MyGardenResponse,
    PartnerGardensResponse,
    PetNameRequest,
)
from app.models.users import Region, User
from app.services.garden_weather import GardenWeatherService
from app.services.gardens import PET_COSTS, GardenService

garden_router = APIRouter(prefix="/garden", tags=["garden"], dependencies=[Depends(get_request_user)])


@garden_router.get("/weather")
async def get_garden_weather(
    region: Region, service: Annotated[GardenWeatherService, Depends(GardenWeatherService)]
) -> GardenWeatherResponse:
    return await service.read(region)


@garden_router.get("/me")
async def read_my_garden(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> MyGardenResponse:
    """8-14 내 정원과 물방울 잔액."""
    return await service.read(user)


@garden_router.post("/water")
async def water_my_tree(
    data: GardenSpendRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> MyGardenResponse:
    """8-14 물방울 1개로 나무에 물 주기."""
    return await service.water(user, data.request_id)


@garden_router.post("/pets/{pet}")
async def buy_garden_pet(
    pet: Annotated[int, Path(ge=0, lt=len(PET_COSTS))],
    data: GardenSpendRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> MyGardenResponse:
    """8-14 물방울로 펫 사기."""
    return await service.buy_pet(user, pet, data.request_id)


@garden_router.put("/pets/{pet}/name")
async def name_garden_pet(
    pet: Annotated[int, Path(ge=0, lt=len(PET_COSTS))],
    data: PetNameRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> MyGardenResponse:
    """8-14 산 펫 이름 짓기."""
    return await service.name_pet(user, pet, data.name)


@garden_router.put("/me")
async def place_garden_pet(
    data: GardenPetRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GardenService, Depends(GardenService)],
) -> MyGardenResponse:
    """8-14 산 펫을 나무 옆에 두거나 빼기."""
    return await service.place_pet(user, data.pet)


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
