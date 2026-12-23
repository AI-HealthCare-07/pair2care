from pydantic import BaseModel, Field


class GardenSaveRequest(BaseModel):
    """8-14 내 정원. 짝꿍에게 보이는 값만 받음 (물방울, 숨긴 선물, 지역은 받지 않음)."""

    stage: int = Field(ge=0, le=4)
    pet: int | None = Field(ge=0, le=9)  # 화면 gardenPets에 펫을 더하면 같이 늘림


class PartnerGarden(BaseModel):
    user_id: int
    nickname: str
    stage: int | None  # 아직 정원을 키우지 않았으면 null
    pet: int | None


class PartnerGardensResponse(BaseModel):
    items: list[PartnerGarden]
