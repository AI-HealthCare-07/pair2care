"""결과지 인식 파이프라인 (ai_worker/ocr). 실제 CLOVA, LLM 없이 가상 결과지 글자와 스텁으로 확인함 (가상 데이터만)."""

import os
import sys
from datetime import date
from decimal import Decimal
from math import cos, radians, sin
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from ai_worker.ocr.clova import ClovaReader, OcrWord, words_from_response
from ai_worker.ocr.document import is_garbled
from ai_worker.ocr.fields import in_range, to_value
from ai_worker.ocr.layout import group_lines
from ai_worker.ocr.llm_extract import ExtractError, parse
from ai_worker.ocr.masking import mask_lines
from ai_worker.ocr.pipeline import read_checkup
from ai_worker.ocr.regex_extract import extract, extract_with_doubts

TODAY = date(2026, 12, 12)
ROWS = [
    ["성명", "홍길동"],
    ["주민등록번호", "800315-1******"],
    ["연락처", "010-1234-5678"],
    ["검진일", "2026년 11월 20일"],
    ["허리둘레", "91.0", "cm", "<90"],
    ["혈압(최고/최저)", "134/86", "mmHg", "<120/80"],
    ["공복혈당", "108", "mg/dL", "<100"],
    ["총콜레스테롤", "212", "mg/dL", "<200"],
    ["HDL 콜레스테롤", "44", "mg/dL", ">=60"],
    ["중성지방", "162", "mg/dL", "<150"],
    ["LDL 콜레스테롤", "136", "mg/dL", "<130"],
    ["당화혈색소", "5.8", "%", "<5.7"],
]
EXPECTED = {
    "checked_on": date(2026, 11, 20),
    "systolic_bp": 134,
    "diastolic_bp": 86,
    "fasting_glucose": 108,
    "waist_cm": Decimal("91.0"),
    "triglyceride": 162,
    "hdl_cholesterol": 44,
    "hba1c": Decimal("5.8"),
}


def table_words(rows: list[list[str]]) -> list[OcrWord]:
    """CLOVA처럼 열 단위 순서로 (이름 열 전부 → 값 열 전부 → ...). 줄마다 y를 조금씩 흔듦."""
    words = []
    for column in range(4):
        for row_index, row in enumerate(rows):
            if column < len(row):
                y = 100 + row_index * 50 + (column % 2) * 3
                words.append(OcrWord(row[column], 80 + column * 250, y, 80 + column * 250 + 100, y + 30))
    return words


class FakeReader:
    def __init__(self, rows: list[list[str]]) -> None:
        self.rows = rows

    async def read(self, image: bytes) -> list[OcrWord]:
        return table_words(self.rows)


class FakeExtractor:
    def __init__(self, answer: dict[str, Any] | Exception) -> None:
        self.answer = answer
        self.seen: list[str] = []

    async def extract(self, lines: list[str]) -> tuple[dict[str, Any], dict[str, int]]:
        self.seen = lines
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer, {"input_tokens": 10}


