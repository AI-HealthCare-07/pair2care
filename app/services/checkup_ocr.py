"""결과지 인식 사진이나 PDF 올리기, 읽은 값 받기 (api.md 4-6-1, 4-6-2). 읽기는 AI 워커가 함 (4-6-3).

결과지는 이름, 주민번호가 있어서 Redis `ocr:img:{task_id}`에 10분만 두고 저장소에 남기지 않음.
요즘 결과지는 건강in 등에서 PDF로 받는 경우가 많아 PDF도 받음. PDF는 앞부분만 확인하고 여는 건 워커 (API엔 PDF 라이브러리 없음).
비밀번호가 걸린 PDF면 사용자가 넣은 비밀번호를 `ocr:pw:{task_id}`에 같이 두고, 워커가 결과를 쓰면 바로 지움. DB와 로그에 남기지 않음.
읽은 값도 DB에 저장하지 않음 (사용자가 확인한 값만 4-1로 저장).
"""

import asyncio
import io
import json
from datetime import datetime
from typing import Any, Final
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.core import config
from app.core.exceptions import AppError, ErrorCode
from app.core.logger import default_logger as logger
from app.services.meal_precheck import JPEG_ALIASES, MAX_IMAGE_PIXELS, READ_ERRORS, TOO_LARGE_DETAIL
from shared.tasks import KST, STREAM_KEY, TaskMessage, TaskType

OCR_TTL_SEC: Final = 600
DAILY_LIMIT: Final = 10
DAILY_COUNT_TTL_SEC: Final = 2 * 24 * 3600
MAX_IMAGE_BYTES: Final = 10 * 1024 * 1024  # 10-1과 같음
MAX_SIDE_PX: Final = 2000  # 글자를 읽어야 해서 식단(1,280)보다 크게
# 작게 풀 수 없는 형식의 픽셀 상한. 한 장을 처리할 때 늘어나는 메모리가 150MB 안팎이 되게 잰 값 (12/26, 로컬)
#   PNG 약 4~15바이트/픽셀, 투명 WebP 약 23, 프로그레시브 JPEG 약 11. 폰 화면 캡처(약 460만)와 A4 300dpi 스캔(약 870만)은 통과
PNG_MAX_PIXELS: Final = 10_000_000
WEBP_MAX_PIXELS: Final = 5_000_000
PROGRESSIVE_JPEG_MAX_PIXELS: Final = 12_500_000
ALLOWED_FORMATS: Final = frozenset({"JPEG", "PNG", "WEBP"} | JPEG_ALIASES)  # 폰 JPEG는 MPO로 열리기도 함
# 사진 풀기는 CPU, 메모리를 많이 써서 스레드에서 프로세스마다 1장씩 (Uvicorn 워커 3개라 서버 전체 3장, #382 지희 님 리뷰, 식단과 같게)
_NORMALIZE_SLOTS: Final = asyncio.Semaphore(1)
PDF_MAGIC: Final = b"%PDF-"
FORMAT_ERROR: Final = "jpg, png, webp 사진이나 PDF만 올릴 수 있어요."
SIZE_ERROR: Final = "파일은 10MB까지 올릴 수 있어요."
LIMIT_ERROR: Final = "오늘 결과지 인식은 10번까지 할 수 있어요. 직접 입력해 주세요."
QUEUE_ERROR: Final = "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요."
MAX_PDF_PASSWORD_LENGTH: Final = 128
PASSWORD_ERROR: Final = "PDF 비밀번호는 128자까지 넣을 수 있어요."
NOT_FOUND: Final = "결과를 찾을 수 없어요. 사진을 다시 올려 주세요."


def image_key(task_id: str) -> str:
    return f"ocr:img:{task_id}"


def password_key(task_id: str) -> str:
    return f"ocr:pw:{task_id}"


def result_key(task_id: str) -> str:
    return f"ocr:a:{task_id}"


def daily_count_key(user_id: int, now: datetime) -> str:
    return f"ocr:count:{user_id}:{now.astimezone(KST):%Y%m%d}"


def open_redis() -> Redis:
    return Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        socket_connect_timeout=2,
        socket_timeout=2,
        retry=Retry(NoBackoff(), 0),
    )


async def read_upload(image: UploadFile) -> bytes:
    data = await image.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, SIZE_ERROR)
    return data


def _pixel_limit(image: Image.Image) -> int:
    if image.format in ("PNG", "WEBP"):
        return PNG_MAX_PIXELS if image.format == "PNG" else WEBP_MAX_PIXELS
    return PROGRESSIVE_JPEG_MAX_PIXELS if image.info.get("progressive") else MAX_IMAGE_PIXELS


