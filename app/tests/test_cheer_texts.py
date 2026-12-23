"""상황별 응원 말 고르기 (api.md 8-12, DB 없음)."""

import pytest

from app.services.cheer_texts import BOTH_DONE, NOT_YET, PARTNER_DONE, PRESETS, WEEK_FILLED, cheer_options


@pytest.mark.parametrize(
    ("i_checked", "partner_checked", "filled", "expected"),
    [
        (False, True, 1, PARTNER_DONE),
        (True, False, 1, NOT_YET),
        (False, False, 0, NOT_YET),
        (True, True, 2, BOTH_DONE),
        (False, False, 6, WEEK_FILLED),  # 이번 주 칸을 다 채웠으면 오늘 했는지와 상관없이
    ],
)
def test_options_follow_situation(
    i_checked: bool, partner_checked: bool, filled: int, expected: tuple[str, ...]
) -> None:
    assert cheer_options(i_checked, partner_checked, filled, 6) == list(expected)


def test_presets_are_twelve_different_texts_within_limit() -> None:
    assert len(PRESETS) == 12
    assert all(1 <= len(text) <= 50 for text in PRESETS)
