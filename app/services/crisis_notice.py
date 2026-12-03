"""자유 입력의 위기 표현 안내 (REQ-NFR-015).

사용자가 직접 쓴 글에 자해·자살 관련 표현이 있으면 LLM을 거치지 않고 서버 규칙(키워드 목록)으로
자살예방 상담전화 109를 안내함. 지금 자유 입력은 건강 기록 메모(6-1·6-3)뿐 (짝꿍 응원 메시지가 생기면 같은 함수를 씀).
  - 글은 그대로 저장함 (지우거나 막지 않음). 응답에 안내만 붙여서 화면이 안내 카드를 띄움
  - 키워드는 띄어쓰기를 지우고 찾음 ("죽고 싶" = "죽고싶"). 놓치는 것보다 한 번 더 안내하는 쪽을 택함
  - 로그·LLM에는 글 내용을 보내지 않음 (메모는 추천 facts에도 안 들어감)
"""

from typing import Final

# 띄어쓰기를 지운 형태로 적음. 혈압계를 차는 "손목"처럼 건강 기록에 흔한 말은 넣지 않음
CRISIS_KEYWORDS: Final = (
    "자살",
    "자해",
    "죽고싶",
    "죽고만싶",
    "살기싫",
    "살고싶지않",
    "사라지고싶",
    "그만살고싶",
    "극단적선택",
    "목숨을끊",
    "스스로목숨",
)

CRISIS_NOTICE: Final = {
    "title": "혼자 견디지 않아도 괜찮아요",
    "message": "지금 많이 힘드시다면 자살예방 상담전화 109에서 24시간 이야기를 들어 드려요.",
    "phone": "109",
}


def has_crisis_expression(text: str | None) -> bool:
    if not text:
        return False
    compact = "".join(text.split())
    return any(keyword in compact for keyword in CRISIS_KEYWORDS)


def crisis_notice_for(text: str | None) -> dict[str, str] | None:
    """위기 표현이 있으면 안내 문구, 없으면 None (6-1·6-3 응답의 crisis_notice)."""
    return dict(CRISIS_NOTICE) if has_crisis_expression(text) else None
