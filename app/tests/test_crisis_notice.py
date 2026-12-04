"""위기 표현 키워드 (REQ-NFR-015, 가상 문장)."""

import pytest

from app.services.crisis_notice import crisis_notice_for, has_crisis_expression


@pytest.mark.parametrize(
    "text",
    ["죽고 싶어요", "죽고싶다", "살기 싫어", "자해했어", "자살 생각이 나요", "다 그만 살고 싶다", "사라지고 싶어"],
)
def test_crisis_expressions_are_found_ignoring_spaces(text: str) -> None:
    assert has_crisis_expression(text)


@pytest.mark.parametrize(
    "text",
    [None, "", "아침 약 먹기 전", "손목 혈압계로 잼", "회식이라 많이 마심", "죽을 만큼 피곤", "운동하고 싶어요"],
)
def test_everyday_memos_are_not_flagged(text: str | None) -> None:
    assert not has_crisis_expression(text)


def test_notice_is_a_copy() -> None:
    notice = crisis_notice_for("죽고 싶어")
    assert notice is not None and notice["phone"] == "109"
    notice["phone"] = "000"  # 응답을 고쳐도 원본 문구는 그대로
    assert crisis_notice_for("죽고 싶어")["phone"] == "109"  # type: ignore[index]
