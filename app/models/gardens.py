"""정원 모델 (docs/erd.dbml, api.md 8-14). 짝꿍에게 보여 줄 나무 단계와 펫만 둠."""

from tortoise import fields, models


class Garden(models.Model):
    id = fields.BigIntField(primary_key=True)
    user = fields.OneToOneField("models.User", related_name="garden", on_delete=fields.CASCADE)
    stage = fields.SmallIntField()  # 0 새싹, 1 묘목, 2 작은 나무, 3 큰 나무, 4 열매
    pet = fields.SmallIntField(null=True)  # 나무 옆에 둔 펫 번호 (0~9, 화면 gardenPets 순서). 없으면 null
    updated_at = fields.DatetimeField(auto_now=True)

    user_id: int  # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만)

    class Meta:
        table = "gardens"
