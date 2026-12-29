"""챌린지 이벤트 알림 (api.md 12-0 PARTNER_ACTIVITY, STREAK_ACHIEVED). 라우터가 BackgroundTasks로 응답 뒤에 부름.

짝꿍에게 가는 알림엔 수치(체크 수, 목표)를 넣지 않음 (REQ-PAIR-003). 알림 설정 표가 아직 없어서 모두 켜짐으로 봄.
"""

from datetime import date, datetime, timedelta

from app.core.logger import default_logger as logger
from app.models.notification_settings import NotificationType
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.notification_setting_repository import NotificationSettingRepository
from app.services.challenge_title_rules import title_for
from app.services.cheer_texts import PRESETS
from app.services.push import send_push
from shared.tasks import KST

WEEK_GOAL_TITLE = "이번 주 목표를 달성했어요!"  # REQ-NFR-003 문구
PARTNER_BODY = (
    "눌러서 함께 채운 칸을 확인해 보세요."  # 챌린지 제목엔 "5000보" 같은 수치가 들어갈 수 있어서 안 씀 (REQ-PAIR-003)
)


def partner_title(nickname: str, checked_on: date, today: date) -> str:
    """8-10은 어제 몫도 체크할 수 있어서 체크한 날에 맞춰 씀 (#528 현지 리뷰)."""
    day = "오늘" if checked_on == today else "어제"
    return f"{nickname}님이 {day} 챌린지를 완료했어요"


def challenge_url(challenge_id: int) -> str:
    return f"/challenges/{challenge_id}"


async def notify_after_check(
    user_id: int, nickname: str, challenge_id: int, checked_on: date, this_week: dict[str, int], is_created: bool
) -> None:
    """8-10 체크 저장 뒤. 같은 날 두 번 눌러 200(이미 있음)이면 안 보냄."""
    if not is_created:
        return
    try:
        challenge = await ChallengeRepository().get_challenge(challenge_id)
        if challenge is None:
            return
        url = challenge_url(challenge_id)
        # 이번 주 체크가 목표에 막 닿았을 때 한 번 (체크는 하루 1행이라 목표 수를 지나칠 때 한 번만 같아짐)
        # shortcut: 체크를 취소했다 다시 누르면 한 번 더 감, 알림 기록 표(notifications)가 생기면 그걸로 중복 확인
        today = datetime.now(KST).date()
        is_this_week = checked_on >= today - timedelta(
            days=today.weekday()
        )  # 월요일에 일요일 몫을 누르면 지난주 횟수라 안 보냄
        if is_this_week and this_week["checked"] == this_week["target"]:
            await send_push(user_id, WEEK_GOAL_TITLE, title_for(challenge, user_id), url)
        if challenge.pair_id is None:  # 짝꿍 알림은 1:1 챌린지만
            return
        for partner_id in await ChallengeRepository().list_joined_user_ids(challenge_id):
            if partner_id != user_id:
                await send_push(partner_id, partner_title(nickname, checked_on, today), PARTNER_BODY, url)
    except Exception:
        logger.exception("check notification failed challenge_id=%s", challenge_id)


async def notify_invites(nickname: str, challenge_id: int, invited_user_ids: list[int]) -> None:
    """8-7 함께하는 챌린지를 만든 뒤 초대받은(INVITED) 사람에게."""
    try:
        for invited_id in invited_user_ids:
            await send_push(
                invited_id,
                f"{nickname}님이 챌린지에 초대했어요",
                "눌러서 함께할지 골라 주세요.",
                challenge_url(challenge_id),
            )
    except Exception:
        logger.exception("invite notification failed challenge_id=%s", challenge_id)


async def notify_cheer(partner_id: int, nickname: str, challenge_id: int, message: str) -> None:
    """8-12 응원을 저장한 뒤 받는 짝꿍에게. 직접 쓴 글은 잠금 화면에 보일 수 있어서 넣지 않음."""
    try:
        settings = await NotificationSettingRepository().list_for_user(partner_id)
        if any(row.noti_type == NotificationType.PARTNER_ACTIVITY and not row.is_enabled for row in settings):
            return
        # 상세가 길어서 응원 카드(#cheer, 프론트 CheerBox.tsx)로 바로 내려가게 함
        url = f"{challenge_url(challenge_id)}#cheer"
        body = message if message in PRESETS else "눌러서 확인해 보세요."
        await send_push(partner_id, f"{nickname}님이 응원을 보냈어요", body, url)
    except Exception:
        logger.exception("cheer notification failed challenge_id=%s", challenge_id)