class LayoutMaskRegexTests(TestCase):
    def test_columns_become_rows_and_personal_lines_are_removed(self) -> None:
        lines = group_lines(table_words(ROWS))
        assert lines[5] == "혈압(최고/최저) 134/86 mmHg <120/80"
        masked = mask_lines(lines)
        joined = "\n".join(masked)
        for secret in ("홍길동", "800315", "010-1234"):
            assert secret not in joined
        assert "검진일 2026년 11월 20일" in masked

    def test_inline_personal_patterns_are_masked(self) -> None:
        assert mask_lines(["비고 800315-1234567 문의 02-123-4567"]) == ["비고 [가림] 문의 [가림]"]

    def test_regex_reads_values_not_reference_ranges(self) -> None:
        assert extract(mask_lines(group_lines(table_words(ROWS)))) == EXPECTED

    def test_tilted_photo_keeps_rows(self) -> None:
        # 4도만 기울어도 옆 줄 값과 묶이던 것 (12/21 노이즈 실험). 양쪽 15도까지
        for degree in (0, 4, -4, 8, -8, 15, -15):
            angle = radians(degree)
            fields = [
                {
                    "inferText": word.text,
                    "boundingPoly": {
                        "vertices": [
                            {"x": x * cos(angle) - y * sin(angle), "y": x * sin(angle) + y * cos(angle)}
                            for x, y in (
                                (word.x0, word.y0),
                                (word.x1, word.y0),
                                (word.x1, word.y1),
                                (word.x0, word.y1),
                            )
                        ]
                    },
                }
                for word in table_words(ROWS)
            ]
            words = words_from_response({"images": [{"inferResult": "SUCCESS", "fields": fields}]})
            assert extract(mask_lines(group_lines(words))) == EXPECTED, degree

    def test_regex_split_blood_pressure_and_similar_tests(self) -> None:
        lines = ["이완기 혈압 82 mmHg", "수축기 혈압 128 mmHg", "식후혈당 160", "공복 혈당 99", "LDL 140", "TG 210"]
        found = extract(lines)
        assert (found["systolic_bp"], found["diastolic_bp"]) == (128, 82)
        assert found["fasting_glucose"] == 99  # 식후혈당 줄은 건너뜀
        assert found["triglyceride"] == 210
        assert found["hdl_cholesterol"] is None  # LDL은 HDL이 아님

    def test_blood_pressure_line_without_a_name(self) -> None:
        def read(*lines: str) -> tuple[int | None, int | None]:
            values = extract_with_doubts(list(lines))[0]
            return values["systolic_bp"], values["diastolic_bp"]

        # 공단 결과지 모양 : 이름, 값, 이름이 세 줄로 나뉨 (숫자는 가상)
        value_line = "134 / 86 mmHg ■ 고혈압 전단계(수축기 120-139 또는 이완기 80-89)"
        assert read("고혈압", value_line, "(수축기/이완기)", "□ 고혈압의심(140 이상 또는 90 이상)") == (134, 86)
        assert read("120/80 mmHg 미만", "<120/80 mmHg", "134/86") == (None, None)  # 참고치, 단위 없는 숫자
        assert read("134/86 mmHg", "128/82 mmHg") == (None, None)  # 어느 쪽이 이번 값인지 모름
        assert read("280/180 mmHg 134/86 mmHg") == (None, None)  # 범위를 벗어난 이번 값 옆의 이전 결과
        assert read("< 120/80 mmHg") == (None, None)
        assert read("< 120/80 mmHg", "134/86 mmHg") == (134, 86)  # 참고치는 세지 않음
        assert read("혈압 134/86", "128/82 mmHg") == (134, 86)  # 이름 있는 줄이 먼저
        # "정상", "목표", "기준" 뒤의 숫자는 내 혈압이 아님 (#669 현지 리뷰). 값 뒤에 붙은 판정 "정상"은 그대로 읽음
        assert read("정상 120/80 mmHg", "목표는 130/80 mmHg 입니다", "판정 기준: 140/90 mmHg") == (None, None)
        assert read("정상 120/80 mmHg", "134/86 mmHg") == (134, 86)
        assert read("118 / 76 mmHg ■ 정상 □ 고혈압 전단계") == (118, 76)
        # OCR이 글자를 띄워 읽은 안내어 (#669 CodeRabbit). "측정 상태"는 "정 상"이 아님
        for word in ("정 상", "목 표", "기 준"):  # 한 번에 넣으면 쌍이 여럿이라 비워져서 따로 봄
            assert read(f"{word} 120/80 mmHg") == (None, None), word
        assert read("118 / 76 mmHg ■ 정 상") == (118, 76)
        for state in ("측정 상태", "측 정 상태", "측정상태"):
            assert read(f"{state} 118/76 mmHg") == (118, 76), state
        # 안내어와 숫자가 두 줄로 나뉜 것 (#669 CodeRabbit). 값 뒤에 붙은 판정 다음 줄은 안내로 안 봄
        for guide in ("정상", "정 상", "목표 혈압", "판정 기준:"):
            assert read(guide, "120/80 mmHg") == (None, None), guide
            assert read(guide, "120/80 mmHg", "134/86 mmHg") == (134, 86), guide
        assert read("공복혈당 99 ■ 정상", "118/76 mmHg ■ 정상") == (118, 76)
        assert read("■ 정상", "118/76 mmHg") == (118, 76)

    def test_blood_pressure_without_a_name_keeps_other_values(self) -> None:
        """이름 없는 줄에서 혈압을 채워도 먼저 읽은 날짜와 수치는 그대로 (#669 CodeRabbit)"""
        found = extract(["검진일 2026-12-20", "공복혈당 99", "134/86 mmHg"])
        assert (found["checked_on"], found["fasting_glucose"]) == (date(2026, 12, 20), 99)
        assert (found["systolic_bp"], found["diastolic_bp"]) == (134, 86)

    def test_regex_two_items_per_line_and_reference_first(self) -> None:
        # 좌우 두 표 : 한 줄에 항목이 둘. 참고치가 앞 : "90 미만"은 값이 아님 (12/12 벤치에서 찾은 실패)
        found = extract(
            [
                "혈압(최고/최저) 146/63 LDL 콜레스테롤 126",
                "허리둘레 90 미만 72.0 cm",
                "공복혈당 100 미만 144",
                "혈색소 13~16.5 12.4 당화혈색소 5.7 미만 6.1",
            ]
        )
        assert (found["systolic_bp"], found["diastolic_bp"]) == (146, 63)
        assert found["waist_cm"] == Decimal("72.0") and found["fasting_glucose"] == 144
        assert found["hba1c"] == Decimal("6.1")
        assert found["hdl_cholesterol"] is None  # LDL 조각의 126은 HDL로 안 감

    def test_range_and_blood_pressure_order(self) -> None:
        values = dict(EXPECTED, fasting_glucose=999, checked_on=date(2027, 1, 1))
        checked = in_range(values, TODAY)
        assert checked["fasting_glucose"] is None and checked["checked_on"] is None
        flipped = in_range(dict(EXPECTED, systolic_bp=80, diastolic_bp=90), TODAY)
        assert flipped["systolic_bp"] is None and flipped["diastolic_bp"] is None

    def test_parse_and_clova_failure(self) -> None:
        assert parse('```json\n{"hba1c": 5.8, "name": "x"}\n```')["hba1c"] == 5.8
        with self.assertRaises(ExtractError):
            parse("모르겠어요")
        with self.assertRaises(RuntimeError):
            words_from_response({"images": [{"inferResult": "ERROR"}]})


