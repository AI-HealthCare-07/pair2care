"""짝꿍 응원 모델 (docs/erd.dbml, api.md 8-12)."""

from tortoise import fields, models


class Cheer(models.Model):
    id = fields.BigIntField(primary_key=True)

    from_user = fields.ForeignKeyField("models.User", related_name="sent_cheers", on_delete=fields.CASCADE)
    to_user = fields.ForeignKeyField("models.User", related_name="received_cheers", on_delete=fields.CASCADE)
    challenge = fields.ForeignKeyField("models.Challenge", related_name="cheers", on_delete=fields.CASCADE)

    message = fields.CharField(max_length=255)
    sent_on = fields.DateField()  # 보낸 날짜(KST). 챌린지마다 하루 1번을 DB가 지키게
    created_at = fields.DatetimeField(auto_now_add=True)

    # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만. DB 변경 없음)
    from_user_id: int
    to_user_id: int
    challenge_id: int

    class Meta:
        table = "cheers"
        unique_together = (("challenge", "from_user", "sent_on"),)
