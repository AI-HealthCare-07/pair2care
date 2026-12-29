from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class PushSubscription(models.Model):
    """웹 푸시 구독 (api.md 12-5, ERD push_subscriptions). 기기(브라우저)마다 1행, 같은 endpoint는 upsert."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="push_subscriptions", on_delete=fields.CASCADE
    )
    endpoint = fields.CharField(max_length=512, unique=True)  # 브라우저 푸시 서비스 주소
    p256dh = fields.CharField(max_length=255)
    auth = fields.CharField(max_length=100)
    user_agent = fields.CharField(max_length=512, null=True)
    last_used_at = fields.DatetimeField(null=True)  # 마지막 발송 성공 시각
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "push_subscriptions"
