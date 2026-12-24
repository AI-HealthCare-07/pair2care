import asyncio
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from tortoise.contrib.test import TruncationTestCase
from tortoise.transactions import in_transaction

from ai_worker.core import config, default_logger
from ai_worker.main import ensure_group, process_message
from ai_worker.tasks.daily_action_facts import gather_daily_action_facts, week_start
from ai_worker.tasks.guardrails import HOLD_GUARDRAIL, GuardrailCheck
from ai_worker.tasks.llm_recommendation import (
    MODEL,
    NO_EVIDENCE,
    PROMPT_VERSION,
    ClaudeCallError,
    RecommendationResult,
    load_guides,
    retrieve_guides,
)
from ai_worker.tasks.recommendation_runner import _gather_facts, run_recommendation
from app.main import app
from app.models.foods import Food
from app.models.health_logs import HealthLog, HealthLogType
from app.models.llm_usage_logs import LlmUsageLog
from app.models.meals import Meal
from app.models.recommendation_feedbacks import RecommendationFeedback
from app.models.recommendations import GenerationStatus, Recommendation, RecommendationType
from app.models.users import Gender, User
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from shared.tasks import GROUP_NAME, KST, RESULT_CHANNEL, STREAM_KEY, TaskMessage

DAILY = "/api/v1/recommendations/daily"
EMAIL = "recommendation@example.com"


async def read_task(redis: Redis) -> tuple[str, dict[str, str]]:
    streams = await redis.xreadgroup(GROUP_NAME, "recommendation-test", {STREAM_KEY: ">"}, count=1, block=2000)
    assert streams
    return streams[0][1][0]


