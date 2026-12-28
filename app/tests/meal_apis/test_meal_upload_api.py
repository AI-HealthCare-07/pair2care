"""10-1 사진 올리기 (api.md 10-1, POST /api/v1/meals).

사진 저장은 MEAL_STORAGE=local + 임시 폴더, 큐는 Redis.xadd를 바꿔치기, 사전 점검은 대부분 바꿔치기
(사전 점검 자체는 app/tests/test_meal_precheck.py). 실제 사진으로 끝까지 도는 테스트는 따로 둠.
"""

import asyncio
import contextlib
import io
import random
import tempfile
import threading
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import asyncmy  # type: ignore[import-untyped]  # Tortoise MySQL 드라이버, 타입 정보 없음
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi import HTTPException, UploadFile
from httpx import ASGITransport, AsyncClient, Response
from PIL import ExifTags, Image
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from tortoise.contrib.test import TestCase, TruncationTestCase
from tortoise.exceptions import OperationalError
from tortoise.transactions import in_transaction

from app.core import config, default_logger
from app.core.exceptions import AppError
from app.main import app
from app.models.meals import Meal, MealCategory, MealStatus
from app.models.users import Gender, User
from app.repositories import meal_repository
from app.repositories.meal_repository import MealCommitUncertainError, MealRepository
from app.services import meal_storage, meal_upload
from app.services.events import redis_client
from app.services.health_log_rules import KST
from app.services.meal_precheck import BLUR_DETAIL, MealPrecheckError, PrecheckedImage, precheck_meal_image
from app.services.meal_storage import KEY_PATTERN, MealStorageConfigError
from app.tests.conftest import TEST_DB_NAME
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from shared.tasks import STREAM_KEY, TaskMessage, TaskType

URL = "/api/v1/meals"
MAX_BYTES = 10 * 1024 * 1024
STORED_BYTES = b"stored-image-bytes"
TOO_LARGE = "사진은 10MB까지 올릴 수 있어요."
FUTURE_EATEN_AT = "먹은 시간은 지금 이후로 할 수 없어요."


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def make_user(email: str) -> User:
    return await User.create(
        email=email, hashed_password="x", nickname="테스터", gender=Gender.MALE, birthday=date(1990, 1, 1)
    )


class UploadFixtures(IsolatedAsyncioTestCase):
    """로컬 저장 임시 폴더, 가짜 사전 점검, 가짜 XADD를 테스트마다 새로 끼움 (TestCase·TruncationTestCase 둘 다 씀)."""

    async def set_up_upload(self) -> None:
        self.media_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "MEAL_STORAGE", "local"))
        self.enterContext(patch.object(config, "MEAL_LOCAL_DIR", str(self.media_dir)))
        self.precheck = self.enterContext(
            patch.object(meal_upload, "precheck_meal_image", return_value=PrecheckedImage(STORED_BYTES, "jpg"))
        )
        self.xadd = self.enterContext(patch.object(Redis, "xadd", AsyncMock(return_value="1-0")))
        # Semaphore는 처음 기다리는 이벤트 루프에 묶임 → 테스트(루프)마다 새 차례
        self.enterContext(patch.object(meal_upload, "_image_slot", meal_upload.ImageSlot()))
        self.client = await self.enterAsyncContext(new_client())
        async with redis_client() as redis:  # 테스트마다 회원 번호가 다시 1부터라 앞 테스트의 하루 횟수를 지움
            if keys := await redis.keys("meal_upload:count:*"):
                await redis.delete(*keys)

    async def login(self, email: str = "meal-upload@example.com") -> User:
        await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await self.client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        self.client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def upload(self, image: bytes = b"original-photo", **form: str) -> Response:
        return await self.client.post(URL, files={"image": ("내 점심.jpg", image, "image/jpeg")}, data=form)

    def stored_files(self) -> list[Path]:
        return [path for path in self.media_dir.rglob("*") if path.is_file()]

    def sent_tasks(self) -> list[TaskMessage]:
        tasks = []
        for call in self.xadd.await_args_list:
            stream, fields = call.args[0], call.args[1]
            assert stream == STREAM_KEY
            assert set(fields) == {"payload"}  # 워커가 읽는 모양 (shared/tasks.py)
            tasks.append(TaskMessage.model_validate_json(fields["payload"]))
        return tasks

    async def assert_nothing_saved(self) -> None:
        assert self.stored_files() == []
        assert await Meal.all().count() == 0
        self.xadd.assert_not_awaited()


