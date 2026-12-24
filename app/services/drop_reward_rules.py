"""챌린지 물방울 보상 규칙 (api.md 8-15, REQ-CHAL-005, 정할 것 38번).

DB·I/O·await 없는 순수 계산만 (docs/system-design.md "Put pure logic in a *_rules.py module").
"""

from datetime import date, datetime, timedelta
from typing import Final

from app.models.challenge_checks import RewardMode
from app.services.meal_feedback_rules import as_kst

# 금액 : 혼자 1, 함께하는 챌린지 2 (12/23 팀장 확정, 정할 것 38번 ①)
REWARD_AMOUNT: Final[dict[RewardMode, int]] = {RewardMode.SOLO: 1, RewardMode.PAIR: 2, RewardMode.GROUP: 2}
# 사용자별 같은 완료 날짜(KST)에 챌린지로 받는 합의 상한. 가입 보상·쓰기는 세지 않음 (정할 것 38번 ④)
DAILY_CHALLENGE_CAP: Final = 5
# 가입 축하 물방울. 사용자당 한 번 (정할 것 38번 ⑤)
SIGNUP_BONUS: Final = 10
# 원장 idempotency_key (사용자 안에서 유니크). 가입 보상은 이 키 하나라 한 사람에 한 행
SIGNUP_KEY: Final = "signup"
# 체크·취소가 어제까지 가능(8-10) → 완료 날짜 D는 D+2 0시부터 바뀌지 않음
FINAL_AFTER_DAYS: Final = 2
# 0시 직전에 시작한 취소가 잠금을 기다리다 0시 뒤에 커밋되는 경우를 피하는 여유 (잠금 대기 상한 50초보다 넉넉히)
SETTLE_GRACE: Final = timedelta(minutes=10)


def reward_amount(mode: RewardMode) -> int:
    """보상 유형별 물방울 개수."""
    return REWARD_AMOUNT[mode]


def final_reward_date(now: datetime) -> date:
    """지금 지급해도 되는 마지막 완료 날짜 (이 날짜 이하의 체크만 지급).

    (지금 − 10분)의 KST 날짜 − 2일. 예 : 12/23 00:10 KST부터 12/21 체크가 대상.
    시간대가 없는 값은 KST로 봄 (as_kst, DB timezone=Asia/Seoul).
    """
    return (as_kst(now) - SETTLE_GRACE).date() - timedelta(days=FINAL_AFTER_DAYS)


def reward_mode_of(*, pair_id: int | None, other_joined_count: int) -> RewardMode:
    """체크할 때의 보상 유형. 나 말고 JOINED가 있을 때만 함께하는 챌린지로 봄 (정할 것 38번 ②).

    화면용 challenge_mode()는 INVITED도 세지만 여기선 JOINED만 셈 → 수락 전 초대만으로는 SOLO.
    1:1에서 짝꿍이 빠진 상태는 체크 자체가 409라(8-8 decision_required) 여기까지 오지 않음.
    """
    if other_joined_count == 0:
        return RewardMode.SOLO
    return RewardMode.PAIR if pair_id is not None else RewardMode.GROUP


def allocate_day(remaining: int, amounts: list[int]) -> list[int]:
    """한 완료 날짜 안에서 체크마다 실제로 줄 개수 (하루 한도, 정할 것 38번 ④).

    amounts는 체크 id 오름차순의 몫. 앞에서부터 남은 한도만큼 채우고, 남은 한도보다 큰 몫은 남은 만큼만 줌
    (4개 받은 뒤 2개짜리 → 1개). 다 찬 뒤의 체크는 0 → 0개 행으로 정산 기록을 남김.
    """
    left = max(remaining, 0)
    granted: list[int] = []
    for amount in amounts:
        give = min(amount, left)
        granted.append(give)
        left -= give
    return granted


def challenge_key(challenge_id: int, reward_date: date) -> str:
    """챌린지 보상 원장 키. 챌린지가 지워져 challenge_id가 null이 돼도 키가 남아 다시 줄 수 없음."""
    return f"challenge:{challenge_id}:{reward_date.isoformat()}"
