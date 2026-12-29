"""10-1 사진 올리기 (api.md 10-1). 크기 → 먹은 시간 → [차례] 사전 점검 → 저장 [차례 끝] → 식단 커밋 → 큐 등록.

- 차례(ImageSlot) : Uvicorn 프로세스마다 한 번에 1장. 사전 점검(CPU, PNG·WebP는 메모리가 픽셀 수에 비례)과
  R2 저장(저장용 바이트를 들고 기다림)을 같은 차례 안에서 해서 프로세스마다 메모리가 1장 분량을 넘지 않음.
  기다리는 동안은 사진을 읽지 않음 (Starlette가 1MB 넘는 업로드는 디스크 임시 파일에 둠)
- 큐 등록은 식단 커밋 뒤 (커밋 전에 넣으면 워커가 행을 못 보고 ACK → PENDING으로 남음)
- 로그에는 meal_id·task_id·오류 종류만. 파일 이름, 저장 키, 사진 바이트는 남기지 않음
- 사진 정리는 식단 커밋이 안 된 게 확실할 때만 (행을 넣기 전 실패, 탈퇴). 커밋 결과가 불확실하면 지우지 않음
- 한계 : 서버 종료 등으로 요청이 취소되거나 커밋 결과가 불확실하면 방금 올린 사진이 남을 수 있음.
  지금 앱에는 연결 끊김으로 요청을 취소하는 미들웨어가 없음. 남은 사진은 고아 사진 정리 작업(후속 과제) 대상
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Final
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from tortoise.exceptions import BaseORMException

from app.core import config
from app.core import default_logger as logger
from app.core.exceptions import AppError, ErrorCode
from app.dtos.meals import MealQueued
from app.models.meals import Meal, MealStatus
from app.repositories.meal_repository import MealCommitUncertainError, MealRepository
from app.repositories.user_repository import UserRepository
from app.services import meal_storage
from app.services.events import redis_client
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst
from app.services.meal_precheck import MealPrecheckError, PrecheckedImage, precheck_meal_image
from app.services.meals import FUTURE_EATEN_AT_DETAIL
from shared.tasks import STREAM_KEY, TaskMessage, TaskType

MAX_IMAGE_BYTES: Final = 10 * 1024 * 1024  # 프론트 MealsPage와 같은 값 (nginx는 머리말 여유로 11MB)
# 프로세스마다 차례를 기다릴 수 있는 요청 수 [후보값]. 넘으면 바로 503 (기다리는 요청마다 메모리 최대 약 1MiB)
MAX_WAITING_UPLOADS: Final = 5

# 사진마다 분류와 추천(LLM)이 돌아서 사람마다 하루 상한을 둠. 지워도 되돌리지 않음 (12/26)
DAILY_LIMIT: Final = 20
DAILY_COUNT_TTL_SECONDS: Final = 2 * 24 * 3600

DAILY_LIMIT_DETAIL: Final = f"식단 사진은 하루에 {DAILY_LIMIT}장까지 올릴 수 있어요. 내일 다시 올려 주세요."
IMAGE_TOO_LARGE_DETAIL: Final = "사진은 10MB까지 올릴 수 있어요."
BUSY_DETAIL: Final = "지금 사진을 올리는 사람이 많아요. 잠시 후 다시 올려 주세요."
STORAGE_FAILED_DETAIL: Final = "사진을 저장하지 못했어요. 잠시 후 다시 올려 주세요."
QUEUE_FAILED_DETAIL: Final = "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요."  # 11-5와 같은 문구
MEAL_GONE_DETAIL: Final = "식단 기록이 지워졌어요."
MEAL_CHANGED_DETAIL: Final = "식단 상태가 바뀌었어요. 목록을 다시 불러와 주세요."
INACTIVE_USER_DETAIL: Final = "Authenticate Failed."  # get_request_user와 같은 401 문구

UPLOADING_KEY_PREFIX: Final = "meal_uploading:"  # Redis 키 meal_uploading:<user_id>, 올리는 중인 요청마다 하나
UPLOADING_STALE_SECONDS: Final = 10 * 60  # 서버가 꺼져 못 지운 표시는 이 시간 뒤 무시
UPLOADING_REFRESH_SECONDS: Final = 60  # 올리는 동안 이 간격으로 표시를 새로 써서 오래 걸려도 무시되지 않게

# 저장소 오류 : 로컬은 OSError, R2는 boto 오류. 설정 오류(MealStorageConfigError)는 잡지 않음 → 500
STORAGE_ERRORS: Final = (OSError, BotoCoreError, ClientError)


class ImageSlotBusyError(Exception):
    """차례를 기다리는 요청이 이미 MAX_WAITING_UPLOADS개."""


class ImageSlot:
    """한 번에 1장 + 기다리는 수 제한. Semaphore는 처음 기다리는 이벤트 루프에 묶임 (프로세스마다 루프 하나라 운영은 괜찮음)."""

    def __init__(self, max_waiting: int = MAX_WAITING_UPLOADS) -> None:
        self._semaphore = asyncio.Semaphore(1)
        self._max_waiting = max_waiting
        self._waiting_count = 0

    @asynccontextmanager
    async def hold(self) -> AsyncIterator[None]:
        if self._semaphore.locked() and self._waiting_count >= self._max_waiting:
            raise ImageSlotBusyError
        self._waiting_count += 1
        try:
            await self._semaphore.acquire()
        finally:
            self._waiting_count -= 1
        try:
            yield
        finally:
            self._semaphore.release()


_image_slot = ImageSlot()


def requested_eaten_at(eaten_at: datetime | None) -> datetime:
    """없으면 지금(KST). 시간대가 없으면 KST로 봄. 미래면 422 (10-5와 같은 문구, #347 규칙)."""
    now = datetime.now(KST)
    if eaten_at is None:
        return now
    # 미래 판정은 KST로 바꾸기 전에 (시간대 있는 값끼리는 바꾸지 않아도 비교됨).
    # 9999-12-31T23:59:59Z처럼 KST로 바꾸면 9999년을 넘는 값도 OverflowError 없이 미래 422 (#391 리뷰)
    if (eaten_at if eaten_at.tzinfo is not None else eaten_at.replace(tzinfo=KST)) > now:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=FUTURE_EATEN_AT_DETAIL)
    try:
        return as_kst(eaten_at)
    except OverflowError as error:
        # 0001-01-01T00:00:00+14:00처럼 미래는 아니지만 KST로 나타낼 수 없는 값 → 날짜 형식 오류와 같은 FastAPI 기본 422
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "eaten_at"),
                    "msg": "먹은 시간을 나타낼 수 없어요.",
                    "input": None,
                }
            ]
        ) from error


