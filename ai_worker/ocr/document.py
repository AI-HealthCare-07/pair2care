"""사진이나 PDF → 글자와 좌표 (api.md 4-6-3 2번).

- 사진 : CLOVA OCR
- 텍스트 PDF(건강in 등에서 받은 것) : OCR 없이 PDF 안의 글자와 좌표를 그대로 꺼냄 → 더 정확하고 CLOVA 비용 없음
- 스캔 PDF(글자 없이 그림만) : 쪽을 그림으로 바꿔 쪽마다 CLOVA
- 비밀번호 걸린 PDF : PdfLockedError
- 글자가 깨진 쪽 : 화면엔 멀쩡히 보여도 폰트의 글자 대응표가 빠져 꺼내면 엉뚱한 글자가 나옴 (실제 병원 종합검진 PDF에서 확인).
  그 쪽은 버리고, 남은 쪽에서 아무것도 못 찾으면 reason PDF_UNREADABLE로 캡처를 부탁함 (쪽마다 OCR은 비용 때문에 안 함)
쪽이 바뀌면 y에 쪽 높이를 더해서 다른 쪽 글자가 한 줄로 묶이지 않게 함.
"""

import asyncio
import unicodedata
from dataclasses import dataclass
from typing import Final

from ai_worker.ocr.clova import OcrReader, OcrWord

PDF_MAGIC: Final = b"%PDF-"
MAX_TEXT_PAGES: Final = 20  # 글자 꺼내기는 공짜. 종합검진은 수치가 6쪽, 14쪽처럼 흩어져 있음
MAX_SCAN_PAGES: Final = 3  # 스캔 PDF는 쪽마다 CLOVA라 앞쪽만
MIN_LETTERS: Final = 20  # 이보다 글자가 적은 쪽은 깨졌는지 따지지 않음
MIN_READABLE: Final = 0.7
MIN_TEXT_WORDS: Final = 10  # 이보다 적으면 글자가 없는 스캔 PDF로 봄
PAGE_GAP: Final = 100
RENDER_DPI: Final = 200


class PdfLockedError(Exception):
    """비밀번호가 걸린 PDF. 다시 해도 같아서 재시도하지 않고 reason PDF_LOCKED로 알림."""


@dataclass
class ReadWords:
    words: list[OcrWord]
    has_garbled_pages: bool = False  # 글자가 깨진 쪽이 있었음 → 아무것도 못 찾으면 PDF_UNREADABLE


def is_garbled(text: str) -> bool:
    """한글, 영숫자, 문장부호, 기호가 아닌 글자(캐나다 음절 문자, 확장 라틴 등)가 많으면 깨진 쪽."""
    letters = [ch for ch in text if not ch.isspace() and not ch.isdigit()]
    if len(letters) < MIN_LETTERS:
        return False
    readable = sum("가" <= ch <= "힣" or ch.isascii() or unicodedata.category(ch)[0] in "PS" for ch in letters)
    return readable / len(letters) < MIN_READABLE


def _pdf_text_words(data: bytes) -> tuple[ReadWords, list[bytes]]:
    """(텍스트 PDF의 글자, 스캔 PDF면 그릴 쪽 jpg들). 스캔이면 글자는 비어 있음."""
    import fitz  # type: ignore[import-untyped]  # 워커(ai 그룹)에만 있고 타입 정보가 없음. API는 PDF를 열지 않음

    with fitz.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise PdfLockedError
        pages = [document[index] for index in range(min(len(document), MAX_TEXT_PAGES))]
        words: list[OcrWord] = []
        has_garbled_pages = False
        offset = 0.0
        for page in pages:
            if is_garbled(page.get_text()):
                has_garbled_pages = True
            else:
                for x0, y0, x1, y1, text, *_ in page.get_text("words"):
                    words.append(OcrWord(text, x0, y0 + offset, x1, y1 + offset))
            offset += page.rect.height + PAGE_GAP
        if len(words) >= MIN_TEXT_WORDS or has_garbled_pages:
            return ReadWords(words, has_garbled_pages), []
        scan_pages = pages[:MAX_SCAN_PAGES]
        return ReadWords([]), [page.get_pixmap(dpi=RENDER_DPI).tobytes("jpg") for page in scan_pages]


async def read_words(data: bytes, reader: OcrReader) -> ReadWords:
    if not data.startswith(PDF_MAGIC):
        return ReadWords(await reader.read(data))
    text, scanned_pages = await asyncio.to_thread(_pdf_text_words, data)  # PDF 열기, 그리기는 CPU 일이라 스레드로
    if not scanned_pages:
        return text
    words: list[OcrWord] = []
    offset = 0.0
    for page_image in scanned_pages:
        page_words = await reader.read(page_image)
        words += [OcrWord(word.text, word.x0, word.y0 + offset, word.x1, word.y1 + offset) for word in page_words]
        offset += max((word.y1 for word in page_words), default=0) + PAGE_GAP
    return ReadWords(words)
