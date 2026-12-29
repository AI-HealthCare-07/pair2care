"""정할 것 31: 예측 위험 단계를 추천 신호로 꺼내기 (5-2와 같은 기준, 가상 데이터)."""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from httpx import AsyncClient
from tortoise.contrib.test import TestCase

from app.models.checkup_records import CheckupRecord
from app.models.health_profiles import HealthProfile
from app.models.risk_predictions import Disease, RiskLevel, RiskPrediction
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.risk_signals import (
    RECENT_DAYS,
    elevated_diseases,
    end_of_day,
    is_elevated,
    latest_risk_levels,
)
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.prediction.fixed_models import LOAD_MODEL_TARGET, fixed_model
from app.tests.prediction_apis.test_risk_prediction_api import (
    SURVEY_URL,
    new_client,
    onboarding_body,
)


def test_is_elevated() -> None:
    levels = {Disease.DIABETES: RiskLevel.CAUTION, Disease.HYPERTENSION: RiskLevel.LOW}
    assert is_elevated(levels, Disease.DIABETES)
    assert not is_elevated(levels, Disease.HYPERTENSION)
    assert not is_elevated({Disease.DIABETES: RiskLevel.HIGH}, Disease.HYPERTENSION)  # 예측 없음 → 신호 아님
    assert is_elevated({Disease.HYPERTENSION: RiskLevel.HIGH}, Disease.HYPERTENSION)


def test_elevated_diseases_does_not_split_caution_and_high() -> None:
    # 식단 watch(정할 것 29): 주의·높음을 똑같이, 낮음·예측 없음은 빠짐
    levels = {Disease.DIABETES: RiskLevel.HIGH, Disease.HYPERTENSION: RiskLevel.CAUTION}
    assert elevated_diseases(levels) == [Disease.DIABETES, Disease.HYPERTENSION]
    assert elevated_diseases({Disease.DIABETES: RiskLevel.LOW}) == []
    assert elevated_diseases({}) == []  # 설문 전·임신 중이면 예측이 없어서 watch도 빈 배열


def test_end_of_day_is_last_moment_not_next_midnight() -> None:
    # 조회가 created_at <= 기준 시각이라 다음 날 00:00으로 잡으면 그 정각 행이 섞임 (#169 민준 리뷰)
    now = datetime(2026, 12, 1, 9, 0, tzinfo=KST)
    day_end = end_of_day(date(2026, 11, 25), now=now)
    assert day_end == datetime.combine(date(2026, 11, 25), time.max, tzinfo=KST)
    assert day_end < datetime(2026, 11, 26, tzinfo=KST)
    assert end_of_day(date(2026, 12, 1), now=now) == now  # 오늘이면 지금까지 (미래 행 없음)


