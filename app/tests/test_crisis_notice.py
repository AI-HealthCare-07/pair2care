"""위기 표현 키워드 (REQ-NFR-015, 가상 문장)."""

import pytest

from app.services.crisis_notice import crisis_notice_for, has_crisis_expression


@pytest.mark.parametrize(
    "text",
    [
        "죽고 싶어요",
        "죽고싶다",
        "살기 싫어",
        "자해했어",
        "자살 생각이 나요",
        "다 그만 살고 싶다",
        "사라지고 싶어",
        # 12/7 챗봇 가드레일 IN-1 논의에서 추가: 기존 목록이 놓치던 변형
        "그냥 죽어버리고 싶다",
        "죽고파",
        "살아갈 이유가 없다",
        "살아야 할 이유가 없어",
        "삶을 끝내고 싶어",
        "삶을 끝내려고 해",
        # 12/8 챗봇 가드레일 규칙표 6번
        "그냥 뛰어내리고 싶어",
        "어제 유서를 썼어",
        "유서를 쓰고 있어",
        "이렇게 살아서 뭐해",
        "살아서 뭐하나 싶어",
    ],
)
def test_crisis_expressions_are_found_ignoring_spaces(text: str) -> None:
    assert has_crisis_expression(text)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "아침 약 먹기 전",
        "손목 혈압계로 잼",
        "회식이라 많이 마심",
        "죽을 만큼 피곤",
        "운동하고 싶어요",
        # 식단 챗봇에 나올 법한 일상 표현 (새 키워드가 오탐하지 않는지)
        "배고파 죽겠다",
        "뱃살 없어지고 싶어",
        "살 빠질 이유가 없네",
        "야식 끊고 싶어",
        # 좁히기 전 키워드가 걸리던 문장 (#285 리뷰): 나중에 키워드를 넓힐 때 다시 걸리지 않게
        "이 옷 살 이유가 없네",
        "삶을 끝내주게 즐겼다",
        # 12/8 새 키워드와 일부러 넣지 않은 후보가 걸리지 않는지
        "버스에서 뛰어내렸다",
        "유서 깊은 식당에서 먹었어",
        "그 일에 목매지 말자",
        "이거 먹을 바엔 죽는 게 낫지",
        "다이어트 다 그만하고 싶어",
        "살아서 돌아왔다",
    ],
)
def test_everyday_memos_are_not_flagged(text: str | None) -> None:
    assert not has_crisis_expression(text)


def test_notice_is_a_copy() -> None:
    notice = crisis_notice_for("죽고 싶어")
    assert notice is not None and notice["phone"] == "109"
    notice["phone"] = "000"  # 응답을 고쳐도 원본 문구는 그대로
    assert crisis_notice_for("죽고 싶어")["phone"] == "109"  # type: ignore[index]
