"""CLOVA OCR General 호출. 키는 .env의 CLOVA_OCR_INVOKE_URL, CLOVA_OCR_SECRET (로그, 코드에 값 안 남김)."""

import asyncio
import base64
import os
import time
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

_SEMAPHORE = asyncio.Semaphore(3)  # 동시 호출 수 제한 (CLAUDE.md 5절)


@dataclass(frozen=True)
class OcrWord:
    """글자 한 덩어리와 상자 좌표 (왼쪽 위 x0, y0 ~ 오른쪽 아래 x1, y1)."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float


class OcrReader(Protocol):
    async def read(self, image: bytes) -> list[OcrWord]: ...


def words_from_response(body: dict[str, Any]) -> list[OcrWord]:
    """CLOVA 응답의 fields → OcrWord. 인식 실패면 RuntimeError (워커가 재시도)."""
    image = body["images"][0]
    if image.get("inferResult") != "SUCCESS":
        raise RuntimeError(f"CLOVA OCR 인식 실패: {image.get('inferResult')}")
    words = []
    for field in image.get("fields", []):
        xs = [point["x"] for point in field["boundingPoly"]["vertices"]]
        ys = [point["y"] for point in field["boundingPoly"]["vertices"]]
        words.append(OcrWord(field["inferText"], min(xs), min(ys), max(xs), max(ys)))
    return words


class ClovaReader:
    async def read(self, image: bytes) -> list[OcrWord]:
        url, secret = os.getenv("CLOVA_OCR_INVOKE_URL"), os.getenv("CLOVA_OCR_SECRET")
        if not url or not secret:
            raise RuntimeError("CLOVA_OCR_INVOKE_URL, CLOVA_OCR_SECRET이 설정되지 않았어")
        if not url.startswith("https://"):  # 결과지 원본과 비밀키가 평문으로 가지 않게 (#391 CodeRabbit)
            raise RuntimeError("CLOVA_OCR_INVOKE_URL은 https 주소만 써")
        body = {
            "version": "V2",
            "requestId": str(uuid.uuid4()),
            "timestamp": int(time.time() * 1000),
            "images": [{"format": "jpg", "name": "checkup", "data": base64.b64encode(image).decode()}],
        }
        async with _SEMAPHORE, httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, json=body, headers={"X-OCR-SECRET": secret})
        response.raise_for_status()
        return words_from_response(response.json())