class MealUploadCase(UploadFixtures, TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.set_up_upload()

    @contextlib.contextmanager
    def deactivated_during_upload(self, user_id: int) -> Iterator[None]:
        """로그인 확인을 지난 뒤(사전 점검 때) 계정이 막힌 상황. 미리 막으면 get_request_user에서 401이라 사진 코드까지 안 감."""
        run_precheck = meal_upload.run_precheck

        async def deactivate_then_precheck(image_bytes: bytes) -> PrecheckedImage | str:
            await User.filter(id=user_id).update(is_active=False)
            return await run_precheck(image_bytes)

        with patch.object(meal_upload, "run_precheck", deactivate_then_precheck):
            yield


class TestMealDailyLimit(MealUploadCase):
    async def used(self, user: User) -> int:
        async with redis_client() as redis:
            return int(await redis.get(meal_upload.daily_count_key(user.id, datetime.now(KST))) or 0)

    async def test_21st_photo_is_429_and_other_user_is_not_blocked(self) -> None:
        user = await self.login()
        async with redis_client() as redis:
            await redis.set(meal_upload.daily_count_key(user.id, datetime.now(KST)), meal_upload.DAILY_LIMIT - 1)
        assert (await self.upload()).status_code == 202
        limited = await self.upload()
        assert (limited.status_code, limited.json()["code"]) == (429, "MEAL_UPLOAD_DAILY_LIMIT")
        assert limited.json()["detail"] == "식단 사진은 하루에 20장까지 올릴 수 있어요. 내일 다시 올려 주세요."
        assert (await Meal.all().count(), len(self.stored_files())) == (1, 1)  # 막힌 사진은 저장하지 않음
        assert await self.used(user) == 20  # 막힌 요청은 세지 않음
        await self.login("meal-upload-other@example.com")
        assert (await self.upload()).status_code == 202

    async def test_failed_upload_is_not_counted_but_deleted_meal_is(self) -> None:
        user = await self.login()
        self.precheck.side_effect = MealPrecheckError(BLUR_DETAIL)
        assert (await self.upload()).status_code == 422
        self.precheck.side_effect = None
        self.xadd.side_effect = RedisConnectionError("down")
        assert (await self.upload()).status_code == 503
        assert await self.used(user) == 0
        self.xadd.side_effect = None
        meal_id = (await self.upload()).json()["meal_id"]
        await self.client.delete(f"{URL}/{meal_id}")
        assert await self.used(user) == 1  # 지웠다 다시 올려도 분석은 한 번 돌았음

    async def test_concurrent_uploads_stop_at_limit(self) -> None:
        user = await self.login()
        async with redis_client() as redis:
            await redis.set(meal_upload.daily_count_key(user.id, datetime.now(KST)), meal_upload.DAILY_LIMIT - 2)

        async def take() -> bool:
            try:
                async with meal_upload.count_daily_upload(user.id):
                    await asyncio.sleep(0.05)
                return True
            except AppError:
                return False

        assert sum(await asyncio.gather(*(take() for _ in range(8)))) <= 2
        assert await self.used(user) <= 20


class TestMealTaskIdColumn(TestCase):
    async def test_task_id_is_saved_and_nullable(self) -> None:
        user = await make_user("meal-task-id@example.com")
        task_id = uuid4()
        eaten_at = datetime(2026, 12, 10, 12, 0, tzinfo=KST)

        with_task = await Meal.create(user=user, image_url="meals/1/a.jpg", eaten_at=eaten_at, task_id=task_id)
        without_task = await Meal.create(user=user, image_url="meals/1/b.jpg", eaten_at=eaten_at)

        assert (await Meal.get(id=with_task.id)).task_id == task_id
        assert (await Meal.get(id=without_task.id)).task_id is None
        assert (await Meal.get(id=without_task.id)).status == MealStatus.PENDING


class TestMealUploadSuccess(MealUploadCase):
    async def test_upload_saves_pending_meal_and_queues_same_task_id(self) -> None:
        user = await self.login()
        before = datetime.now(KST)

        response = await self.upload()

        assert response.status_code == 202
        body = response.json()
        meal = await Meal.get(id=body["meal_id"])
        assert body == {"meal_id": meal.id, "task_id": str(meal.task_id), "status": "PENDING"}
        assert meal.user_id == user.id
        assert meal.status == MealStatus.PENDING
        assert meal.category == MealCategory.MEAL
        assert float(meal.portion) == 1.0
        assert meal.retry_count == 0
        assert before - timedelta(seconds=1) <= meal.eaten_at.replace(tzinfo=KST) <= datetime.now(KST)
        # 저장 키는 put이 만든 키 (URL 아님), 사전 점검이 돌려준 바이트가 저장됨
        assert KEY_PATTERN.fullmatch(meal.image_url)
        assert meal.image_url.startswith(f"meals/{user.id}/")
        assert (self.media_dir / meal.image_url).read_bytes() == STORED_BYTES
        # DB·메시지·응답 task_id가 모두 같음
        [task] = self.sent_tasks()
        assert (task.task_type, task.user_id, task.target_id) == (TaskType.MEAL_CLASSIFY, user.id, meal.id)
        assert UUID(task.task_id) == meal.task_id

    async def test_precheck_gets_original_bytes(self) -> None:
        await self.login()
        await self.upload(b"original-photo")
        assert self.precheck.call_args.args == (b"original-photo",)

    async def test_precheck_and_storage_run_in_threadpool(self) -> None:
        await self.login()
        calls: list[Any] = []

        async def fake_threadpool(func: Any, *args: Any) -> Any:
            calls.append(func)
            return func(*args)

        with patch.object(meal_upload, "run_in_threadpool", fake_threadpool):
            assert (await self.upload()).status_code == 202
        assert calls == [self.precheck, meal_storage.put]

    async def test_eaten_at_with_offset_and_without_timezone_are_kst(self) -> None:
        await self.login()
        with_offset = await self.upload(eaten_at="2026-12-10T03:30:00+00:00")
        naive = await self.upload(eaten_at="2026-12-10T12:30:00")

        for response in (with_offset, naive):
            meal = await Meal.get(id=response.json()["meal_id"])
            assert meal.eaten_at.replace(tzinfo=KST) == datetime(2026, 12, 10, 12, 30, tzinfo=KST)

    async def test_exactly_10mb_is_not_too_large(self) -> None:
        await self.login()
        assert (await self.upload(b"x" * MAX_BYTES)).status_code == 202

    async def test_logs_have_no_file_name_or_storage_key(self) -> None:
        await self.login()
        with self.assertLogs(default_logger, level="INFO") as logs:
            default_logger.info("로그 수집 시작")
            response = await self.upload()
        meal = await Meal.get(id=response.json()["meal_id"])
        joined = "\n".join(logs.output)
        assert "내 점심" not in joined
        assert meal.image_url not in joined


class TestMealUploadRejected(MealUploadCase):
    async def test_without_token_is_401(self) -> None:
        response = await self.upload()
        assert response.status_code == 401
        await self.assert_nothing_saved()

    async def test_without_image_is_422(self) -> None:
        await self.login()
        response = await self.client.post(URL, data={"eaten_at": "2026-12-10T12:00:00+09:00"})
        assert response.status_code == 422
        await self.assert_nothing_saved()

    async def test_over_10mb_is_413_before_precheck(self) -> None:
        await self.login()
        response = await self.upload(b"x" * (MAX_BYTES + 1))
        assert response.status_code == 413
        assert response.json() == {"detail": TOO_LARGE}
        self.precheck.assert_not_called()
        await self.assert_nothing_saved()

    async def test_future_eaten_at_is_422(self) -> None:
        await self.login()
        future = (datetime.now(KST) + timedelta(minutes=5)).isoformat()
        response = await self.upload(eaten_at=future)
        assert response.status_code == 422
        assert response.json() == {"detail": FUTURE_EATEN_AT}
        self.precheck.assert_not_called()
        await self.assert_nothing_saved()

    async def test_bad_eaten_at_format_is_422(self) -> None:
        await self.login()
        response = await self.upload(eaten_at="어제 점심")
        assert response.status_code == 422
        await self.assert_nothing_saved()

    async def test_far_future_eaten_at_that_overflows_kst_is_future_422(self) -> None:
        # 9999-12-31T23:59:59Z는 KST로 바꾸면 9999년을 넘어 OverflowError → 바꾸기 전에 미래로 판정해 10-1 문구 그대로 (#391 리뷰)
        await self.login()
        response = await self.upload(eaten_at="9999-12-31T23:59:59Z")
        assert response.status_code == 422
        assert response.json() == {"detail": FUTURE_EATEN_AT}
        self.precheck.assert_not_called()
        await self.assert_nothing_saved()

    async def test_far_past_eaten_at_that_overflows_kst_is_422_like_bad_format(self) -> None:
        # 0001-01-01T00:00:00+14:00은 미래가 아니지만 KST로 나타낼 수 없음 → 날짜 형식 오류와 같은 FastAPI 기본 422
        await self.login()
        response = await self.upload(eaten_at="0001-01-01T00:00:00+14:00")
        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "eaten_at"]
        self.precheck.assert_not_called()
        await self.assert_nothing_saved()

    async def test_precheck_failure_is_422_with_its_detail(self) -> None:
        await self.login()
        self.precheck.side_effect = MealPrecheckError(BLUR_DETAIL)
        response = await self.upload()
        assert response.status_code == 422
        assert response.json() == {"detail": BLUR_DETAIL}
        await self.assert_nothing_saved()