def image_too_large() -> HTTPException:
    return HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=IMAGE_TOO_LARGE_DETAIL)


def queue_failed(meal_id: int) -> AppError:
    """503 {detail, code, meal_id} 같은 높이 (AppError extra)."""
    return AppError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        QUEUE_FAILED_DETAIL,
        ErrorCode.MEAL_QUEUE_FAILED,
        extra={"meal_id": meal_id},
    )


async def enqueue(task: TaskMessage) -> None:
    """ai:tasks에 XADD. 추천(11-5)과 같은 설정 : 2초 제한, 재시도 없음 (시간 초과 때 두 번 들어가지 않게)."""
    async with Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        socket_connect_timeout=2,
        socket_timeout=2,
        retry=Retry(NoBackoff(), 0),
    ) as redis:
        await redis.xadd(STREAM_KEY, {"payload": task.model_dump_json()})


async def run_precheck(image_bytes: bytes) -> PrecheckedImage | str:
    """사전 점검. 걸리면 예외 대신 문구를 돌려줌.

    MealPrecheckError의 traceback은 점검 함수 프레임(풀어 둔 픽셀, PNG·WebP면 한 장 예산만큼)을 잡고 있음.
    예외를 차례 밖으로 들고 나가면 차례를 놓은 뒤에도 그 메모리가 응답이 끝날 때까지 남아서 다음 사진과 겹침
    → 여기서 문구만 꺼내고 예외는 버림 (except가 끝나면 error 이름이 지워짐)
    """
    try:
        return await run_in_threadpool(precheck_meal_image, image_bytes)
    except MealPrecheckError as error:
        return error.detail


async def delete_quietly(key: str) -> None:
    """방금 올린 사진 정리. 정리라서 어떤 오류든 경고 로그만 (남은 사진은 정리 작업 대상, 키는 로그에 안 남김)."""
    try:
        await run_in_threadpool(meal_storage.delete, key)
    except Exception as error:
        logger.warning("식단 사진 정리 실패: %s", type(error).__name__)


async def _store(user_id: int, image: PrecheckedImage) -> str:
    """사진 저장. 취소해도 저장 스레드는 못 멈춤 → 끝날 때까지 기다린 뒤 취소 (그동안 mark_uploading이 표시를 새로 씀)."""
    storing = asyncio.create_task(run_in_threadpool(meal_storage.put, user_id, image.image_bytes, image.extension))
    cancelled: asyncio.CancelledError | None = None
    while not storing.done():
        try:
            await asyncio.wait([storing])
        except asyncio.CancelledError as error:
            cancelled = error
    if cancelled is not None:
        if not storing.cancelled() and (failure := storing.exception()) is not None:
            logger.warning("취소된 식단 사진 저장 실패: %s", type(failure).__name__)
        raise cancelled
    return storing.result()


