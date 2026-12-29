"""3-6 문항 정의 상수·응답 만들기 (DB 없이 도는 순수 테스트)."""

import pytest

from app.models.health_profiles import SurveyKind
from app.services.survey.questions import (
    ASK_WHEN_APPLICABLE_FIELDS,
    QUESTIONS,
    SURVEY_VERSION,
    WEEKLY_COPIED_FIELDS,
    WEEKLY_FIELDS,
    build_questions,
)

HEALTH_PROFILE_ANSWER_FIELDS = (
    "height_cm",
    "weight_kg",
    "waist_cm",
    "father_diabetes_history",
    "mother_diabetes_history",
    "sibling_diabetes_history",
    "father_hypertension_history",
    "mother_hypertension_history",
    "sibling_hypertension_history",
    "alcohol_ever",
    "alcohol_frequency",
    "alcohol_amount",
    "binge_frequency",
    "smoking_lifetime",
    "smoking_current",
    "cigarettes_per_day",
    "heated_tobacco",
    "liquid_ecig",
    "is_hypertension_diagnosed",
    "is_diabetes_diagnosed",
    "is_pregnant",
)


def test_questions_cover_health_profile_columns_in_order() -> None:
    # 21문항이 health_profiles 설문 컬럼과 하나씩 맞고, 번호가 1부터 빠짐없이 이어짐
    assert [q["no"] for q in QUESTIONS] == list(range(1, 22))
    assert tuple(q["field"] for q in QUESTIONS) == HEALTH_PROFILE_ANSWER_FIELDS


def test_skip_rules_point_to_later_questions() -> None:
    # 건너뛰기는 항상 뒤 문항을 가리킴 (앞 문항을 건너뛰면 화면 순서가 꼬임)
    no_by_field = {q["field"]: q["no"] for q in QUESTIONS}
    for question in QUESTIONS:
        for rule in question.get("skip", []):
            assert all(no_by_field[field] > question["no"] for field in rule["fields"])


def test_weekly_and_copied_fields_split_all_questions() -> None:
    # 재설문 문항 2·3·10~16·19·20·21 / 나머지는 직전 값 복사 (survey-mapping.md 재설문 규칙)
    weekly_nos = [q["no"] for q in QUESTIONS if q["field"] in WEEKLY_FIELDS]
    assert weekly_nos == [2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21]
    assert set(WEEKLY_FIELDS) | set(WEEKLY_COPIED_FIELDS) == set(HEALTH_PROFILE_ANSWER_FIELDS)
    assert not set(WEEKLY_FIELDS) & set(WEEKLY_COPIED_FIELDS)
    assert set(ASK_WHEN_APPLICABLE_FIELDS) <= set(WEEKLY_FIELDS)


def test_onboarding_returns_all_questions_without_ask_flag() -> None:
    body = build_questions(SurveyKind.ONBOARDING)

    assert body["survey_version"] == SURVEY_VERSION
    assert body["kind"] == "ONBOARDING"
    assert len(body["questions"]) == 21
    assert all("ask_when_applicable" not in q for q in body["questions"])


def test_weekly_asks_again_only_when_previously_not_applicable() -> None:
    # 직전에 술을 안 마셔서 13번이 8 → 이번에 마시면 물음 / 16번은 직전에 해당(10개비) → 안 물음
    previous = {"binge_frequency": 8, "cigarettes_per_day": 10}

    body = build_questions(SurveyKind.WEEKLY, previous)

    flags = {q["field"]: q.get("ask_when_applicable") for q in body["questions"]}
    assert [q["no"] for q in body["questions"]] == [2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21]
    assert flags["binge_frequency"] is True
    assert flags["cigarettes_per_day"] is False
    assert flags["weight_kg"] is None  # 13·16번, 그리고 안 물을 때의 10·14번에만 붙음


def test_weekly_skips_settled_answers() -> None:
    # 12/4 결정: 10번 "있다"(2)·14번 "5갑 이상"(2)은 다시 바뀔 수 없어서 안 물음(false) → 서버가 직전 값 복사
    settled = build_questions(SurveyKind.WEEKLY, {"alcohol_ever": 2, "smoking_lifetime": 2, "binge_frequency": 3})
    flags = {q["field"]: q.get("ask_when_applicable") for q in settled["questions"]}
    assert (flags["alcohol_ever"], flags["smoking_lifetime"]) == (False, False)

    # "없다"(1)·"피운 적 없음"(3)·"5갑 미만"(1)은 이번 주에 바뀔 수 있어서 계속 물음 → 키를 안 붙임
    # (true면 화면이 13·16번 규칙대로 미리 채운 답을 지워서 매주 빈칸이 됨, 현지 리뷰)
    for alcohol, smoking in ((1, 3), (1, 1)):
        body = build_questions(SurveyKind.WEEKLY, {"alcohol_ever": alcohol, "smoking_lifetime": smoking})
        flags = {q["field"]: q.get("ask_when_applicable") for q in body["questions"]}
        assert (flags["alcohol_ever"], flags["smoking_lifetime"]) == (None, None)
        asked = {q["field"]: q for q in body["questions"]}
        assert "ask_when_applicable" not in asked["alcohol_ever"]
        assert "ask_when_applicable" not in asked["smoking_lifetime"]


def test_weekly_888_means_not_applicable() -> None:
    body = build_questions(SurveyKind.WEEKLY, {"binge_frequency": 3, "cigarettes_per_day": 888})

    flags = {q["field"]: q.get("ask_when_applicable") for q in body["questions"]}
    assert flags == flags | {"binge_frequency": False, "cigarettes_per_day": True}


def test_build_questions_does_not_change_constant() -> None:
    # 응답에 ask_when_applicable을 붙여도 서버 상수는 그대로 (다음 요청에 섞이면 안 됨)
    build_questions(SurveyKind.WEEKLY, {"binge_frequency": 8, "cigarettes_per_day": 888})

    assert all("ask_when_applicable" not in q for q in QUESTIONS)


def test_help_on_waist_and_alcohol_amount() -> None:
    # 질문 아래 보조 설명 (M02). 표시용이라 survey_version과 상관없음. 3번 허리둘레는 그림 대신 (11/30)
    helps = {q["field"]: q["help"] for q in QUESTIONS if "help" in q}
    assert helps == {
        "waist_cm": "숨을 편하게 내쉰 상태에서, 갈비뼈 맨 아래와 골반 뼈 맨 위의 가운데를 재요. 모르면 비워 두세요.",
        "alcohol_amount": "술 종류 상관없이 마신 잔 수로 골라 주세요 (캔맥주 1개는 1.5잔)",
    }


def test_weekly_keeps_help() -> None:
    body = build_questions(SurveyKind.WEEKLY, {"binge_frequency": 8, "cigarettes_per_day": 888})

    amount = next(q for q in body["questions"] if q["field"] == "alcohol_amount")
    assert amount["help"].startswith("술 종류 상관없이")


def test_weekly_without_previous_row_is_an_error() -> None:
    # WEEKLY는 직전 설문 행을 보고 문항을 고름. 없으면 호출 쪽(3-6)이 409로 먼저 막아야 하므로 여기서는 바로 오류
    with pytest.raises(ValueError, match="직전 설문 행"):
        build_questions(SurveyKind.WEEKLY)
