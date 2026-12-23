from pydantic import BaseModel, Field

from app.models.gardens import FruitMode


class GardenSaveRequest(BaseModel):
    """8-14 내 정원. 짝꿍에게 보이는 값만 받음 (물방울, 날씨 지역은 받지 않음)."""

    stage: int = Field(ge=0, le=4)
    pet: int | None = Field(ge=0, le=9)  # 화면 gardenPets에 펫을 더하면 같이 늘림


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
    fruit: FruitResponse


class PartnerGardensResponse(BaseModel):
    items: list[PartnerGarden]
