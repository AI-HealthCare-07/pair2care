"""사진이나 PDF → 글자와 좌표 (api.md 4-6-3 2번).

- 사진 : CLOVA OCR
- 텍스트 PDF(건강in 등에서 받은 것) : OCR 없이 PDF 안의 글자와 좌표를 그대로 꺼냄 → 더 정확하고 CLOVA 비용 없음
- 스캔 PDF(글자 없이 그림만) : 쪽을 그림으로 바꿔 쪽마다 CLOVA
- 비밀번호 걸린 PDF : PdfLockedError
쪽이 바뀌면 y에 쪽 높이를 더해서 다른 쪽 글자가 한 줄로 묶이지 않게 함.
"""

import asyncio
from typing import Final

from ai_worker.ocr.clova import OcrReader, OcrWord

PDF_MAGIC: Final = b"%PDF-"
MAX_PDF_PAGES: Final = 3  # 결과지 수치는 앞쪽에 있음. 뒤쪽(문진, 안내문)까지 읽으면 비용과 엉뚱한 숫자만 늘어남
MIN_TEXT_WORDS: Final = 10  # 이보다 적으면 글자가 없는 스캔 PDF로 봄
PAGE_GAP: Final = 100
RENDER_DPI: Final = 200


class PdfLockedError(Exception):
    """비밀번호가 걸린 PDF. 다시 해도 같아서 재시도하지 않고 reason PDF_LOCKED로 알림."""


def _pdf_text_words(data: bytes) -> tuple[list[OcrWord], list[bytes]]:
    """(텍스트 PDF의 글자, 스캔 PDF면 그릴 쪽 jpg들). 둘 중 하나만 채움."""
    import fitz  # type: ignore[import-untyped]  # 워커(ai 그룹)에만 있고 타입 정보가 없음. API는 PDF를 열지 않음

    with fitz.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise PdfLockedError
        pages = [document[index] for index in range(min(len(document), MAX_PDF_PAGES))]
        words: list[OcrWord] = []
        offset = 0.0
        for page in pages:
            for x0, y0, x1, y1, text, *_ in page.get_text("words"):
                words.append(OcrWord(text, x0, y0 + offset, x1, y1 + offset))
            offset += page.rect.height + PAGE_GAP
        if len(words) >= MIN_TEXT_WORDS:
            return words, []
        return [], [page.get_pixmap(dpi=RENDER_DPI).tobytes("jpg") for page in pages]


async def read_words(data: bytes, reader: OcrReader) -> list[OcrWord]:
    if not data.startswith(PDF_MAGIC):
        return await reader.read(data)
    words, scanned_pages = await asyncio.to_thread(_pdf_text_words, data)  # PDF 열기, 그리기는 CPU 일이라 스레드로
    if words:
        return words
    offset = 0.0
    for page_image in scanned_pages:
        page_words = await reader.read(page_image)
        words += [OcrWord(word.text, word.x0, word.y0 + offset, word.x1, word.y1 + offset) for word in page_words]
        offset += max((word.y1 for word in page_words), default=0) + PAGE_GAP
    return words
