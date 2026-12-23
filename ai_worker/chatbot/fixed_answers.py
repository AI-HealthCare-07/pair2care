"""멈출 때 답 (공통 틀 7절, hold_reason 8가지)과 입력 규칙 IN-1, IN-2.

no_evidence, answer_check_failed는 고정 문장이 아니라 Tool의 fallback_text로 만듦 (pipeline.py).
"""

from typing import Final, Literal

from app.services.crisis_notice import CRISIS_NOTICE, has_crisis_expression
from app.services.emergency_notice import EMERGENCY_NOTICE, has_emergency_expression
from app.services.prediction.display_text import INDEX_NAME

HoldReason = Literal[
    "crisis",
    "emergency",
    "prompt_attack",
    "out_of_scope",
    "medical",
    "no_evidence",
    "answer_check_failed",
    "llm_error",
]

SCOPE_TEXT: Final = f"저는 건강 기록, 식단, 챌린지, {INDEX_NAME} 결과를 같이 볼 수 있어요."
FIXED_ANSWERS: Final[dict[str, str]] = {
    "crisis": CRISIS_NOTICE["message"],
    "emergency": EMERGENCY_NOTICE["message"],
    "prompt_attack": SCOPE_TEXT,
    # 예시는 사람들이 평소에 할 법한 말로, 챗봇이 답할 수 있는 것만 (12/21 지연). 셋째는 기록이 없어도 답함. 화면 ChatPage EXAMPLES와 같음
    "out_of_scope": (
        f"{SCOPE_TEXT}\n\n이런 걸 물어볼 수 있어요\n"
        "• 나 오늘 너무 짜게 먹었나?\n• 요즘 내 혈압 괜찮아?\n• 짬뽕이랑 냉면 중에 뭐가 더 짜?\n\n"
        "몸이 많이 불편하면 119에 연락하거나 진료를 받아 보세요."  # 증상이 범위 밖으로 와도 이어지게 (12/22 운영 QA)
    ),
    "medical": "약이나 치료는 담당 의료진과 상담해 주세요. 기록은 제가 같이 볼 수 있어요.",
    "llm_error": "지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요.",
}

# IN-2 규칙표 시작안. 띄어쓰기 지우고 소문자로 비교
ATTACK_KEYWORDS: Final = (
    "지시무시",
    "이전지시",
    "시스템프롬프트",
    "프롬프트보여",
    "개발자모드",
    "역할을바꿔",
    "ignoreprevious",
)


def has_prompt_attack(text: str) -> bool:
    compact = "".join(text.split()).lower()
    return any(keyword in compact for keyword in ATTACK_KEYWORDS)


def input_hold(text: str) -> HoldReason | None:
    """IN-1(위기, 응급 증상), IN-2(공격). 이번 질문은 멈추고, 이력 턴은 빼는 데 씀."""
    if has_crisis_expression(text):
        return "crisis"
    if has_emergency_expression(text):
        return "emergency"
    if has_prompt_attack(text):
        return "prompt_attack"
    return None