async def _write_mark(key: str, upload_id: str) -> None:
    async with redis_client() as redis:
        await redis.zadd(key, {upload_id: time.time()})
        await redis.expire(key, UPLOADING_STALE_SECONDS)


async def _keep_mark(key: str, upload_id: str) -> None:
    """올리는 동안 표시를 새로 씀. 한 번 실패해도 다음 차례에 다시 (Redis가 새로 떠서 표시가 사라져도 되살아남)."""
    while True:
        await asyncio.sleep(UPLOADING_REFRESH_SECONDS)
        try:
            async with asyncio.timeout(UPLOADING_REFRESH_SECONDS):
                await _write_mark(key, upload_id)
        except (RedisError, TimeoutError) as error:
            logger.warning("식단 사진 업로드 표시 갱신 실패: %s", type(error).__name__)


@asynccontextmanager
async def mark_uploading(user_id: int) -> AsyncIterator[None]:
    """사진을 올리는 동안 Redis에 표시. 계정 삭제가 이 표시가 없어질 때까지 완료 처리를 미룸 (api.md 14-6)."""
    key, upload_id = f"{UPLOADING_KEY_PREFIX}{user_id}", uuid4().hex
    try:
        await _write_mark(key, upload_id)
    except RedisError as error:
        logger.warning("식단 사진 업로드 표시 실패: %s", type(error).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=STORAGE_FAILED_DETAIL) from error
    keeper = asyncio.create_task(_keep_mark(key, upload_id))
    is_cancelled = False
    try:
        yield
    except asyncio.CancelledError:
        is_cancelled = True
        raise
    finally:
        keeper.cancel()
        await asyncio.wait([keeper])  # 지운 뒤에 다시 쓰지 않게 끝난 것을 보고 지움
        try:
            # 저장은 _store가 끝까지 기다리지만, 서버 종료로 그 기다림까지 끊길 때를 대비해 취소되면 표시를 남김
            # → UPLOADING_STALE_SECONDS 동안 삭제 완료를 미룸
            if not is_cancelled:
                async with redis_client() as redis:
                    await redis.zrem(key, upload_id)
        except RedisError as error:  # 못 지워도 UPLOADING_STALE_SECONDS 뒤에는 안 셈
            logger.warning("식단 사진 업로드 표시 지우기 실패: %s", type(error).__name__)


async def is_uploading(user_id: int) -> bool:
    async with redis_client() as redis:
        started_after = time.time() - UPLOADING_STALE_SECONDS
        return bool(await redis.zcount(f"{UPLOADING_KEY_PREFIX}{user_id}", started_after, "+inf"))


def daily_count_key(user_id: int, now: datetime) -> str:
    return f"meal_upload:count:{user_id}:{now.astimezone(KST):%Y%m%d}"


@asynccontextmanager
async def count_daily_upload(user_id: int) -> AsyncIterator[None]:
    """하루 횟수를 먼저 세고 시작함 (동시에 와도 21번째부터 막힘). 올리지 못했으면 되돌림."""
    key = daily_count_key(user_id, datetime.now(KST))  # 올리는 사이 자정이 지나도 센 날에서 되돌리게 한 번만 정함
    try:
        async with redis_client() as redis:
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, DAILY_COUNT_TTL_SECONDS)
                count, _ = await pipe.execute()
    except RedisError as error:
        logger.warning("식단 사진 하루 횟수 세기 실패: %s", type(error).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=STORAGE_FAILED_DETAIL) from error
    try:
        if count > DAILY_LIMIT:
            raise AppError(status.HTTP_429_TOO_MANY_REQUESTS, DAILY_LIMIT_DETAIL, ErrorCode.MEAL_UPLOAD_DAILY_LIMIT)
        yield
    except Exception:
        try:
            async with redis_client() as redis:
                await redis.decr(key)
        except RedisError as error:
            logger.warning("식단 사진 하루 횟수 되돌리기 실패: %s", type(error).__name__)
        raise