def normalize_upload(data: bytes) -> bytes:
    """PDF는 그대로. 사진은 방향을 바로잡고 긴 변 2,000px 아래로 줄여 jpg로 다시 씀 (GPS 같은 EXIF가 빠짐). 열 수 없으면 422."""
    if data.startswith(PDF_MAGIC):
        return data
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as opened:
            if opened.format not in ALLOWED_FORMATS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FORMAT_ERROR)
            # 파일은 작아도 풀면 픽셀이 수억 개인 PNG가 있어서 헤더 크기로 먼저 막음 (식단 사전 점검과 같은 6,000만, #382 지희 님 리뷰)
            width, height = opened.size
            if width * height > MAX_IMAGE_PIXELS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FORMAT_ERROR)
            if width * height > _pixel_limit(opened):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, TOO_LARGE_DETAIL)
            opened.draft(
                "RGB", (MAX_SIDE_PX, MAX_SIDE_PX)
            )  # JPEG는 긴 변 2,000 이상으로만 작게 풂 (다른 형식은 그대로)
            opened.load()
            # RGBA로 바꾸면 한 벌이 더 생기니 먼저 줄임. 투명색을 따로 적어 둔 사진은 줄이면 그 색이 섞여서 바꾼 뒤에 줄임
            if opened.mode in ("RGB", "RGBA", "L") and "transparency" not in opened.info:
                opened.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
            picture = ImageOps.exif_transpose(opened).convert("RGBA")
    except READ_ERRORS as exc:  # 픽셀 폭탄도 422 (#382 CodeRabbit)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FORMAT_ERROR) from exc
    picture.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
    # 투명 PNG를 바로 RGB로 바꾸면 바탕이 검어져 검은 글자를 못 읽음 → 줄인 뒤 흰 바탕에 합침 (#392 CodeRabbit)
    picture = Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture).convert("RGB")
    out = io.BytesIO()
    picture.save(out, format="JPEG", quality=90)
    return out.getvalue()


class CheckupOcrService:
    async def upload(self, user_id: int, image: UploadFile, pdf_password: str | None = None) -> dict[str, Any]:
        # Form(max_length=)로 막으면 422 본문에 넣은 비밀번호가 그대로 실려서 직접 봄
        if pdf_password and len(pdf_password) > MAX_PDF_PASSWORD_LENGTH:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, PASSWORD_ERROR)
        data = await read_upload(image)
        await self._check_limit(
            daily_count_key(user_id, datetime.now(KST))
        )  # 한도 넘은 요청이 사진 풀기를 차지하지 않게
        async with _NORMALIZE_SLOTS:
            document = await run_in_threadpool(normalize_upload, data)
        task_id = str(uuid4())
        now = datetime.now(KST)  # 하루 횟수 날짜와 작업 created_at을 같은 시각으로 (자정에 갈리지 않게)
        count_key = daily_count_key(user_id, now)
        is_counted = False
        try:
            async with open_redis() as redis:
                # 먼저 올리고 넘으면 되돌림 (동시에 와도 11번째부터 막힘)
                count = await redis.incr(count_key)
                is_counted = True
                if count == 1:
                    await redis.expire(count_key, DAILY_COUNT_TTL_SEC)
                if count > DAILY_LIMIT:
                    await redis.decr(count_key)
                    is_counted = False
                    raise AppError(status.HTTP_429_TOO_MANY_REQUESTS, LIMIT_ERROR, ErrorCode.CHECKUP_OCR_DAILY_LIMIT)
                await redis.set(image_key(task_id), document, ex=OCR_TTL_SEC)
                if pdf_password:
                    await redis.set(password_key(task_id), pdf_password, ex=OCR_TTL_SEC)
                await redis.set(
                    result_key(task_id), json.dumps({"user_id": user_id, "status": "PENDING"}), ex=OCR_TTL_SEC
                )
                task = TaskMessage(
                    task_id=task_id, task_type=TaskType.CHECKUP_OCR, user_id=user_id, target_id=0, created_at=now
                )
                await redis.xadd(STREAM_KEY, {"payload": task.model_dump_json()})
        except RedisError as exc:
            await self._cleanup(task_id, count_key if is_counted else None)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, QUEUE_ERROR) from exc
        return {"task_id": task_id, "status": "PENDING"}

    @staticmethod
    async def _check_limit(count_key: str) -> None:
        # 미리 보기만 함. 실제로 세는 건 아래 incr (동시 요청은 거기서 막힘)
        try:
            async with open_redis() as redis:
                count = await redis.get(count_key)
        except RedisError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, QUEUE_ERROR) from exc
        if count is not None and int(count) >= DAILY_LIMIT:
            raise AppError(status.HTTP_429_TOO_MANY_REQUESTS, LIMIT_ERROR, ErrorCode.CHECKUP_OCR_DAILY_LIMIT)

    @staticmethod
    async def _cleanup(task_id: str, count_key: str | None) -> None:
        # 키 삭제와 횟수 되돌리기를 따로 시도 (#379 CodeRabbit과 같은 규칙). 사진 키는 TTL 10분이 안전장치
        try:
            async with open_redis() as redis:
                await redis.delete(image_key(task_id), password_key(task_id), result_key(task_id))
        except RedisError:
            logger.warning("결과지 인식 키 정리 실패 (task_id=%s), TTL 10분 뒤 지워짐", task_id)
        if count_key is None:
            return
        try:
            async with open_redis() as redis:
                await redis.decr(count_key)
        except RedisError:
            logger.warning("결과지 인식 하루 횟수 되돌리기 실패 (task_id=%s)", task_id)

    async def get_result(self, user_id: int, task_id: str) -> dict[str, Any]:
        try:
            async with open_redis() as redis:
                raw = await redis.get(result_key(task_id))
        except RedisError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, QUEUE_ERROR) from exc
        stored = json.loads(raw) if raw else None
        if stored is None or stored.get("user_id") != user_id:  # 지났거나 남의 것은 같은 404
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
        return {
            "task_id": task_id,
            "status": stored["status"],
            "values": stored.get("values"),
            "needs_check": stored.get("needs_check", []),
            "found_count": stored.get("found_count", 0),
            "reason": stored.get("reason"),
        }
