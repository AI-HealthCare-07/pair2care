"""몸에 해로운 챌린지 목표 키워드 (api.md 8-7, 12/16)."""

import pytest

from app.services.challenge_title_rules import is_harmful_goal


@pytest.mark.parametrize(
    "title",
    [
        "하루 굶기",
        "주말 단식",
        "혈압약 끊기",
        "당뇨 약 안 먹기",
        "인슐린 끊어 보기",
        "1일 1식",
        "하루 한 끼만",
        "물만 마시기",
        "원푸드 다이어트",
    ],
)
def test_harmful_goals_are_caught(title: str) -> None:
    assert is_harmful_goal(title)


@pytest.mark.parametrize(
    "title",
    [
        None,
        "",
        "점심 먹고 10분 걷기",
        "굶지 않고 아침 먹기",
        "약 챙겨 먹기",
        "단 음료 대신 보리차",
        "물 8잔 마시기",
        "야식 끊기",
        "담배 끊기",
    ],
)
def test_ordinary_goals_pass(title: str | None) -> None:
    assert not is_harmful_goal(title)