class ClovaUrlTests(IsolatedAsyncioTestCase):
    async def test_missing_llm_key_keeps_regex_values(self) -> None:
        # 키가 없으면 재시도 3번 뒤 FAILED가 아니라 정규식 값만 남김 (api.md 4-6-3, #392 CodeRabbit)
        from ai_worker.ocr.llm_extract import AnthropicExtractor

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            result = await read_checkup(b"jpg", TODAY, FakeReader(ROWS), AnthropicExtractor())
        assert result.values == EXPECTED
        assert result.llm_error == "no_key"

    async def test_http_url_is_refused_before_sending(self) -> None:
        with patch.dict(os.environ, {"CLOVA_OCR_INVOKE_URL": "http://ocr.example", "CLOVA_OCR_SECRET": "test-secret"}):
            with self.assertRaises(RuntimeError):
                await ClovaReader().read(b"image")


class PipelineTests(IsolatedAsyncioTestCase):
    async def test_regex_and_llm_agree(self) -> None:
        llm = {key: (str(value) if isinstance(value, date) else value) for key, value in EXPECTED.items()}
        extractor = FakeExtractor(llm)
        result = await read_checkup(b"jpg", TODAY, FakeReader(ROWS), extractor)
        assert result.values == EXPECTED
        assert result.needs_check == [] and result.found_count == 8
        assert not any("홍길동" in line for line in extractor.seen)  # LLM엔 마스킹된 줄만

    async def test_two_candidates_in_one_line_need_check_even_if_both_agree(self) -> None:
        # 정정 발급 결과지 : 한 줄에 취소값 139와 최종값 116. 정규식과 LLM이 같은 139를 골라도 확인 필요
        rows = [*ROWS[:5], ["수축기혈압", "139", "116", "mmHg"], ["이완기혈압", "86", "mmHg"], *ROWS[6:]]
        llm = dict(EXPECTED, checked_on="2026-11-20", systolic_bp=139)
        result = await read_checkup(b"jpg", TODAY, FakeReader(rows), FakeExtractor(llm))
        assert result.values["systolic_bp"] == 139
        assert result.needs_check == ["systolic_bp"]

    async def test_one_number_line_and_normal_blood_pressure_need_no_check(self) -> None:
        # 숫자 하나뿐인 줄, "134/86"처럼 수축기와 이완기가 한 줄인 혈압은 후보 하나로 봄
        rows = [*ROWS[:5], ["수축기혈압", "134", "mmHg"], ["이완기혈압", "86", "mmHg"], *ROWS[6:]]
        llm = dict(EXPECTED, checked_on="2026-11-20")
        for table in (ROWS, rows):
            result = await read_checkup(b"jpg", TODAY, FakeReader(table), FakeExtractor(llm))
            assert result.values == EXPECTED and result.needs_check == []

    def test_doubts_by_line_shape(self) -> None:
        header = "검사항목 현재결과 이전결과 임상참고치"
        cases = [
            (["혈압 134/86 116/76"], {"systolic_bp", "diastolic_bp"}),
            (["혈압 134/86 150/999"], set()),  # 이완기가 범위 밖인 쌍은 후보가 아님
            (["수축기혈압 139 취소 수축기혈압 116"], {"systolic_bp"}),  # 같은 이름이 한 줄에 두 번
            ([header, "공복혈당 87 93 70~99"], set()),  # 이전 결과 열이 있는 종합검진 표
            (["정정 발급", header, "공복혈당 87 93 70~99"], {"fasting_glucose"}),
            (["수정 발급", header, "공복혈당 87 93 70~99"], {"fasting_glucose"}),
            (["정 정 발 급", header, "공복혈당 87 93 70~99"], {"fasting_glucose"}),  # 글자를 띄운 제목
            ([header, "공복혈당 87 93 70~99", "소견 : 생활습관 수정 권고"], set()),  # 소견란 말은 정정 문서가 아님
            ([header, "공복혈당 87 93 70~99", "소견 : 약 변경은 의사와 상의"], set()),
            ([header, "공복혈당 87 93 70~99", "종합판정 정상"], set()),  # 붙여 읽으면 "판정정상"
        ]
        for lines, expected in cases:
            with self.subTest(lines=lines):
                assert extract_with_doubts(lines)[1] == expected

    async def test_llm_number_not_in_text_is_dropped(self) -> None:
        # LLM이 원문에 없는 숫자(110)를 내면 버리고 정규식 값을 쓰되 확인 필요로 표시
        llm = dict(EXPECTED, checked_on="2026-11-20", fasting_glucose=110)
        result = await read_checkup(b"jpg", TODAY, FakeReader(ROWS), FakeExtractor(llm))
        assert result.values["fasting_glucose"] == 108
        assert result.needs_check == ["fasting_glucose"]

    async def test_llm_value_wins_when_both_differ(self) -> None:
        # 둘 다 원문 숫자인데 다르면 LLM 값 + 확인 필요 (벤치에서 LLM이 더 정확)
        rows = [*ROWS[:6], ["공복혈당", "100 미만", "108"], *ROWS[7:]]
        llm = dict(EXPECTED, checked_on="2026-11-20", waist_cm=90)  # 원문에 있는 다른 숫자(참고치 90)
        result = await read_checkup(b"jpg", TODAY, FakeReader(rows), FakeExtractor(llm))
        assert result.values["waist_cm"] == Decimal("90.0")
        assert result.needs_check == ["waist_cm"]

    async def test_llm_fills_what_regex_missed(self) -> None:
        rows = [["검진일", "2026.11.20"], ["혈압", "수치", "134", "86"]]  # 정규식이 못 읽는 모양
        llm = {"checked_on": "2026-11-20", "systolic_bp": 134, "diastolic_bp": 86}
        result = await read_checkup(b"jpg", TODAY, FakeReader(rows), FakeExtractor(llm))
        assert (result.values["systolic_bp"], result.values["diastolic_bp"]) == (134, 86)
        assert {"systolic_bp", "diastolic_bp"} <= set(result.needs_check)

    async def test_llm_failure_keeps_regex_values(self) -> None:
        error = ExtractError("x")
        error.usage = {"input_tokens": 5}
        result = await read_checkup(b"jpg", TODAY, FakeReader(ROWS), FakeExtractor(error))
        assert result.values == EXPECTED
        assert not result.is_llm_ok
        assert set(result.needs_check) == set(EXPECTED)  # 한쪽만 읽어서 모두 확인 필요
        assert result.usages == [{"input_tokens": 5}]


