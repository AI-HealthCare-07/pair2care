"""5-2 최근 예측·5-3 예측 상세 API."""

from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.checkup_records import CheckupRecord
from app.models.users import User
from app.services.survey.questions import SURVEY_VERSION
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.prediction.fixed_models import (
    LOAD_ARCHIVED_MODEL_TARGET,
    LOAD_ARCHIVED_SEX_MEANS_TARGET,
    LOAD_MODEL_TARGET,
    LOAD_SEX_MEANS_TARGET,
    explain_model,
    explain_sex_means,
    fixed_model,
)
from app.tests.survey.test_validation import make_answers

LATEST_URL = "/api/v1/risk-predictions/latest"
SURVEY_URL = "/api/v1/health-profiles"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def onboarding_body(**overrides: Any) -> dict[str, Any]:
    return {"kind": "ONBOARDING", "survey_version": SURVEY_VERSION, **make_answers(**overrides)}


def weekly_same_habits(weight_kg: float) -> dict[str, Any]:
    """몸무게만 바꾸고 나머지 습관은 가입 설문과 같은 주간 설문 (술 마심·비흡연)."""
    return {
        "kind": "WEEKLY",
        "survey_version": SURVEY_VERSION,
        "weight_kg": weight_kg,
        "waist_cm": None,
        "alcohol_ever": 2,
        "alcohol_frequency": 5,
        "alcohol_amount": 3,
        "binge_frequency": None,  # 직전에도 해당 → 안 물음, 복사
        "smoking_lifetime": 3,
        "smoking_current": None,
        "cigarettes_per_day": None,
        "heated_tobacco": 8,  # 17, 18번은 매주 물음 (12/16)
        "liquid_ecig": 8,
        "is_hypertension_diagnosed": False,
        "is_diabetes_diagnosed": False,
        "is_pregnant": None,
    }


