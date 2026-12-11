"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검"). DB 없이 도는 순수 함수 테스트."""

import io
import random
import struct
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image, ImageFilter
from PIL.PngImagePlugin import PngInfo

from app.services import meal_precheck
from app.services.meal_precheck import (
    BLUR_DETAIL,
    BRIGHTNESS_DETAIL,
    FORMAT_DETAIL,
    SELFIE_DETAIL,
    TOO_LARGE_DETAIL,
    TOO_SMALL_DETAIL,
    MealPrecheckError,
    check_size_of,
    detect_faces,
    is_lossless_webp,
    normalize_mode,
    precheck_meal_image,
    rgb_for_checks,
    storage_size,
)


def noise_image(width: int, height: int, seed: int = 0) -> Image.Image:
    """무늬가 있는 RGB 사진 (한 색이면 압축이 너무 잘 돼서 자르기, 흐림 테스트가 안 됨)"""
    rng = random.Random(seed)
    return Image.frombytes("RGB", (width, height), rng.randbytes(width * height * 3))


def striped(color: tuple[int, int, int], size: tuple[int, int] = (320, 240)) -> Image.Image:
    """한 색 사진 + 20px마다 어두운 세로줄 (한 색만이면 흐림 검사에 걸림). 줄은 x % 20 == 5라 (0, 0)과 가운데는 원래 색"""
    image = Image.new("RGB", size, color)
    for x in range(5, size[0], 20):
        image.paste((20, 20, 20), (x, 0, x + 2, size[1]))
    return image


def blocky_noise(size: tuple[int, int]) -> Image.Image:
    """큰 무늬 사진을 빨리 만듦 (작은 무늬를 10배로 키움). 큰 사진을 줄여도 경계가 남음"""
    return noise_image(size[0] // 10, size[1] // 10).resize(size, Image.Resampling.NEAREST)


def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", zlib.crc32(chunk_type + data))


def png_with_bad_chunk() -> bytes:
    """헤더(320×240 RGB)는 멀쩡하고 픽셀 자리에 이름이 깨진 청크가 있는 PNG. Pillow는 픽셀을 풀 때 SyntaxError를 냄"""
    header = struct.pack(">IIBBBBB", 320, 240, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", b"")
        + png_chunk(b"!!!!", b"")
        + png_chunk(b"IEND", b"")
    )


def encode(image: Image.Image, image_format: str, **params: object) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **params)
    return buffer.getvalue()


# ───── 형식 422: 이미지로 읽을 수 없는 파일 ─────


@pytest.mark.parametrize(
    "image_bytes",
    [
        b"",
        "사진이 아니라 글자".encode(),
        b"\xff\xd8\xff\xe0" + b"\x00" * 16,  # JPEG 머리만 있고 내용이 없음
        png_with_bad_chunk(),  # 헤더는 통과, 픽셀을 풀다 SyntaxError (#316 CodeRabbit)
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


# ───── 형식별 픽셀 상한 (후보값, 풀면 메모리가 픽셀 수에 비례하는 형식만) ─────

# 상한을 작게 바꿔 끼운 값 (300×400). 실제 후보값 크기의 사진을 풀지 않으려고
SMALL_LIMIT = 300 * 400


def gray_16(width: int, height: int) -> Image.Image:
    rng = np.random.default_rng(0)
    return Image.fromarray(rng.integers(0, 65_535, (height, width), dtype=np.uint16))  # uint16 → I;16


def rgba_noise(width: int, height: int) -> Image.Image:
    image = noise_image(width, height).convert("RGBA")
    image.putalpha(255)
    return image


# (설명, 사진 만들기, 저장 형식, 저장 옵션)
LIMITED_KINDS: list[tuple[str, Callable[[int, int], Image.Image], str, dict[str, object]]] = [
    ("프로그레시브 JPEG 4:2:0", noise_image, "JPEG", {"progressive": True, "subsampling": 2}),
    ("프로그레시브 JPEG 4:4:4", noise_image, "JPEG", {"progressive": True, "subsampling": 0}),
    ("PNG RGB", noise_image, "PNG", {}),
    ("PNG RGBA", rgba_noise, "PNG", {}),
    ("PNG 16비트 회색", gray_16, "PNG", {}),
    ("WebP 손실", noise_image, "WEBP", {"quality": 90}),
    ("WebP 무손실", noise_image, "WEBP", {"lossless": True}),
]


@pytest.mark.parametrize(
    ("image_format", "is_progressive", "limit"),
    [
        ("JPEG", True, meal_precheck.PROGRESSIVE_JPEG_MAX_PIXELS),
        ("PNG", False, meal_precheck.PNG_WEBP_MAX_PIXELS),
        ("WEBP", False, meal_precheck.PNG_WEBP_MAX_PIXELS),
    ],
)
def test_format_pixel_limit_boundary_exact(image_format: str, is_progressive: bool, limit: int) -> None:
    # 상한 직전·같음은 통과, 넘으면 큰 사진 문구 (곱이 정확히 맞게 세로 1px)
    meal_precheck.check_format_pixels(limit - 1, 1, image_format, is_progressive=is_progressive)
    meal_precheck.check_format_pixels(limit, 1, image_format, is_progressive=is_progressive)
    with pytest.raises(MealPrecheckError) as caught:
        meal_precheck.check_format_pixels(limit + 1, 1, image_format, is_progressive=is_progressive)
    assert caught.value.detail == TOO_LARGE_DETAIL


def test_baseline_jpeg_has_no_format_pixel_limit() -> None:
    # 일반 JPEG는 저장 크기로 작게 풀어서(draft) 메모리가 픽셀 수와 거의 상관없음 → 6,000만 상한만
    meal_precheck.check_format_pixels(meal_precheck.MAX_IMAGE_PIXELS, 1, "JPEG", is_progressive=False)


def test_format_pixel_limits_are_not_over_the_common_limit() -> None:
    assert meal_precheck.PROGRESSIVE_JPEG_MAX_PIXELS <= meal_precheck.MAX_IMAGE_PIXELS
    assert meal_precheck.PNG_WEBP_MAX_PIXELS <= meal_precheck.MAX_IMAGE_PIXELS


def limit_to_small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(meal_precheck, "PROGRESSIVE_JPEG_MAX_PIXELS", SMALL_LIMIT)
    monkeypatch.setattr(meal_precheck, "PNG_WEBP_MAX_PIXELS", SMALL_LIMIT)


@pytest.mark.parametrize(("label", "make", "image_format", "params"), LIMITED_KINDS)
@pytest.mark.parametrize("size", [(300, 399), (300, 400)])
def test_format_pixel_limit_passes_up_to_limit(
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    make: Callable[[int, int], Image.Image],
    image_format: str,
    params: dict[str, object],
    size: tuple[int, int],
) -> None:
    limit_to_small(monkeypatch)
    precheck_meal_image(encode(make(*size), image_format, **params))  # 직전(119,700)·같음(120,000)은 통과


@pytest.mark.parametrize(("label", "make", "image_format", "params"), LIMITED_KINDS)
def test_format_pixel_limit_rejects_over_limit_before_decoding(
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    make: Callable[[int, int], Image.Image],
    image_format: str,
    params: dict[str, object],
) -> None:
    limit_to_small(monkeypatch)
    # 넘으면 헤더만 보고 거절 → 픽셀을 풀지 않음 (메모리를 아끼는 게 목적)
    monkeypatch.setattr(meal_precheck, "load_pixels", lambda image: pytest.fail(f"{label}: 픽셀을 풀었음"))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(make(300, 401), image_format, **params))
    assert caught.value.detail == TOO_LARGE_DETAIL


def test_progressive_mpo_is_limited_like_progressive_jpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    # 폰 카메라 MPO(JPEG 여러 장)도 프로그레시브면 같은 상한
    limit_to_small(monkeypatch)
    buffer = io.BytesIO()
    frames = [noise_image(300, 401), noise_image(300, 401, seed=1)]
    frames[0].save(buffer, format="MPO", save_all=True, append_images=frames[1:], progressive=True)
    assert Image.open(io.BytesIO(buffer.getvalue())).format == "MPO"
    monkeypatch.setattr(meal_precheck, "load_pixels", lambda image: pytest.fail("픽셀을 풀었음"))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(buffer.getvalue())
    assert caught.value.detail == TOO_LARGE_DETAIL


def test_baseline_jpeg_of_same_size_is_not_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    # 프로그레시브만 상한이 걸리는지 구분 (같은 크기 일반 JPEG는 통과)
    limit_to_small(monkeypatch)
    precheck_meal_image(encode(noise_image(300, 401), "JPEG", progressive=False))


# ───── 통과한 사진의 출력 ─────


@pytest.mark.parametrize(
    ("image_format", "params", "extension"),
    [
        ("JPEG", {}, "jpg"),
        ("PNG", {}, "png"),
        ("WEBP", {}, "webp"),
        ("WEBP", {"lossless": True}, "webp"),
    ],
)
def test_extension_follows_actual_format(image_format: str, params: dict[str, object], extension: str) -> None:
    # 저장 키 확장자는 Pillow가 읽은 실제 형식 (함수는 파일 이름을 받지도 않음)
    assert precheck_meal_image(encode(noise_image(320, 240), image_format, **params)).extension == extension


ORIENTATION_TAG = 0x0112  # EXIF Orientation
ROTATE_90_CLOCKWISE = 6  # 폰 사진에 흔함: 픽셀은 가로로 누워 있고 "시계 방향으로 90도 돌려서 보라"는 표시만 있음


def with_orientation(image_format: str, orientation: int, size: tuple[int, int] = (400, 300)) -> bytes:
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = orientation
    return encode(noise_image(*size), image_format, exif=exif.tobytes())


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_exif_orientation_is_applied_to_pixels(image_format: str) -> None:
    # 저장한 사진에는 방향 표시가 없으니 픽셀 자체를 돌려 둬야 화면, 분류 워커가 똑바로 봄 (PNG는 eXIf 청크)
    result = precheck_meal_image(with_orientation(image_format, ROTATE_90_CLOCKWISE))
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.size == (300, 400)


GPS_IFD_TAG = 0x8825
XMP_PACKET = '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF/></x:xmpmeta>'


def with_location(image_format: str, orientation: int) -> bytes:
    """위치(GPS)가 든 EXIF와 XMP를 붙인 사진 (폰 사진처럼)"""
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = orientation
    exif[GPS_IFD_TAG] = {1: "N", 2: (37.0, 30.0, 0.0)}
    params: dict[str, object] = {"exif": exif.tobytes()}
    if image_format == "PNG":
        png_info = PngInfo()
        png_info.add_itxt("XML:com.adobe.xmp", XMP_PACKET)
        params["pnginfo"] = png_info
    else:
        params["xmp"] = XMP_PACKET.encode()
    return encode(noise_image(400, 300), image_format, **params)


@pytest.mark.parametrize("orientation", [1, ROTATE_90_CLOCKWISE])
@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_saved_image_has_no_exif_or_xmp(image_format: str, orientation: int) -> None:
    # 방향을 돌릴 때 exif_transpose는 나머지 EXIF(GPS 포함)를 info에 남겨 둠 → 저장할 때 따라가면 안 됨
    original = with_location(image_format, orientation)
    with Image.open(io.BytesIO(original)) as source:
        assert source.getexif().get_ifd(GPS_IFD_TAG)  # 넣은 위치가 원본엔 있음

    result = precheck_meal_image(original)

    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        saved.load()
        assert len(saved.getexif()) == 0
        assert not {"exif", "xmp", "XML:com.adobe.xmp"} & set(saved.info)
    assert b"adobe:ns:meta" not in result.image_bytes


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((4_000, 3_000), (1_280, 960)),  # 긴 변 1,280으로
        ((3_000, 4_000), (960, 1_280)),  # 세로 사진도 같음
        ((1_000, 800), (1_000, 800)),  # 작으면 그대로 (키우지 않음)
        ((1_280, 224), (1_280, 224)),  # 딱 경계
        (
            (6_000, 300),
            (4_480, 224),
        ),  # 가는 사진: 짧은 변 224 아래로 안 내려감 (이때만 긴 변이 1,280을 넘음, 12/8 결정)
    ],
)
def test_storage_size(size: tuple[int, int], expected: tuple[int, int]) -> None:
    assert storage_size(*size) == expected


@pytest.mark.parametrize(
    ("image_format", "size", "expected"), [("JPEG", (4_000, 3_000), (1_280, 960)), ("PNG", (6_000, 300), (4_480, 224))]
)
def test_saved_image_is_shrunk_for_storage(image_format: str, size: tuple[int, int], expected: tuple[int, int]) -> None:
    result = precheck_meal_image(encode(blocky_noise(size), image_format))
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.size == expected


def test_rotated_photo_is_shrunk_in_its_upright_shape() -> None:
    # 누운 4,000×3,000 + 90도 표시 → 똑바로 세운 3,000×4,000 → 960×1,280
    result = precheck_meal_image(with_orientation("JPEG", ROTATE_90_CLOCKWISE, size=(4_000, 3_000)))
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.size == (960, 1_280)


def test_animated_webp_keeps_only_first_frame() -> None:
    red = striped((200, 30, 30))
    blue = striped((30, 30, 200))
    animated = encode(red, "WEBP", save_all=True, append_images=[blue], duration=100, lossless=True)
    with Image.open(io.BytesIO(animated)) as source:
        assert getattr(source, "n_frames", 1) == 2  # 원본은 움직이는 사진

    result = precheck_meal_image(animated)

    with Image.open(io.BytesIO(result.image_bytes)) as opened:
        assert getattr(opened, "n_frames", 1) == 1  # 복사본(copy)엔 n_frames가 없어서 연 파일에서 셈
    saved = saved_image(result.image_bytes)
    r, g, b = saved.getpixel((160, 120))[:3]  # type: ignore[index]
    assert r > 150 and b < 80  # 첫 장면(빨강). 다시 인코딩해서 값이 조금 달라질 수 있음


def test_multi_picture_jpeg_is_saved_as_single_jpeg() -> None:
    """폰 카메라가 만드는 MPO(JPEG 여러 장을 이어 붙인 것)도 JPEG로 받고 첫 장만 저장"""
    image_bytes = encode(blocky_noise((400, 300)), "MPO", save_all=True, append_images=[blocky_noise((400, 300))])
    assert Image.open(io.BytesIO(image_bytes)).format == "MPO"

    result = precheck_meal_image(image_bytes)

    assert result.extension == "jpg"
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.format == "JPEG"
        assert getattr(saved, "n_frames", 1) == 1


@pytest.mark.parametrize("image_format", ["JPEG", "WEBP"])
def test_lossy_formats_are_saved_at_quality_90(image_format: str) -> None:
    # Pillow 기본값(JPEG 75, WebP 80)은 화질이 꽤 떨어짐. 같은 픽셀을 quality 90으로 저장한 것과 바이트까지 같아야 함
    original = encode(noise_image(320, 240), image_format, quality=95)
    decoded = saved_image(original)

    result = precheck_meal_image(original)

    assert result.image_bytes == encode(decoded, image_format, quality=90)


def test_lossless_webp_stays_lossless() -> None:
    original = noise_image(320, 240)
    result = precheck_meal_image(encode(original, "WEBP", lossless=True))
    assert saved_image(result.image_bytes).tobytes() == original.tobytes()  # 픽셀 하나도 안 바뀜


@pytest.mark.parametrize("is_lossless", [True, False])
@pytest.mark.parametrize("mode", ["RGB", "RGBA"])  # RGBA 손실 WebP는 VP8X, ALPH 청크 뒤에 VP8이 옴
@pytest.mark.parametrize("is_animated", [False, True])  # 움직이면 ANMF 청크 안에 들어 있음
def test_is_lossless_webp(is_lossless: bool, mode: str, is_animated: bool) -> None:
    first = noise_image(64, 48).convert(mode)
    params: dict[str, object] = {"lossless": is_lossless}
    if is_animated:
        params |= {"save_all": True, "append_images": [noise_image(64, 48, seed=1).convert(mode)], "duration": 100}
    assert is_lossless_webp(encode(first, "WEBP", **params)) is is_lossless


def test_is_lossless_webp_on_broken_bytes() -> None:
    assert is_lossless_webp(b"RIFF\x00\x00\x00\x00WEBPVP8L") is False  # 청크 머리가 잘림 → 손실로 봄 (품질 90)


# ───── 모드(색 방식) 규칙 ─────


def saved_image(result_bytes: bytes) -> Image.Image:
    with Image.open(io.BytesIO(result_bytes)) as saved:
        saved.load()
        return saved.copy()


def test_16_bit_png_is_saved_as_8_bit_gray() -> None:
    # 16비트 회색을 그대로 두면 분류 워커의 convert("RGB")가 255에서 잘라 거의 흰 사진이 됨
    stripes = np.full((240, 320), 32_768, dtype=np.uint16)  # 16비트의 가운데 회색
    stripes[:, 5::20] = 0  # 흐림 검사에 안 걸리게 세로줄 (x % 20 == 5, (0, 0)은 회색 그대로)
    gray_16 = Image.fromarray(stripes)  # uint16 → I;16
    saved = saved_image(precheck_meal_image(encode(gray_16, "PNG")).image_bytes)
    assert saved.mode == "L"
    assert saved.getpixel((0, 0)) == 128


def test_16_bit_png_transparent_color_counts_as_white() -> None:
    # 16비트 회색도 tRNS 투명색을 가질 수 있음. 8비트로 줄이면서 투명 정보를 잃으면 투명한 검정이 검정으로 보임 (#316 CodeRabbit)
    pixels = np.zeros((240, 320), dtype=np.uint16)
    pixels[:, 220:] = 32_768
    with Image.open(io.BytesIO(encode(Image.fromarray(pixels), "PNG", transparency=0))) as opened:
        opened.load()
        assert opened.mode == "I;16"  # 원본은 알파 채널이 없음
        normalized = normalize_mode(opened)

    assert normalized.mode == "LA"  # 저장할 때도 투명이 남음
    assert normalized.getpixel((300, 0)) == (128, 255)
    assert rgb_for_checks(normalized).getpixel((0, 0)) == (255, 255, 255)


def test_cmyk_jpeg_is_saved_as_rgb_with_same_color() -> None:
    red = striped((200, 30, 30)).convert("CMYK")
    saved = saved_image(precheck_meal_image(encode(red, "JPEG")).image_bytes)
    assert saved.mode == "RGB"
    r, g, b = saved.getpixel((160, 120))  # type: ignore[misc]
    assert r > 150 and g < 80 and b < 80


@pytest.mark.parametrize(("has_transparency", "mode"), [(False, "RGB"), (True, "RGBA")])
def test_palette_png_is_saved_in_full_color(has_transparency: bool, mode: str) -> None:
    # 팔레트(P) 그대로 줄이면 Pillow가 가장 가까운 점만 골라(NEAREST) 계단이 생김 → 줄이기 전에 풀색으로
    # 작게 만들고 키움 (큰 무늬 사진 양자화는 느림). PNG 픽셀 상한(후보값) 안에서 1,280으로 줄어드는 크기
    palette = noise_image(200, 150).quantize(64).resize((1_600, 1_200))
    params: dict[str, object] = {"transparency": 0} if has_transparency else {}
    saved = saved_image(precheck_meal_image(encode(palette, "PNG", **params)).image_bytes)
    assert saved.mode == mode
    assert saved.size == (1_280, 960)


@pytest.mark.parametrize("image_format", ["PNG", "WEBP"])
def test_transparency_is_kept_for_storage(image_format: str) -> None:
    # 반쯤 투명한 무늬 (다 투명하면 흰 배경으로 봐서 "너무 밝아요"에 걸림)
    half_clear = noise_image(320, 240).convert("RGBA")
    half_clear.putalpha(128)
    assert saved_image(precheck_meal_image(encode(half_clear, image_format)).image_bytes).mode == "RGBA"


@pytest.mark.parametrize(("mode", "transparent"), [("RGB", (0, 0, 0)), ("L", 0)])
def test_png_transparent_color_counts_as_white(mode: str, transparent: object) -> None:
    # 알파 채널 없이 "이 색은 투명"(tRNS)만 적은 PNG도 투명으로 봄 (#316 지희 님 리뷰).
    # 그대로 두면 투명한 검정이 검정으로 보여서 밝기 검사에 잘못 걸림
    image = Image.new(mode, (320, 240), 0)
    image.paste(noise_image(100, 240).convert(mode), (220, 0))
    with Image.open(io.BytesIO(encode(image, "PNG", transparency=transparent))) as opened:
        opened.load()
        assert opened.mode == mode  # 원본은 알파 채널이 없음
        normalized = normalize_mode(opened)

    assert "A" in normalized.getbands()  # 저장할 때도 투명이 남음
    assert rgb_for_checks(normalized).getpixel((0, 0)) == (255, 255, 255)


def test_check_view_puts_transparency_on_white() -> None:
    # 밝기, 흐림 검사용: 투명한 곳을 그대로 RGB로 바꾸면 검게 돼서 "너무 어두워요"로 잘못 걸림
    clear = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    assert rgb_for_checks(clear).getpixel((0, 0)) == (255, 255, 255)
    assert rgb_for_checks(Image.new("L", (10, 10), 90)).getpixel((0, 0)) == (90, 90, 90)


# ───── 검사용 사진 (줄이기만, 짧은 변 ≤ 640, 긴 변 ≤ 1,280) ─────


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((4_000, 3_000), (853, 640)),  # 짧은 변 640으로
        ((1_000, 800), (800, 640)),
        ((6_000, 300), (1_280, 64)),  # 가는 사진은 긴 변 1,280 기준이라 검사 크기가 커지지 않음
        ((600, 400), (600, 400)),  # 작으면 그대로 (키우지 않음)
    ],
)
def test_check_size(size: tuple[int, int], expected: tuple[int, int]) -> None:
    assert check_size_of(*size) == expected


# ───── 너무 어둡거나 밝음 ─────


@pytest.mark.parametrize("color", [(5, 5, 5), (250, 250, 250)])
def test_too_dark_or_too_bright_is_rejected(color: tuple[int, int, int]) -> None:
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(Image.new("RGB", (400, 300), color), "PNG"))
    assert (
        caught.value.detail == BRIGHTNESS_DETAIL == "사진이 너무 어둡거나 밝아요. 다시 찍거나 다른 사진을 골라 주세요."
    )


def test_transparent_parts_count_as_white_for_brightness() -> None:
    # 투명한 곳은 흰 배경으로 봄 → 다 투명한 사진은 "너무 밝아요" (검게 봐서 "너무 어두워요"가 되지 않음)
    clear = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(clear, "PNG"))
    assert caught.value.detail == BRIGHTNESS_DETAIL


# ───── 흐림 ─────


def test_blurry_photo_is_rejected() -> None:
    blurry = noise_image(400, 300).filter(ImageFilter.GaussianBlur(radius=8))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(blurry, "PNG"))
    assert caught.value.detail == BLUR_DETAIL == "사진이 흐려요. 초점을 맞춰 다시 찍거나 다른 사진을 골라 주세요."


def test_sharp_photo_passes_blur_check() -> None:
    precheck_meal_image(encode(noise_image(400, 300), "PNG"))


def test_dark_photo_gets_brightness_message_not_blur() -> None:
    # 어두운 사진은 경계도 약해서 흐림에도 걸림 → 밝기를 먼저 봐서 "어두워요"로 안내
    dark_and_flat = Image.new("RGB", (400, 300), (5, 5, 5))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(dark_and_flat, "PNG"))
    assert caught.value.detail == BRIGHTNESS_DETAIL


# ───── 셀카 (얼굴이 사진의 큰 부분) ─────
# 실제 얼굴 사진은 커밋하지 않음 → 얼굴 상자를 돌려주는 가짜 검출기로 비율 판단만 봄


def detector_returning(*boxes: tuple[int, int, int, int]) -> Callable[[np.ndarray], list[tuple[int, int, int, int]]]:
    seen: list[np.ndarray] = []

    def detect(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
        seen.append(gray)
        return list(boxes)

    detect.seen = seen  # type: ignore[attr-defined]
    return detect


def test_big_face_is_rejected_as_selfie() -> None:
    # 검사용 크기 400×300 = 12만 픽셀 중 얼굴 200×200 = 4만 (33%)
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(noise_image(400, 300), "PNG"), face_detector=detector_returning((100, 50, 200, 200)))
    assert caught.value.detail == SELFIE_DETAIL == "음식이 잘 보이게 다시 찍거나 다른 사진을 골라 주세요."


@pytest.mark.parametrize("boxes", [(), ((10, 10, 60, 60),)])  # 얼굴 없음, 작은 얼굴(3%, 뒤에 지나가는 사람)
def test_no_face_or_small_face_passes(boxes: tuple[tuple[int, int, int, int], ...]) -> None:
    precheck_meal_image(encode(noise_image(400, 300), "PNG"), face_detector=detector_returning(*boxes))


def test_face_detector_sees_shrunk_gray_photo() -> None:
    detect = detector_returning()
    precheck_meal_image(encode(blocky_noise((4_000, 3_000)), "JPEG"), face_detector=detect)
    (gray,) = detect.seen  # type: ignore[attr-defined]
    assert gray.shape == (640, 853) and gray.dtype == np.uint8  # 검사용 크기(853×640), 회색


def test_face_detector_is_not_called_for_blurry_photo() -> None:
    detect = detector_returning((0, 0, 400, 300))
    blurry = noise_image(400, 300).filter(ImageFilter.GaussianBlur(radius=8))
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(encode(blurry, "PNG"), face_detector=detect)
    assert caught.value.detail == BLUR_DETAIL and detect.seen == []  # type: ignore[attr-defined]


def test_real_detector_finds_no_face_in_noise_and_works_across_threads() -> None:
    # 10-1은 run_in_threadpool로 여러 스레드에서 부름 → 검출기는 스레드마다 하나 (CascadeClassifier 동시 사용 보장 없음)
    gray = np.asarray(noise_image(400, 300).convert("L"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(detect_faces, [gray] * 8))
    assert results == [[]] * 8


# ───── 걸리는 사진은 다시 인코딩하지 않음 (모든 검사를 통과한 뒤 맨 끝에) ─────


def recording_encoder(calls: list[str]) -> Callable[..., bytes]:
    def fake_encode(*args: object, **kwargs: object) -> bytes:
        calls.append("encode")
        return b""

    return fake_encode


@pytest.mark.parametrize(
    "image_bytes",
    [
        encode(Image.new("RGB", (400, 300), (5, 5, 5)), "PNG"),  # 밝기
        encode(noise_image(400, 300).filter(ImageFilter.GaussianBlur(radius=8)), "PNG"),  # 흐림
    ],
    ids=["dark", "blurry"],  # 바이트가 그대로 이름이 되면 수만 자라 Windows 환경변수 길이 제한(32767자)에 걸림
)
def test_rejected_photo_is_not_encoded(monkeypatch: pytest.MonkeyPatch, image_bytes: bytes) -> None:
    calls: list[str] = []
    monkeypatch.setattr(meal_precheck, "encode_for_storage", recording_encoder(calls))
    with pytest.raises(MealPrecheckError):
        precheck_meal_image(image_bytes)
    assert calls == []


def test_selfie_is_not_encoded(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(meal_precheck, "encode_for_storage", recording_encoder(calls))
    with pytest.raises(MealPrecheckError):
        precheck_meal_image(encode(noise_image(400, 300), "PNG"), face_detector=detector_returning((0, 0, 300, 300)))
    assert calls == []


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
    # 머리(헤더)는 멀쩡해서 열리지만 픽셀을 풀다 끊기는 파일 → 500이 아니라 형식 422
    whole = encode(noise_image(640, 480), image_format)
    with pytest.raises(MealPrecheckError) as caught:
        precheck_meal_image(whole[: len(whole) // 2])
    assert caught.value.detail == FORMAT_DETAIL