def text_pdf(rows: list[list[str]], pages: int = 1) -> bytes:
    """건강in에서 받은 것 같은 텍스트 PDF (가상). 표를 칸 위치에 맞춰 글자로 씀."""
    import fitz  # type: ignore[import-untyped]

    document = fitz.open()
    for _ in range(pages):
        page = document.new_page()
        for row_index, row in enumerate(rows):
            for column, cell in enumerate(row):
                page.insert_text((60 + column * 130, 80 + row_index * 24), cell, fontsize=11, fontname="korea")
    return bytes(document.tobytes())


def scan_pixmap() -> Any:
    import fitz  # type: ignore[import-untyped]

    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), False)
    pixmap.clear_with(200)
    return pixmap


class CountingReader(FakeReader):
    def __init__(self, rows: list[list[str]]) -> None:
        super().__init__(rows)
        self.calls = 0

    async def read(self, image: bytes) -> list[OcrWord]:
        self.calls += 1
        return await super().read(image)


class PdfTests(IsolatedAsyncioTestCase):
    async def test_text_pdf_is_read_without_ocr(self) -> None:
        # 텍스트 PDF는 CLOVA를 부르지 않고 PDF 안의 글자로 읽음 (같은 값, 비용 없음)
        reader = CountingReader([])
        result = await read_checkup(
            text_pdf(ROWS), TODAY, reader, FakeExtractor(dict(EXPECTED, checked_on="2026-11-20"))
        )
        assert result.values == EXPECTED
        assert reader.calls == 0
        assert result.reason is None

    async def test_scanned_pdf_pages_go_to_ocr(self) -> None:
        # 글자가 없는 PDF(스캔)는 쪽을 그림으로 바꿔 쪽마다 CLOVA. 앞 3쪽까지만
        import fitz  # type: ignore[import-untyped]

        document = fitz.open()
        for _ in range(4):
            document.new_page().insert_image(fitz.Rect(50, 50, 200, 200), pixmap=scan_pixmap())  # 글자 없이 그림만
        reader = CountingReader(ROWS)
        result = await read_checkup(bytes(document.tobytes()), TODAY, reader, FakeExtractor({}))
        assert reader.calls == 3
        assert result.values["fasting_glucose"] == 108  # 첫 쪽 정규식 값 (같은 값이 다음 쪽에도 있지만 첫 값)

    async def test_text_page_and_scanned_page_are_both_read(self) -> None:
        # 1쪽은 글자, 2쪽은 스캔 그림이면 둘 다 읽음 (쪽마다 판정, #382 CodeRabbit)
        import fitz  # type: ignore[import-untyped]

        document = fitz.open(stream=text_pdf([["허리둘레", "91.0", "cm"], *[["안내", "문장"]] * 5]), filetype="pdf")
        document.new_page().insert_image(fitz.Rect(50, 50, 200, 200), pixmap=scan_pixmap())
        reader = CountingReader([["공복혈당", "108", "mg/dL"]])
        result = await read_checkup(bytes(document.tobytes()), TODAY, reader, FakeExtractor({}))
        assert reader.calls == 1
        assert (result.values["waist_cm"], result.values["fasting_glucose"]) == (Decimal("91.0"), 108)

    def test_huge_page_is_rendered_small(self) -> None:
        import fitz  # type: ignore[import-untyped]

        from ai_worker.ocr.document import MAX_RENDER_SIDE, _render

        page = fitz.open().new_page(width=14400, height=14400)
        image, zoom = _render(page)
        assert round(14400 * zoom) <= MAX_RENDER_SIDE

    async def test_locked_pdf_is_reported_not_retried(self) -> None:
        import fitz  # type: ignore[import-untyped]

        document = fitz.open(stream=text_pdf(ROWS), filetype="pdf")
        locked = document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="800315", owner_pw="owner")
        reader = CountingReader(ROWS)
        result = await read_checkup(bytes(locked), TODAY, reader, FakeExtractor({}))
        assert result.reason == "PDF_LOCKED"
        assert result.found_count == 0 and reader.calls == 0 and result.usages == []
        # 비밀번호가 맞으면 읽고, 틀리면 다시 넣게 알림
        opened = await read_checkup(bytes(locked), TODAY, reader, FakeExtractor({}), "800315")
        assert opened.reason is None and opened.found_count == 8
        wrong = await read_checkup(bytes(locked), TODAY, reader, FakeExtractor({}), "800316")
        assert (wrong.reason, wrong.found_count) == ("PDF_WRONG_PASSWORD", 0)
        # 안 잠긴 PDF에 비밀번호가 와도 그대로 읽음
        assert (await read_checkup(text_pdf(ROWS), TODAY, reader, FakeExtractor({}), "800315")).found_count == 8


