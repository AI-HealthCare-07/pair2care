"""사진이나 PDF → 글자와 좌표 (api.md 4-6-3 2번).

- 사진 : CLOVA OCR
- 텍스트 PDF(건강in 등에서 받은 것) : OCR 없이 PDF 안의 글자와 좌표를 그대로 꺼냄 → 더 정확하고 CLOVA 비용 없음
- 스캔 PDF(글자 없이 그림만) : 쪽을 그림으로 바꿔 쪽마다 CLOVA
- 비밀번호 걸린 PDF : 사용자가 넣은 비밀번호로 엶. 없으면 PdfLockedError, 틀리면 PdfWrongPasswordError
- 글자가 깨진 쪽 : 화면엔 멀쩡히 보여도 폰트의 글자 대응표가 빠져 꺼내면 엉뚱한 글자가 나옴 (실제 병원 종합검진 PDF에서 확인).
  그 쪽은 버리고, 남은 쪽에서 아무것도 못 찾으면 reason PDF_UNREADABLE로 캡처를 부탁함 (쪽마다 OCR은 비용 때문에 안 함)
쪽이 바뀌면 y에 쪽 높이를 더해서 다른 쪽 글자가 한 줄로 묶이지 않게 함.
"""

import asyncio
import unicodedata
from dataclasses import dataclass
from typing import Any, Final

from ai_worker.ocr.clova import OcrReader, OcrWord

PDF_MAGIC: Final = b"%PDF-"
MAX_TEXT_PAGES: Final = 20  # 글자 꺼내기는 공짜. 종합검진은 수치가 6쪽, 14쪽처럼 흩어져 있음
MAX_SCAN_PAGES: Final = 3  # 스캔 PDF는 쪽마다 CLOVA라 앞쪽만
MIN_LETTERS: Final = 20  # 이보다 글자가 적은 쪽은 깨졌는지 따지지 않음
MIN_READABLE: Final = 0.7
MIN_TEXT_WORDS: Final = 10  # 쪽 글자가 이보다 적고 그림이 있으면 스캔 쪽으로 봄
PAGE_GAP: Final = 100
RENDER_DPI: Final = 200
MAX_RENDER_SIDE: Final = 3000  # 픽셀. A4 200dpi는 약 2339


class PdfLockedError(Exception):
    """비밀번호가 걸린 PDF. 다시 해도 같아서 재시도하지 않고 reason PDF_LOCKED로 알림."""


class PdfWrongPasswordError(PdfLockedError):
    """사용자가 넣은 비밀번호로 안 열림. reason PDF_WRONG_PASSWORD로 알려 다시 넣게 함."""


@dataclass
class ReadWords:
    words: list[OcrWord]
    has_garbled_pages: bool = False  # 글자가 깨진 쪽이 있었음 → 아무것도 못 찾으면 PDF_UNREADABLE


def is_garbled(text: str) -> bool:
    """한글, 영숫자, 문장부호, 기호가 아닌 글자(캐나다 음절 문자, 확장 라틴, U+FFFD 등)가 많으면 깨진 쪽."""
    letters = [ch for ch in text if not ch.isspace() and not ch.isdigit()]
    if len(letters) < MIN_LETTERS:
        return False
    readable = sum(_is_readable(ch) for ch in letters)
    return readable / len(letters) < MIN_READABLE


def _is_readable(ch: str) -> bool:
    if ch == "\ufffd":  # 바꿀 수 없는 글자 표시. 기호(So)라도 깨진 글자로 셈 (#382 CodeRabbit)
        return False
    return "가" <= ch <= "힣" or ch.isascii() or unicodedata.category(ch)[0] in "PS"


def _render(page: Any) -> tuple[bytes, float]:
    """쪽 → jpg와 배율(픽셀/pt). 긴 변이 MAX_RENDER_SIDE를 넘지 않게 (큰 MediaBox로 메모리 폭주 막기, #382 CodeRabbit)."""
    import fitz  # type: ignore[import-untyped]

    zoom = min(RENDER_DPI / 72, MAX_RENDER_SIDE / max(page.rect.width, page.rect.height, 1))
    return page.get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("jpg"), zoom


def _pdf_words(data: bytes, password: str | None = None) -> tuple[ReadWords, list[tuple[float, bytes, float]]]:
    """(글자가 있는 쪽의 글자, OCR할 스캔 쪽 [(y 오프셋, jpg, 배율)]). 쪽마다 따로 판정 (#382 CodeRabbit).

    스캔 쪽(글자가 거의 없고 그림이 있는 쪽)은 앞 MAX_SCAN_PAGES쪽 안에서만, 깨진 쪽이 없을 때만 OCR
    (깨진 PDF는 캡처 안내, 뒤쪽 영상 사진에 CLOVA를 쓰지 않음).
    """
    import fitz  # type: ignore[import-untyped]  # 워커(ai 그룹)에만 있고 타입 정보가 없음. API는 PDF를 열지 않음

    with fitz.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            if password is None:
                raise PdfLockedError
            if not document.authenticate(password):
                raise PdfWrongPasswordError
        words: list[OcrWord] = []
        has_garbled_pages = False
        scan_pages: list[tuple[float, Any]] = []
        offset = 0.0
        for index in range(min(len(document), MAX_TEXT_PAGES)):
            page = document[index]
            page_words = page.get_text("words")
            if is_garbled(page.get_text()):
                has_garbled_pages = True
            elif len(page_words) < MIN_TEXT_WORDS and index < MAX_SCAN_PAGES and page.get_images():
                scan_pages.append((offset, page))
            else:
                words += [OcrWord(text, x0, y0 + offset, x1, y1 + offset) for x0, y0, x1, y1, text, *_ in page_words]
            offset += page.rect.height + PAGE_GAP
        if has_garbled_pages:
            scan_pages = []
        return ReadWords(words, has_garbled_pages), [(at, *_render(page)) for at, page in scan_pages]


async def read_words(data: bytes, reader: OcrReader, password: str | None = None) -> ReadWords:
    if not data.startswith(PDF_MAGIC):
        return ReadWords(await reader.read(data))
    read, scan_pages = await asyncio.to_thread(_pdf_words, data, password)  # PDF 열기, 그리기는 CPU 일이라 스레드로
    for offset, page_image, zoom in scan_pages:
        # OCR 좌표는 픽셀이라 pt로 되돌려 그 쪽 자리에 둠 (다른 쪽 글자와 한 줄로 묶이지 않게)
        read.words += [
            OcrWord(word.text, word.x0 / zoom, word.y0 / zoom + offset, word.x1 / zoom, word.y1 / zoom + offset)
            for word in await reader.read(page_image)
        ]
    return read
