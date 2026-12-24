"""챌린지 물방울 보상 규칙 (api.md 8-15, REQ-CHAL-005). DB 없는 순수 함수.

보상 유형은 체크할 때 한 번 정함 : 나 말고 JOINED가 있을 때만 함께하는 챌린지(PAIR·GROUP), 아니면 SOLO.
화면용 mode(8-9, INVITED도 셈)와 규칙이 다름 → 수락 전 초대만 걸어 두고 2개를 받지 않게 (정할 것 38번 ②, 잠정).
"""

from datetime import UTC, date, datetime

import pytest

from app.models.challenge_checks import RewardMode
from app.services.drop_reward_rules import final_reward_date, reward_amount, reward_mode_of
from app.services.health_log_rules import KST

# ───── 보상 유형 : 체크할 때 나 말고 JOINED 수와 pair_id로 판정 ─────


@pytest.mark.parametrize(
    ("pair_id", "other_joined_count", "expected"),
    [
        (7, 1, RewardMode.PAIR),  # 1:1 짝꿍 챌린지, 짝꿍이 수락함
        (None, 1, RewardMode.GROUP),  # 1:N, 나 말고 1명 참여 중
        (None, 3, RewardMode.GROUP),  # 1:N 최대 4명
        (7, 0, RewardMode.SOLO),  # 1:1인데 짝꿍이 아직 수락 전(INVITED) → 혼자로 봄
        (None, 0, RewardMode.SOLO),  # 혼자, 또는 1:N에서 초대만 걸어 둠, 또는 continue-solo 뒤
    ],
)
def test_reward_mode_counts_only_other_joined_members(
    pair_id: int | None, other_joined_count: int, expected: RewardMode
) -> None:
    assert reward_mode_of(pair_id=pair_id, other_joined_count=other_joined_count) == expected


# ───── 금액 : SOLO 1, 함께하는 챌린지 2 (GROUP 2개는 잠정, 정할 것 38번 ①) ─────


@pytest.mark.parametrize(
    ("mode", "expected"),
    [(RewardMode.SOLO, 1), (RewardMode.PAIR, 2), (RewardMode.GROUP, 2)],
)
def test_reward_amount_by_mode(mode: RewardMode, expected: int) -> None:
    assert reward_amount(mode) == expected


def test_every_reward_mode_has_amount() -> None:
    """유형이 늘어도 금액이 빠지지 않게 (정산 SQL이 모든 유형의 금액을 받음)."""
    assert all(reward_amount(mode) > 0 for mode in RewardMode)


# ───── 확정일 : 체크·취소가 어제까지라 D는 D+2 0시 뒤 확정, 자정 경계 취소를 피해 10분 여유 ─────
# 예 : 12/21 체크 → 12/23 00:10(KST)부터 지급 대상

CHECKED_ON = date(2026, 12, 21)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 22, 23, 59, 59, tzinfo=KST), date(2026, 12, 20)),  # D+1 : 아직 어제라 취소 가능
        (datetime(2026, 12, 23, 0, 0, 0, tzinfo=KST), date(2026, 12, 20)),  # D+2 0시 : 여유 10분 안
        (datetime(2026, 12, 23, 0, 9, 59, tzinfo=KST), date(2026, 12, 20)),  # 여유 마지막 1초
        (datetime(2026, 12, 23, 0, 10, 0, tzinfo=KST), CHECKED_ON),  # 여기서부터 D 확정
        (datetime(2026, 12, 23, 15, 0, 0, tzinfo=KST), CHECKED_ON),
    ],
)
def test_final_reward_date_waits_two_days_and_ten_minutes(now: datetime, expected: date) -> None:
    assert final_reward_date(now) == expected


def test_final_reward_date_uses_kst_for_utc_input() -> None:
    """서버 시계가 UTC여도 KST 날짜로 셈 (12/22 15:10 UTC = 12/23 00:10 KST)."""
    assert final_reward_date(datetime(2026, 12, 22, 15, 10, tzinfo=UTC)) == CHECKED_ON


def test_final_reward_date_reads_naive_as_kst() -> None:
    """DB에서 읽은 시간대 없는 값은 KST로 봄 (as_kst와 같은 규칙)."""
    assert final_reward_date(datetime(2026, 12, 23, 0, 10)) == CHECKED_ON
