from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class ChatHoldReason(StrEnum):
    """저장하는 멈춤 이유 (api.md 13-2). crisis, prompt_attack 턴은 저장하지 않아서 없음 (13-3 3번)."""

    OUT_OF_SCOPE = "out_of_scope"
    MEDICAL = "medical"
    NO_EVIDENCE = "no_evidence"
    ANSWER_CHECK_FAILED = "answer_check_failed"
    LLM_ERROR = "llm_error"


class ChatMessage(models.Model):
    """챗봇 대화 1턴 = 1행 (api.md 13-3, 13-4, 13-5, 12/16 결정). 30일 지나면 지움, 짝꿍에게 안 보임."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="chat_messages", on_delete=fields.CASCADE
    )
    task_id = fields.CharField(max_length=36, unique=True)  # 같은 작업이 두 번 처리돼도(XAUTOCLAIM) 한 행
    question = fields.CharField(max_length=300)
    answer = fields.TextField()  # not_counted 문장까지 붙은 최종 답 (13-2 answer)
    hold_reason = fields.CharEnumField(enum_type=ChatHoldReason, max_length=20, null=True)  # 통과면 null
    created_at = fields.DatetimeField(auto_now_add=True, db_index=True)  # 30일 지난 행 지우기

    class Meta:
        table = "chat_messages"
        indexes = (("user", "id"),)  # 13-4 최신부터, before_id