QUEUE_FAILED = "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요."


class TestMealUploadStorageAndUser(MealUploadCase):
    async def test_storage_failure_is_503_without_meal(self) -> None:
        await self.login()
        with patch.object(meal_storage, "put", side_effect=OSError("disk full")):
            response = await self.upload()
        assert response.status_code == 503
        assert response.json() == {"detail": "사진을 저장하지 못했어요. 잠시 후 다시 올려 주세요."}  # code·meal_id 없음
        await self.assert_nothing_saved()

    async def test_withdrawn_user_gets_401_and_photo_is_removed(self) -> None:
        # 로그인 확인 뒤에 막혀도 잠근 뒤 is_active를 다시 봐서 401, 저장한 사진은 지움
        user = await self.login()
        with (
            self.deactivated_during_upload(user.id),
            patch.object(meal_storage, "put", wraps=meal_storage.put) as put,
        ):
            response = await self.upload()
        assert response.status_code == 401
        put.assert_called_once()  # 인증 단계 401이 아니라 사진을 저장했다가 지운 것
        await self.assert_nothing_saved()

    async def test_upload_is_marked_only_while_running(self) -> None:
        """계정 삭제가 기다릴 수 있게 올리는 동안만 표시 (api.md 14-6)."""
        user = await self.login()
        seen: list[bool] = []
        run_precheck = meal_upload.run_precheck

        async def look_then_precheck(image_bytes: bytes) -> PrecheckedImage | str:
            seen.append(await meal_upload.is_uploading(user.id))
            return await run_precheck(image_bytes)

        with patch.object(meal_upload, "run_precheck", look_then_precheck):
            assert (await self.upload()).status_code == 202
        assert seen == [True]
        assert not await meal_upload.is_uploading(user.id)

    async def test_cancelled_upload_is_marked_until_storage_ends(self) -> None:
        """요청이 여러 번 취소돼도 저장 스레드가 끝날 때까지 표시를 새로 씀. 저장이 실패해도 취소로 끝남."""
        user = await self.login()
        key = f"{meal_upload.UPLOADING_KEY_PREFIX}{user.id}"
        for error in (None, OSError("disk")):
            storing, release = threading.Event(), threading.Event()

            def slow_put(
                *_: Any,
                storing: threading.Event = storing,
                release: threading.Event = release,
                error: Exception | None = error,
            ) -> str:
                storing.set()
                release.wait(10)
                if error is not None:
                    raise error
                return "meals/1/x.jpg"

            image = UploadFile(io.BytesIO(b"photo"), size=5)
            with (
                patch.object(meal_storage, "put", slow_put),
                patch.object(meal_upload, "UPLOADING_REFRESH_SECONDS", 0.05),
            ):
                task = asyncio.create_task(meal_upload.MealUploadService().upload(user.id, image, None))
                try:
                    assert await asyncio.to_thread(storing.wait, 5)
                    for _ in range(2):
                        task.cancel()
                        await asyncio.sleep(0.05)
                    assert not task.done()
                    async with meal_upload.redis_client() as redis:
                        [upload_id] = await redis.zrange(key, 0, -1)
                        await redis.zadd(key, {upload_id: 0})  # 마지막 갱신이 오래된 것처럼
                    async with asyncio.timeout(5):
                        while not await meal_upload.is_uploading(user.id):
                            await asyncio.sleep(0.02)
                finally:
                    release.set()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                    async with meal_upload.redis_client() as redis:
                        await redis.delete(key)
        assert await Meal.all().count() == 0

    async def test_already_withdrawn_user_never_stores_photo(self) -> None:
        user = await self.login()
        await User.filter(id=user.id).update(is_active=False)
        with patch.object(meal_storage, "put") as put, pytest.raises(HTTPException) as caught:
            await meal_upload.MealUploadService().upload(user.id, UploadFile(io.BytesIO(b"x")), None)
        assert caught.value.status_code == 401
        put.assert_not_called()

    async def test_photo_delete_failure_keeps_401(self) -> None:
        user = await self.login()
        with (
            self.deactivated_during_upload(user.id),
            patch.object(meal_storage, "delete", side_effect=OSError("busy")),
            self.assertLogs(default_logger, level="WARNING") as logs,
        ):
            response = await self.upload()
        assert response.status_code == 401
        assert any("식단 사진 정리 실패: OSError" in line for line in logs.output)

    async def test_db_failure_removes_photo_and_raises(self) -> None:
        await self.login()
        with (
            patch.object(meal_upload.MealRepository, "create_pending", side_effect=OperationalError("db down")),
            self.assertRaises(OperationalError),
        ):
            await self.upload()
        await self.assert_nothing_saved()


