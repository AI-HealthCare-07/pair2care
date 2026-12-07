"""자유 입력의 위기 표현 안내 공통 모듈 (REQ-NFR-015, 12/3 지연 님 결정).

사용자가 직접 쓴 글에 자해·자살 관련 표현이 있으면 LLM을 거치지 않고 서버 규칙(키워드 목록)으로
자살예방 상담전화 109를 안내함. 자유 입력이 있는 기능은 모두 이 모듈 하나를 씀:
  - 지금: 건강 기록 메모 (6-1·6-3, app/services/health_logs.py)
  - 챌린지 제목 (8-7, app/services/challenges.py), 리마인더 제목 (12-4, 명세)
  - 나중에: 식단 챗봇·짝꿍 응원 메시지 → LLM에 보내기 **전에** has_crisis_expression으로 먼저 검사
    (이 모듈은 app·DB에 의존하지 않아서 ai_worker에서도 그대로 import 가능)
규칙
  - 글은 그대로 저장함 (지우거나 막지 않음). 응답에 안내만 붙여서 화면이 안내 카드를 띄움
  - "위기 표현 있음"은 DB에 저장하지 않음 (그 자체가 민감정보). 응답에만 붙이고, 로그엔 내용·id 없이 건수만
  - 키워드는 띄어쓰기를 지우고 찾음 ("죽고 싶" = "죽고싶"). 놓치는 것보다 한 번 더 안내하는 쪽을 택해서,
    "피곤해 죽겠다" 같은 말에 걸려도 어색하지 않게 문구는 "혹시"로 부드럽게 씀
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
    # 12/7 챗봇 가드레일 IN-1 논의에서 추가 (기존 목록이 놓치던 변형). 챗봇 전용 목록은 따로 두지 않음
    # "없어지고싶"은 "뱃살 없어지고 싶어" 같은 식단 표현에 걸려서 넣지 않음
    "죽어버리고싶",
    "죽고파",
    "살이유가없",
    "살아갈이유가없",
    "삶을끝내",
)

# 막거나 놀라게 하지 않는 말투 (일상 표현에 걸려도 어색하지 않게, 12/3 지연 님)
CRISIS_NOTICE: Final = {
    "title": "혹시 마음이 힘드신가요?",
    "message": "혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.",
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
