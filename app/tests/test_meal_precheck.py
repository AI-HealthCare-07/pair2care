"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검"). DB 없이 도는 순수 함수 테스트."""

import io
import random

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.services import meal_precheck
from app.services.meal_precheck import (
    FORMAT_DETAIL,
    TOO_SMALL_DETAIL,
    MealPrecheckError,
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
    # 한 색 사진: 큰 사진을 무늬로 만들면 테스트가 느려짐 (크기만 봄)
    result = precheck_meal_image(encode(Image.new("RGB", size, (180, 120, 60)), image_format))
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.size == expected


def test_rotated_photo_is_shrunk_in_its_upright_shape() -> None:
    # 누운 4,000×3,000 + 90도 표시 → 똑바로 세운 3,000×4,000 → 960×1,280
    result = precheck_meal_image(with_orientation("JPEG", ROTATE_90_CLOCKWISE, size=(4_000, 3_000)))
    with Image.open(io.BytesIO(result.image_bytes)) as saved:
        assert saved.size == (960, 1_280)


def test_animated_webp_keeps_only_first_frame() -> None:
    red = Image.new("RGB", (320, 240), (200, 30, 30))
    blue = Image.new("RGB", (320, 240), (30, 30, 200))
    animated = encode(red, "WEBP", save_all=True, append_images=[blue], duration=100, lossless=True)
    with Image.open(io.BytesIO(animated)) as source:
        assert getattr(source, "n_frames", 1) == 2  # 원본은 움직이는 사진

    result = precheck_meal_image(animated)

    with Image.open(io.BytesIO(result.image_bytes)) as opened:
        assert getattr(opened, "n_frames", 1) == 1  # 복사본(copy)엔 n_frames가 없어서 연 파일에서 셈
    saved = saved_image(result.image_bytes)
    r, g, b = saved.getpixel((160, 120))[:3]  # type: ignore[index]
    assert r > 150 and b < 80  # 첫 장면(빨강). 다시 인코딩해서 값이 조금 달라질 수 있음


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
    gray_16 = Image.new("I;16", (320, 240), 32_768)  # 16비트의 가운데 회색
    saved = saved_image(precheck_meal_image(encode(gray_16, "PNG")).image_bytes)
    assert saved.mode == "L"
    assert saved.getpixel((0, 0)) == 128


def test_cmyk_jpeg_is_saved_as_rgb_with_same_color() -> None:
    red = Image.new("RGB", (320, 240), (200, 30, 30)).convert("CMYK")
    saved = saved_image(precheck_meal_image(encode(red, "JPEG")).image_bytes)
    assert saved.mode == "RGB"
    r, g, b = saved.getpixel((160, 120))  # type: ignore[misc]
    assert r > 150 and g < 80 and b < 80


@pytest.mark.parametrize(("has_transparency", "mode"), [(False, "RGB"), (True, "RGBA")])
def test_palette_png_is_saved_in_full_color(has_transparency: bool, mode: str) -> None:
    # 팔레트(P) 그대로 줄이면 Pillow가 가장 가까운 점만 골라(NEAREST) 계단이 생김 → 줄이기 전에 풀색으로
    palette = noise_image(200, 150).quantize(64).resize((2_000, 1_500))  # 작게 만들고 키움 (큰 무늬 사진 양자화는 느림)
    params: dict[str, object] = {"transparency": 0} if has_transparency else {}
    saved = saved_image(precheck_meal_image(encode(palette, "PNG", **params)).image_bytes)
    assert saved.mode == mode
    assert saved.size == (1_280, 960)


@pytest.mark.parametrize("image_format", ["PNG", "WEBP"])
def test_transparency_is_kept_for_storage(image_format: str) -> None:
    clear = Image.new("RGBA", (320, 240), (0, 0, 0, 0))
    assert saved_image(precheck_meal_image(encode(clear, image_format)).image_bytes).mode == "RGBA"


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