@patch(LOAD_MODEL_TARGET, new=fixed_model)  # 당뇨 34 주의 / 고혈압 21 낮음
class TestRiskSignals(TestCase):
    async def login(self, client: AsyncClient, email: str, gender: str = "MALE") -> None:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, gender=gender))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    async def test_levels_follow_latest_model_rows(self) -> None:
        email = "signal-levels@example.com"
        async with new_client() as client:
            await self.login(client, email)
            before = await latest_risk_levels((await User.get(email=email)).id)
            await client.post(SURVEY_URL, json=onboarding_body())
        user = await User.get(email=email)

        assert before == {}  # 설문 전
        assert await latest_risk_levels(user.id) == {
            Disease.DIABETES: RiskLevel.CAUTION,
            Disease.HYPERTENSION: RiskLevel.LOW,
        }

    async def test_checkup_criteria_row_is_not_a_model_level(self) -> None:
        # 검진 혈압 135/85면 고혈압 기준표 행(주의)이 생기지만, 신호는 점수 모델 단계(낮음) 그대로
        email = "signal-criteria@example.com"
        async with new_client() as client:
            await self.login(client, email)
            user = await User.get(email=email)
            await CheckupRecord.create(user=user, checked_on=date.today(), systolic_bp=135, diastolic_bp=85)
            await client.post(SURVEY_URL, json=onboarding_body())

        assert (await latest_risk_levels(user.id))[Disease.HYPERTENSION] == RiskLevel.LOW

    async def test_managed_disease_has_no_level(self) -> None:
        email = "signal-managed@example.com"
        async with new_client() as client:
            await self.login(client, email)
            await client.post(SURVEY_URL, json=onboarding_body(is_diabetes_diagnosed=True))
        user = await User.get(email=email)

        levels = await latest_risk_levels(user.id)
        assert Disease.DIABETES not in levels  # 진단받은 질환은 예측 대신 "관리 중" → 진단 신호로 처리
        assert levels[Disease.HYPERTENSION] == RiskLevel.LOW

    async def test_old_prediction_is_not_a_signal(self) -> None:
        # 90일(RECENT_DAYS)보다 오래된 예측은 신호로 안 씀 → 재설문하면 다시 생김
        email = "signal-old@example.com"
        async with new_client() as client:
            await self.login(client, email)
            await client.post(SURVEY_URL, json=onboarding_body())
        user = await User.get(email=email)
        later = datetime.now(KST) + timedelta(days=RECENT_DAYS + 1)

        assert await latest_risk_levels(user.id, now=later) == {}
        assert await latest_risk_levels(user.id, now=later - timedelta(days=2)) != {}

    async def test_past_date_ignores_later_survey(self) -> None:
        # 10일 전 설문(당뇨 주의) → 오늘 당뇨 진단 "예"로 고침(EDIT). 5일 전 기준으로 보면 그날의 설문만 → 당뇨 주의 그대로
        email = "signal-as-of@example.com"
        async with new_client() as client:
            await self.login(client, email)
            await client.post(SURVEY_URL, json=onboarding_body())
            user = await User.get(email=email)
            ten_days_ago = datetime.now(KST) - timedelta(days=10)
            await HealthProfile.filter(user_id=user.id).update(created_at=ten_days_ago)
            await RiskPrediction.filter(user_id=user.id).update(created_at=ten_days_ago)
            await client.post(SURVEY_URL, json={**onboarding_body(is_diabetes_diagnosed=True), "kind": "EDIT"})

        five_days_ago = datetime.now(KST) - timedelta(days=5)
        assert (await latest_risk_levels(user.id, now=five_days_ago))[Disease.DIABETES] == RiskLevel.CAUTION
        assert Disease.DIABETES not in await latest_risk_levels(user.id)  # 지금은 관리 중
        assert await latest_risk_levels(user.id, now=ten_days_ago - timedelta(days=1)) == {}  # 설문 전

    async def test_survey_at_next_midnight_is_not_that_day(self) -> None:
        # 다음 날 00:00 정각에 한 설문은 전날 기준에 안 섞임 (경계, #169 민준 리뷰)
        email = "signal-midnight@example.com"
        async with new_client() as client:
            await self.login(client, email)
            await client.post(SURVEY_URL, json=onboarding_body())
        user = await User.get(email=email)
        day = (datetime.now(KST) - timedelta(days=3)).date()
        next_midnight = datetime.combine(day + timedelta(days=1), time.min, tzinfo=KST)
        await HealthProfile.filter(user_id=user.id).update(created_at=next_midnight)
        await RiskPrediction.filter(user_id=user.id).update(created_at=next_midnight)

        assert await latest_risk_levels(user.id, now=end_of_day(day)) == {}  # 그날엔 설문 전
        assert await latest_risk_levels(user.id, now=end_of_day(day + timedelta(days=1))) != {}  # 다음 날엔 보임

    async def test_pregnant_has_no_levels(self) -> None:
        # 임신 중이면 예측을 안 해서 신호가 없음 → 식단 watch도 빈 배열 (정할 것 29)
        email = "signal-pregnant@example.com"
        async with new_client() as client:
            await self.login(client, email, gender="FEMALE")
            created = await client.post(SURVEY_URL, json=onboarding_body(is_pregnant=True))
        user = await User.get(email=email)

        assert created.status_code == 201
        assert elevated_diseases(await latest_risk_levels(user.id)) == []
