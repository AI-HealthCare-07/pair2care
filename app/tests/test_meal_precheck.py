"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검"). DB 없이 도는 순수 함수 테스트."""

import io
import random

import pytest
from PIL import Image

from app.services import meal_precheck
from app.services.meal_precheck import FORMAT_DETAIL, TOO_SMALL_DETAIL, MealPrecheckError, precheck_meal_image


def noise_image(width: int, height: int, seed: int = 0) -> Image.Image:
    """무늬가 있는 RGB 사진 (한 색이면 압축이 너무 잘 돼서 자르기, 흐림 테스트가 안 됨)"""
    rng = random.Random(seed)
    return Image.frombytes("RGB", (width, height), rng.randbytes(width * height * 3))


def encode(image: Image.Image, image_format: str, **params: object) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **params)
    return buffer.getvalue()


# ───── 형식 400: 이미지로 읽을 수 없는 파일 ─────


@pytest.mark.parametrize(
    "image_bytes",
    [
        b"",
        "사진이 아니라 글자".encode(),
        b"\xff\xd8\xff\xe0" + b"\x00" * 16,  # JPEG 머리만 있고 내용이 없음
    ],
)
def test_unreadable_bytes_are_rejected_as_format(image_bytes: bytes) -> None:
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(image_bytes)
    assert caught.value.detail == FORMAT_DETAIL == "jpg, png, webp 사진만 올릴 수 있어요."


@pytest.mark.parametrize("image_format", ["GIF", "BMP", "TIFF"])
def test_other_formats_are_rejected_even_if_pillow_reads_them(image_format: str) -> None:
    # Pillow는 GIF, BMP, TIFF도 열지만 명세는 jpg, png, webp만 (저장 키 확장자도 이 셋)
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(noise_image(320, 240), image_format))
    assert caught.value.detail == FORMAT_DETAIL


def test_over_60_million_pixels_is_rejected_before_decoding() -> None:
    # 10MB 안에 들어오는 잘 압축된 PNG도 풀면 수억 픽셀이 될 수 있음. 1비트라 테스트 메모리는 작음 (8,000×7,600 = 6,080만)
    huge = encode(Image.new("1", (8_000, 7_600)), "PNG")
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(huge)
    assert caught.value.detail == FORMAT_DETAIL


def test_pixel_limit_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    # 경계는 상한을 작게 바꿔서 봄 (6,000만 픽셀 사진을 실제로 풀지 않으려고)
    monkeypatch.setattr(meal_precheck, "MAX_IMAGE_PIXELS", 400 * 300)
    precheck_meal_image(encode(noise_image(400, 300), "PNG"))  # 딱 상한은 통과
    with pytest.raises(MealPrecheckError):
        precheck_meal_image(encode(noise_image(401, 300), "PNG"))


# ───── 너무 작음: 짧은 변 224px 미만 (모델 입력 크기) ─────


@pytest.mark.parametrize("size", [(223, 400), (400, 223)])
def test_short_side_under_224_is_too_small(size: tuple[int, int]) -> None:
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(noise_image(*size), "JPEG"))
    assert caught.value.detail == TOO_SMALL_DETAIL == "사진이 너무 작아요. 다시 찍거나 더 큰 사진을 골라 주세요."


@pytest.mark.parametrize("size", [(224, 400), (400, 224)])
def test_short_side_224_passes(size: tuple[int, int]) -> None:
    precheck_meal_image(encode(noise_image(*size), "JPEG"))


@pytest.mark.parametrize("image_format", ["JPEG", "PNG"])
def test_truncated_image_is_rejected_as_format(image_format: str) -> None:
    # 머리(헤더)는 멀쩡해서 열리지만 픽셀을 풀다 끊기는 파일 → 500이 아니라 형식 400
    whole = encode(noise_image(640, 480), image_format)
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(whole[: len(whole) // 2])
    assert caught.value.detail == FORMAT_DETAIL