GARBLED_MARK = "GARBLEDPAGE"


def garbled_pdf(good_rows: list[list[str]] | None = None) -> bytes:
    """깨진 쪽 하나 + (있으면) 멀쩡한 쪽. 깨진 글자는 테스트 폰트로 못 그려서, 표시 글자로 is_garbled를 바꿔 끼움."""
    import fitz  # type: ignore[import-untyped]

    document = fitz.open()
    page = document.new_page()
    for line_no in range(10):
        page.insert_text((60, 80 + line_no * 24), f"{GARBLED_MARK} 공복혈당 124 121", fontsize=11, fontname="korea")
    if good_rows:
        good = document.new_page()
        for row_index, row in enumerate(good_rows):
            for column, cell in enumerate(row):
                good.insert_text((60 + column * 130, 80 + row_index * 24), cell, fontsize=11, fontname="korea")
    return bytes(document.tobytes())


@patch("ai_worker.ocr.document.is_garbled", lambda text: GARBLED_MARK in text)
class GarbledPdfTests(IsolatedAsyncioTestCase):
    async def test_garbled_pdf_asks_for_capture_without_llm(self) -> None:
        extractor = FakeExtractor(EXPECTED)
        extractor.extract = AsyncMock(side_effect=AssertionError("깨진 글자는 LLM에 안 보냄"))  # type: ignore[method-assign]
        result = await read_checkup(garbled_pdf(), TODAY, CountingReader([]), extractor)
        assert result.reason == "PDF_UNREADABLE" and result.found_count == 0

    async def test_good_pages_still_read_when_some_are_garbled(self) -> None:
        result = await read_checkup(garbled_pdf(ROWS), TODAY, CountingReader([]), FakeExtractor({}))
        assert result.reason is None
        assert result.values["fasting_glucose"] == 108  # 깨진 쪽의 124는 안 읽음


