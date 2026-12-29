"""계정 삭제 요청 (api.md 2-9, 14-5, 14-6, 12/22). 한 사람에 한 행. 처리해도 users 행이 남아서 이 행도 처리 기록으로 남음."""

from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class AccountDeletionRequest(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.OneToOneRelation["User"] = fields.OneToOneField(
        "models.User", related_name="deletion_request", on_delete=fields.CASCADE
    )
    erased_at = fields.DatetimeField(null=True)  # DB에서 지우고 계정을 가린 시각
    processed_by: fields.ForeignKeyNullableRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="processed_deletions", null=True, on_delete=fields.SET_NULL
    )
    processing_started_at = fields.DatetimeField(null=True)  # 처리 중인 요청 하나만 선점, 끝나면 비움
    photos_erased_at = fields.DatetimeField(null=True)
    # 완료 메일을 보내기 직전에 적음. 이 값만 있고 notified_at이 없으면 갔는지 모르는 상태라 다시 보내지 않음
    mail_started_at = fields.DatetimeField(null=True)
    # 계정을 가리면 users.email이 사라져서 완료 메일 주소만 잠깐 옮겨 둠. 메일을 보내면 비움
    notify_email = fields.CharField(max_length=255, null=True)
    notified_at = fields.DatetimeField(null=True)  # 사진까지 지우고 완료 메일을 보낸 시각 = 처리 끝
    created_at = fields.DatetimeField(auto_now_add=True)  # 요청한 시각

    user_id: int

    class Meta:
        table = "account_deletion_requests"
