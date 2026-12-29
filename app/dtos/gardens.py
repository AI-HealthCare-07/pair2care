from typing import Annotated

from pydantic import UUID4, BaseModel, Field, StringConstraints

from app.models.gardens import FruitMode


class GardenSpendRequest(BaseModel):
    """8-14 물 주기, 펫 사기. 같은 request_id를 다시 보내면 물방울을 또 빼지 않음."""

    request_id: UUID4


class GardenPetRequest(BaseModel):
    """8-14 나무 옆에 둘 펫. null이면 뺌."""

    pet: int | None = Field(ge=0, le=9)


class PetNameRequest(BaseModel):
    """8-14 산 펫 이름. 비우면 원래 이름(다람쥐)으로 돌아감."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)]


class MyGardenResponse(BaseModel):
    balance: int  # 물방울 잔액 (8-16과 같은 합)
    water: int
    stage: int
    pets: list[int]
    pet: int | None
    pet_names: dict[str, str]  # 이름을 지은 펫만


class FruitSaveRequest(BaseModel):
    """8-15 비밀 열매. choice가 없으면 방식만 바꿈."""

    mode: FruitMode
    choice: int | None = Field(default=None, ge=0, le=2)  # 화면 gardenSecrets에 더하면 같이 늘림


class FruitResponse(BaseModel):
    mode: FruitMode
    is_mode_locked: bool  # 이미 열려서 보인 열매가 있으면 방식을 못 바꿈
    my_choice: int | None  # 내가 숨긴 것
    is_my_fruit_open: bool  # 내가 숨긴 것이 짝꿍에게 열렸는지
    partner_choice: int | None  # 짝꿍이 숨긴 것. 열리기 전에는 늘 null
    is_partner_fruit_open: bool


class PartnerGarden(BaseModel):
    user_id: int
    nickname: str
    stage: int | None  # 아직 정원을 키우지 않았으면 null
    pet: int | None
    pet_name: str | None  # 나무 옆에 둔 펫의 지은 이름. 다른 펫 이름은 안 보냄
    fruit: FruitResponse


class PartnerGardensResponse(BaseModel):
    items: list[PartnerGarden]