class IsGarbledTests(TestCase):
    def test_is_garbled(self) -> None:
        assert is_garbled("ᖒ໦ ᔾ ᬵᯝ áḥᯝ ⧌ ❳ᱸ ĞĂůƚŚ ƉƌŽŵŽƟŽŶͲ DĞĚŝĐĂů ǆĂŵŝŶĂƟŽŶ")
        assert not is_garbled("혈액 검사 결과 요산 증가가 관찰됩니다. 공복혈당 87 mg/dL (70~99) ↑ ※")


class HeaderLineTests(TestCase):
    def test_checked_on_survives_header_masking_but_birthdate_does_not(self) -> None:
        line = "성명: 가나다 생년월일: 1983년 06월 12일 검진일: 2025년 08월 02일"
        assert mask_lines([line]) == ["검진일: 2025년 08월 02일"]
        assert extract(mask_lines([line]))["checked_on"] == date(2025, 8, 2)

    def test_current_result_not_previous(self) -> None:
        # 현재결과 | 이전결과 | 참고치 표 (종합검진 결과지 꼴)
        values = extract(["공복혈당 87 93 70 ~ 99 mg/dL", "HbA1C(당화혈색소) 5.1 5.3 4.0 ~ 6.4 %"])
        assert (values["fasting_glucose"], values["hba1c"]) == (87, Decimal("5.1"))