class TestMealUploadQueueFailure(MealUploadCase):
    async def test_queue_failure_marks_failed_and_returns_meal_id(self) -> None:
        await self.login()
        self.xadd.side_effect = RedisConnectionError()

        response = await self.upload()

        assert response.status_code == 503
        meal = await Meal.get()
        assert response.json() == {"detail": QUEUE_FAILED, "code": "MEAL_QUEUE_FAILED", "meal_id": meal.id}
        assert meal.status == MealStatus.FAILED
        assert meal.task_id is None
        assert meal.retry_count == 0  # 워커가 돌지 않았으므로 분석 횟수에 안 넣음
        assert (self.media_dir / meal.image_url).exists()  # 사진은 남김 → 10-6

    def fail_after(self, change: Any) -> None:
        """XADD가 실제로는 들어갔거나 그 사이 상태가 바뀐 뒤 응답만 실패한 상황."""

        async def side_effect(stream: str, fields: dict[str, str]) -> None:
            task = TaskMessage.model_validate_json(fields["payload"])
            await change(task)
            raise RedisConnectionError()

        self.xadd.side_effect = side_effect

    async def test_same_task_already_taken_by_worker_is_202_with_current_status(self) -> None:
        await self.login()

        async def worker_took_it(task: TaskMessage) -> None:
            await Meal.filter(id=task.target_id).update(status=MealStatus.PROCESSING)

        self.fail_after(worker_took_it)
        response = await self.upload()

        meal = await Meal.get()
        assert response.status_code == 202
        assert response.json() == {"meal_id": meal.id, "task_id": str(meal.task_id), "status": "PROCESSING"}
        assert meal.status == MealStatus.PROCESSING  # 진행 중인 작업을 덮지 않음

    async def test_replaced_task_is_409(self) -> None:
        await self.login()
        newer = uuid4()

        async def replaced(task: TaskMessage) -> None:
            await Meal.filter(id=task.target_id).update(task_id=newer)

        self.fail_after(replaced)
        response = await self.upload()

        assert response.status_code == 409
        assert response.json() == {"detail": "식단 상태가 바뀌었어요. 목록을 다시 불러와 주세요."}
        meal = await Meal.get()
        assert (meal.status, meal.task_id) == (MealStatus.PENDING, newer)  # 새 작업은 그대로

    async def test_deleted_meal_is_409(self) -> None:
        await self.login()

        async def deleted(task: TaskMessage) -> None:
            await Meal.filter(id=task.target_id).delete()

        self.fail_after(deleted)
        response = await self.upload()

        assert response.status_code == 409
        assert response.json() == {"detail": "식단 기록이 지워졌어요."}

    async def test_withdrawn_meanwhile_is_401(self) -> None:
        user = await self.login()

        async def withdrawn(task: TaskMessage) -> None:
            await Meal.filter(id=task.target_id).delete()
            await User.filter(id=user.id).update(is_active=False)

        self.fail_after(withdrawn)
        assert (await self.upload()).status_code == 401

    async def test_no_live_task_is_503(self) -> None:
        await self.login()

        async def failed_elsewhere(task: TaskMessage) -> None:
            await Meal.filter(id=task.target_id).update(status=MealStatus.FAILED, task_id=None)

        self.fail_after(failed_elsewhere)
        response = await self.upload()

        meal = await Meal.get()
        assert response.status_code == 503
        assert response.json() == {"detail": QUEUE_FAILED, "code": "MEAL_QUEUE_FAILED", "meal_id": meal.id}

    async def test_db_error_while_marking_failed_is_still_503_with_meal_id(self) -> None:
        await self.login()
        self.xadd.side_effect = RedisConnectionError()
        with (
            patch.object(meal_upload.MealRepository, "mark_queue_failed", side_effect=OperationalError("db down")),
            self.assertLogs(default_logger, level="WARNING") as logs,
        ):
            response = await self.upload()

        meal = await Meal.get()
        assert response.status_code == 503
        assert response.json() == {"detail": QUEUE_FAILED, "code": "MEAL_QUEUE_FAILED", "meal_id": meal.id}
        assert meal.status == MealStatus.PENDING  # 남을 수 있음 → 프론트는 10-4로 FAILED인지 보고 10-6
        assert any("식단 큐 실패 처리 중 DB 오류" in line for line in logs.output)


