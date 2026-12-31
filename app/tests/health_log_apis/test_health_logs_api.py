"""6장 건강 기록 API (api.md 6-1~6-5)."""

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.health_logs import HealthLog
from app.models.health_profiles import HealthProfile
from app.services.health_log_rules import KST
from app.services.survey.questions import SURVEY_VERSION
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.prediction.fixed_models import LOAD_MODEL_TARGET, fixed_model
from app.tests.survey.test_validation import make_answers

URL = "/api/v1/health-logs"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def kst_now() -> datetime:
    return datetime.now(KST)


def at(days_ago: int, hour: int = 8) -> str:
    """KST n일 전 hh:00 (ISO, +09:00)."""
    day = kst_now().date() - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, hour, tzinfo=KST).isoformat()


def this_monday() -> date:
    today = kst_now().date()
    return today - timedelta(days=today.weekday())


class TestHealthLogsAPI(TestCase):
    async def login(self, client: AsyncClient, email: str) -> None:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    async def post(self, client: AsyncClient, **body: Any) -> Any:
        return await client.post(URL, json=body)

    # ---------- 6-1 ----------

    async def test_create_blood_pressure(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-bp@example.com")
            response = await self.post(
                client,
                log_type="BLOOD_PRESSURE",
                value=132,
                value2=84,
                measured_at=at(1, 7),
                memo="아침 약 먹기 전",
                unit="cmHg",  # 클라이언트 unit은 무시
            )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert (body["value"], body["value2"], body["unit"], body["memo"]) == (132, 84, "mmHg", "아침 약 먹기 전")
        assert body["measured_at"].endswith("+09:00")
        assert body["crisis_notice"] is None  # 위기 표현 없음

    async def test_exercise_saves_intensity(self) -> None:
        """6-0-1: 운동은 강도를 같이 저장. 그날까지 체중이 없으면 칼로리는 null, 운동이 아닌 기록은 둘 다 null."""
        async with new_client() as client:
            await self.login(client, "hl-intensity@example.com")
            exercise = await self.post(
                client, log_type="EXERCISE", value=30, intensity="MODERATE", measured_at=at(0, 0)
            )
            no_intensity = await self.post(client, log_type="EXERCISE", value=20, measured_at=at(0, 0))
            steps = await self.post(client, log_type="STEPS", value=6000, measured_at=at(0, 0))

        assert exercise.status_code == status.HTTP_201_CREATED
        assert (exercise.json()["intensity"], exercise.json()["estimated_kcal"]) == ("MODERATE", None)
        assert (no_intensity.json()["intensity"], no_intensity.json()["estimated_kcal"]) == (None, None)
        assert (steps.json()["intensity"], steps.json()["estimated_kcal"]) == (None, None)
        saved = await HealthLog.get(id=exercise.json()["id"])
        assert saved.intensity == "MODERATE"

    async def test_exercise_kcal_uses_weight_of_that_day(self) -> None:
        """6-0-1: 그날 체중 기록 70kg + 보통 30분 = 122.5 → 123."""
        async with new_client() as client:
            await self.login(client, "hl-kcal@example.com")
            await self.post(client, log_type="WEIGHT", value=70, measured_at=at(1, 7))
            exercise = await self.post(
                client, log_type="EXERCISE", value=30, intensity="MODERATE", measured_at=at(1, 19)
            )

        assert exercise.json()["estimated_kcal"] == 123

    @patch(LOAD_MODEL_TARGET, new=fixed_model)
    async def test_exercise_kcal_weight_boundaries(self) -> None:
        """6-0-1: 운동한 날(KST) 끝까지의 값만. 체중 기록이 설문보다 먼저, 같은 날 늦은 시각 체중도 씀, 둘 다 없으면 null."""
        async with new_client() as client:
            await self.login(client, "hl-kcal-days@example.com")
            survey = await client.post(
                "/api/v1/health-profiles",
                json={"kind": "ONBOARDING", "survey_version": SURVEY_VERSION, **make_answers(weight_kg=60)},
            )
            assert survey.status_code == status.HTTP_201_CREATED
            # 설문은 4일 전 아침에 한 것으로 (created_at은 자동 입력이라 직접 옮김)
            await HealthProfile.filter(id=survey.json()["health_profile"]["id"]).update(
                created_at=datetime.fromisoformat(at(4, 8))
            )
            await self.post(client, log_type="WEIGHT", value=80, measured_at=at(3, 21))

            def moderate_hour(days_ago: int, hour: int) -> dict[str, Any]:
                return {"log_type": "EXERCISE", "value": 60, "intensity": "MODERATE", "measured_at": at(days_ago, hour)}

            before_any = await client.post(URL, json=moderate_hour(5, 19))  # 그날까지 체중도 설문도 없음
            survey_day = await client.post(URL, json=moderate_hour(4, 7))  # 같은 날 늦은 시각 설문 60kg
            weight_day = await client.post(URL, json=moderate_hour(3, 7))  # 같은 날 21시 체중 80kg이 설문보다 먼저
            later = await client.post(URL, json=moderate_hour(1, 7))  # 가장 최근 체중 80kg

        assert before_any.json()["estimated_kcal"] is None
        assert survey_day.json()["estimated_kcal"] == 210  # 3.5 × 60 × 60 ÷ 60
        assert weight_day.json()["estimated_kcal"] == 280
        assert later.json()["estimated_kcal"] == 280

    async def test_intensity_only_for_exercise(self) -> None:
        """6-0-1: 운동이 아닌 기록에 강도 값이 오면 422, null은 통과. 모르는 값은 FastAPI 기본 422."""
        async with new_client() as client:
            await self.login(client, "hl-intensity-422@example.com")
            steps = await self.post(client, log_type="STEPS", value=6000, intensity="LIGHT")
            weekly = await self.post(client, log_type="WALK_DAYS", value=3, intensity="LIGHT")  # 기존 문구가 먼저
            unknown = await self.post(client, log_type="EXERCISE", value=30, intensity="FAST")
            null_ok = await self.post(client, log_type="WEIGHT", value=70, intensity=None)

        assert steps.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert steps.json() == {"detail": "운동 기록에만 강도를 넣을 수 있어요."}
        assert weekly.json() == {"detail": "주간 기록은 주간 기록 API로 저장해 주세요."}
        assert unknown.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert null_ok.status_code == status.HTTP_201_CREATED
        assert await HealthLog.all().count() == 1

    async def test_crisis_memo_is_saved_with_109_notice(self) -> None:
        # REQ-NFR-015: 메모는 그대로 저장하고 응답에 109 안내만 붙임 (6-2 조회에는 안 붙임)
        async with new_client() as client:
            await self.login(client, "hl-crisis@example.com")
            created = await self.post(client, log_type="CONDITION", value=2, memo="요즘 너무 지쳐서 죽고 싶 어요")
            listed = await client.get(
                URL, params={"log_type": "CONDITION", "from": str(kst_now().date()), "to": str(kst_now().date())}
            )
            log_id = created.json()["id"]
            calm = await client.patch(f"{URL}/{log_id}", json={"memo": "오늘은 좀 나아요"})
            again = await client.patch(f"{URL}/{log_id}", json={"memo": "자해하고 싶은 마음이 들어요"})

        assert created.status_code == status.HTTP_201_CREATED
        assert created.json()["memo"] == "요즘 너무 지쳐서 죽고 싶 어요"  # 막거나 지우지 않음
        assert created.json()["crisis_notice"]["phone"] == "109"
        assert "crisis_notice" not in listed.json()["items"][0]
        assert calm.json()["crisis_notice"] is None
        assert again.json()["crisis_notice"]["phone"] == "109"

    async def test_measured_at_defaults_to_now_and_decimal_kept(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-weight@example.com")
            response = await self.post(client, log_type="WEIGHT", value=70.4)

        assert response.json()["value"] == 70.4
        assert response.json()["unit"] == "kg"

    async def test_rule_violations_are_422(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-400@example.com")
            weekly = await self.post(client, log_type="WALK_DAYS", value=3)
            future = await self.post(
                client, log_type="WEIGHT", value=70, measured_at=(kst_now() + timedelta(hours=1)).isoformat()
            )
            pressure = await self.post(client, log_type="BLOOD_PRESSURE", value=80, value2=90)
            decimals = await self.post(client, log_type="WEIGHT", value=70.25)

        assert {weekly.status_code, future.status_code, pressure.status_code, decimals.status_code} == {
            status.HTTP_422_UNPROCESSABLE_CONTENT
        }
        assert weekly.json() == {"detail": "주간 기록은 주간 기록 API로 저장해 주세요."}
        assert future.json() == {"detail": "아직 오지 않은 시각으로는 기록할 수 없어요."}
        assert pressure.json() == {"detail": "수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요."}
        assert decimals.json() == {"detail": "체중은 소수 첫째 자리까지 입력해 주세요."}
        assert not await HealthLog.all().exists()

    async def test_steps_same_day_overwrites_with_200(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-steps@example.com")
            first = await self.post(client, log_type="STEPS", value=4000, measured_at=at(1, 9))
            second = await self.post(client, log_type="STEPS", value=8500, measured_at=at(1, 21))
            other_day = await self.post(client, log_type="STEPS", value=3000, measured_at=at(2, 21))

        assert first.status_code == status.HTTP_201_CREATED
        assert second.status_code == status.HTTP_200_OK
        assert second.json()["id"] == first.json()["id"]
        assert second.json()["value"] == 8500
        assert other_day.status_code == status.HTTP_201_CREATED
        assert await HealthLog.filter(log_type="STEPS").count() == 2

    async def test_same_day_overwrite_keeps_memo_when_not_sent(self) -> None:
        """#281: 같은 날 덮어쓸 때 memo를 안 보내면 기존 메모 유지, 보내면(null 포함) 그 값으로 바뀜."""
        async with new_client() as client:
            await self.login(client, "hl-keep-memo@example.com")
            await self.post(client, log_type="STEPS", value=8000, measured_at=at(1, 9), memo="공원 한 바퀴")
            kept = await self.post(client, log_type="STEPS", value=9000, measured_at=at(1, 21))
            changed = await self.post(client, log_type="STEPS", value=9500, measured_at=at(1, 22), memo="저녁 산책")
            cleared = await self.post(client, log_type="STEPS", value=9600, measured_at=at(1, 23), memo=None)

        assert kept.status_code == status.HTTP_200_OK
        assert (kept.json()["value"], kept.json()["memo"]) == (9000, "공원 한 바퀴")
        assert changed.json()["memo"] == "저녁 산책"
        assert cleared.json()["memo"] is None  # 명시한 null은 지움 (화면에서 메모 칸을 비운 경우)
        assert await HealthLog.filter(log_type="STEPS").count() == 1

    async def test_blood_pressure_many_times_a_day(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-bp-many@example.com")
            for hour in (7, 12, 21):
                response = await self.post(
                    client, log_type="BLOOD_PRESSURE", value=130, value2=80, measured_at=at(1, hour)
                )
                assert response.status_code == status.HTTP_201_CREATED

        assert await HealthLog.filter(log_type="BLOOD_PRESSURE").count() == 3

    # ---------- 6-2 ----------

    async def test_list_by_types_and_kst_dates_ascending(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-list@example.com")
            await self.post(client, log_type="WEIGHT", value=71, measured_at=at(2, 8))
            await self.post(client, log_type="BLOOD_PRESSURE", value=130, value2=80, measured_at=at(3, 8))
            await self.post(client, log_type="BLOOD_GLUCOSE", value=100, measured_at=at(2, 8))
            await self.post(client, log_type="WEIGHT", value=72, measured_at=at(10, 8))  # 기간 밖
            today = kst_now().date()
            response = await client.get(
                URL,
                params={"log_type": "BLOOD_PRESSURE,WEIGHT", "from": str(today - timedelta(days=5)), "to": str(today)},
            )

        items = response.json()["items"]
        assert [(item["log_type"], item["value"]) for item in items] == [("BLOOD_PRESSURE", 130), ("WEIGHT", 71)]

    async def test_list_shows_intensity_and_kcal(self) -> None:
        """6-2: 행마다 intensity, estimated_kcal. 강도 없는 예전 기록은 null. 그날까지 체중을 나중에 넣으면 다시 계산됨."""
        async with new_client() as client:
            await self.login(client, "hl-list-kcal@example.com")
            await self.post(client, log_type="WEIGHT", value=80, measured_at=at(3, 8))
            await self.post(client, log_type="EXERCISE", value=60, intensity="MODERATE", measured_at=at(2, 19))
            await self.post(client, log_type="EXERCISE", value=30, measured_at=at(1, 19))  # 강도 없음
            params = {"log_type": "EXERCISE,WEIGHT", "from": str(at(2, 0))[:10], "to": str(kst_now().date())}
            before = await client.get(URL, params=params)
            await self.post(
                client, log_type="WEIGHT", value=70, measured_at=at(2, 7)
            )  # 운동한 날 아침 체중을 나중에 넣음
            after = await client.get(URL, params=params)

        exercises = [item for item in before.json()["items"] if item["log_type"] == "EXERCISE"]
        assert [(item["intensity"], item["estimated_kcal"]) for item in exercises] == [("MODERATE", 280), (None, None)]
        recalculated = [item for item in after.json()["items"] if item["log_type"] == "EXERCISE"]
        assert recalculated[0]["estimated_kcal"] == 245  # 3.5 × 70 × 60 ÷ 60
        weights = [item for item in after.json()["items"] if item["log_type"] == "WEIGHT"]
        assert [(item["intensity"], item["estimated_kcal"]) for item in weights] == [(None, None)]

    async def test_list_validation(self) -> None:
        today = kst_now().date()
        async with new_client() as client:
            await self.login(client, "hl-list-400@example.com")
            unknown = await client.get(URL, params={"log_type": "SLEEPING", "from": str(today), "to": str(today)})
            reversed_ = await client.get(
                URL, params={"log_type": "WEIGHT", "from": str(today), "to": str(today - timedelta(days=1))}
            )
            too_long = await client.get(
                URL, params={"log_type": "WEIGHT", "from": str(today - timedelta(days=366)), "to": str(today)}
            )
            missing = await client.get(URL, params={"log_type": "WEIGHT"})

        assert {unknown.status_code, reversed_.status_code, too_long.status_code} == {
            status.HTTP_422_UNPROCESSABLE_CONTENT
        }
        assert unknown.json() == {"detail": "알 수 없는 기록 종류예요."}
        assert reversed_.json() == {"detail": "시작 날짜가 끝 날짜보다 늦어요."}
        assert too_long.json() == {"detail": "한 번에 366일까지 조회할 수 있어요."}
        assert missing.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_list_empty_type_list_is_422(self) -> None:
        # 쉼표만 보내면 종류가 하나도 없음 → 모르는 종류와 같은 422
        today = str(kst_now().date())
        async with new_client() as client:
            await self.login(client, "hl-list-empty@example.com")
            response = await client.get(URL, params={"log_type": " , ", "from": today, "to": today})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json() == {"detail": "알 수 없는 기록 종류예요."}

    async def test_list_too_many_is_422(self) -> None:
        # 한도(1000건)를 넘으면 422. 한도를 2로 줄여 3건으로 확인
        today = kst_now().date()
        params = {"log_type": "WEIGHT", "from": str(today - timedelta(days=3)), "to": str(today)}
        async with new_client() as client:
            await self.login(client, "hl-list-many@example.com")
            for days_ago in (1, 2, 3):
                await self.post(client, log_type="WEIGHT", value=70, measured_at=at(days_ago))
            with patch("app.services.health_logs.MAX_ITEMS", 2):
                response = await client.get(URL, params=params)

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json() == {"detail": "기록이 너무 많아요. 기간을 줄여 주세요."}

    # ---------- 6-3 ----------

    async def test_update_value_null_is_422(self) -> None:
        # 값을 null로 보내면 422 (기록을 지우려면 같은 6-3의 DELETE). 원래 값은 그대로
        async with new_client() as client:
            await self.login(client, "hl-update-null@example.com")
            created = await self.post(client, log_type="BLOOD_PRESSURE", value=130, value2=85, measured_at=at(1, 7))
            log_id = created.json()["id"]
            response = await client.patch(f"{URL}/{log_id}", json={"value": None})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json() == {"detail": "수축기 혈압을 입력해 주세요."}
        assert (await HealthLog.get(id=log_id)).value == 130

    async def test_update_and_delete(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-update@example.com")
            created = await self.post(client, log_type="BLOOD_PRESSURE", value=140, value2=90, measured_at=at(1, 7))
            log_id = created.json()["id"]
            updated = await client.patch(f"{URL}/{log_id}", json={"value": 135, "memo": None})
            bad = await client.patch(f"{URL}/{log_id}", json={"value2": 140})
            type_change = await client.patch(f"{URL}/{log_id}", json={"log_type": "WEIGHT"})
            deleted = await client.delete(f"{URL}/{log_id}")

        assert updated.status_code == status.HTTP_200_OK
        assert (updated.json()["value"], updated.json()["value2"], updated.json()["memo"]) == (135, 90, None)
        assert bad.status_code == type_change.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert bad.json() == {"detail": "수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요."}
        assert type_change.json() == {"detail": "기록 종류는 바꿀 수 없어요. 지우고 새로 저장해 주세요."}
        assert deleted.status_code == status.HTTP_204_NO_CONTENT
        assert not await HealthLog.filter(id=log_id).exists()

    async def test_update_intensity(self) -> None:
        """6-3: 강도 바꾸기, null이면 지움, 시간만 고치면 강도 유지하고 칼로리 다시 계산, 날짜를 옮기면 그날 체중."""
        async with new_client() as client:
            await self.login(client, "hl-update-kcal@example.com")
            await self.post(client, log_type="WEIGHT", value=60, measured_at=at(3, 7))
            await self.post(client, log_type="WEIGHT", value=80, measured_at=at(1, 7))
            created = await self.post(client, log_type="EXERCISE", value=60, intensity="LIGHT", measured_at=at(3, 19))
            log_id = created.json()["id"]
            url = f"{URL}/{log_id}"
            vigorous = await client.patch(url, json={"intensity": "VIGOROUS"})
            minutes_only = await client.patch(url, json={"value": 30})
            moved = await client.patch(url, json={"measured_at": at(1, 19)})
            memo_only = await client.patch(url, json={"memo": "저녁 산책"})
            cleared = await client.patch(url, json={"intensity": None})
            steps = await self.post(client, log_type="STEPS", value=5000, measured_at=at(1, 9))
            overwrite = await self.post(client, log_type="STEPS", value=6000, measured_at=at(1, 10), intensity="LIGHT")
            steps_intensity = await client.patch(f"{URL}/{steps.json()['id']}", json={"intensity": "LIGHT"})
            steps_null = await client.patch(f"{URL}/{steps.json()['id']}", json={"intensity": None})

        assert created.json()["estimated_kcal"] == 150  # 2.5 × 60 × 60 ÷ 60
        assert (vigorous.json()["intensity"], vigorous.json()["estimated_kcal"]) == ("VIGOROUS", 360)
        assert (minutes_only.json()["intensity"], minutes_only.json()["estimated_kcal"]) == ("VIGOROUS", 180)
        assert moved.json()["estimated_kcal"] == 240  # 6.0 × 80 × 30 ÷ 60
        assert (memo_only.json()["intensity"], memo_only.json()["estimated_kcal"]) == ("VIGOROUS", 240)
        assert (cleared.json()["intensity"], cleared.json()["estimated_kcal"]) == (None, None)
        assert steps_intensity.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert steps_intensity.json() == {"detail": "운동 기록에만 강도를 넣을 수 있어요."}
        assert overwrite.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT  # 같은 날 덮어쓰기도 막음
        assert steps_null.status_code == status.HTTP_200_OK
        assert (await HealthLog.get(id=steps.json()["id"])).intensity is None

    async def test_update_measured_at_null_is_422(self) -> None:
        # 수정에서 measured_at null은 "지금"으로 바꾸지 않고 422 (조용히 오늘로 옮겨지는 것 방지, #105 리뷰)
        async with new_client() as client:
            await self.login(client, "hl-null-time@example.com")
            created = await self.post(client, log_type="WEIGHT", value=70, measured_at=at(2, 8))
            response = await client.patch(f"{URL}/{created.json()['id']}", json={"measured_at": None})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json() == {"detail": "측정 시각을 입력해 주세요."}
        row = await HealthLog.get(id=created.json()["id"])
        assert row.measured_at.astimezone(KST).isoformat() == at(2, 8)

    async def test_steps_cannot_move_onto_another_day_with_steps(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-move@example.com")
            await self.post(client, log_type="STEPS", value=5000, measured_at=at(1, 9))
            yesterday = await self.post(client, log_type="STEPS", value=3000, measured_at=at(2, 9))
            response = await client.patch(f"{URL}/{yesterday.json()['id']}", json={"measured_at": at(1, 20)})

        assert response.status_code == status.HTTP_409_CONFLICT  # 저장된 다른 날 기록과 비교해야 앎
        assert response.json() == {"detail": "그 날짜에는 이미 기록이 있어요. 그 기록을 고쳐 주세요."}

    async def test_weekly_row_cannot_be_patched(self) -> None:
        async with new_client() as client:
            await self.login(client, "hl-weekly-patch@example.com")
            await client.put(f"{URL}/weekly/{this_monday()}", json={"walk_days": 3})
            row = await HealthLog.get(log_type="WALK_DAYS")
            response = await client.patch(f"{URL}/{row.id}", json={"value": 4})

        assert response.status_code == status.HTTP_409_CONFLICT  # 저장된 행이 주간 기록이라서
        assert response.json() == {"detail": "주간 기록은 주간 기록 API로 고쳐 주세요."}

    async def test_others_log_is_404(self) -> None:
        async with new_client() as owner:
            await self.login(owner, "hl-owner@example.com")
            created = await self.post(owner, log_type="WEIGHT", value=70)
        async with new_client() as other:
            await self.login(other, "hl-other@example.com")
            patch_ = await other.patch(f"{URL}/{created.json()['id']}", json={"value": 71})
            delete = await other.delete(f"{URL}/{created.json()['id']}")

        assert patch_.status_code == delete.status_code == status.HTTP_404_NOT_FOUND
        assert patch_.json() == {"detail": "기록을 찾을 수 없어요."}

    # ---------- 6-4·6-5 ----------

    async def test_weekly_put_only_sent_fields_and_get(self) -> None:
        monday = this_monday()
        async with new_client() as client:
            await self.login(client, "hl-weekly@example.com")
            first = await client.put(
                f"{URL}/weekly/{monday}",
                json={"walk_days": 3, "sitting_hours": 9, "sleep_weekday_hours": 6.5, "sleep_weekend_hours": 8},
            )
            second = await client.put(
                f"{URL}/weekly/{monday}", json={"walk_days": 4, "stress": 1, "sitting_hours": None}
            )
            fetched = await client.get(f"{URL}/weekly/{monday}")

        assert first.status_code == status.HTTP_200_OK
        assert (
            second.json()
            == fetched.json()
            == {
                "week_start": str(monday),
                "walk_days": 4,  # 덮어씀
                "strength_days": None,
                "sitting_hours": None,  # null → 삭제
                "sleep_weekday_hours": 6.5,  # 안 보냄 → 그대로
                "sleep_weekend_hours": 8,
                "breakfast": None,
                "stress": 1,
            }
        )
        assert await HealthLog.filter(log_type="WALK_DAYS").count() == 1  # 한 주 1행

    async def test_weekly_rules(self) -> None:
        monday = this_monday()
        async with new_client() as client:
            await self.login(client, "hl-weekly-400@example.com")
            one_side = await client.put(f"{URL}/weekly/{monday}", json={"sleep_weekday_hours": 7})
            mixed = await client.put(
                f"{URL}/weekly/{monday}", json={"sleep_weekday_hours": 7, "sleep_weekend_hours": None}
            )
            not_monday = await client.put(f"{URL}/weekly/{monday + timedelta(days=1)}", json={"walk_days": 3})
            too_old = await client.put(f"{URL}/weekly/{monday - timedelta(days=14)}", json={"walk_days": 3})
            last_week = await client.put(f"{URL}/weekly/{monday - timedelta(days=7)}", json={"walk_days": 2})
            out_of_range = await client.put(f"{URL}/weekly/{monday}", json={"walk_days": 8})
            old_get = await client.get(f"{URL}/weekly/{monday - timedelta(days=14)}")

        assert {one_side.status_code, not_monday.status_code, too_old.status_code} == {
            status.HTTP_422_UNPROCESSABLE_CONTENT
        }
        assert one_side.json() == mixed.json() == {"detail": "수면 시간은 주중과 주말을 함께 입력해 주세요."}
        assert not_monday.json() == {"detail": "주간 기록은 그 주 월요일 날짜로 보내 주세요."}
        assert too_old.json() == {"detail": "주간 기록은 이번 주와 지난주만 저장할 수 있어요."}
        assert last_week.status_code == status.HTTP_200_OK
        assert out_of_range.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert old_get.status_code == status.HTTP_200_OK  # 조회는 지난 주도 됨, 없으면 null
        assert old_get.json()["walk_days"] is None

    async def test_weekly_sleep_both_null_deletes(self) -> None:
        monday = this_monday()
        async with new_client() as client:
            await self.login(client, "hl-sleep-del@example.com")
            await client.put(f"{URL}/weekly/{monday}", json={"sleep_weekday_hours": 6, "sleep_weekend_hours": 9})
            response = await client.put(
                f"{URL}/weekly/{monday}", json={"sleep_weekday_hours": None, "sleep_weekend_hours": None}
            )

        assert (response.json()["sleep_weekday_hours"], response.json()["sleep_weekend_hours"]) == (None, None)
        assert not await HealthLog.filter(log_type="SLEEP").exists()
