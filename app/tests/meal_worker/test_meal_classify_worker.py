"""식단 분류 워커 연결 (MEAL_CLASSIFY, api.md 10-2). MySQL + Redis 필요.

분류기와 사진 읽기는 가짜로 바꿔 끼움 (torch, 사진 저장소 없이 CI에서 돎)
"""

import asyncio
import hashlib
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from redis.asyncio import Redis
from tortoise.contrib.test import TruncationTestCase

from ai_worker.core import config
from ai_worker.core import default_logger as worker_logger
from ai_worker.main import ensure_group, finish_message, process_message
from ai_worker.tasks import meal_runner
from ai_worker.tasks.meal_candidates import (
    MODEL_CLASS_COUNT,
    MODEL_VERSION,
    Candidate,
    MealImageError,
    MealModelError,
)
from ai_worker.tasks.meal_food_gate import FoodGate
from app.core import config as app_config
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.models.users import Gender, User
from app.services import meal_storage
from shared.tasks import DEAD_LETTER_KEY, GROUP_NAME, KST, RESULT_CHANNEL, STREAM_KEY, TaskMessage, TaskType

IMAGE_KEY = "meals/1/fake.jpg"
IMAGE_BYTES = b"fake-image"
CONSUMER = "meal-worker-test"
REAL_GET_CLASSIFIER = meal_runner.get_classifier  # setUp이 가짜로 바꾸기 전 진짜 (지연 로드 테스트용)