class TestMarkQueueFailed(TestCase):
    async def test_changes_only_this_users_pending_task(self) -> None:
        owner = await make_user("queue-owner@example.com")
        other = await make_user("queue-other@example.com")
        task_id = uuid4()
        eaten_at = datetime(2026, 12, 10, 12, 0, tzinfo=KST)
        repository = MealRepository()

        async def meal_with(**values: Any) -> Meal:
            defaults: dict[str, Any] = {"status": MealStatus.PENDING, "task_id": task_id}
            return await Meal.create(user=owner, image_url="meals/1/a.jpg", eaten_at=eaten_at, **(defaults | values))

        processing = await meal_with(status=MealStatus.PROCESSING)
        other_task = await meal_with(task_id=uuid4())
        pending = await meal_with()

        assert not await repository.mark_queue_failed(pending.id, other.id, task_id)  # 다른 사용자
        assert not await repository.mark_queue_failed(other_task.id, owner.id, task_id)  # 다른 작업
        assert not await repository.mark_queue_failed(processing.id, owner.id, task_id)  # PENDING 아님
        assert (await Meal.get(id=pending.id)).status == MealStatus.PENDING

        assert await repository.mark_queue_failed(pending.id, owner.id, task_id)
        saved = await Meal.get(id=pending.id)
        assert (saved.status, saved.task_id, saved.retry_count) == (MealStatus.FAILED, None, 0)
        assert (await Meal.get(id=processing.id)).status == MealStatus.PROCESSING
        assert (await Meal.get(id=other_task.id)).status == MealStatus.PENDING