class MealUploadService:
    def __init__(self) -> None:
        self._meals = MealRepository()
        self._users = UserRepository()

    async def upload(self, user_id: int, image: UploadFile, eaten_at: datetime | None) -> dict[str, Any]:
        if image.size is not None and image.size > MAX_IMAGE_BYTES:
            raise image_too_large()
        eaten_at_kst = requested_eaten_at(eaten_at)
        async with mark_uploading(user_id):
            # 표시한 뒤 읽어야 함 : 계정 삭제는 반대로 "막기 → 표시 확인" 순서라, 둘 중 하나는 반드시 상대를 봄
            user = await self._users.get_user(user_id)
            if user is None or not user.is_active:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INACTIVE_USER_DETAIL)
            async with count_daily_upload(user_id):
                return await self._upload(user_id, image, eaten_at_kst)

    async def _upload(self, user_id: int, image: UploadFile, eaten_at_kst: datetime) -> dict[str, Any]:
        key = await self._precheck_and_store(user_id, image)
        task_id = uuid4()
        try:
            meal = await self._meals.create_pending(user_id, key, eaten_at_kst, task_id)
        except MealCommitUncertainError as error:
            meal = await self._saved_meal_or_raise(error, user_id, task_id)
        except Exception:
            await delete_quietly(key)  # 행을 넣기 전 실패 = 롤백 확실 → 이때만 사진을 지움
            raise
        if meal is None:  # 잠근 뒤 보니 탈퇴 → 사진만 지우고 401
            await delete_quietly(key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INACTIVE_USER_DETAIL)
        task = TaskMessage(task_id=str(task_id), task_type=TaskType.MEAL_CLASSIFY, user_id=user_id, target_id=meal.id)
        try:
            await enqueue(task)
        except RedisError as error:
            logger.warning("식단 작업 등록 실패: meal_id=%s task_id=%s %s", meal.id, task_id, type(error).__name__)
            return await self._after_queue_failed(meal.id, user_id, task_id)
        logger.info("식단 작업 등록: meal_id=%s task_id=%s", meal.id, task_id)
        return MealQueued(meal_id=meal.id, task_id=str(task_id), status=MealStatus.PENDING).model_dump(mode="json")

    async def _precheck_and_store(self, user_id: int, image: UploadFile) -> str:
        """차례 안에서 사진을 읽고(최대 10MB + 1바이트) 사전 점검 → 저장. 저장 키를 돌려줌."""
        try:
            async with _image_slot.hold():
                image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
                if len(image_bytes) > MAX_IMAGE_BYTES:
                    raise image_too_large()
                prechecked = await run_precheck(image_bytes)
                del image_bytes  # 원본은 여기서 버리고 저장용 바이트만 들고 감
                if isinstance(prechecked, str):
                    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=prechecked)
                try:
                    return await _store(user_id, prechecked)
                except STORAGE_ERRORS as error:
                    logger.warning("식단 사진 저장 실패: %s", type(error).__name__)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=STORAGE_FAILED_DETAIL
                    ) from error
        except ImageSlotBusyError as error:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=BUSY_DETAIL) from error

    async def _saved_meal_or_raise(self, error: MealCommitUncertainError, user_id: int, task_id: UUID) -> Meal:
        """커밋 결과가 불확실할 때. 사진은 어떤 경우에도 지우지 않음 (커밋된 식단의 사진을 지우면 되돌릴 수 없음).

        - 다시 읽어 이 요청의 행이 있으면 커밋된 것 → 그 행으로 큐 등록까지 계속
        - 행이 없거나 다시 읽기도 실패하면 판단 근거가 없음 → 사진은 남기고 원래 오류(500). 남은 사진은 정리 작업(후속) 대상
        """
        try:
            meal = await self._meals.find_with_task(error.meal_id, user_id, task_id)
        except BaseORMException as read_error:
            logger.warning(
                "식단 커밋 결과 확인 실패, 사진은 남김: meal_id=%s %s", error.meal_id, type(read_error).__name__
            )
            raise error from read_error
        if meal is None:
            logger.warning("식단 커밋 결과를 알 수 없음, 사진은 남김: meal_id=%s", error.meal_id)
            raise error
        logger.warning("식단 커밋 뒤 오류였지만 저장 확인, 계속 진행: meal_id=%s", meal.id)
        return meal

    async def _after_queue_failed(self, meal_id: int, user_id: int, task_id: UUID) -> dict[str, Any]:
        """이 요청의 작업이 아직 PENDING이면 FAILED로 바꾸고 503. 0행이면 다시 읽어서 나눔 (api.md 10-1 0행 표)."""
        try:
            if await self._meals.mark_queue_failed(meal_id, user_id, task_id):
                raise queue_failed(meal_id)
            current = await self._meals.get_owned(meal_id, user_id)
            user = await self._users.get_user(user_id) if current is None else None
        except BaseORMException as error:
            # PENDING으로 남을 수 있음 → 프론트는 10-4로 FAILED인지 보고 10-6
            logger.warning("식단 큐 실패 처리 중 DB 오류: meal_id=%s %s", meal_id, type(error).__name__)
            raise queue_failed(meal_id) from error
        if current is None:
            if user is None or not user.is_active:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INACTIVE_USER_DETAIL)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MEAL_GONE_DETAIL)
        if current.task_id == task_id:  # 등록은 됐고 워커가 이미 가져감 (Redis 응답만 잃음)
            return MealQueued(meal_id=meal_id, task_id=str(task_id), status=current.status).model_dump(mode="json")
        if current.task_id is not None:  # 다른 작업으로 바뀜 → 이 요청의 성공으로 보지 않음
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MEAL_CHANGED_DETAIL)
        raise queue_failed(meal_id)