class ReviewFixTests(IsolatedAsyncioTestCase):
    """#382 CodeRabbit 리뷰에서 고친 것."""

    def test_huge_number_is_none_not_crash(self) -> None:
        assert to_value("waist_cm", "1e27") is None and to_value("waist_cm", "88.5") == Decimal("88.5")

    def test_spaced_reference_and_range_are_not_values(self) -> None:
        assert extract(["공복혈당 < 100"])["fasting_glucose"] is None
        assert extract(["허리둘레 70-99 cm"])["waist_cm"] is None
        assert extract(["공복혈당 108 mg/dL <100", "중성지방 60 ~ 149 132"])["fasting_glucose"] == 108
        assert extract(["중성지방 60 ~ 149 132"])["triglyceride"] == 132

    def test_name_without_label_is_masked(self) -> None:
        # 라벨 없는 머리말 이름도 LLM에 안 감 (REQ-NFR-010, #382 현지 리뷰)
        # 님, 귀하가 붙은 줄은 통째로 빠짐. 낱자로 띄워 읽거나 앞말과 붙은 이름도 (#382 CodeRabbit)
        header = [
            "홍길동 님의 건강검진 결과",
            "김영희님 검진 결과",
            "홍길동 귀하",
            "홍 길 동 님의 건강검진 결과",
            "검진결과홍길동님",
            "홍길동 귀 하 검진 결과",  # OCR이 띄워 읽은 귀하
        ]
        assert mask_lines([*header, "공복혈당 108 mg/dL <100"]) == ["공복혈당 108 mg/dL <100"]
        # 같은 줄의 검진일 조각은 남김 (성명 라벨 줄과 같게)
        assert mask_lines(["홍길동 님 검진일 2025.08.02"]) == ["검진일 2025.08.02"]

    def test_plain_rrn_and_phone_are_masked(self) -> None:
        assert mask_lines(["비고 8003151234567", "비고 01012345678", "공복혈당 108"]) == [
            "비고 [가림]",
            "비고 [가림]",
            "공복혈당 108",
        ]

    def test_spaced_phone_is_masked_but_spaced_values_are_not(self) -> None:
        # "연락처" 라벨이 윗줄에 따로 있으면 라벨 줄만 빠지고 번호 줄이 남던 구멍
        assert mask_lines(["연락처", "010 1234 5678", "비고 011 234 5678"]) == ["[가림]", "비고 [가림]"]
        assert mask_lines(["혈압 120 80 mmHg", "총콜레스테롤 210 1234 5678"]) == [
            "혈압 120 80 mmHg",
            "총콜레스테롤 210 1234 5678",
        ]

    def test_number_format_is_not_spaced_phone(self) -> None:
        assert mask_lines(["중성지방 1,010 150 2024"]) == ["중성지방 1,010 150 2024"]
        assert mask_lines(["비고,010 1234 5678", "비고.010 1234 5678"]) == ["비고,[가림]", "비고.[가림]"]
        assert mask_lines(["1.010 1234 5678", "2,010 1234 5678"]) == ["1.[가림]", "2,[가림]"]

    def test_spaced_rrn_is_masked(self) -> None:
        assert mask_lines(["비고 900101 1234567", "공복혈당 108"]) == ["비고 [가림]", "공복혈당 108"]

    def test_after_meal_glucose_is_not_fasting(self) -> None:
        for line in ("식후 2시간 혈당 140 mg/dL", "식후 3시간 혈당 140", "식후 30분 혈당 140", "식후혈당 140"):
            assert extract([line])["fasting_glucose"] is None, line
        assert extract(["혈당 98 mg/dL"])["fasting_glucose"] == 98

    def test_absurdly_large_number_is_dropped_before_int(self) -> None:
        assert to_value("systolic_bp", "1e200000") is None
        assert to_value("systolic_bp", "128") == 128

    def test_replacement_char_counts_as_garbled(self) -> None:
        assert is_garbled("�" * 30 + " 혈압")

    def test_layout_is_same_with_running_center(self) -> None:
        words = [
            OcrWord(str(index), index * 10, 100 + index % 3, index * 10 + 8, 112 + index % 3) for index in range(500)
        ]
        assert len(group_lines(words)) == 1

    async def test_llm_request_error_falls_back_to_regex(self) -> None:
        result = await read_checkup(
            b"img", TODAY, FakeReader(ROWS), FakeExtractor(ExtractError("요청 실패 TimeoutError"))
        )
        assert not result.is_llm_ok and result.values["fasting_glucose"] == 108
        assert result.llm_error == "format"  # 까닭을 정하지 않은 ExtractError는 형식 오류로 셈

    async def test_dotted_date_is_grounded_and_label_lines_reach_llm(self) -> None:
        rows = [
            ["검진일", "2026.11.20"],
            ["검사 항목", "현재결과"],
            ["공복혈당"],
            ["108", "mg/dL"],
            ["이 검사는 공복에 합니다"],
        ]
        extractor = FakeExtractor({"checked_on": "2026-11-20"})
        result = await read_checkup(b"img", TODAY, FakeReader(rows), extractor)
        assert result.values["checked_on"] == date(2026, 11, 20) and "checked_on" not in result.needs_check
        assert "검사 항목 현재결과" in extractor.seen and "공복혈당" in extractor.seen  # 이름만 있는 줄도 보냄
        assert "이 검사는 공복에 합니다" not in extractor.seen  # 설명 문장은 뺌


