"""식단 분류 워커 연결 (MEAL_CLASSIFY, api.md 10-2). MySQL + Redis 필요.

분류기와 사진 읽기는 가짜로 바꿔 끼움 (torch, 사진 저장소 없이 CI에서 돎)
"""

import asyncio
import json
from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from redis.asyncio import Redis
from tortoise.contrib.test import TruncationTestCase

from ai_worker.core import config
from ai_worker.core import default_logger as worker_logger
from ai_worker.main import ensure_group, process_message
from ai_worker.tasks import meal_runner
from ai_worker.tasks.meal_candidates import MODEL_VERSION, Candidate, MealImageError
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.models.users import Gender, User
from shared.tasks import DEAD_LETTER_KEY, GROUP_NAME, KST, RESULT_CHANNEL, STREAM_KEY, TaskMessage, TaskType

IMAGE_KEY = "meals/1/fake.jpg"
IMAGE_BYTES = b"fake-image"
CONSUMER = "meal-worker-test"


class FakeClassifier:
    def __init__(self, candidates: list[Candidate]) -> None:
        self.candidates = candidates
        self.seen: list[bytes] = []

    def classify(self, image_bytes: bytes) -> list[Candidate]:
        self.seen.append(image_bytes)
        return self.candidates


class TestMealClassifyWorker(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.redis = await self.enterAsyncContext(
            Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, decode_responses=True)
        )
        await ensure_group(self.redis)
        self.user = await User.create(
            email="meal-worker@example.com",
            hashed_password="not-a-real-hash",
            nickname="식단워커",
            gender=Gender.FEMALE,
            birthday=date(1990, 1, 1),
        )
        # 분류기는 확률 높은 순 5개를 줌 (top_candidates). 라벨마다 foods 행이 있어야 저장됨
        self.foods = [
            await Food.create(name=label, mfds_code=f"FAKE-{index}", model_label=label)
            for index, label in enumerate(["육개장", "짬뽕", "칼국수", "김치찌개", "비빔밥"])
        ]
        self.scores = [0.6, 0.2, 0.1, 0.06, 0.04]
        self.classifier = FakeClassifier(
            [Candidate(food.model_label, score) for food, score in zip(self.foods, self.scores, strict=True)]
        )
        self.read_image = Mock(return_value=IMAGE_BYTES)
        self.enterContext(patch.object(meal_runner, "read_image", self.read_image))
        self.enterContext(patch.object(meal_runner, "get_classifier", Mock(return_value=self.classifier)))

    async def make_meal(self, **values: Any) -> Meal:
        fields: dict[str, Any] = {
            "user": self.user,
            "image_url": IMAGE_KEY,
            "eaten_at": datetime(2026, 12, 9, 12, 0, tzinfo=KST),
        }
        fields.update(values)
        return await Meal.create(**fields)

    async def send(self, meal: Meal) -> tuple[str, dict[str, str]]:
        """10-1이 하듯 작업을 넣고, 워커처럼 하나 읽어 옴"""
        task = TaskMessage(task_type=TaskType.MEAL_CLASSIFY, user_id=meal.user_id, target_id=meal.id)
        await self.redis.xadd(STREAM_KEY, {"payload": task.model_dump_json()})
        streams = await self.redis.xreadgroup(GROUP_NAME, CONSUMER, {STREAM_KEY: ">"}, count=1, block=2000)
        assert streams
        message_id, fields = streams[0][1][0]
        return message_id, fields

    async def test_pending_meal_is_classified_and_completed(self) -> None:
        meal = await self.make_meal()
        await process_message(self.redis, *await self.send(meal))

        saved = await Meal.get(id=meal.id)
        assert saved.status == MealStatus.COMPLETED
        self.read_image.assert_called_once_with(IMAGE_KEY)
        assert self.classifier.seen == [IMAGE_BYTES]

    async def test_completed_meal_saves_top5_food_ids_and_model_version(self) -> None:
        meal = await self.make_meal()
        await process_message(self.redis, *await self.send(meal))

        saved = await Meal.get(id=meal.id)
        assert saved.candidates == [
            {"food_id": food.id, "score": score} for food, score in zip(self.foods, self.scores, strict=True)
        ]
        assert saved.model_version == MODEL_VERSION
        assert saved.food_id is None  # 고르는 건 사용자 몫 (10-5)

    async def test_completed_result_is_published_before_ack(self) -> None:
        # 발행 전에 워커가 죽으면 다시 처리해야 알림을 잃지 않음 → 발행이 ACK보다 먼저 (api.md 10-2)
        steps: list[str] = []
        real_publish, real_xack = self.redis.publish, self.redis.xack

        async def publish(channel: str, data: str) -> int:
            steps.append("publish")
            return await real_publish(channel, data)

        async def xack(*args: Any) -> int:
            steps.append("ack")
            return await real_xack(*args)

        self.enterContext(patch.object(self.redis, "publish", publish))
        self.enterContext(patch.object(self.redis, "xack", xack))
        meal = await self.make_meal()
        message_id, fields = await self.send(meal)

        async with self.redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await process_message(self.redis, message_id, fields)
            async with asyncio.timeout(2):
                async for event in results.listen():
                    if event["type"] == "message":
                        result = json.loads(event["data"])
                        break

        assert (result["status"], result["target_id"], result["user_id"]) == ("COMPLETED", meal.id, self.user.id)
        assert steps == ["publish", "ack"]
        assert (await self.redis.xpending(STREAM_KEY, GROUP_NAME))["pending"] == 0

    async def test_meal_is_processing_while_classifying(self) -> None:
        # 분류(몇 초)하는 동안 10-4 조회가 PROCESSING을 보여 줘야 함. 분류는 다른 스레드라 이벤트 루프로 DB를 읽음
        meal = await self.make_meal()
        loop = asyncio.get_running_loop()
        statuses: list[MealStatus] = []
        candidates = self.classifier.candidates

        async def current_status() -> MealStatus:
            return (await Meal.get(id=meal.id)).status

        def classify(image_bytes: bytes) -> list[Candidate]:
            statuses.append(asyncio.run_coroutine_threadsafe(current_status(), loop).result(timeout=5))
            return candidates

        self.enterContext(patch.object(self.classifier, "classify", classify))
        await process_message(self.redis, *await self.send(meal))

        assert statuses == [MealStatus.PROCESSING]
        assert (await Meal.get(id=meal.id)).status == MealStatus.COMPLETED

    async def publish_and_wait(self, meal: Meal) -> dict[str, Any]:
        """작업 하나를 처리하고 발행된 결과를 받아 옴"""
        message_id, fields = await self.send(meal)
        async with self.redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await process_message(self.redis, message_id, fields)
            async with asyncio.timeout(2):
                async for event in results.listen():
                    if event["type"] == "message":
                        return dict(json.loads(event["data"]))
        raise AssertionError("결과가 발행되지 않음")

    async def test_unknown_label_fails_at_once_without_retry(self) -> None:
        # 모델 라벨이 foods에 없으면 다시 해도 같음 → 재시도 없이 FAILED (api.md 10-2)
        self.classifier.candidates = [Candidate("없는음식", 0.9)]
        meal = await self.make_meal()

        with self.assertLogs(worker_logger, level="WARNING") as logs:
            result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count, saved.candidates) == (MealStatus.FAILED, 1, None)
        assert result["status"] == "FAILED"
        assert len(self.classifier.seen) == 1
        assert any("없는음식" in line for line in logs.output)
        assert not any(IMAGE_KEY in line or self.user.email in line for line in logs.output)

    async def test_missing_image_fails_at_once_without_retry(self) -> None:
        # 사진이 저장소에 없으면 다시 해도 같음 → 재시도 없이 FAILED (api.md 10-2)
        self.read_image.side_effect = FileNotFoundError(IMAGE_KEY)
        meal = await self.make_meal()

        with self.assertLogs(worker_logger, level="WARNING") as logs:
            result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.FAILED, 1)
        assert result["status"] == "FAILED"
        self.read_image.assert_called_once_with(IMAGE_KEY)
        assert self.classifier.seen == []
        assert not any(IMAGE_KEY in line for line in logs.output)

    async def test_unreadable_image_fails_at_once_without_retry(self) -> None:
        # 깨진 파일처럼 사진을 열 수 없으면 다시 해도 같음 → 재시도 없이 FAILED (api.md 10-2)
        broken = Mock(side_effect=MealImageError("열 수 없는 사진"))
        self.enterContext(patch.object(self.classifier, "classify", broken))
        meal = await self.make_meal()

        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.FAILED, 1)
        assert result["status"] == "FAILED"
        broken.assert_called_once_with(IMAGE_BYTES)

    async def test_other_error_three_times_marks_failed_once_and_dead_letters(self) -> None:
        # R2 연결, DB 같은 오류는 3번까지 재시도. 다 실패하면 DB도 FAILED, retry_count는 한 번만 + 1
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        broken = Mock(side_effect=RuntimeError("일시 오류"))
        self.enterContext(patch.object(self.classifier, "classify", broken))
        meal = await self.make_meal()
        message_id, fields = await self.send(meal)

        async with self.redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await process_message(self.redis, message_id, fields)
            async with asyncio.timeout(2):
                async for event in results.listen():
                    if event["type"] == "message":
                        result = json.loads(event["data"])
                        break

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.FAILED, 1)
        assert result["status"] == "FAILED"
        assert broken.call_count == 3
        dead = [entry for _, entry in await self.redis.xrange(DEAD_LETTER_KEY) if entry["message_id"] == message_id]
        assert [entry["reason"] for entry in dead] == ["MAX_RETRY_EXCEEDED"]

    async def test_error_twice_then_success_completes(self) -> None:
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        flaky = Mock(side_effect=[RuntimeError("일시 오류"), RuntimeError("일시 오류"), self.classifier.candidates])
        self.enterContext(patch.object(self.classifier, "classify", flaky))
        meal = await self.make_meal()

        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.COMPLETED, 0)
        assert result["status"] == "COMPLETED"
        assert flaky.call_count == 3
