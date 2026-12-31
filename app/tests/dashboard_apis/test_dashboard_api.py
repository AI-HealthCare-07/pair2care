"""7장 대시보드 API (api.md 7-1~7-3)."""

from datetime import date, datetime, time, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.health_profiles import HealthProfile
from app.models.pairs import PairStatus
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.survey.questions import SURVEY_VERSION
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.model_tests.test_meal_models import make_food, make_meal, make_user
from app.tests.pair_apis.test_pair_end_api import make_pair
from app.tests.prediction.fixed_models import LOAD_MODEL_TARGET, fixed_model
from app.tests.survey.test_validation import make_answers

URL = "/api/v1/dashboard"
CHALLENGE_URL = "/api/v1/challenges"
SURVEY_URL = "/api/v1/health-profiles"
LOGS_URL = "/api/v1/health-logs"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def onboarding_body(**overrides: Any) -> dict[str, Any]:
    return {"kind": "ONBOARDING", "survey_version": SURVEY_VERSION, **make_answers(**overrides)}


def today_kst() -> date:
    return datetime.now(KST).date()


def this_monday() -> date:
    return today_kst() - timedelta(days=today_kst().weekday())


def at(day: date, hour: int) -> str:
    return datetime(day.year, day.month, day.day, hour, tzinfo=KST).isoformat()