class FakeAnthropic:
    """AsyncAnthropic 대신. messages.create에 넘긴 인자를 기억하고 정해 둔 답을 돌려줌 (실제 호출 없음).

    CI엔 anthropic 패키지가 없어서 sys.modules에 끼워 넣음 (test_llm_recommendation.py와 같은 방식, #497 지연 리뷰)
    """

    def __init__(self, message: Any) -> None:
        self.message = message
        self.kwargs: dict[str, Any] = {}
        self.messages = self

    def __call__(self, **_: Any) -> "FakeAnthropic":
        return self

    async def __aenter__(self) -> "FakeAnthropic":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self.message


def claude_message(text: str, stop_reason: str = "end_turn") -> Any:
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=300, output_tokens=70),
    )


class HaikuExtractTests(IsolatedAsyncioTestCase):
    """하이쿠 5.5는 생각이 기본으로 켜져 512토큰에 잘림 (12/17 챗봇 답 쓰기와 같은 원인, #493 리뷰). 칸 옮기기는 생각을 끔."""

    async def extract_with(self, message: Any) -> tuple[FakeAnthropic, Any]:
        from ai_worker.ocr.llm_extract import AnthropicExtractor

        fake = FakeAnthropic(message)
        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch.dict(sys.modules, {"anthropic": SimpleNamespace(AsyncAnthropic=fake)}),
        ):
            try:
                return fake, await AnthropicExtractor().extract(["공복혈당 108 mg/dL"])
            except ExtractError as exc:
                return fake, exc

    async def test_extract_turns_thinking_off(self) -> None:
        fake, result = await self.extract_with(claude_message('{"fasting_glucose": 108}'))
        assert fake.kwargs["thinking"] == {"type": "disabled"}
        values, tokens = result
        assert values["fasting_glucose"] == 108 and tokens["output_tokens"] == 70

    async def test_cut_by_max_tokens_is_named(self) -> None:
        _, error = await self.extract_with(claude_message('{"fasting_glu', stop_reason="max_tokens"))
        assert isinstance(error, ExtractError) and error.reason == "max_tokens"
        assert error.usage is not None and error.usage["output_tokens"] == 70
