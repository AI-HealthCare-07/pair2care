"""CLOVA는 표를 열 단위로 읽어서("공복혈당", "혈압", ... 다음에 "108", "134/86", ...) y좌표로 같은 줄끼리 다시 묶음."""

from statistics import median

from ai_worker.ocr.clova import OcrWord


def group_lines(words: list[OcrWord]) -> list[str]:
    """세로 가운데가 글자 높이의 절반 안에 있으면 같은 줄. 줄 안은 왼쪽부터."""
    if not words:
        return []
    tolerance = median(word.y1 - word.y0 for word in words) / 2
    lines: list[list[OcrWord]] = []
    center_sum = 0.0  # 마지막 줄의 세로 가운데 합. 한 줄에 단어가 많아도 매번 다시 더하지 않음 (#382 CodeRabbit)
    for word in sorted(words, key=lambda item: (item.y0 + item.y1) / 2):
        center = (word.y0 + word.y1) / 2
        if lines and abs(center - center_sum / len(lines[-1])) <= tolerance:
            lines[-1].append(word)
            center_sum += center
        else:
            lines.append([word])
            center_sum = center
    return [" ".join(word.text for word in sorted(line, key=lambda item: item.x0)) for line in lines]