@patch(LOAD_MODEL_TARGET, new=fixed_model)  # 모델 파일과 상관없이 당뇨 34 / 고혈압 21
class TestDashboardAPI(TestCase):
    async def login(self, client: AsyncClient, email: str) -> None:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    # ---------- 7-1 ----------

    async def test_risk_trend_this_week(self) -> None:
        async with new_client() as client:
            await self.login(client, "db-trend@example.com")
            survey = await client.post(SURVEY_URL, json=onboarding_body())
            response = await client.get(f"{URL}/risk-trend")
            latest = await client.get("/api/v1/risk-predictions/latest")

        assert response.status_code == status.HTTP_200_OK
        diabetes, hypertension = response.json()["series"]
        # 건강 나이는 5-2와 같은 계산 (12/1, 추이에서 "가입 때 → 지금"을 보이게)
        health_age = latest.json()["predictions"][0]["health_age"]
        assert diabetes["disease"] == "DIABETES" and diabetes["managed"] is False
        assert diabetes["points"] == [
            {
                "week_start": this_monday().isoformat(),
                "score": 34,
                "level": "CAUTION",
                "prediction_id": survey.json()["predictions"][0]["id"],
                "criteria_level": None,
                "survey_kind": "ONBOARDING",
                "health_age": health_age,
            }
        ]
        assert hypertension["points"][0]["score"] == 21

    async def test_risk_trend_edit_point_has_survey_kind_edit(self) -> None:
        async with new_client() as client:
            await self.login(client, "db-trend-edit@example.com")
            await client.post(SURVEY_URL, json=onboarding_body())
            edited = await client.post(SURVEY_URL, json={**onboarding_body(height_cm=180.0), "kind": "EDIT"})
            response = await client.get(f"{URL}/risk-trend")

        # 같은 주에 고치면 그 주의 점은 마지막(EDIT) 예측 → 화면이 "수정"으로 표시 (3-4)
        point = response.json()["series"][0]["points"][0]
        assert point["prediction_id"] == edited.json()["predictions"][0]["id"]
        assert point["survey_kind"] == "EDIT"

    async def test_risk_trend_managed_and_empty(self) -> None:
        async with new_client() as client:
            await self.login(client, "db-trend-managed@example.com")
            empty = await client.get(f"{URL}/risk-trend")
            await client.post(SURVEY_URL, json=onboarding_body(is_hypertension_diagnosed=True))
            managed = await client.get(f"{URL}/risk-trend")
            too_many = await client.get(f"{URL}/risk-trend", params={"weeks": 53})

        # 설문 전에도 200 + 두 질환 빈 추이 (화면은 "아직 기록이 없어요")
        assert [s["points"] for s in empty.json()["series"]] == [[], []]
        assert managed.json()["series"][1] == {"disease": "HYPERTENSION", "managed": True, "points": []}
        assert too_many.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # ---------- 7-2 ----------

    async def test_logs_day_bucket_averages_blood_pressure(self) -> None:
        yesterday = today_kst() - timedelta(days=1)
        async with new_client() as client:
            await self.login(client, "db-logs@example.com")
            for value, value2, hour in ((130, 82, 7), (133, 84, 21)):
                await client.post(
                    LOGS_URL,
                    json={
                        "log_type": "BLOOD_PRESSURE",
                        "value": value,
                        "value2": value2,
                        "measured_at": at(yesterday, hour),
                    },
                )
            response = await client.get(
                f"{URL}/logs",
                params={"log_type": "BLOOD_PRESSURE", "from": str(yesterday), "to": str(today_kst()), "bucket": "day"},
            )

        assert response.json() == {
            "log_type": "BLOOD_PRESSURE",
            "unit": "mmHg",
            "bucket": "day",
            "points": [{"date": yesterday.isoformat(), "value": 131.5, "value2": 83.0, "count": 2}],
        }

    async def test_logs_validation(self) -> None:
        today = str(today_kst())
        async with new_client() as client:
            await self.login(client, "db-logs-400@example.com")
            weekly = await client.get(f"{URL}/logs", params={"log_type": "SLEEP", "from": today, "to": today})
            unknown = await client.get(f"{URL}/logs", params={"log_type": "PULSE", "from": today, "to": today})
            bad_bucket = await client.get(
                f"{URL}/logs", params={"log_type": "WEIGHT", "from": today, "to": today, "bucket": "month"}
            )

        assert weekly.status_code == unknown.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert weekly.json() == {"detail": "주간 기록은 주간 기록 API로 조회해 주세요."}
        assert unknown.json() == {"detail": "알 수 없는 기록 종류예요."}
        assert bad_bucket.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_logs_date_range_rules(self) -> None:
        # 7-2 기간 규칙 : 시작 > 끝, 366일 넘음은 422. 딱 366일은 됨 (6-2와 같은 한도)
        today = today_kst()
        async with new_client() as client:
            await self.login(client, "db-logs-range@example.com")
            reversed_ = await client.get(
                f"{URL}/logs", params={"log_type": "WEIGHT", "from": str(today), "to": str(today - timedelta(days=1))}
            )
            too_long = await client.get(
                f"{URL}/logs", params={"log_type": "WEIGHT", "from": str(today - timedelta(days=366)), "to": str(today)}
            )
            longest = await client.get(
                f"{URL}/logs", params={"log_type": "WEIGHT", "from": str(today - timedelta(days=365)), "to": str(today)}
            )

        assert reversed_.status_code == too_long.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert reversed_.json() == {"detail": "시작 날짜가 끝 날짜보다 늦어요."}
        assert too_long.json() == {"detail": "한 번에 366일까지 조회할 수 있어요."}
        assert longest.status_code == status.HTTP_200_OK

    async def test_logs_too_many_raw_points_is_422(self) -> None:
        # raw는 점 한도를 넘으면 422 (day·week로 묶으라는 안내). 한도를 2로 줄여 3개로 확인
        today = today_kst()
        params = {"log_type": "WEIGHT", "from": str(today - timedelta(days=3)), "to": str(today)}
        async with new_client() as client:
            await self.login(client, "db-logs-many@example.com")
            for days_ago in (1, 2, 3):
                day = today - timedelta(days=days_ago)
                await client.post(LOGS_URL, json={"log_type": "WEIGHT", "value": 70, "measured_at": at(day, 8)})
            with patch("app.services.dashboard.MAX_RAW_POINTS", 2):
                raw = await client.get(f"{URL}/logs", params={**params, "bucket": "raw"})
                day_bucket = await client.get(f"{URL}/logs", params={**params, "bucket": "day"})

        assert raw.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert raw.json() == {"detail": "기록이 너무 많아요. 기간을 줄이거나 day나 week로 묶어 주세요."}
        assert day_bucket.status_code == status.HTTP_200_OK  # 묶을 때는 다른 한도

    # ---------- 7-3 ----------

    async def test_summary_this_week(self) -> None:
        monday = this_monday()
        yesterday = today_kst() - timedelta(days=1)
        async with new_client() as client:
            await self.login(client, "db-summary@example.com")
            await client.post(SURVEY_URL, json=onboarding_body())
            if yesterday >= monday:  # 월요일에 돌리면 어제는 지난주
                await client.post(LOGS_URL, json={"log_type": "STEPS", "value": 6000, "measured_at": at(yesterday, 21)})
            await client.post(LOGS_URL, json={"log_type": "WEIGHT", "value": 70.4})
            await client.put(f"{LOGS_URL}/weekly/{monday}", json={"walk_days": 3})
            response = await client.get(f"{URL}/summary")

        body = response.json()
        assert body["week_start"] == monday.isoformat()
        assert body["priority_disease"] == "DIABETES"  # 34 CAUTION > 21 LOW
        assert [(r["disease"], r["score"], r["level"]) for r in body["latest_risk"]] == [
            ("DIABETES", 34, "CAUTION"),
            ("HYPERTENSION", 21, "LOW"),
        ]
        assert body["logs"]["WEIGHT"]["avg_value"] == 70.4
        assert "WALK_DAYS" not in body["logs"]  # 주간 기록은 weekly_record_done으로만
        assert body["weekly_record_done"] is True
        assert body["weekly_survey_done"] is True  # 이번 주 가입 설문도 "이번 주 설문 완료"
        assert body["challenge"] is None and body["meal"] is None

    async def test_summary_logs_vs_last_week_same_as_chatbot(self) -> None:
        # M07 "지난주보다" (12/15 지연): 챗봇 기록 Tool과 같은 함수. 다 끝난 주는 그 전 주 7일 전체와 비교
        last_monday = this_monday() - timedelta(days=7)
        async with new_client() as client:
            await self.login(client, "db-summary-vs@example.com")
            for day, value in ((last_monday - timedelta(days=7), 71.0), (last_monday + timedelta(days=2), 70.4)):
                await client.post(LOGS_URL, json={"log_type": "WEIGHT", "value": value, "measured_at": at(day, 8)})
            await client.post(  # 그 전 주엔 걸음 기록이 없음 → 비교 안 함
                LOGS_URL,
                json={"log_type": "STEPS", "value": 6000, "measured_at": at(last_monday + timedelta(days=1), 21)},
            )
            response = await client.get(f"{URL}/summary", params={"week_start": str(last_monday)})

        logs = response.json()["logs"]
        assert logs["WEIGHT"]["vs_last_week"] == {"average": {"direction": "DOWN", "difference": 0.6}}
        assert logs["STEPS"]["vs_last_week"] is None

    async def test_summary_exercise_kcal(self) -> None:
        """7-3: 운동 estimated_kcal = 기록마다 반올림한 값(6-2 목록)의 합, kcal_log_count = 그 기록 수 (6-0-1)."""
        last_monday = this_monday() - timedelta(days=7)
        tuesday, thursday = last_monday + timedelta(days=1), last_monday + timedelta(days=3)
        async with new_client() as client:
            await self.login(client, "db-summary-kcal@example.com")
            await client.post(LOGS_URL, json={"log_type": "WEIGHT", "value": 70, "measured_at": at(tuesday, 7)})
            for day, minutes, intensity in ((tuesday, 30, "MODERATE"), (thursday, 30, "LIGHT"), (thursday, 20, None)):
                body = {"log_type": "EXERCISE", "value": minutes, "measured_at": at(day, 19), "intensity": intensity}
                await client.post(LOGS_URL, json=body)
            summary = await client.get(f"{URL}/summary", params={"week_start": str(last_monday)})
            listed = await client.get(
                LOGS_URL, params={"log_type": "EXERCISE", "from": str(last_monday), "to": str(thursday)}
            )
            empty_week = await client.get(f"{URL}/summary", params={"week_start": str(last_monday - timedelta(days=7))})

        exercise = summary.json()["logs"]["EXERCISE"]
        assert (exercise["count"], exercise["total_value"]) == (3, 80)
        assert (exercise["estimated_kcal"], exercise["kcal_log_count"]) == (211, 2)  # 123 + 88 (87.5 올림)
        assert exercise["estimated_kcal"] == sum(item["estimated_kcal"] or 0 for item in listed.json()["items"])
        assert "EXERCISE" not in empty_week.json()["logs"]

    async def test_summary_exercise_without_kcal(self) -> None:
        """강도를 골라도 그날까지 체중이 없으면 빠짐 → 낼 수 있는 기록이 없으면 null, 0."""
        last_monday = this_monday() - timedelta(days=7)
        async with new_client() as client:
            await self.login(client, "db-summary-nokcal@example.com")
            body = {"log_type": "EXERCISE", "value": 30, "intensity": "MODERATE", "measured_at": at(last_monday, 19)}
            await client.post(LOGS_URL, json=body)
            summary = await client.get(f"{URL}/summary", params={"week_start": str(last_monday)})

        exercise = summary.json()["logs"]["EXERCISE"]
        assert (exercise["count"], exercise["estimated_kcal"], exercise["kcal_log_count"]) == (1, None, 0)

    async def test_summary_weekly_survey_done_by_week(self) -> None:
        # S-11 진입 카드 (12/1): 그 주(월~일)에 ONBOARDING·WEEKLY를 했는지. EDIT는 안 셈 (12-3 재설문 기준과 같게)
        monday = this_monday()
        email = "db-summary-survey@example.com"
        async with new_client() as client:
            await self.login(client, email)
            before = await client.get(f"{URL}/summary")
            await client.post(SURVEY_URL, json=onboarding_body())
            user = await User.get(email=email)
            # 가입 설문을 지난주로 옮기고 이번 주엔 EDIT만 → 이번 주 미완료, 지난주 완료
            await HealthProfile.filter(user_id=user.id).update(
                created_at=datetime.combine(monday - timedelta(days=3), datetime.min.time(), tzinfo=KST)
            )
            await client.post(SURVEY_URL, json={**onboarding_body(), "kind": "EDIT"})
            edit_only = await client.get(f"{URL}/summary")
            last_week = await client.get(f"{URL}/summary", params={"week_start": str(monday - timedelta(days=7))})
            await client.post(SURVEY_URL, json={**onboarding_body(), "kind": "WEEKLY"})
            weekly = await client.get(f"{URL}/summary")

        assert before.json()["weekly_survey_done"] is False
        assert edit_only.json()["weekly_survey_done"] is False
        assert last_week.json()["weekly_survey_done"] is True
        assert weekly.json()["weekly_survey_done"] is True

    async def test_summary_meal_average_of_logged_days(self) -> None:
        # 7-3 meal (REQ-DASH-004, 12/2): 이번 주 음식을 고른 식단만, 기록한 날 하루 합계의 평균
        monday = this_monday()
        email = "db-summary-meal@example.com"
        async with new_client() as client:
            await self.login(client, email)
            user = await User.get(email=email)
            empty = await client.get(f"{URL}/summary")
            food = await make_food()  # 1인분 126kcal·나트륨 844.2mg
            at = lambda day, hour: datetime.combine(monday + timedelta(days=day), time(hour), tzinfo=KST)  # noqa: E731
            await make_meal(
                user, food, eaten_at=at(0, 8), nutrients={"kcal": 126.0, "sodium_mg": 844.2, "sugar_g": 3.2}
            )
            await make_meal(
                user, food, eaten_at=at(0, 19), nutrients={"kcal": 189.0, "sodium_mg": 1266.3, "sugar_g": 4.8}
            )
            await make_meal(
                user, food, eaten_at=at(1, 12), nutrients={"kcal": 63.0, "sodium_mg": 422.1, "sugar_g": 1.6}
            )
            await make_meal(user, None, eaten_at=at(1, 18))  # 음식을 안 고른 식단(분류 중·실패)은 안 셈
            await make_meal(user, food, eaten_at=at(-1, 12), nutrients={"kcal": 999.0, "sodium_mg": 999.0})  # 지난주
            summary = await client.get(f"{URL}/summary")

        assert empty.json()["meal"] is None
        # 월 315kcal·2110.5mg·8.0g, 화 63kcal·422.1mg·1.6g → 2일 평균 189.0kcal·1266.3mg·4.8g
        assert summary.json()["meal"] == {
            "days_logged": 2,
            "kcal_avg": 189.0,
            "sodium_avg_mg": 1266.3,
            "sugar_avg_g": 4.8,
        }

    async def test_summary_challenge_counts_my_active_challenges(self) -> None:
        today = today_kst()
        async with new_client() as client:
            await self.login(client, "db-summary-challenge@example.com")
            walk = await client.post(CHALLENGE_URL, json={"title": "10분 걷기", "times_per_week": 3, "mode": "SOLO"})
            water = await client.post(CHALLENGE_URL, json={"title": "물 6잔", "times_per_week": 2, "mode": "SOLO"})
            await client.post(f"{CHALLENGE_URL}/{walk.json()['id']}/checks", json={"checked_on": str(today)})
            response = await client.get(f"{URL}/summary")
            last_week = await client.get(
                f"{URL}/summary", params={"week_start": str(this_monday() - timedelta(days=7))}
            )

        assert water.status_code == status.HTTP_201_CREATED
        # 이번 주 걷기 1번 / 목표 3 + 2 → 1 ÷ 5 (api.md 7-3, 8-11과 같은 계산)
        assert response.json()["challenge"] == {"achieved_checks": 1, "target_checks": 5, "achievement_rate": 0.2}
        assert last_week.json()["challenge"]["achieved_checks"] == 0

    async def test_summary_challenge_skips_challenges_ended_before_that_week(self) -> None:
        # api.md 7-3 · 8-9 (#354) : 종료일이 그 주 월요일보다 앞이면 빼고, 그 주 안에 끝났으면 그 주까지는 넣음
        monday = this_monday()
        async with new_client() as client:
            await self.login(client, "db-summary-ended@example.com")
            user = await User.get(email="db-summary-ended@example.com")
            walk = await client.post(CHALLENGE_URL, json={"title": "10분 걷기", "times_per_week": 3, "mode": "SOLO"})
            water = await client.post(CHALLENGE_URL, json={"title": "물 6잔", "times_per_week": 2, "mode": "SOLO"})
            walk_id, water_id = walk.json()["id"], water.json()["id"]
            await Challenge.filter(id=walk_id).update(ends_on=monday - timedelta(days=1))  # 지난주 일요일에 끝남
            await Challenge.filter(id=water_id).update(ends_on=monday)  # 이번 주 월요일에 끝남
            await ChallengeCheck.create(challenge_id=water_id, user_id=user.id, checked_on=monday)
            response = await client.get(f"{URL}/summary")
            last_week = await client.get(f"{URL}/summary", params={"week_start": str(monday - timedelta(days=7))})

        # 이번 주 : 걷기는 빠지고 물만 1 ÷ 2. 지난주 : 둘 다 그 주에 진행 중이라 목표 3 + 2
        assert response.json()["challenge"] == {"achieved_checks": 1, "target_checks": 2, "achievement_rate": 0.5}
        assert last_week.json()["challenge"]["target_checks"] == 5

    async def test_summary_challenge_skips_pair_challenge_waiting_for_decision(self) -> None:
        # api.md 7-3 (12/16 확정) : 짝꿍이 나가 "종료 / 혼자 계속"을 고르는 중(decision_required)인 1:1은 고르기 전까지
        # 어느 주를 봐도 뺌. 새 체크가 막혀서 넣으면 달성률이 떨어져 보임. 짝꿍이 그대로인 1:1은 그대로 셈
        monday = this_monday()
        async with new_client() as client:
            await self.login(client, "db-summary-deciding@example.com")
            me = await User.get(email="db-summary-deciding@example.com")
            left = await make_user("db-summary-deciding-left@example.com")
            stay = await make_user("db-summary-deciding-stay@example.com")
            now = datetime.now(KST)
            for partner, partner_status, target, code in (
                (left, ParticipantStatus.LEFT, 3, "DECIDE01"),
                (stay, ParticipantStatus.JOINED, 2, "DECIDE02"),
            ):
                pair = await make_pair(me, code, PairStatus.ACCEPTED, partner)
                challenge = await Challenge.create(
                    created_by=me,
                    pair=pair,
                    title="걷기",
                    times_per_week=target,
                    starts_on=monday,
                    status=ChallengeStatus.ACTIVE,
                )
                await ChallengeParticipant.create(
                    challenge=challenge, user=me, status=ParticipantStatus.JOINED, joined_at=now
                )
                await ChallengeParticipant.create(
                    challenge=challenge, user=partner, status=partner_status, joined_at=now
                )
                await ChallengeCheck.create(challenge_id=challenge.id, user_id=me.id, checked_on=monday)
            response = await client.get(f"{URL}/summary")
            last_week = await client.get(f"{URL}/summary", params={"week_start": str(monday - timedelta(days=7))})

        # 고르는 중인 걷기(목표 3)는 빠지고 짝꿍이 그대로인 쪽(목표 2)만 : 1 ÷ 2
        assert response.json()["challenge"] == {"achieved_checks": 1, "target_checks": 2, "achievement_rate": 0.5}
        assert last_week.json()["challenge"]["target_checks"] == 2

    async def test_summary_before_survey_and_managed(self) -> None:
        async with new_client() as client:
            await self.login(client, "db-summary-empty@example.com")
            empty = await client.get(f"{URL}/summary")
            await client.post(SURVEY_URL, json=onboarding_body(is_diabetes_diagnosed=True))
            managed = await client.get(f"{URL}/summary")
            not_monday = await client.get(
                f"{URL}/summary", params={"week_start": str(this_monday() + timedelta(days=1))}
            )

        assert empty.status_code == status.HTTP_200_OK
        assert (empty.json()["priority_disease"], empty.json()["latest_risk"], empty.json()["logs"]) == (None, [], {})
        assert empty.json()["weekly_record_done"] is False
        # 관리 중이면 그 질환 먼저 (진단받은 당뇨는 예측 행이 없어도)
        assert managed.json()["priority_disease"] == "DIABETES"
        assert managed.json()["managed_diseases"] == ["DIABETES"]
        assert [r["disease"] for r in managed.json()["latest_risk"]] == ["HYPERTENSION"]
        assert not_monday.json() == {"detail": "week_start는 그 주 월요일 날짜로 보내 주세요."}