class TestRecommendations(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        signup = await self.client.post("/api/v1/auth/signup", json=make_signup_data(EMAIL))
        assert signup.status_code == 201
        login = await self.client.post("/api/v1/auth/login", json={"email": EMAIL, "password": DEFAULT_PASSWORD})
        self.client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        self.redis = await self.enterAsyncContext(
            Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, decode_responses=True)
        )
        await ensure_group(self.redis)

    async def test_daily_deduplicates_and_completes_through_redis(self) -> None:
        client = self.client
        redis = self.redis
        empty = await client.get(DAILY)
        assert (empty.status_code, empty.json()) == (200, None)  # 저장본 없음은 404가 아니라 200 null
        assert (await client.get(DAILY, params={"target_on": "invalid"})).status_code == 422
        responses = await asyncio.gather(client.post(DAILY), client.post(DAILY))
        created, existing = sorted(responses, key=lambda response: -response.status_code)
        assert (created.status_code, existing.status_code) == (202, 200)
        assert existing.json()["id"] == created.json()["recommendation_id"]
        message_id, fields = await read_task(redis)
        task = TaskMessage.model_validate_json(fields["payload"])
        assert task.task_id == created.json()["task_id"]
        async with redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await process_message(redis, message_id, fields)
            async with asyncio.timeout(2):
                async for event in results.listen():
                    if event["type"] == "message":
                        assert json.loads(event["data"])["status"] == "COMPLETED"
                        break
        saved = (await client.get(DAILY)).json()
        assert saved["status"] == "COMPLETED"
        assert saved["content"] == NO_EVIDENCE
        assert saved["sources"] == []
        assert not await LlmUsageLog.filter(recommendation_id=task.target_id).exists()

    async def test_daily_prevention_from_weekly_record(self) -> None:
        user = await User.get(email=EMAIL)
        current = week_start(datetime.now(KST).date())
        await HealthLog.create(
            user_id=user.id, log_type=HealthLogType.WALK_DAYS, value=0, measured_at=current, memo="private memo"
        )
        selector = AsyncMock(return_value=("prevention_walk", {"input_tokens": 7, "output_tokens": 2}))
        self.enterContext(patch("ai_worker.tasks.llm_recommendation.AnthropicSelector.choose", selector))
        response = await self.client.post(DAILY)
        assert response.status_code == 202
        message_id, fields = await read_task(self.redis)
        await process_message(self.redis, message_id, fields)
        saved = (await self.client.get(DAILY)).json()
        assert saved["status"] == "COMPLETED"
        assert saved["content"] != NO_EVIDENCE
        assert saved["sources"][0]["url"].endswith("cntnts_sn=5293")
        selector.assert_awaited_once()
        assert selector.await_args is not None
        prompt, _ = selector.await_args.args
        assert "private memo" not in prompt
        assert "has_zero_walk_days" not in prompt
        assert json.loads(prompt)["meal_facts"] == {}
        assert await LlmUsageLog.filter(recommendation_id=saved["id"], is_success=True).count() == 1
        assert (await self.client.post(DAILY)).status_code == 200
        assert selector.await_count == 1

    async def test_usage_is_kept_when_recommendation_is_erased_during_call(self) -> None:
        """모델을 부르는 사이 계정 삭제로 추천이 지워져도 이미 쓴 사용량은 번호 없이 남음 (#572 코드래빗)."""
        user = await User.get(email=EMAIL)
        current = week_start(datetime.now(KST).date())
        await HealthLog.create(user_id=user.id, log_type=HealthLogType.WALK_DAYS, value=0, measured_at=current)

        async def erased_meanwhile(*_args):
            await Recommendation.filter(user_id=user.id).delete()
            await User.filter(id=user.id).update(is_active=False)
            return "prevention_walk", {"input_tokens": 7, "output_tokens": 2}

        self.enterContext(patch("ai_worker.tasks.llm_recommendation.AnthropicSelector.choose", erased_meanwhile))
        assert (await self.client.post(DAILY)).status_code == 202
        message_id, fields = await read_task(self.redis)
        await process_message(self.redis, message_id, fields)
        assert not await Recommendation.filter(user_id=user.id).exists()
        usage = await LlmUsageLog.get()
        assert (usage.user_id, usage.recommendation_id, usage.input_tokens, usage.is_success) == (None, None, 7, True)

    async def test_weekly_record_scope_and_fallback(self) -> None:
        user = await User.get(email=EMAIL)
        other_email = "other-recommendation@example.com"
        signup = await self.client.post("/api/v1/auth/signup", json=make_signup_data(other_email))
        assert signup.status_code == 201
        other = await User.get(email=other_email)
        today = datetime.now(KST).date()
        current = week_start(today)
        for owner, when in (
            (other.id, current),
            (user.id, current - timedelta(days=14)),
            (user.id, current + timedelta(days=7)),
        ):
            await HealthLog.create(user_id=owner, log_type=HealthLogType.WALK_DAYS, value=0, measured_at=when)
        assert await gather_daily_action_facts(user.id, today) == {}
        await HealthLog.create(
            user_id=user.id, log_type=HealthLogType.WALK_DAYS, value=0, measured_at=current - timedelta(days=7)
        )
        assert await gather_daily_action_facts(user.id, today) == {"has_zero_walk_days": True}
        await HealthLog.create(user_id=user.id, log_type=HealthLogType.WALK_DAYS, value=3, measured_at=current)
        # 이번 주 3일 → 지난주 0일로 돌아가지 않음, 이번 주 일수는 서버 전용 facts로 (정할 것 31)
        assert await gather_daily_action_facts(user.id, today) == {
            "walk_days_this_week": Decimal("3"),
            "has_walk_days": True,
        }

    async def test_daily_prevention_keeps_existing_walking_habit(self) -> None:
        user = await User.get(email=EMAIL)
        current = week_start(datetime.now(KST).date())
        await HealthLog.create(user_id=user.id, log_type=HealthLogType.WALK_DAYS, value=3, measured_at=current)
        selector = AsyncMock(return_value=("prevention_keep_walking", {"input_tokens": 7}))
        self.enterContext(patch("ai_worker.tasks.llm_recommendation.AnthropicSelector.choose", selector))
        response = await self.client.post(DAILY)
        assert response.status_code == 202
        message_id, fields = await read_task(self.redis)
        await process_message(self.redis, message_id, fields)
        saved = (await self.client.get(DAILY)).json()
        assert saved["status"] == "COMPLETED"
        assert saved["content"] != NO_EVIDENCE
        assert saved["sources"][0]["url"].endswith("cntnts_sn=5293")
        selector.assert_awaited_once()

    async def test_disliked_yesterday_is_skipped_today(self) -> None:
        # 어제 별로예요를 누른 안내는 오늘 후보에서 빠지고 다음 순위가 나옴
        user = await User.get(email=EMAIL)
        today = datetime.now(KST).date()
        for log_type in (HealthLogType.WALK_DAYS, HealthLogType.STRENGTH_DAYS):
            await HealthLog.create(user_id=user.id, log_type=log_type, value=0, measured_at=week_start(today))
        guides = {guide.id: guide for guide in load_guides()}
        yesterday = await Recommendation.create(
            user_id=user.id,
            rec_type=RecommendationType.DAILY_ACTION,
            target_on=today - timedelta(days=1),
            status=GenerationStatus.COMPLETED,
            content=f"{guides['prevention_walk'].action} [1]",
            sources=[{"number": 1, "title": "운동", "url": "https://example.com"}],
        )
        await RecommendationFeedback.create(recommendation_id=yesterday.id, user_id=user.id, is_helpful=False)
        selector = AsyncMock(return_value=("prevention_strength_plan", {"input_tokens": 7}))
        self.enterContext(patch("ai_worker.tasks.llm_recommendation.AnthropicSelector.choose", selector))
        assert (await self.client.post(DAILY)).status_code == 202
        message_id, fields = await read_task(self.redis)
        await process_message(self.redis, message_id, fields)
        assert selector.await_args.args[1] == ["prevention_strength_plan"]
        saved = (await self.client.get(DAILY)).json()
        assert saved["content"] == f"{guides['prevention_strength_plan'].action} [1]"

    async def test_guardrail_hold_completes_and_logs_usage(self) -> None:
        # G-OUT-3 금지어 보류: 실패가 아니라 근거 없음 문구로 COMPLETED, Claude를 불렀으니 사용량은 성공으로 기록
        held = RecommendationResult(
            NO_EVIDENCE,
            [],
            MODEL,
            PROMPT_VERSION,
            input_tokens=10,
            output_tokens=2,
            called_model=True,
            guardrails=(GuardrailCheck("G-OUT-3", "output", "blocked", ("prevention_walk", "치료")),),
            hold_reason=HOLD_GUARDRAIL,
        )
        self.enterContext(
            patch("ai_worker.tasks.recommendation_runner.generate_recommendation", AsyncMock(return_value=held))
        )
        response = await self.client.post(DAILY)
        assert response.status_code == 202
        message_id, fields = await read_task(self.redis)
        with self.assertLogs(default_logger, level="INFO") as logs:
            await process_message(self.redis, message_id, fields)
        saved = (await self.client.get(DAILY)).json()
        assert saved["status"] == "COMPLETED"
        assert saved["content"] == NO_EVIDENCE
        assert await LlmUsageLog.filter(recommendation_id=saved["id"], is_success=True).count() == 1
        assert any(
            "hold=guardrail_blocked" in line and "G-OUT-3:blocked:prevention_walk,치료" in line for line in logs.output
        )

    async def test_queue_error_does_not_count_as_model_failure(self) -> None:
        client = self.client
        self.enterContext(patch.object(Redis, "xadd", AsyncMock(side_effect=RedisConnectionError())))
        assert (await client.post(DAILY)).status_code == 503
        saved = (await client.get(DAILY)).json()
        assert saved["status"] == "FAILED"
        assert saved["retry_count"] == 0

    async def test_worker_retry_limit_and_stale_task(self) -> None:
        client = self.client
        redis = self.redis
        failing_model = AsyncMock(side_effect=ClaudeCallError("mock"))
        self.enterContext(patch("ai_worker.tasks.recommendation_runner.generate_recommendation", failing_model))
        self.enterContext(patch("ai_worker.main.MAX_ATTEMPTS", 1))
        previous = None
        for attempt in range(1, 4):
            response = await client.post(DAILY)
            assert response.status_code == 202
            message_id, fields = await read_task(redis)
            if previous is not None:
                await process_message(redis, *previous)
                assert (await client.get(DAILY)).json()["status"] == "PENDING"
                assert failing_model.await_count == attempt - 1
            await process_message(redis, message_id, fields)
            saved = (await client.get(DAILY)).json()
            assert saved["status"] == "FAILED"
            assert saved["retry_count"] == attempt
            assert saved["id"] == response.json()["recommendation_id"]
            previous = message_id, fields
        limited = await client.post(DAILY)
        assert limited.status_code == 429
        assert limited.json()["detail"] == "추천을 다시 요청할 수 있는 횟수를 모두 사용했어요."
        assert await LlmUsageLog.filter(recommendation_id=saved["id"], is_success=False).count() == 3

    async def test_meal_ownership_selection_and_usage(self) -> None:
        client = self.client
        redis = self.redis
        user = await User.get(email=EMAIL)
        other = await User.create(
            email="recommendation-other@example.com",
            hashed_password="not-a-real-hash",
            nickname="다른사용자",
            gender=Gender.FEMALE,
            birthday=date(1990, 1, 1),
        )
        food = await Food.create(name="육개장_간편조리세트_닭개장", mfds_code="FAKE-DAK", model_label="닭개장")
        non_broth_food = await Food.create(name="게장_간장", mfds_code="FAKE-GEJANG", model_label="간장게장")
        eaten_at = datetime(2026, 11, 20, 9, 0, tzinfo=KST)
        meal = await Meal.create(
            user=user,
            image_url="https://example.com/fake/meal.jpg",
            eaten_at=eaten_at,
            portion=Decimal("1.5"),
            nutrients={"sodium_mg": 900},
        )
        other_meal = await Meal.create(
            user=other,
            food=food,
            image_url="https://example.com/fake/other.jpg",
            eaten_at=eaten_at,
            portion=Decimal("1.5"),
        )
        assert (await client.get(f"/api/v1/meals/{other_meal.id}/recommendation")).status_code == 404
        no_rec = await client.get(f"/api/v1/meals/{meal.id}/recommendation")
        assert (no_rec.status_code, no_rec.json()) == (200, None)  # 내 식단에 추천만 없으면 200 null
        unselected = await client.post(f"/api/v1/meals/{meal.id}/recommendation")
        assert unselected.status_code == 409
        assert unselected.json()["detail"] == "음식을 골라 저장한 뒤 추천을 받아 주세요."
        await Meal.filter(id=meal.id).update(food_id=food.id)
        assert (await client.post(f"/api/v1/meals/{other_meal.id}/recommendation")).status_code == 404

        started = asyncio.Event()
        finish = asyncio.Event()

        async def choose(*args):
            started.set()
            await finish.wait()
            return "htn_less_salt", {"input_tokens": 7, "output_tokens": 2}

        selector = AsyncMock(side_effect=choose)
        self.enterContext(patch("ai_worker.tasks.llm_recommendation.AnthropicSelector.choose", selector))
        response = await client.post(f"/api/v1/meals/{meal.id}/recommendation")
        assert response.status_code == 202
        message_id, fields = await read_task(redis)
        task = TaskMessage.model_validate_json(fields["payload"])
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(run_recommendation(task))
            try:
                async with asyncio.timeout(5):
                    await started.wait()
                    await run_recommendation(task)
                    async with in_transaction(Recommendation._meta.default_connection) as conn:
                        rec = await Recommendation.filter(id=task.target_id).using_db(conn).select_for_update().get()
                        assert rec.status == "PROCESSING"
            finally:
                finish.set()
        await process_message(redis, message_id, fields)
        selector.assert_awaited_once()
        assert selector.await_args is not None
        prompt, _ = selector.await_args.args
        assert json.loads(prompt)["meal_facts"] == {"sodium_mg": 900, "portion": 1.5}
        assert "육개장_간편조리세트_닭개장" not in prompt
        assert "닭개장" not in prompt
        assert "is_broth_dish" not in prompt
        result = (await client.get(f"/api/v1/meals/{meal.id}/recommendation")).json()
        assert result["status"] == "COMPLETED"
        assert result["target_on"] == "2026-11-20"
        assert result["sources"][0]["number"] == 1
        usage = await LlmUsageLog.get(recommendation_id=result["id"])
        assert (usage.meal_id, usage.input_tokens, usage.output_tokens, usage.is_success) == (meal.id, 7, 2, True)

        non_broth_meal = await Meal.create(
            user=user,
            food=non_broth_food,
            image_url="https://example.com/fake/non-broth.jpg",
            eaten_at=datetime(2026, 11, 20, 12, 0, tzinfo=KST),
            portion=Decimal("1.0"),
            nutrients={"sodium_mg": 665},
        )
        selector.side_effect = None
        selector.return_value = ("meal_less_salty_seasoning", {"input_tokens": 7})
        assert (await client.post(f"/api/v1/meals/{non_broth_meal.id}/recommendation")).status_code == 202
        await process_message(redis, *await read_task(redis))
        non_broth = (await client.get(f"/api/v1/meals/{non_broth_meal.id}/recommendation")).json()
        assert non_broth["status"] == "COMPLETED"
        assert "연하게" in non_broth["content"]
        assert selector.await_args is not None
        prompt, ids = selector.await_args.args
        assert ids == ["meal_less_salty_seasoning"]
        assert "게장_간장" not in prompt
        assert "간장게장" not in prompt
        assert "is_non_broth_dish" not in prompt
        assert json.loads(prompt)["meal_facts"] == {"sodium_mg": 665, "portion": 1.0}

    async def test_meal_facts_use_only_the_chosen_food(self) -> None:
        """밥과 반찬을 더한 나트륨을 국 하나의 값으로 보지 않음 (12/24 지연 님)."""
        user = await User.get(email=EMAIL)
        food = await Food.create(name="콩나물국", mfds_code="FAKE-KONG", model_label="콩나물국")
        kimchi = {"food_id": 41, "name": "배추김치", "nutrients": {"sodium_mg": 275.5, "sugar_g": 1.2, "carbs_g": 3.2}}
        total = {"sodium_mg": 875.5, "sugar_g": 1.4, "carbs_g": None}
        for extra_foods, expected in (
            ([kimchi], {"sodium_mg": 600.0, "sugar_g": 0.2, "carbs_g": None}),
            (None, total),  # 예전 기록
        ):
            meal = await Meal.create(
                user=user,
                food=food,
                image_url="meals/1/fake.jpg",
                eaten_at=datetime(2026, 11, 20, 9, 0, tzinfo=KST),
                nutrients=total,
                extra_foods=extra_foods,
            )
            rec = Recommendation(user_id=user.id, rec_type=RecommendationType.MEAL_ALTERNATIVE, meal_id=meal.id)
            facts = await _gather_facts(rec)
            assert {key: facts[key] for key in expected} == expected
            guide_ids = {guide.id for guide in retrieve_guides("MEAL_ALTERNATIVE", facts, load_guides())}
            assert ("htn_less_salt" in guide_ids) is (extra_foods is None)