@patch(LOAD_MODEL_TARGET, new=fixed_model)  # 모델 파일과 상관없이 당뇨 34 / 고혈압 21
class TestRiskPredictionAPI(TestCase):
    async def login(self, client: AsyncClient, email: str, **signup: Any) -> None:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, **signup))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    async def test_latest_without_survey_is_404(self) -> None:
        async with new_client() as client:
            await self.login(client, "rp-404@example.com")
            response = await client.get(LATEST_URL)

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": "아직 설문 기록이 없어요."}

    async def test_latest_after_onboarding(self) -> None:
        async with new_client() as client:
            await self.login(client, "rp-latest@example.com")
            created = await client.post(SURVEY_URL, json=onboarding_body(is_hypertension_diagnosed=True))
            response = await client.get(LATEST_URL)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["health_profile_id"] == created.json()["health_profile"]["id"]
        assert [(p["disease"], p["score"]) for p in body["predictions"]] == [("DIABETES", 34)]
        assert "checkup_record_id" not in body["predictions"][0]
        assert body["managed_diseases"] == ["HYPERTENSION"]
        assert body["skipped_reason"] is None
        assert body["metabolic_syndrome"] is None  # 검진 없음
        assert body["checkup_bands"] is None
        assert body["predictions"][0]["health_age"] is None  # 고정 모델엔 means_by_sex가 없어 null → 화면은 줄을 숨김

    async def test_latest_with_checkup_has_criteria_and_metabolic(self) -> None:
        email = "rp-checkup@example.com"
        async with new_client() as client:
            await self.login(client, email)
            user = await User.get(email=email)
            checkup = await CheckupRecord.create(
                user=user, checked_on=date.today(), systolic_bp=135, diastolic_bp=85, waist_cm=95
            )
            await client.post(SURVEY_URL, json=onboarding_body())
            response = await client.get(LATEST_URL)

        body = response.json()
        methods = [(p["disease"], p["method"]) for p in body["predictions"]]
        assert methods == [("DIABETES", "MODEL"), ("HYPERTENSION", "MODEL"), ("HYPERTENSION", "CHECKUP_CRITERIA")]
        assert body["predictions"][2]["checkup_record_id"] == checkup.id
        # 허리·혈압 해당 2개, 중성지방·HDL·혈당 모름 → UNKNOWN
        assert body["metabolic_syndrome"] == {
            "status": "UNKNOWN",
            "met_count": 2,
            "missing": ["triglyceride", "hdl_cholesterol", "fasting_glucose"],
        }

    # 고정 모델은 계수가 모두 0이라 "그 질환이 쓰는 값만" 거르기를 끔 (거르기는 test_views에서 실제 모델로 확인)
    @patch("app.services.prediction.service.used_fields_of", new=lambda row: None)
    async def test_detail_compares_with_previous_model_row(self) -> None:
        async with new_client() as client:
            await self.login(client, "rp-detail@example.com")
            first = await client.post(SURVEY_URL, json=onboarding_body())
            second = await client.post(SURVEY_URL, json=weekly_same_habits(76.0))
            new_id = second.json()["predictions"][0]["id"]
            response = await client.get(f"/api/v1/risk-predictions/{new_id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["disease"] == "DIABETES"
        assert body["model_version"] == "diabetes_risk:fixed"
        assert body["factors"] == []  # 고정 모델은 계수가 0
        # 고정 모델은 계수가 0이라 몸무게가 바뀌어도 확률이 그대로 → 방향 NONE, 비교 SAME (#271)
        assert body["changed_inputs"] == [{"feature": "weight_kg", "before": 78.2, "after": 76.0, "direction": "NONE"}]
        assert body["previous"]["id"] == first.json()["predictions"][0]["id"]
        assert body["previous"]["score"] == 34
        assert body["previous"]["comparable_score"] == 34 and body["previous"]["change"] == "SAME"

    async def test_first_detail_has_no_previous(self) -> None:
        async with new_client() as client:
            await self.login(client, "rp-first@example.com")
            created = await client.post(SURVEY_URL, json=onboarding_body())
            response = await client.get(f"/api/v1/risk-predictions/{created.json()['predictions'][0]['id']}")

        assert response.json()["previous"] is None
        assert response.json()["changed_inputs"] is None

    async def test_criteria_detail_shows_used_values(self) -> None:
        email = "rp-criteria@example.com"
        async with new_client() as client:
            await self.login(client, email)
            user = await User.get(email=email)
            checked_on = date.today() - timedelta(days=30)  # 1년 안이라 유효
            await CheckupRecord.create(user=user, checked_on=checked_on, fasting_glucose=108, hba1c=5.5)
            created = await client.post(SURVEY_URL, json=onboarding_body())
            criteria_id = created.json()["predictions"][1]["id"]
            response = await client.get(f"/api/v1/risk-predictions/{criteria_id}")

        body = response.json()
        assert body["method"] == "CHECKUP_CRITERIA"
        assert body["score"] is None
        assert body["used_values"] == {"fasting_glucose": 108, "hba1c": 5.5}
        assert body["checked_on"] == checked_on.isoformat()
        assert body["factors"] is None and body["changed_inputs"] is None and body["previous"] is None

    async def test_other_users_prediction_is_404(self) -> None:
        async with new_client() as owner:
            await self.login(owner, "rp-owner@example.com")
            created = await owner.post(SURVEY_URL, json=onboarding_body())
        prediction_id = created.json()["predictions"][0]["id"]

        async with new_client() as other:
            await self.login(other, "rp-other@example.com")
            response = await other.get(f"/api/v1/risk-predictions/{prediction_id}")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_health_age_and_factor_years(self) -> None:
        # bmi 26.3 vs 같은 성별 평균 24.3 → 0.1 × 2.0 ÷ 0.05 = +4살 (다른 문항 계수 0 → 0살이라 빠짐)
        with patch(LOAD_MODEL_TARGET, new=explain_model), patch(LOAD_SEX_MEANS_TARGET, new=explain_sex_means):
            async with new_client() as client:
                await self.login(client, "rp-health-age@example.com")
                created = await client.post(SURVEY_URL, json=onboarding_body())
                latest = await client.get(LATEST_URL)
                detail = await client.get(f"/api/v1/risk-predictions/{created.json()['predictions'][0]['id']}")

        diabetes = latest.json()["predictions"][0]
        actual_age = diabetes["health_age"]["actual_age"]
        assert diabetes["disease"] == "DIABETES"
        assert diabetes["health_age"] == {
            "decade": (actual_age + 4) // 10 * 10,
            "actual_age": actual_age,
            "out_of_range": None,
        }
        assert detail.json()["health_age"] == diabetes["health_age"]
        assert detail.json()["factors"] == [{"feature": "bmi", "direction": "UP", "years": 4}]

    async def test_without_sex_means_health_age_null_and_stored_factors(self) -> None:
        # 모델 JSON에 means_by_sex가 없거나 다른 버전 → 건강 나이 null, 요인은 저장값(years null)
        async with new_client() as client:
            await self.login(client, "rp-no-means@example.com")
            created = await client.post(SURVEY_URL, json=onboarding_body())
            latest = await client.get(LATEST_URL)
            detail = await client.get(f"/api/v1/risk-predictions/{created.json()['predictions'][0]['id']}")

        assert all(p["health_age"] is None for p in latest.json()["predictions"])
        assert detail.json()["health_age"] is None
        assert all(factor["years"] is None for factor in detail.json()["factors"])

    async def test_old_version_row_explained_with_archived_model(self) -> None:
        # explain 버전으로 저장 → 배포 모델이 fixed로 바뀐 뒤 조회. 보관 파일(explain)로 설명하면 건강 나이가 그대로 보임
        with patch(LOAD_MODEL_TARGET, new=explain_model):
            async with new_client() as client:
                await self.login(client, "rp-archived@example.com")
                created = await client.post(SURVEY_URL, json=onboarding_body())
        prediction_id = created.json()["predictions"][0]["id"]

        with (
            patch(LOAD_MODEL_TARGET, new=fixed_model),
            patch(LOAD_ARCHIVED_MODEL_TARGET, new=lambda _version, disease: explain_model(disease)),
            patch(LOAD_ARCHIVED_SEX_MEANS_TARGET, new=lambda _version, disease: explain_sex_means(disease)),
        ):
            async with new_client() as client:
                await self.login(client, "rp-archived@example.com")
                detail = await client.get(f"/api/v1/risk-predictions/{prediction_id}")

        assert detail.json()["model_version"] == "diabetes_risk:explain"
        assert detail.json()["health_age"] is not None
        assert detail.json()["factors"] == [{"feature": "bmi", "direction": "UP", "years": 4}]

    async def test_old_version_row_without_archive_health_age_null(self) -> None:
        # 보관 파일이 없는 예전 버전 → 건강 나이 null, 요인은 저장값(years null). 점수는 그대로
        with patch(LOAD_MODEL_TARGET, new=explain_model):
            async with new_client() as client:
                await self.login(client, "rp-no-archive@example.com")
                created = await client.post(SURVEY_URL, json=onboarding_body())
        prediction_id = created.json()["predictions"][0]["id"]

        async with new_client() as client:  # 클래스 기본 fixed_model, 보관 폴더엔 explain 버전 없음
            await self.login(client, "rp-no-archive@example.com")
            detail = await client.get(f"/api/v1/risk-predictions/{prediction_id}")

        assert detail.json()["score"] == created.json()["predictions"][0]["score"]
        assert detail.json()["health_age"] is None
        assert all(factor["years"] is None for factor in detail.json()["factors"])

    async def test_criteria_row_health_age_is_null(self) -> None:
        email = "rp-health-age-criteria@example.com"
        with patch(LOAD_MODEL_TARGET, new=explain_model), patch(LOAD_SEX_MEANS_TARGET, new=explain_sex_means):
            async with new_client() as client:
                await self.login(client, email)
                user = await User.get(email=email)
                await CheckupRecord.create(user=user, checked_on=date.today(), systolic_bp=135, diastolic_bp=85)
                await client.post(SURVEY_URL, json=onboarding_body())
                response = await client.get(LATEST_URL)

        criteria = [p for p in response.json()["predictions"] if p["method"] == "CHECKUP_CRITERIA"]
        assert criteria and all(p["health_age"] is None for p in criteria)


@patch(LOAD_MODEL_TARGET, new=fixed_model)
class TestCheckupCriteriaWithoutModel(TestCase):
    """12/1: 진단 "예"·나이 범위 밖도 넣은 검진 수치는 기준표로 판정, 임신 중만 제외 (api.md 5-1·5-2)."""

    async def login(self, client: AsyncClient, email: str, **signup: Any) -> None:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, **signup))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    async def survey_with_checkup(self, email: str, signup: dict[str, Any], **answers: Any) -> dict[str, Any]:
        async with new_client() as client:
            await self.login(client, email, **signup)
            user = await User.get(email=email)
            await CheckupRecord.create(
                user=user,
                checked_on=date.today(),
                systolic_bp=190,
                diastolic_bp=115,
                fasting_glucose=90,
                hba1c=5.3,
                waist_cm=95,
            )
            created = await client.post(SURVEY_URL, json=onboarding_body(**answers))
            assert created.status_code == status.HTTP_201_CREATED
            response = await client.get(LATEST_URL)
        return dict(response.json())

    async def test_managed_user_sees_checkup_criteria(self) -> None:
        # 고혈압·당뇨 둘 다 진단 + 190/115 → 예측은 없어도 기준표 판정은 나옴 (전엔 아무 말 없었음)
        body = await self.survey_with_checkup(
            "crit-managed@example.com", {}, is_hypertension_diagnosed=True, is_diabetes_diagnosed=True
        )

        assert [(p["disease"], p["method"], p["level"]) for p in body["predictions"]] == [
            ("DIABETES", "CHECKUP_CRITERIA", "LOW"),
            ("HYPERTENSION", "CHECKUP_CRITERIA", "HIGH"),
        ]
        assert body["managed_diseases"] == ["DIABETES", "HYPERTENSION"]
        assert body["skipped_reason"] is None
        assert body["checkup_bands"]["blood_pressure"] == {
            "band": "SEVERE",
            "systolic_bp": "SEVERE",
            "diastolic_bp": "HIGH",
        }

    async def test_age_out_of_range_sees_checkup_criteria_and_metabolic(self) -> None:
        body = await self.survey_with_checkup("crit-young@example.com", {"birthday": f"{date.today().year - 25}-01-01"})

        assert body["skipped_reason"] == "AGE_OUT_OF_RANGE"
        assert [(p["disease"], p["method"]) for p in body["predictions"]] == [
            ("DIABETES", "CHECKUP_CRITERIA"),
            ("HYPERTENSION", "CHECKUP_CRITERIA"),
        ]
        assert body["metabolic_syndrome"] is not None

    async def test_pregnant_has_no_criteria_and_no_metabolic(self) -> None:
        # 임신 중엔 혈당·혈압 판단 기준이 따로 있고 허리둘레·지질도 달라져서 둘 다 안 함 (12/1 팀 결정)
        body = await self.survey_with_checkup("crit-pregnant@example.com", {"gender": "FEMALE"}, is_pregnant=True)

        assert body["predictions"] == []
        assert body["skipped_reason"] == "PREGNANT"
        assert body["metabolic_syndrome"] is None
        assert body["checkup_bands"] is None

    async def test_criteria_without_model_hidden_when_newer_checkup_exists(self) -> None:
        email = "crit-stale@example.com"
        await self.survey_with_checkup(email, {}, is_hypertension_diagnosed=True, is_diabetes_diagnosed=True)
        user = await User.get(email=email)
        # 다시 예측 없이 더 최근 검진이 생긴 상태 → 지난 검진으로 한 판정은 숨김 (MODEL 행이 없어 검진 id로 거름)
        await CheckupRecord.create(user=user, checked_on=date.today() + timedelta(days=1), systolic_bp=118)
        async with new_client() as client:
            login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
            body = (await client.get(LATEST_URL)).json()

        assert body["predictions"] == []
        assert body["managed_diseases"] == ["DIABETES", "HYPERTENSION"]
