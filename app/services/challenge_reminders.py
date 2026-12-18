"""정한 시각 챌린지 리마인더 (api.md 12-0 CHALLENGE_REMINDER, 12-3). AI 워커가 10분마다 부름 (정할 것 28번, 12/18).

오늘 아직 체크 안 한 진행 중 챌린지가 하나라도 있을 때만 보냄. 다 했으면 안 보냄 (NOTI-004).
같은 슬롯, 같은 날 중복은 워커가 Redis 키로 막음 (ai_worker/tasks/reminder_runner.py).
"""

from datetime import date, datetime, time

from tortoise.expressions import Q

from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import ChallengeStatus
from app.models.push_subscriptions import PushSubscription
from app.repositories.notification_setting_repository import NotificationSettingRepository
from app.services.notification_settings import effective_settings

SLOT_MINUTES = 10
REMINDER_TITLE = "오늘 챌린지, 잊지 않으셨죠?"
REMINDER_BODY = "아직 체크하지 않은 챌린지가 있어요."
REMINDER_URL = "/home"


def slot_of(now: datetime) -> datetime:
    """10분 단위로 내림 (19:07 → 19:00). 사용자가 고르는 시각도 10분 단위라 같으면 이번 슬롯."""
    return now.replace(minute=now.minute - now.minute % SLOT_MINUTES, second=0, microsecond=0)


async def due_user_ids(slot_time: time) -> list[int]:
    """푸시를 켠 사용자 중 리마인더가 켜져 있고 시각이 이 슬롯인 사람."""
    user_ids = sorted({row[0] for row in await PushSubscription.all().values_list("user_id")})
    rows = await NotificationSettingRepository().list_reminder_rows(user_ids)
    by_user = {row.user_id: row for row in rows}  # type: ignore[attr-defined]
    due = []
    for user_id in user_ids:
        row = by_user.get(user_id)
        reminder = effective_settings([row] if row else [])[0]  # 0번이 CHALLENGE_REMINDER (없으면 기본 19:00)
        if reminder.is_enabled and reminder.notify_at == slot_time:
            due.append(user_id)
    return due


async def has_unchecked_today(user_id: int, today: date) -> bool:
    """오늘 기간 안에 있는 진행 중 챌린지(JOINED) 중 오늘 체크가 없는 게 있으면 True."""
    rows = await ChallengeParticipant.filter(
        Q(challenge__ends_on__isnull=True) | Q(challenge__ends_on__gte=today),
        user_id=user_id,
        status=ParticipantStatus.JOINED,
        challenge__status=ChallengeStatus.ACTIVE,
        challenge__starts_on__lte=today,
    ).values_list("challenge_id")
    challenge_ids = {row[0] for row in rows}
    if not challenge_ids:
        return False
    checked = await ChallengeCheck.filter(
        user_id=user_id, checked_on=today, challenge_id__in=challenge_ids
    ).values_list("challenge_id")
    return len(challenge_ids - {row[0] for row in checked}) > 0
