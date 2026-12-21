"""CLOVA OCR General 호출. 키는 .env의 CLOVA_OCR_INVOKE_URL, CLOVA_OCR_SECRET (로그, 코드에 값 안 남김)."""

import asyncio
import base64
import os
import time
import uuid
from dataclasses import dataclass
from math import atan2, cos, sin
from statistics import median
from typing import Any, Protocol

import httpx

MIN_ANGLE_WIDTH = 40  # 이보다 좁은 글자 상자(픽셀)는 각도가 1픽셀에도 크게 흔들려서 뺌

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


def straighten(boxes: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """기울여 찍은 사진의 글자 좌표를 바로 세움. 4도만 기울어도 옆 줄과 묶여 값이 바뀌었음 (12/21 노이즈 실험).

    글자 상자 윗변 각도의 가운데값만큼 되돌림. 45도 넘게 누운 사진은 그대로 둠.
    """
    angles = [
        atan2(right[1] - left[1], right[0] - left[0])
        for left, right, *_ in boxes
        if right[0] - left[0] > MIN_ANGLE_WIDTH and abs(right[1] - left[1]) < right[0] - left[0]
    ]
    if not angles:
        return boxes
    angle = median(angles)
    points = [point for box in boxes for point in box]
    center_x, center_y = sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points)
    # 가운데를 축으로 돌려 쪽 밖으로 안 나가게 함 (스캔 PDF는 쪽마다 자리가 정해져 있음)
    return [
        [
            (
                center_x + (x - center_x) * cos(angle) + (y - center_y) * sin(angle),
                center_y + (y - center_y) * cos(angle) - (x - center_x) * sin(angle),
            )
            for x, y in box
        ]
        for box in boxes
    ]


def words_from_response(body: dict[str, Any]) -> list[OcrWord]:
    """CLOVA 응답의 fields → OcrWord. 인식 실패면 RuntimeError (워커가 재시도)."""
    image = body["images"][0]
    if image.get("inferResult") != "SUCCESS":
        raise RuntimeError(f"CLOVA OCR 인식 실패: {image.get('inferResult')}")
    fields = image.get("fields", [])
    boxes = straighten([[(point["x"], point["y"]) for point in field["boundingPoly"]["vertices"]] for field in fields])
    words = []
    for field, box in zip(fields, boxes, strict=True):
        xs, ys = [x for x, _ in box], [y for _, y in box]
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
