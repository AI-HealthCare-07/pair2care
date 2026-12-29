"""상황별 정해진 응원 말 (api.md 8-12). DB 없는 순수 계산만. 재촉하는 말은 넣지 않음 (REQ-NFR-007)."""

from typing import Final

PARTNER_DONE: Final = ("오늘도 해냈네요!", "꾸준함이 멋져요", "저도 곧 할게요")
NOT_YET: Final = ("오늘 같이 해 봐요", "천천히 해도 괜찮아요", "생각나서 응원 보내요")
BOTH_DONE: Final = ("우리 둘 다 해냈어요!", "내일도 같이 해요", "함께라서 든든해요")
WEEK_FILLED: Final = ("이번 주 목표 달성!", "우리 정말 잘하고 있어요", "다음 주도 같이 가요")
PRESETS: Final = frozenset(PARTNER_DONE + NOT_YET + BOTH_DONE + WEEK_FILLED)


def cheer_options(i_checked_today: bool, partner_checked_today: bool, filled: int, total: int) -> list[str]:
    """지금 상황에 맞는 응원 말 3개. 이번 주 함께 채운 칸을 다 채웠으면 그 말이 먼저."""
    if filled >= total:
        return list(WEEK_FILLED)
    if partner_checked_today:
        return list(BOTH_DONE if i_checked_today else PARTNER_DONE)
    return list(NOT_YET)
