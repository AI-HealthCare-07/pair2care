"""10-9 식단 feedback의 focus·watch·notice (정할 것 29, 가상 데이터)."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from httpx import AsyncClient
from tortoise.contrib.test import TestCase

from app.models.health_profiles import HealthProfile
from app.models.risk_predictions import Disease, RiskLevel, RiskPrediction
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.meal_emphasis import (
    PREGNANT_NOTICE,
    MealEmphasis,
    build_meal_emphasis,
    meal_day,
    meal_emphasis,
)
from app.services.prediction.risk_signals import RECENT_DAYS
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.prediction.fixed_models import LOAD_MODEL_TARGET, fixed_model
from app.tests.prediction_apis.test_risk_prediction_api import SURVEY_URL, new_client, onboarding_body


def profile(*, hypertension: bool = False, diabetes: bool = False, pregnant: bool | None = None) -> HealthProfile:
    return HealthProfile(is_hypertension_diagnosed=hypertension, is_diabetes_diagnosed=diabetes, is_pregnant=pregnant)


def test_focus_is_diagnosis_only_and_watch_is_elevated_prediction() -> None:
    caution_both = {Disease.DIABETES: RiskLevel.CAUTION, Disease.HYPERTENSION: RiskLevel.HIGH}

    assert build_meal_emphasis(profile(), caution_both) == MealEmphasis(
        focus=[], watch=["sodium_mg", "sugar_g", "carbs_g"]
    )
    # api.md 10-9 예시: 고혈압 진단 + 당뇨 주의
    assert build_meal_emphasis(profile(hypertension=True), {Disease.DIABETES: RiskLevel.CAUTION}) == MealEmphasis(
        focus=["sodium_mg"], watch=["sugar_g", "carbs_g"]
    )
    assert build_meal_emphasis(profile(hypertension=True, diabetes=True), {}) == MealEmphasis(
        focus=["sodium_mg", "sugar_g", "carbs_g"], watch=[]
    )
    assert build_meal_emphasis(profile(), {Disease.DIABETES: RiskLevel.LOW}) == MealEmphasis()  # 낮음은 안 봄


def test_focus_item_never_repeats_in_watch() -> None:
    # 진단 질환은 원래 예측이 없지만, 혹시 같은 질환 단계가 있어도 focus 항목은 watch에 안 나옴
    emphasis = build_meal_emphasis(profile(hypertension=True), {Disease.HYPERTENSION: RiskLevel.HIGH})
    assert emphasis == MealEmphasis(focus=["sodium_mg"], watch=[])


def test_meal_day_treats_naive_time_as_kst() -> None:
    # 날 SQL로 읽은 eaten_at은 시간대가 없음 → KST로 봐야 자정 근처 끼니가 다른 날 설문을 보지 않음 (#245 지연 리뷰)
    assert meal_day(datetime(2026, 12, 2, 23, 30)) == date(2026, 12, 2)
    assert meal_day(datetime(2026, 12, 2, 23, 30, tzinfo=KST)) == date(2026, 12, 2)
    assert meal_day(datetime(2026, 12, 2, 15, 30, tzinfo=UTC)) == date(2026, 12, 3)  # UTC 15:30 = KST 다음 날 00:30


def test_pregnant_or_no_survey_has_no_emphasis() -> None:
    elevated = {Disease.DIABETES: RiskLevel.HIGH}
    assert build_meal_emphasis(profile(diabetes=True, pregnant=True), elevated) == MealEmphasis(notice=PREGNANT_NOTICE)
    assert build_meal_emphasis(None, elevated) == MealEmphasis()


@patch(LOAD_MODEL_TARGET, new=fixed_model)  # 당뇨 34 주의 / 고혈압 21 낮음
class TestMealEmphasis(TestCase):
    async def signup(self, client: AsyncClient, email: str, gender: str = "MALE") -> int:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, gender=gender))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return (await User.get(email=email)).id

    async def test_watch_from_latest_prediction_and_focus_from_diagnosis(self) -> None:
        async with new_client() as client:
            user_id = await self.signup(client, "emphasis-basic@example.com")
            before = await meal_emphasis(user_id, datetime.now(KST))
            await client.post(SURVEY_URL, json=onboarding_body(is_hypertension_diagnosed=True))

        assert before == MealEmphasis()  # 설문 전
        assert await meal_emphasis(user_id, datetime.now(KST)) == MealEmphasis(
            focus=["sodium_mg"], watch=["sugar_g", "carbs_g"]
        )

    async def test_pregnant_user_gets_notice_only(self) -> None:
        async with new_client() as client:
            user_id = await self.signup(client, "emphasis-pregnant@example.com", gender="FEMALE")
            response = await client.post(SURVEY_URL, json=onboarding_body(is_pregnant=True))
            assert response.status_code == 201

        assert await meal_emphasis(user_id, datetime.now(KST)) == MealEmphasis(notice=PREGNANT_NOTICE)

    async def test_old_prediction_is_not_watched(self) -> None:
        # 식단 날짜 기준 90일보다 오래된 예측이면 S-09에 "주의"가 보여도 watch는 빈 배열 (10-9 의도된 동작)
        async with new_client() as client:
            user_id = await self.signup(client, "emphasis-old@example.com")
            await client.post(SURVEY_URL, json=onboarding_body())
        later = datetime.now(KST) + timedelta(days=RECENT_DAYS + 1)

        assert await meal_emphasis(user_id, later, now=later) == MealEmphasis()
        recent = later - timedelta(days=2)
        assert await meal_emphasis(user_id, recent, now=recent) == MealEmphasis(watch=["sugar_g", "carbs_g"])

    async def test_past_meal_keeps_that_days_survey(self) -> None:
        # 10일 전 설문(당뇨 주의) → 오늘 당뇨 진단 "예"로 고침. 5일 전 끼니는 그날 설문 기준 그대로
        async with new_client() as client:
            user_id = await self.signup(client, "emphasis-as-of@example.com")
            await client.post(SURVEY_URL, json=onboarding_body())
            ten_days_ago = datetime.now(KST) - timedelta(days=10)
            await HealthProfile.filter(user_id=user_id).update(created_at=ten_days_ago)
            await RiskPrediction.filter(user_id=user_id).update(created_at=ten_days_ago)
            await client.post(SURVEY_URL, json={**onboarding_body(is_diabetes_diagnosed=True), "kind": "EDIT"})

        now = datetime.now(KST)
        assert await meal_emphasis(user_id, now - timedelta(days=5)) == MealEmphasis(watch=["sugar_g", "carbs_g"])
        assert await meal_emphasis(user_id, now) == MealEmphasis(focus=["sugar_g", "carbs_g"])
        assert await meal_emphasis(user_id, now - timedelta(days=11)) == MealEmphasis()  # 설문 전 끼니
        # 어제 23:30 끼니를 시간대 없이 넘겨도 어제 설문 기준 (UTC로 읽으면 오늘이 돼서 진단 focus가 나옴)
        yesterday_late = (now - timedelta(days=1)).replace(hour=23, minute=30, tzinfo=None)
        assert await meal_emphasis(user_id, yesterday_late) == MealEmphasis(watch=["sugar_g", "carbs_g"])
