"""정원과 비밀 열매 모델 (docs/erd.dbml, api.md 8-14, 8-15)."""

from enum import StrEnum

from tortoise import fields, models


class Garden(models.Model):
    id = fields.BigIntField(primary_key=True)
    user = fields.OneToOneField("models.User", related_name="garden", on_delete=fields.CASCADE)
    water = fields.SmallIntField(default=0)  # 물 준 횟수 0~20
    stage = fields.SmallIntField()  # 0 새싹, 1 묘목, 2 작은 나무, 3 큰 나무, 4 열매. 서버가 water로 계산
    pets: list[int] | None = fields.JSONField(null=True)  # type: ignore[assignment]  # 산 펫 번호, 산 순서
    pet = fields.SmallIntField(null=True)  # 나무 옆에 둔 펫 번호 (0~9, 화면 gardenPets 순서). 없으면 null
    pet_names: dict[str, str] | None = fields.JSONField(null=True)  # type: ignore[assignment]  # 펫 번호(글자) → 지은 이름, 안 지은 펫은 없음
    has_grown = fields.BooleanField(default=False)  # 한 번이라도 다 자랐는지. 열린 열매가 다시 안 닫히게
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    user_id: int  # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만)

    class Meta:
        table = "gardens"


class FruitMode(StrEnum):
    GIFT = "GIFT"
    PENALTY = "PENALTY"


# 짝꿍 한 쌍의 비밀 열매. 방식은 둘이 같이 쓰고, 고른 것은 방식마다 따로 둬서 오가도 남음
class GardenFruit(models.Model):
    id = fields.BigIntField(primary_key=True)
    pair = fields.OneToOneField("models.Pair", related_name="garden_fruit", on_delete=fields.CASCADE)
    mode = fields.CharEnumField(FruitMode, default=FruitMode.GIFT)
    # pairs의 requester, partner가 숨긴 선물과 벌칙 번호 (0~2, 화면 gardenSecrets 순서). 안 골랐으면 null
    requester_gift = fields.SmallIntField(null=True)
    requester_penalty = fields.SmallIntField(null=True)
    partner_gift = fields.SmallIntField(null=True)
    partner_penalty = fields.SmallIntField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    pair_id: int  # 외래키 id 칸 (타입 검사용 선언만)

    class Meta:
        table = "garden_fruits"
