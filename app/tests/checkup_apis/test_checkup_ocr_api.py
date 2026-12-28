"""4-6 결과지 인식 : 사진 올리기 → Redis Stream → 워커 → 읽은 값 받기 (CLOVA, LLM은 스텁, 가상 결과지)."""

import asyncio
import io
import json
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from PIL import Image
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.exceptions import ConnectionError as RedisConnectionError
from tortoise.contrib.test import TruncationTestCase

from ai_worker.main import ensure_group, process_message
from ai_worker.tests.test_ocr_pipeline import ROWS, FakeExtractor, FakeReader, text_pdf
from app.core import config
from app.main import app
from app.models.llm_usage_logs import LlmFeature, LlmUsageLog
from app.models.users import User
from app.services.checkup_ocr import (
    DAILY_LIMIT,
    MAX_IMAGE_BYTES,
    daily_count_key,
    image_key,
    normalize_upload,
    password_key,
    result_key,
)
from app.services.meal_precheck import TOO_LARGE_DETAIL
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from shared.tasks import GROUP_NAME, KST, RESULT_CHANNEL, STREAM_KEY, TaskMessage, TaskType

OCR = "/api/v1/checkup-records/ocr"
EMAIL = "ocr@example.com"


def jpeg(size: tuple[int, int] = (300, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format="JPEG")
    return out.getvalue()


class TestCheckupOcr(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        self.client.headers["Authorization"] = await self.login(EMAIL)
        self.user = await User.get(email=EMAIL)
        self.redis = await self.enterAsyncContext(Redis(host=config.REDIS_HOST, port=config.REDIS_PORT))
        await ensure_group(self.redis)
        self.count_key = daily_count_key(self.user.id, datetime.now(KST))
        await self.redis.delete(self.count_key)
        self.task_ids: list[str] = []

    async def asyncTearDown(self) -> None:
        await self.redis.delete(self.count_key)
        for task_id in self.task_ids:  # 사진, 결과 키를 남기지 않음 (TTL 10분 전에 다음 실행과 안 섞이게)
            await self.redis.delete(image_key(task_id), password_key(task_id), result_key(task_id))
        await super().asyncTearDown()

    async def login(self, email: str) -> str:
        assert (await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))).status_code == 201
        login = await self.client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        return f"Bearer {login.json()['access_token']}"

    async def upload(
        self, data: bytes, name: str = "sheet.jpg", content_type: str = "image/jpeg", pdf_password: str | None = None
    ) -> tuple[str, bytes, dict[bytes, bytes]]:
        response = await self.client.post(
            OCR,
            files={"image": (name, data, content_type)},
            data={"pdf_password": pdf_password} if pdf_password else None,
        )
        assert response.status_code == 202, response.text
        task_id = response.json()["task_id"]
        self.task_ids.append(task_id)
        # 다른 테스트가 남긴 메시지는 건너뛰고 이 사진의 메시지를 찾음
        while True:
            streams = await self.redis.xreadgroup(GROUP_NAME, "ocr-test", {STREAM_KEY: ">"}, count=1, block=2000)
            assert streams
            message_id, fields = streams[0][1][0]
            if json.loads(fields[b"payload"])["task_id"] == task_id:
                return task_id, message_id, fields
            await self.redis.xack(STREAM_KEY, GROUP_NAME, message_id)

    async def process(self, message_id: bytes, fields: dict[bytes, bytes], reader: object, extractor: object) -> str:
        decoded = {key.decode(): value.decode() for key, value in fields.items()}
        with (
            patch("ai_worker.tasks.ocr_runner.ClovaReader", return_value=reader),
            patch("ai_worker.tasks.ocr_runner.AnthropicExtractor", return_value=extractor),
        ):
            async with Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, decode_responses=True) as redis:
                async with redis.pubsub() as results:
                    await results.subscribe(RESULT_CHANNEL)
                    await process_message(redis, message_id.decode(), decoded)
                    async with asyncio.timeout(3):
                        async for event in results.listen():
                            if event["type"] == "message":
                                return str(json.loads(event["data"])["status"])
        raise AssertionError("발행 없음")

    async def test_upload_read_and_result(self) -> None:
        task_id, message_id, fields = await self.upload(jpeg((2400, 1200)))
        task = TaskMessage.model_validate_json(fields[b"payload"])
        assert (task.task_type, task.user_id, task.target_id) == (TaskType.CHECKUP_OCR, self.user.id, 0)
        stored = await self.redis.get(image_key(task_id))
        assert stored is not None and max(Image.open(io.BytesIO(stored)).size) == 2000  # 줄여서 jpg로
        assert 0 < await self.redis.ttl(image_key(task_id)) <= 600

        pending = (await self.client.get(f"{OCR}/{task_id}")).json()
        assert (pending["status"], pending["values"]) == ("PENDING", None)

        llm = {"checked_on": "2026-11-20", "systolic_bp": 134, "diastolic_bp": 86, "fasting_glucose": 108}
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor(llm)) == "COMPLETED"
        body = (await self.client.get(f"{OCR}/{task_id}")).json()
        assert body["status"] == "COMPLETED" and body["found_count"] == 8
        assert body["values"]["systolic_bp"] == 134 and body["values"]["hba1c"] == 5.8
        assert body["values"]["checked_on"] == "2026-11-20"
        assert set(body["needs_check"]) == {"waist_cm", "triglyceride", "hdl_cholesterol", "hba1c"}  # LLM이 빠뜨린 칸
        assert await self.redis.exists(image_key(task_id)) == 0  # 사진은 읽자마자 지움
        logs = await LlmUsageLog.filter(user_id=self.user.id)
        assert [(log.feature, log.is_success) for log in logs] == [(LlmFeature.CHECKUP_OCR, True)]

    async def test_redelivered_completed_task_keeps_result(self) -> None:
        # 결과를 쓰고 ACK 전에 멈춰 같은 메시지가 다시 와도 끝난 결과와 횟수를 건드리지 않음 (#382 CodeRabbit)
        task_id, message_id, fields = await self.upload(jpeg())
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
        assert (await self.client.get(f"{OCR}/{task_id}")).json()["found_count"] == 8
        assert await self.redis.get(self.count_key) == b"1"

    async def test_pixel_bomb_is_422(self) -> None:
        with patch("app.services.checkup_ocr.Image.open", side_effect=Image.DecompressionBombError("too many pixels")):
            response = await self.client.post(OCR, files={"image": ("s.png", jpeg(), "image/png")})
        assert response.status_code == 422

    async def test_too_many_pixels_is_422_and_big_photo_is_shrunk(self) -> None:
        # 헤더 픽셀 수로 먼저 막음 (#382 지희 님 리뷰). 상한을 작게 바꿔 확인
        with patch("app.services.checkup_ocr.MAX_IMAGE_PIXELS", 300 * 200 - 1):
            response = await self.client.post(OCR, files={"image": ("s.jpg", jpeg(), "image/jpeg")})
        assert response.status_code == 422
        response = await self.client.post(OCR, files={"image": ("big.jpg", jpeg((4200, 3000)), "image/jpeg")})
        assert response.status_code == 202
        stored = await self.redis.get(f"ocr:img:{response.json()['task_id']}")
        with Image.open(io.BytesIO(stored)) as picture:
            assert max(picture.size) <= 2000

    async def test_pdf_is_kept_as_is_and_read(self) -> None:
        pdf = text_pdf(ROWS)
        task_id, message_id, fields = await self.upload(pdf, "result.pdf", "application/pdf")
        assert await self.redis.get(image_key(task_id)) == pdf  # PDF는 다시 쓰지 않고 그대로
        reader = FakeReader([])
        reader.read = AsyncMock(side_effect=AssertionError("텍스트 PDF는 OCR 안 씀"))  # type: ignore[method-assign]
        assert await self.process(message_id, fields, reader, FakeExtractor({})) == "COMPLETED"
        body = (await self.client.get(f"{OCR}/{task_id}")).json()
        assert body["found_count"] == 8 and body["reason"] is None

    async def test_locked_pdf_reason_and_count_back(self) -> None:
        import fitz  # type: ignore[import-untyped]

        locked = fitz.open(stream=text_pdf(ROWS), filetype="pdf").tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="owner"
        )
        task_id, message_id, fields = await self.upload(bytes(locked), "locked.pdf", "application/pdf")
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
        body = (await self.client.get(f"{OCR}/{task_id}")).json()
        assert (body["reason"], body["found_count"]) == ("PDF_LOCKED", 0)
        assert await self.redis.get(self.count_key) == b"0"  # 열지도 못한 PDF는 하루 횟수에서 뺌

    async def test_count_is_given_back_once_when_reply_is_lost(self) -> None:
        """Redis가 처리하고 응답만 잃어도 하루 횟수는 한 번만 되돌림 (#669 CodeRabbit)"""
        import fitz  # type: ignore[import-untyped]

        locked = fitz.open(stream=text_pdf(ROWS), filetype="pdf").tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="owner"
        )
        _, message_id, fields = await self.upload(bytes(locked), "locked.pdf", "application/pdf")
        run = Pipeline._execute_transaction
        lost: list[bool] = []

        async def lose_first_reply(pipe: Pipeline, *args: object) -> object:
            done = await run(pipe, *args)  # type: ignore[arg-type]
            if not lost:
                lost.append(True)
                raise RedisConnectionError("응답을 잃음")
            return done

        with patch.object(Pipeline, "_execute_transaction", lose_first_reply):
            assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
        assert lost and await self.redis.get(self.count_key) == b"0"

    async def test_pdf_password_opens_and_is_removed(self) -> None:
        import fitz  # type: ignore[import-untyped]

        locked = bytes(
            fitz.open(stream=text_pdf(ROWS), filetype="pdf").tobytes(
                encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="right-password", owner_pw="owner"
            )
        )
        for password, reason, found, count in (
            ("wrong-password", "PDF_WRONG_PASSWORD", 0, b"0"),
            ("right-password", None, 8, b"1"),
        ):
            task_id, message_id, fields = await self.upload(locked, "locked.pdf", "application/pdf", password)
            assert password not in fields[b"payload"].decode()  # 큐 메시지에는 비밀번호가 없음
            assert 0 < await self.redis.ttl(password_key(task_id)) <= 600
            assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
            body = (await self.client.get(f"{OCR}/{task_id}")).json()
            assert (body["reason"], body["found_count"]) == (reason, found)
            assert await self.redis.exists(password_key(task_id), image_key(task_id)) == 0
            assert await self.redis.get(self.count_key) == count
        # 결과를 쓰고 지우기 전에 멈춰 다시 온 작업 : 다시 읽지 않고 비밀번호만 지움
        await self.redis.set(password_key(task_id), "right-password", ex=600)
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "COMPLETED"
        assert await self.redis.exists(password_key(task_id)) == 0
        assert await self.redis.get(self.count_key) == b"1"

    async def test_too_long_pdf_password_is_422_without_echo(self) -> None:
        response = await self.client.post(
            OCR, files={"image": ("a.pdf", text_pdf(ROWS), "application/pdf")}, data={"pdf_password": "z" * 129}
        )
        assert response.status_code == 422 and "zzz" not in response.text

    async def test_wrong_file_is_422_and_too_big_is_413(self) -> None:
        bad = await self.client.post(OCR, files={"image": ("a.txt", b"not image", "text/plain")})
        assert bad.status_code == 422
        gif = io.BytesIO()
        Image.new("RGB", (10, 10)).save(gif, format="GIF")
        assert (await self.client.post(OCR, files={"image": ("a.gif", gif.getvalue(), "image/gif")})).status_code == 422
        big = await self.client.post(OCR, files={"image": ("big.jpg", b"0" * (MAX_IMAGE_BYTES + 1), "image/jpeg")})
        assert big.status_code == 413
        assert await self.redis.get(self.count_key) is None  # 검사에서 막히면 횟수도 안 씀

    async def test_daily_limit_and_queue_failure(self) -> None:
        await self.redis.set(self.count_key, DAILY_LIMIT)
        limited = await self.client.post(OCR, files={"image": ("s.jpg", jpeg(), "image/jpeg")})
        assert limited.status_code == 429 and limited.json()["code"] == "CHECKUP_OCR_DAILY_LIMIT"
        assert await self.redis.get(self.count_key) == str(DAILY_LIMIT).encode()
        broken = await self.client.post(OCR, files={"image": ("s.jpg", b"not an image", "image/jpeg")})
        assert broken.status_code == 429  # 한도부터 봐서 사진은 풀지도 않음

        await self.redis.set(self.count_key, 0)
        with (
            patch("app.services.checkup_ocr.uuid4", return_value="ocr-queue-failure"),
            patch.object(Redis, "xadd", AsyncMock(side_effect=RedisConnectionError("down"))),
        ):
            failed = await self.client.post(OCR, files={"image": ("s.jpg", jpeg(), "image/jpeg")})
        assert failed.status_code == 503
        assert await self.redis.exists(image_key("ocr-queue-failure"), result_key("ocr-queue-failure")) == 0
        assert await self.redis.get(self.count_key) == b"0"

    async def test_others_task_is_404(self) -> None:
        task_id, message_id, _ = await self.upload(jpeg())
        other = await self.login("ocr-other@example.com")
        foreign = await self.client.get(f"{OCR}/{task_id}", headers={"Authorization": other})
        unknown = await self.client.get(f"{OCR}/no-such-task")
        assert foreign.status_code == unknown.status_code == 404
        await self.redis.xack(STREAM_KEY, GROUP_NAME, message_id)

    async def test_expired_photo_is_failed_and_404(self) -> None:
        task_id, message_id, fields = await self.upload(jpeg())
        await self.redis.delete(image_key(task_id))  # 10분 지난 것처럼
        assert await self.process(message_id, fields, FakeReader(ROWS), FakeExtractor({})) == "FAILED"
        assert (await self.client.get(f"{OCR}/{task_id}")).status_code == 404
        assert await self.redis.get(self.count_key) == b"0"

    async def test_three_failures_publish_failed(self) -> None:
        task_id, message_id, fields = await self.upload(jpeg())
        broken = FakeReader(ROWS)
        broken.read = AsyncMock(side_effect=RuntimeError("CLOVA down"))  # type: ignore[method-assign]
        with patch("ai_worker.main.asyncio.sleep", AsyncMock()):
            assert await self.process(message_id, fields, broken, FakeExtractor({})) == "FAILED"
        body = (await self.client.get(f"{OCR}/{task_id}")).json()
        assert (body["status"], body["values"]) == ("FAILED", None)
        assert await self.redis.exists(image_key(task_id)) == 0
        assert await self.redis.get(self.count_key) == b"0"
        await self.redis.xdel("ai:tasks:dead", *[i for i, _ in await self.redis.xrevrange("ai:tasks:dead", count=1)])