class TestMealUploadSlot(MealUploadCase):
    async def test_too_large_is_413_without_waiting_for_slot(self) -> None:
        # 크기는 차례를 기다리기 전에 봄 → 차례가 꽉 차 있어도 503 바쁨이 아니라 413
        await self.login()
        slot = meal_upload.ImageSlot(max_waiting=0)
        with patch.object(meal_upload, "_image_slot", slot):
            async with slot.hold(), asyncio.timeout(5):  # 기다리면 시간 초과로 실패
                response = await self.upload(b"x" * (MAX_BYTES + 1))
        assert response.status_code == 413

    async def test_read_is_capped_even_when_size_is_unknown(self) -> None:
        # UploadFile.size가 없어도 차례 안에서 10MB + 1바이트까지만 읽고 413 (메모리에 10MB 넘게 안 올림)
        user = await self.login()
        image = UploadFile(file=io.BytesIO(b"x" * (MAX_BYTES + 5)), size=None)
        with self.assertRaises(HTTPException) as caught:
            await meal_upload.MealUploadService().upload(user.id, image, None)
        assert caught.exception.status_code == 413
        assert image.file.tell() == MAX_BYTES + 1  # 다 읽지 않고 10MB + 1바이트에서 멈춤
        self.precheck.assert_not_called()

    async def test_busy_when_waiting_limit_is_full(self) -> None:
        await self.login()
        slot = meal_upload.ImageSlot(max_waiting=0)
        with patch.object(meal_upload, "_image_slot", slot):
            async with slot.hold(), asyncio.timeout(5):  # 다른 요청이 처리 중이고, 더 기다릴 자리가 없음
                response = await self.upload()
        assert response.status_code == 503
        assert response.json() == {"detail": "지금 사진을 올리는 사람이 많아요. 잠시 후 다시 올려 주세요."}
        await self.assert_nothing_saved()

    async def test_one_photo_at_a_time_and_waiting_photo_is_not_read(self) -> None:
        # 앞 사진이 점검 중이면 뒤 사진은 점검도 읽기도 하지 않고 기다림 (DB 없이 차례 부분만)
        started, release = threading.Event(), threading.Event()

        def slow_precheck(image_bytes: bytes) -> PrecheckedImage:
            started.set()
            assert release.wait(5)
            return PrecheckedImage(STORED_BYTES, "jpg")

        self.precheck.side_effect = slow_precheck
        uploads = [UploadFile(file=io.BytesIO(b"photo"), size=5) for _ in range(2)]
        read_counts = [0, 0]
        for index, upload in enumerate(uploads):
            original = upload.read

            async def counted(size: int = -1, index: int = index, original: Any = original) -> bytes:
                read_counts[index] += 1
                return await original(size)

            upload.read = counted  # type: ignore[method-assign]
        service = meal_upload.MealUploadService()
        first = asyncio.create_task(service._precheck_and_store(1, uploads[0]))
        try:
            await asyncio.to_thread(started.wait, 5)
            second = asyncio.create_task(service._precheck_and_store(1, uploads[1]))
            await asyncio.sleep(0.2)

            assert self.precheck.call_count == 1
            assert read_counts == [1, 0]  # 기다리는 사진은 아직 메모리로 안 읽음
        finally:
            release.set()  # 중간 assert가 실패해도 점검 스레드가 5초 매달리지 않게
        keys = await asyncio.gather(first, second)
        assert self.precheck.call_count == 2
        assert all(KEY_PATTERN.fullmatch(key) for key in keys)

    async def test_storage_runs_inside_the_slot(self) -> None:
        # R2를 기다리는 저장용 바이트가 프로세스마다 1장 분량을 넘지 않게 저장까지 차례 안에서
        await self.login()
        seen: list[bool] = []
        original_put = meal_storage.put

        def put(user_id: int, image_bytes: bytes, extension: str) -> str:
            seen.append(meal_upload._image_slot._semaphore.locked())
            return original_put(user_id, image_bytes, extension)

        with patch.object(meal_storage, "put", put):
            assert (await self.upload()).status_code == 202
        assert seen == [True]
        assert not meal_upload._image_slot._semaphore.locked()

    async def test_slot_is_released_after_failure(self) -> None:
        await self.login()
        self.precheck.side_effect = MealPrecheckError(BLUR_DETAIL)
        assert (await self.upload()).status_code == 422
        self.precheck.side_effect = None
        # 차례를 안 돌려줬으면 두 번째 요청이 Semaphore에서 계속 기다림 → 시간 초과로 실패하게 (#391 리뷰)
        async with asyncio.timeout(5):
            assert (await self.upload()).status_code == 202


class TestImageSlot(TestCase):
    async def test_waiting_count_limit(self) -> None:
        slot = meal_upload.ImageSlot(max_waiting=1)
        entered = asyncio.Event()

        async def hold_until(release: asyncio.Event) -> None:
            async with slot.hold():
                entered.set()
                await release.wait()

        release = asyncio.Event()
        holder = asyncio.create_task(hold_until(release))
        await entered.wait()
        waiter = asyncio.create_task(hold_until(asyncio.Event()))
        await asyncio.sleep(0)  # 한 명이 기다리는 중
        with self.assertRaises(meal_upload.ImageSlotBusyError):
            async with asyncio.timeout(2), slot.hold():  # 제한이 없으면 기다리다 시간 초과로 실패
                pass
        waiter.cancel()
        release.set()
        await holder
        with contextlib.suppress(asyncio.CancelledError):
            await waiter
        # 취소된 대기자는 셈에서 빠져야 함 → 다시 누가 처리 중일 때 한 명은 기다릴 수 있음
        entered.clear()
        release = asyncio.Event()
        holder = asyncio.create_task(hold_until(release))
        await entered.wait()
        waiter = asyncio.create_task(hold_until(asyncio.Event()))
        await asyncio.sleep(0)
        assert not waiter.done()  # 바쁨으로 바로 끝나지 않고 기다리는 중
        waiter.cancel()
        release.set()
        await holder
        with contextlib.suppress(asyncio.CancelledError):
            await waiter


