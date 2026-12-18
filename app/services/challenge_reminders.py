"""정한 시각 챌린지 리마인더 (api.md 12-0 CHALLENGE_REMINDER, 12-3). AI 워커가 10분마다 부름 (정할 것 28번, 12/18).

오늘 아직 체크 안 했고 이번 주 목표도 못 채운 진행 중 챌린지가 있을 때만 보냄 (NOTI-004).
같은 슬롯, 같은 날 중복은 워커가 Redis 키로 막음 (ai_worker/tasks/reminder_runner.py).
"""

from datetime import date, datetime, time, timedelta

from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.notification_setting_repository import NotificationSettingRepository
from app.repositories.push_subscription_repository import PushSubscriptionRepository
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
    user_ids = await PushSubscriptionRepository().list_user_ids()
    rows = await NotificationSettingRepository().list_reminder_rows(user_ids)
    by_user = {row.user_id: row for row in rows}  # type: ignore[attr-defined]
    due = []
    for user_id in user_ids:
        row = by_user.get(user_id)
        reminder = effective_settings([row] if row else [])[0]  # 0번이 CHALLENGE_REMINDER (없으면 기본 19:00)
        if reminder.is_enabled and reminder.notify_at == slot_time:
            due.append(user_id)
    return due


def needs_reminder(targets: dict[int, int], checks: list[tuple[int, date]], today: date) -> bool:
    """오늘 체크가 없고 이번 주 목표도 아직 못 채운 챌린지가 하나라도 있으면 True.
    목표를 이미 채운 챌린지는 오늘 안 해도 되니 빼고 봄 (NOTI-004 "아직 안 한 챌린지", #531 현지 리뷰)."""
    week_start = today - timedelta(days=today.weekday())
    checked_today = {cid for cid, day in checks if day == today}
    week_count: dict[int, int] = {}
    for cid, day in checks:
        if day >= week_start:
            week_count[cid] = week_count.get(cid, 0) + 1
    return any(cid not in checked_today and week_count.get(cid, 0) < target for cid, target in targets.items())


async def has_unchecked_today(user_id: int, today: date) -> bool:
    """오늘 기간 안에 있는 진행 중 챌린지(JOINED) 중 오늘 할 게 남았으면 True."""
    repository = ChallengeRepository()
    targets = await repository.list_open_targets(user_id, today)
    if not targets:
        return False
    week_start = today - timedelta(days=today.weekday())
    return needs_reminder(targets, await repository.list_checked_since(user_id, list(targets), week_start), today)