@pytest.mark.parametrize(
    ("image_format", "size", "options"),
    [
        ("PNG", (2500, 4001), {}),
        ("WEBP", (2000, 2501), {}),
        ("JPEG", (3000, 4167), {"progressive": True}),
    ],
)
def test_pixel_limit_by_format_is_checked_before_decoding(
    image_format: str, size: tuple[int, int], options: Any
) -> None:
    """작게 풀 수 없는 형식은 헤더만 보고 거절. 평범한 JPEG는 같은 크기도 통과."""
    buffer = io.BytesIO()
    Image.new("L" if image_format != "WEBP" else "RGB", size).save(buffer, format=image_format, **options)
    image_class = type(Image.open(io.BytesIO(buffer.getvalue())))  # 형식마다 load가 달라서 그 형식의 것을 막음
    with patch.object(image_class, "load", side_effect=AssertionError("풀면 안 됨")):
        with pytest.raises(HTTPException) as error:
            normalize_upload(buffer.getvalue())
    assert (error.value.status_code, error.value.detail) == (422, TOO_LARGE_DETAIL)
    plain = io.BytesIO()
    Image.new("RGB", size).save(plain, format="JPEG")
    assert max(Image.open(io.BytesIO(normalize_upload(plain.getvalue()))).size) == 2000


def test_phone_screenshot_and_scan_png_pass() -> None:
    for size in ((1440, 3200), (2480, 3508)):
        buffer = io.BytesIO()
        Image.new("RGB", size, "white").save(buffer, format="PNG")
        assert max(Image.open(io.BytesIO(normalize_upload(buffer.getvalue()))).size) == 2000


def test_rotated_photo_is_upright_after_shrinking_first() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # 시계 방향 90도
    buffer = io.BytesIO()
    Image.new("RGB", (3000, 1500), "white").save(buffer, format="PNG", exif=exif)
    assert Image.open(io.BytesIO(normalize_upload(buffer.getvalue()))).size == (1000, 2000)


def test_transparent_png_gets_white_background() -> None:
    """투명 바탕을 흰색에 합쳐서 JPEG로 (그대로 RGB로 바꾸면 검은 바탕, #392 CodeRabbit)."""
    picture = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    out = Image.open(io.BytesIO(normalize_upload(buffer.getvalue())))
    assert min(out.convert("RGB").getpixel((20, 20))) > 240
