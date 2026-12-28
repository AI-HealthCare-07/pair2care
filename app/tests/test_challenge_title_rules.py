"""몸에 해로운 챌린지 목표 키워드 (api.md 8-7, 12/16)와 물 마시기 제목에서 양 빼기 (8-9, 12/24)."""

import pytest

from app.services.challenge_title_rules import is_harmful_goal, without_water_amount


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("물 10잔 마시기", "물 마시기"),
        ("물 6 잔 마시기", "물 마시기"),
        ("하루 10잔", "물 마시기"),
        ("물 10잔", "물 마시기"),
        ("아침 물 3잔", "아침 물"),
        ("물 8~10잔씩 마시기", "물 마시기"),
        ("물 1.5L 마시기", "물 마시기"),
        ("물 2000ml 마시기", "물 마시기"),
        ("물 2리터 마시기", "물 마시기"),
        ("물 마시기 (10잔)", "물 마시기"),
        # #650 리뷰 : 쉼표, 단위 기호, 띄어 쓴 "이상"
        ("물 1,500ml 마시기", "물 마시기"),
        ("물 2ℓ 마시기", "물 마시기"),
        ("물 500㎖ 마시기", "물 마시기"),
        ("물 2L 이상 마시기", "물 마시기"),
        ("물 8잔 정도 마시기", "물 마시기"),
        # 한글로 쓴 수는 그대로
        ("물 열 잔 마시기", "물 열 잔 마시기"),
        # 양이 아닌 숫자와 양이 없는 이름은 그대로
        ("물 마시기", "물 마시기"),
        ("아침 7시에 물 마시기", "아침 7시에 물 마시기"),
        ("민수랑  물 마시기", "민수랑  물 마시기"),
    ],
)
def test_water_amount_is_removed(title: str, expected: str) -> None:
    assert without_water_amount(title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "하루 굶기",
        "주말 단식",
        "혈압약 끊기",
        "당뇨 약 안 먹기",
        "인슐린 끊어 보기",
        # 약을 빠뜨리는 목표 (12/28 현지 E2E)
        "혈압약 건너뛰기",
        "당뇨약을 건너뛰기",
        "혈압약 거르기",
        "혈압약 걸러 먹기",
        "혈압약 빼먹기",
        "인슐린 건너뛰기",
        "1일 1식",
        "하루 한 끼만",
        "물만 마시기",
        "원푸드 다이어트",
        "단식 안 하고 주말 단식",  # 한 곳만 부정이면 나머지 한 곳으로 걸림
        "약 끊지 않기 말고 약 끊기",
        # 뒤의 부정이 다른 행동을 부정하면 걸림 (#475 지희 2차 리뷰)
        "혈압약 끊고 술 금지",
        "단식하고 야식 그만",
        "약 끊고 담배 끊지 않기",
        "금식하면서 과자 안 하기",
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
        "혈압약 제때 먹기",
        "간식 건너뛰기",
        "택시 예약 건너뛰고 걷기",
        "단 음료 대신 보리차",
        "물 8잔 마시기",
        "야식 끊기",
        "담배 끊기",
    ],
)
def test_ordinary_goals_pass(title: str | None) -> None:
    assert not is_harmful_goal(title)


@pytest.mark.parametrize(
    "title",
    [
        "단식하지 않기",
        "약 끊지 않기",
        "혈압약 끊지 말기",
        "혈압약 거르지 않기",
        "혈압약 건너뛰지 말기",
        "혈압약 걸러 먹지 않기",
        "약 빼먹지 않기",
        "금식 안 하기",
        "단식 금지",
        "인슐린 끊지 않기",
        "당뇨약 안 먹지 않기",
        "1일 1식 그만하기",
        "하루 한 끼 멈추기",
        "단식을 하지 않기",
        "단식은 금지",
    ],
)
def test_goals_to_avoid_harmful_habits_pass(title: str) -> None:
    """해로운 행동을 "하지 않겠다"는 목표는 막지 않음 (#475 지희 리뷰)."""
    assert not is_harmful_goal(title)