class TestMealUploadCommitOrder(UploadFixtures, TruncationTestCase):
    """테스트 전체를 감싸는 트랜잭션이 없어야 "커밋됐는지"를 볼 수 있음 → TruncationTestCase."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.set_up_upload()

    async def test_meal_is_committed_before_xadd(self) -> None:
        # XADD 순간에 다른 연결(워커와 같은 처지)에서 행이 보여야 함. 커밋 전이면 워커가 못 보고 ACK → PENDING으로 남음
        await self.login()
        seen: list[tuple[str, str]] = []

        async def other_connection_reads(stream: str, fields: dict[str, str]) -> str:
            task = TaskMessage.model_validate_json(fields["payload"])
            connection = await asyncmy.connect(
                host=config.DB_HOST,
                port=config.DB_PORT,
                user=config.DB_USER,
                password=config.DB_PASSWORD,
                database=TEST_DB_NAME,
            )
            try:
                async with connection.cursor() as cursor:
                    await cursor.execute("SELECT status, task_id FROM meals WHERE id = %s", (task.target_id,))
                    seen.extend(await cursor.fetchall())
            finally:
                connection.close()
            return "1-0"

        self.xadd.side_effect = other_connection_reads
        response = await self.upload()

        assert response.status_code == 202
        assert seen == [("PENDING", response.json()["task_id"])]


def photo_with_exif() -> bytes:
    """GPS와 방향(6 = 시계 방향 90도)이 든 무늬 JPEG 320×240."""
    rng = random.Random(0)
    image = Image.frombytes("RGB", (320, 240), rng.randbytes(320 * 240 * 3))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.IFD.GPSInfo] = {ExifTags.GPS.GPSLatitudeRef: "N", ExifTags.GPS.GPSLatitude: (37.0, 33.0, 0.0)}
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


class TestMealUploadRealPhoto(MealUploadCase):
    async def test_real_photo_is_saved_without_exif_and_upright(self) -> None:
        await self.login()
        original = photo_with_exif()
        assert Image.open(io.BytesIO(original)).getexif().get(ExifTags.IFD.GPSInfo) is not None

        with patch.object(meal_upload, "precheck_meal_image", precheck_meal_image):  # 진짜 사전 점검
            response = await self.upload(original)

        assert response.status_code == 202
        meal = await Meal.get(id=response.json()["meal_id"])
        assert meal.image_url.endswith(".jpg")
        saved = Image.open(self.media_dir / meal.image_url)
        assert saved.size == (240, 320)  # 방향을 픽셀에 적용
        assert len(saved.getexif()) == 0  # GPS, 방향 등 EXIF 없음


class TestMealUploadReviewCases(MealUploadCase):
    async def test_rejected_precheck_does_not_carry_its_exception(self) -> None:
        # 점검 예외의 traceback은 풀어 둔 픽셀 프레임을 잡고 있음 → 422 예외에 붙여 차례 밖으로 들고 나가지 않음
        self.precheck.side_effect = MealPrecheckError(BLUR_DETAIL)
        upload = UploadFile(file=io.BytesIO(b"photo"), size=5)
        with self.assertRaises(HTTPException) as caught:
            await meal_upload.MealUploadService()._precheck_and_store(1, upload)
        assert caught.exception.status_code == 422
        assert caught.exception.__cause__ is None
        assert caught.exception.__context__ is None

    async def test_r2_errors_on_put_are_503(self) -> None:
        await self.login()
        for error in (
            ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject"),
            EndpointConnectionError(endpoint_url="https://example.com"),
        ):
            with patch.object(meal_storage, "put", side_effect=error):
                response = await self.upload()
            assert response.status_code == 503
            assert "code" not in response.json()
        await self.assert_nothing_saved()

    async def test_storage_config_error_is_not_hidden_as_503(self) -> None:
        # 설정 오류는 일시 장애가 아니라 배포 문제 → 500으로 드러나게 (STORAGE_ERRORS에 안 넣음)
        await self.login()
        with (
            patch.object(meal_storage, "put", side_effect=MealStorageConfigError("bad config")),
            self.assertRaises(MealStorageConfigError),
        ):
            await self.upload()
        await self.assert_nothing_saved()

    async def test_photo_cleanup_swallows_any_error(self) -> None:
        # 토큰 인증 통과 → 사진 점검 중 계정이 막힘 → 저장 → 잠금에서 탈퇴 발견 → 정리 delete
        # 정리가 설정 오류로 실패해도 응답은 401 그대로 (500으로 바뀌지 않음)
        user = await self.login()
        with (
            self.deactivated_during_upload(user.id),
            patch.object(meal_storage, "delete", side_effect=MealStorageConfigError("bad config")) as delete,
        ):
            response = await self.upload()

        assert response.status_code == 401
        self.precheck.assert_called_once()  # 인증 단계 401이 아니라 사진 처리까지 온 것
        [stored] = self.stored_files()  # 정리가 실패해서 저장된 사진이 그대로 남음
        delete.assert_called_once_with(stored.relative_to(self.media_dir).as_posix())  # 방금 저장한 그 키로 지우려 함
        assert await Meal.all().count() == 0
        self.xadd.assert_not_awaited()

    async def test_redis_timeout_is_queue_failure(self) -> None:
        await self.login()
        self.xadd.side_effect = RedisTimeoutError()
        response = await self.upload()
        meal = await Meal.get()
        assert response.status_code == 503
        assert response.json()["code"] == "MEAL_QUEUE_FAILED"
        assert (meal.status, meal.task_id) == (MealStatus.FAILED, None)

    async def test_db_error_while_reading_user_after_zero_rows_is_503(self) -> None:
        await self.login()

        async def deleted(stream: str, fields: dict[str, str]) -> None:
            task = TaskMessage.model_validate_json(fields["payload"])
            await Meal.filter(id=task.target_id).delete()
            # 인증(get_request_user도 get_user를 씀)이 끝난 뒤부터만 사용자 조회가 DB 오류
            self.enterContext(
                patch.object(meal_upload.UserRepository, "get_user", side_effect=OperationalError("db down"))
            )
            raise RedisConnectionError()

        self.xadd.side_effect = deleted
        response = await self.upload()
        assert response.status_code == 503
        assert response.json()["code"] == "MEAL_QUEUE_FAILED"

    async def test_failure_logs_have_no_file_name_or_storage_key(self) -> None:
        await self.login()
        self.xadd.side_effect = RedisConnectionError()
        with self.assertLogs(default_logger, level="INFO") as logs:
            response = await self.upload()
        meal = await Meal.get(id=response.json()["meal_id"])
        joined = "\n".join(logs.output)
        assert "식단 작업 등록 실패" in joined
        assert "내 점심" not in joined
        assert meal.image_url not in joined


class TestCreatePending(TestCase):
    async def test_missing_user_creates_nothing(self) -> None:
        eaten_at = datetime(2026, 12, 10, 12, 0, tzinfo=KST)
        meal = await MealRepository().create_pending(999_999, "meals/1/" + "a" * 32 + ".jpg", eaten_at, uuid4())
        assert meal is None
        assert await Meal.all().count() == 0

    async def test_error_before_insert_is_passed_through_as_certain_failure(self) -> None:
        # 행을 넣기 전 오류 = 커밋을 보내지 않음 (롤백 확실) → 원래 예외 그대로
        user = await make_user("create-before@example.com")
        with (
            patch.object(Meal, "create", side_effect=OperationalError("insert failed")),
            self.assertRaises(OperationalError),
        ):
            await MealRepository().create_pending(user.id, PHOTO_KEY, EATEN_AT, uuid4())
        assert await Meal.all().count() == 0

    async def test_error_after_insert_is_commit_uncertain(self) -> None:
        # 행을 넣은 뒤(커밋하거나 연결을 돌려줄 때) 오류 = 커밋됐는지 알 수 없음 → 따로 알림 (meal_id 포함)
        user = await make_user("create-after@example.com")
        task_id = uuid4()
        with (
            patch.object(meal_repository, "in_transaction", commit_then_fail),
            self.assertRaises(MealCommitUncertainError) as caught,
        ):
            await MealRepository().create_pending(user.id, PHOTO_KEY, EATEN_AT, task_id)
        saved = await Meal.get(id=caught.exception.meal_id)  # 이 경우는 실제로 커밋됨
        assert saved.task_id == task_id


PHOTO_KEY = "meals/1/" + "a" * 32 + ".jpg"
EATEN_AT = datetime(2026, 12, 10, 12, 0, tzinfo=KST)


@contextlib.asynccontextmanager
async def commit_then_fail(connection_name: str | None = None) -> AsyncIterator[Any]:
    """커밋까지 한 뒤 예외 (예 : 커밋 뒤 연결을 풀에 돌려주다 실패). 테스트 트랜잭션 안이라 savepoint로 커밋됨."""
    async with in_transaction(connection_name) as connection:
        yield connection
    raise OperationalError("connection lost after commit")


class TestMealUploadCommitUncertain(MealUploadCase):
    """커밋 결과가 불확실하면 사진을 지우지 않음. 커밋 전 실패(롤백 확실)일 때만 지움."""

    async def test_committed_then_error_continues_with_saved_meal(self) -> None:
        # 커밋은 됐는데 그 뒤 예외 → 다시 읽어 행이 있으면 저장된 것이므로 큐 등록까지 계속 (사진은 그대로)
        user = await self.login()
        with (
            patch.object(meal_repository, "in_transaction", commit_then_fail),
            patch.object(meal_storage, "delete") as delete,
        ):
            response = await self.upload()

        assert response.status_code == 202
        meal = await Meal.get(id=response.json()["meal_id"])
        assert (meal.user_id, meal.status) == (user.id, MealStatus.PENDING)
        assert (self.media_dir / meal.image_url).read_bytes() == STORED_BYTES
        delete.assert_not_called()
        [task] = self.sent_tasks()
        assert UUID(task.task_id) == meal.task_id

    async def test_uncertain_and_row_not_found_keeps_photo(self) -> None:
        # 결과를 모르는데 다시 읽어도 행이 없음 → 커밋이 늦게 보이는 것일 수도 있어서 지우지 않음 (500)
        await self.login()
        with (
            patch.object(
                meal_upload.MealRepository, "create_pending", side_effect=MealCommitUncertainError(meal_id=999_999)
            ),
            patch.object(meal_storage, "delete") as delete,
            self.assertLogs(default_logger, level="WARNING") as logs,
            self.assertRaises(MealCommitUncertainError),
        ):
            await self.upload()

        assert len(self.stored_files()) == 1  # 사진은 남음 (고아 사진 정리는 후속 작업)
        delete.assert_not_called()
        self.xadd.assert_not_awaited()
        assert any("사진은 남김" in line for line in logs.output)

    async def test_uncertain_and_recheck_fails_keeps_photo(self) -> None:
        # 다시 읽기마저 DB 오류 → 판단할 근거가 없으니 지우지 않음
        await self.login()
        with (
            patch.object(meal_upload.MealRepository, "create_pending", side_effect=MealCommitUncertainError(meal_id=1)),
            patch.object(meal_upload.MealRepository, "find_with_task", side_effect=OperationalError("db down")),
            patch.object(meal_storage, "delete") as delete,
            self.assertRaises(MealCommitUncertainError),
        ):
            await self.upload()

        assert len(self.stored_files()) == 1
        delete.assert_not_called()
        self.xadd.assert_not_awaited()

    async def test_recheck_ignores_other_users_or_other_task(self) -> None:
        # 다시 읽기는 meal_id·user_id·task_id가 모두 맞아야 "이 요청이 저장한 행"으로 봄
        owner = await make_user("recheck-owner@example.com")
        other = await make_user("recheck-other@example.com")
        task_id = uuid4()
        meal = await Meal.create(user=owner, image_url=PHOTO_KEY, eaten_at=EATEN_AT, task_id=task_id)
        repository = MealRepository()

        assert (await repository.find_with_task(meal.id, owner.id, task_id)) is not None
        assert await repository.find_with_task(meal.id, other.id, task_id) is None
        assert await repository.find_with_task(meal.id, owner.id, uuid4()) is None