class FakeClassifier:
    def __init__(self, candidates: list[Candidate], label_count: int = MODEL_CLASS_COUNT) -> None:
        self.candidates = candidates
        self.seen: list[bytes] = []
        self.labels = [f"라벨{index}" for index in range(label_count)]  # 체크포인트 class_names 수만 봄
        self.feature_count = 2
        self.food_gate: FoodGate | None = None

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

    async def send(self, meal: Meal, user_id: int | None = None) -> tuple[str, dict[str, str]]:
        """10-1이 하듯 작업을 넣고, 워커처럼 하나 읽어 옴. user_id를 주면 그 사용자의 작업인 척함"""
        owner_id = meal.user_id if user_id is None else user_id
        task = TaskMessage(task_type=TaskType.MEAL_CLASSIFY, user_id=owner_id, target_id=meal.id)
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

    async def test_not_food_photo_completes_with_empty_candidates(self) -> None:
        # 음식 사진이 아닌 것 같으면 분류기가 빈 목록을 줌 → 실패가 아니라 COMPLETED + [] (api.md 10-2)
        self.classifier.candidates = []
        meal = await self.make_meal()
        await process_message(self.redis, *await self.send(meal))

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.candidates, saved.retry_count) == (MealStatus.COMPLETED, [], 0)
        assert saved.model_version == MODEL_VERSION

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
        assert not await self.is_pending(message_id)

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

    async def test_photo_saved_by_meal_storage_is_read_and_classified(self) -> None:
        # 가짜 사진 읽기를 빼고 진짜 저장소(로컬 디스크)를 씀: 10-1이 put한 키를 워커가 get으로 읽음
        self.enterContext(patch.object(meal_runner, "read_image", meal_runner.read_from_storage))
        media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(app_config, "MEAL_STORAGE", "local"))
        self.enterContext(patch.object(app_config, "MEAL_LOCAL_DIR", media_dir))
        key = meal_storage.put(self.user.id, IMAGE_BYTES, "jpg")
        meal = await self.make_meal(image_url=key)

        await process_message(self.redis, *await self.send(meal))

        saved = await Meal.get(id=meal.id)
        assert saved.status == MealStatus.COMPLETED
        assert self.classifier.seen == [IMAGE_BYTES]

    async def test_malformed_image_key_fails_at_once_without_retry(self) -> None:
        # put이 만든 키 모양이 아니면 저장소가 ValueError → 다시 해도 같으니 재시도 없이 FAILED (12/9 결정)
        get = Mock(wraps=meal_storage.get)
        self.enterContext(patch.object(meal_runner, "read_image", meal_runner.read_from_storage))
        self.enterContext(patch.object(meal_storage, "get", get))
        meal = await self.make_meal(image_url="meals/1/not-a-storage-key.jpg")

        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.FAILED, 1)
        assert result["status"] == "FAILED"
        get.assert_called_once_with("meals/1/not-a-storage-key.jpg")
        assert self.classifier.seen == []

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

    async def is_pending(self, message_id: str) -> bool:
        """이 메시지가 아직 ACK 안 됐는지 (Stream 전체 개수는 다른 실행이 남긴 메시지에 흔들려서 안 봄)"""
        return bool(await self.redis.xpending_range(STREAM_KEY, GROUP_NAME, min=message_id, max=message_id, count=1))

    async def process_and_collect(self, message_id: str, fields: dict[str, str]) -> list[dict[str, Any]]:
        """처리하고 0.5초 동안 발행된 결과를 모두 모음 (발행이 없어야 하는 경우 확인용)"""
        published: list[dict[str, Any]] = []
        async with self.redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await process_message(self.redis, message_id, fields)
            try:
                async with asyncio.timeout(0.5):
                    async for event in results.listen():
                        if event["type"] == "message":
                            published.append(json.loads(event["data"]))
            except TimeoutError:
                pass
        return published

    async def assert_skipped_without_publish(self, message_id: str, fields: dict[str, str]) -> None:
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        assert await self.process_and_collect(message_id, fields) == []
        assert self.classifier.seen == []
        assert not await self.is_pending(message_id)

    async def test_deleted_meal_is_acked_without_publish(self) -> None:
        # 작업이 처리되기 전에 지워진 식단(10-7): 알릴 화면도 없으니 ACK만
        meal = await self.make_meal()
        message_id, fields = await self.send(meal)
        await meal.delete()
        await self.assert_skipped_without_publish(message_id, fields)

    async def test_other_users_meal_is_acked_without_publish(self) -> None:
        other = await User.create(
            email="meal-worker-other@example.com",
            hashed_password="not-a-real-hash",
            nickname="다른사용자",
            gender=Gender.MALE,
            birthday=date(1990, 1, 1),
        )
        meal = await self.make_meal()
        await self.assert_skipped_without_publish(*await self.send(meal, user_id=other.id))
        assert (await Meal.get(id=meal.id)).status == MealStatus.PENDING

    async def test_finished_meal_is_republished_without_classifying(self) -> None:
        # 이미 끝난 식단의 지난 메시지: 다시 분류하지 않고 지금 상태를 다시 발행 (api.md 10-2)
        done = [{"food_id": self.foods[1].id, "score": 0.7}]
        meal = await self.make_meal(status=MealStatus.COMPLETED, candidates=done, model_version="old-model")
        before = await Meal.get(id=meal.id)

        published = await self.process_and_collect(*await self.send(meal))

        assert [result["status"] for result in published] == ["COMPLETED"]
        assert self.classifier.seen == []
        after = await Meal.get(id=meal.id)
        assert (after.status, after.candidates, after.model_version, after.updated_at) == (
            MealStatus.COMPLETED,
            done,
            "old-model",
            before.updated_at,
        )

    async def test_redelivered_processing_meal_is_classified(self) -> None:
        # 분류 중 워커가 죽으면 식단은 PROCESSING으로 남고 메시지가 다시 배달됨 → 이어서 처리
        meal = await self.make_meal(status=MealStatus.PROCESSING)

        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count, saved.model_version) == (MealStatus.COMPLETED, 0, MODEL_VERSION)
        assert result["status"] == "COMPLETED"
        assert self.classifier.seen == [IMAGE_BYTES]

    async def test_meal_deleted_while_classifying_is_not_saved_or_published(self) -> None:
        # 분류(몇 초) 사이에 사용자가 식단을 지우면(10-7) 저장하지 않고, 알릴 화면도 없으니 발행하지 않음
        meal = await self.make_meal()
        loop = asyncio.get_running_loop()
        candidates = self.classifier.candidates

        async def delete_meal() -> None:
            await Meal.filter(id=meal.id).delete()

        def classify(image_bytes: bytes) -> list[Candidate]:
            asyncio.run_coroutine_threadsafe(delete_meal(), loop).result(timeout=5)
            return candidates

        self.enterContext(patch.object(self.classifier, "classify", classify))
        message_id, fields = await self.send(meal)

        with self.assertNoLogs(worker_logger, level="ERROR"):
            published = await self.process_and_collect(message_id, fields)

        assert published == []
        assert not await Meal.filter(id=meal.id).exists()
        assert not await self.is_pending(message_id)

    async def test_meal_finished_elsewhere_while_classifying_is_not_overwritten(self) -> None:
        # 분류 사이에 다른 처리(같은 메시지 중복 배달 등)가 먼저 끝냈으면 그 결과를 덮지 않음
        meal = await self.make_meal()
        loop = asyncio.get_running_loop()
        candidates = self.classifier.candidates
        first = [{"food_id": self.foods[2].id, "score": 0.8}]

        async def finish_elsewhere() -> None:
            await Meal.filter(id=meal.id).update(status=MealStatus.COMPLETED, candidates=first, model_version="other")

        def classify(image_bytes: bytes) -> list[Candidate]:
            asyncio.run_coroutine_threadsafe(finish_elsewhere(), loop).result(timeout=5)
            return candidates

        self.enterContext(patch.object(self.classifier, "classify", classify))
        await process_message(self.redis, *await self.send(meal))

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.candidates, saved.model_version) == (MealStatus.COMPLETED, first, "other")

    async def test_unretryable_failure_does_not_overwrite_meal_finished_elsewhere(self) -> None:
        # 재시도 없는 실패(없는 라벨 등)도 분류 사이에 다른 처리가 먼저 끝냈으면 FAILED로 덮지 않음
        meal = await self.make_meal()
        loop = asyncio.get_running_loop()
        first = [{"food_id": self.foods[2].id, "score": 0.8}]

        async def finish_elsewhere() -> None:
            await Meal.filter(id=meal.id).update(status=MealStatus.COMPLETED, candidates=first, model_version="other")

        def classify(image_bytes: bytes) -> list[Candidate]:
            asyncio.run_coroutine_threadsafe(finish_elsewhere(), loop).result(timeout=5)
            return [Candidate("없는음식", 0.9)]

        self.enterContext(patch.object(self.classifier, "classify", classify))
        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count, saved.candidates) == (MealStatus.COMPLETED, 0, first)
        assert result["status"] == "COMPLETED"

    async def test_retry_after_failure_completes_and_keeps_retry_count(self) -> None:
        # 10-6 다시 분석: FAILED → PENDING으로 바꾸고 새 작업을 넣음. retry_count는 실패할 때만 오름
        meal = await self.make_meal(status=MealStatus.FAILED, retry_count=1)
        await Meal.filter(id=meal.id).update(status=MealStatus.PENDING)

        result = await self.publish_and_wait(meal)

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.COMPLETED, 1)
        assert saved.candidates is not None and len(saved.candidates) == 5
        assert result["status"] == "COMPLETED"

    async def test_old_failed_message_does_not_fail_meal_waiting_for_retry(self) -> None:
        # 10-6으로 다시 PENDING이 된 식단에 지난 메시지의 최종 실패(배달 횟수 초과 등)가 와도 FAILED로 덮지 않음
        meal = await self.make_meal(status=MealStatus.PENDING, retry_count=1)
        message_id, fields = await self.send(meal)
        task = TaskMessage.model_validate_json(fields["payload"])

        published: list[str] = []
        async with self.redis.pubsub() as results:
            await results.subscribe(RESULT_CHANNEL)
            await finish_message(self.redis, message_id, task, False)
            try:
                async with asyncio.timeout(0.5):
                    async for event in results.listen():
                        if event["type"] == "message":
                            published.append(event["data"])
            except TimeoutError:
                pass

        saved = await Meal.get(id=meal.id)
        assert (saved.status, saved.retry_count) == (MealStatus.PENDING, 1)
        assert published == []
        assert not await self.is_pending(message_id)

    async def test_attempt_over_time_limit_is_retried(self) -> None:
        # 한 번 시도는 MEAL_TASK_TIMEOUT_SEC(60초) 안에 끝나야 함. 넘으면 TimeoutError로 재시도 (api.md 10-2)
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        self.enterContext(patch.object(meal_runner, "MEAL_TASK_TIMEOUT_SEC", 0.05))

        def slow_once(key: str) -> bytes:
            if self.read_image.call_count == 1:
                time.sleep(0.3)  # 첫 시도만 사진 읽기가 멈춘 척
            return IMAGE_BYTES

        self.read_image.side_effect = slow_once
        meal = await self.make_meal()

        result = await self.publish_and_wait(meal)

        assert self.read_image.call_count == 2
        assert result["status"] == "COMPLETED"
        assert (await Meal.get(id=meal.id)).status == MealStatus.COMPLETED

    async def test_model_load_is_outside_time_limit(self) -> None:
        # 모델 로드(첫 작업 때 몇 초)는 60초에 넣지 않음 → 로드가 길어도 한 번에 성공
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        self.enterContext(patch.object(meal_runner, "MEAL_TASK_TIMEOUT_SEC", 0.2))

        def slow_load() -> FakeClassifier:
            time.sleep(0.3)  # 제한 시간보다 긴 로드
            return self.classifier

        def read(key: str) -> bytes:
            # 사진 읽기는 제한 시간 안에 끝나지만 0초는 아님 (0초면 로드가 안에 있어도 제한 시간이 안 걸림)
            time.sleep(0.05)
            return IMAGE_BYTES

        self.read_image.side_effect = read
        self.enterContext(patch.object(meal_runner, "get_classifier", Mock(side_effect=slow_load)))
        meal = await self.make_meal()

        result = await self.publish_and_wait(meal)

        assert result["status"] == "COMPLETED"
        assert self.read_image.call_count == 1

    def use_real_loader(self, load_classifier: Mock, checkpoint: bytes = b"fake-checkpoint") -> None:
        """진짜 get_classifier를 쓰되, torch 모듈(meal_classify) 자리에 가짜 load_classifier를 끼움 (CI엔 torch 없음).
        체크포인트 경로는 임시 파일 (로드 뒤 해시를 구하려고 파일을 읽음)"""
        folder = self.enterContext(TemporaryDirectory())
        path = Path(folder) / "linear_head.pt"
        path.write_bytes(checkpoint)
        self.enterContext(patch.object(config, "MEAL_MODEL_PATH", str(path)))
        fake_module = ModuleType("ai_worker.tasks.meal_classify")
        fake_module.load_classifier = load_classifier  # type: ignore[attr-defined]
        self.enterContext(patch.dict(sys.modules, {"ai_worker.tasks.meal_classify": fake_module}))
        self.enterContext(patch.object(meal_runner, "get_classifier", REAL_GET_CLASSIFIER))
        self.enterContext(patch.object(meal_runner, "_classifier", None))

    async def test_model_is_loaded_once_on_first_meal_task(self) -> None:
        load = Mock(return_value=self.classifier)
        self.use_real_loader(load)

        for _ in range(2):
            result = await self.publish_and_wait(await self.make_meal())
            assert result["status"] == "COMPLETED"

        load.assert_called_once_with(config.MEAL_MODEL_PATH, config.MEAL_BACKBONE_REVISION)

    async def test_model_load_failure_fails_meal_and_retries_load_next_task(self) -> None:
        # 모델 파일을 못 읽으면 다시 해도 같음 → 그 식단만 바로 FAILED. 워커는 계속 돌고 다음 식단 작업 때 다시 불러 봄
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        load = Mock(side_effect=[MealModelError("체크포인트 없음"), self.classifier])
        self.use_real_loader(load)
        first, second = await self.make_meal(), await self.make_meal()

        with self.assertLogs(worker_logger, level="ERROR"):
            failed = await self.publish_and_wait(first)
        completed = await self.publish_and_wait(second)

        assert (failed["status"], completed["status"]) == ("FAILED", "COMPLETED")
        saved = await Meal.get(id=first.id)
        assert (saved.status, saved.retry_count) == (MealStatus.FAILED, 1)
        assert load.call_count == 2

    async def test_checkpoint_with_other_label_count_is_not_served(self) -> None:
        # 서버 파일과 MODEL_VERSION이 어긋나면(18종 v2 파일 + v3 코드) 버전이 틀린 기록을 남기지 않고 실패로 드러냄
        self.enterContext(patch("ai_worker.main.asyncio.sleep", AsyncMock()))
        old_model = FakeClassifier(self.classifier.candidates, label_count=18)
        load = Mock(side_effect=[old_model, self.classifier])
        self.use_real_loader(load)
        first, second = await self.make_meal(), await self.make_meal()

        with self.assertLogs(worker_logger, level="ERROR"):
            failed = await self.publish_and_wait(first)
        completed = await self.publish_and_wait(second)

        assert (failed["status"], completed["status"]) == ("FAILED", "COMPLETED")
        assert (await Meal.get(id=first.id)).model_version is None
        assert old_model.seen == []  # 어긋난 모델로는 한 장도 분류하지 않음
        assert load.call_count == 2  # 캐시에 넣지 않아 다음 식단 작업 때 다시 불러 봄

    async def test_food_gate_is_attached_only_when_file_matches_model(self) -> None:
        checkpoint = b"fake-checkpoint"
        gate = {
            "version": "food-gate-test",
            "backbone_revision": config.MEAL_BACKBONE_REVISION,
            "checkpoint_sha256": hashlib.sha256(checkpoint).hexdigest(),
            "threshold": 0.4,
            "weight": [1.0, 0.0],
            "bias": 0.0,
        }
        path = Path(self.enterContext(TemporaryDirectory())) / "food_gate.json"
        self.enterContext(patch.object(meal_runner, "FOOD_GATE_PATH", path))
        for sha256, expected in ((gate["checkpoint_sha256"], "food-gate-test"), ("0" * 64, None)):
            path.write_text(json.dumps(gate | {"checkpoint_sha256": sha256}), encoding="utf-8")
            self.use_real_loader(Mock(return_value=self.classifier), checkpoint)
            loaded = meal_runner.get_classifier().food_gate
            assert (loaded.version if loaded else None) == expected

    async def test_model_load_logs_checkpoint_hash_and_version(self) -> None:
        # 어떤 체크포인트가 서빙 중인지 로그로 확인 (MLflow 기록과 맞춰 보기)
        checkpoint = b"fake-checkpoint"
        self.use_real_loader(Mock(return_value=self.classifier), checkpoint)

        with self.assertLogs(worker_logger, level="INFO") as logs:
            await self.publish_and_wait(await self.make_meal())

        digest = hashlib.sha256(checkpoint).hexdigest()[:12]
        assert any(digest in line and MODEL_VERSION in line for line in logs.output)
