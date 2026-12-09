"""식단 분류 워커 연결 (MEAL_CLASSIFY, api.md 10-2). MySQL + Redis 필요.

분류기와 사진 읽기는 가짜로 바꿔 끼움 (torch, 사진 저장소 없이 CI에서 돎)
"""

from datetime import date, datetime
from typing import Any
from unittest.mock import Mock, patch

from redis.asyncio import Redis
from tortoise.contrib.test import TruncationTestCase

from ai_worker.core import config
from ai_worker.main import ensure_group, process_message
from ai_worker.tasks import meal_runner
from ai_worker.tasks.meal_candidates import Candidate
from app.models.meals import Meal, MealStatus
from app.models.users import Gender, User
from shared.tasks import GROUP_NAME, KST, STREAM_KEY, TaskMessage, TaskType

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
        self.classifier = FakeClassifier([Candidate("육개장", 0.9)])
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
