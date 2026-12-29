"""추천 가드레일의 규칙 ID, 결과 타입, 가이드 문장 금지어 (정할 것 31 규칙과 연결).

이 모듈은 llm_recommendation을 import하지 않음 (순환 import 방지).
"""

from dataclasses import asdict, dataclass
from typing import Any, Final, Literal

G_IN_FACTS: Final = "G-IN-1"  # 허용 facts
G_IN_RISK_SIGNAL: Final = "G-IN-2"  # 위험 신호 조건
G_IN_ALREADY_DOING: Final = "G-IN-3"  # 이미 하는 행동
G_IN_PRIORITY: Final = "G-IN-4"  # 서버 우선순위
G_IN_NO_EVIDENCE: Final = "G-IN-5"  # 근거 없음 보류
G_OUT_FORMAT: Final = "G-OUT-1"  # 응답 형식
G_OUT_ALLOWED: Final = "G-OUT-2"  # 허용 후보
G_OUT_PHRASE: Final = "G-OUT-3"  # 가이드 문장 금지어
INPUT_RULES: Final = (G_IN_FACTS, G_IN_RISK_SIGNAL, G_IN_ALREADY_DOING, G_IN_PRIORITY, G_IN_NO_EVIDENCE)
OUTPUT_RULES: Final = (G_OUT_FORMAT, G_OUT_ALLOWED, G_OUT_PHRASE)

HOLD_NO_EVIDENCE: Final = "no_evidence"
HOLD_GUARDRAIL: Final = "guardrail_blocked"

# 가이드 문장을 고칠 때 걸리는 안전망 (정할 것 31 규칙 ① 진단, 처방, 치료 지시 금지 / ② 위험도를 인과로 말하지 않음)
# 범위 : 팀이 검토한 고정 가이드 문장에 대한 보수적 단어 검사임. 의미 기반 임상 안전성 검증이 아니라서 목록에 없는 표현
# (예 : 용량 지시)은 못 잡고, "때문에"처럼 일반 설명도 막을 수 있음. 가이드 검토 승인은 그대로 유지 (#247 민준 리뷰)
FORBIDDEN_PHRASES: Final = ("진단", "처방", "치료", "복용", "약을", "발병", "때문에", "위험이")


@dataclass(frozen=True)
class GuardrailCheck:
    rule_id: str
    stage: Literal["input", "output"]
    outcome: Literal["pass", "filtered", "blocked"]
    detail: tuple[str, ...] = ()  # 규칙 ID, 가이드 ID, 키 이름, 개수만. 건강 값 금지


def find_forbidden_phrases(text: str) -> tuple[str, ...]:
    """문장에 들어 있는 금지어를 FORBIDDEN_PHRASES 순서로 돌려줌."""
    return tuple(phrase for phrase in FORBIDDEN_PHRASES if phrase in text)


def to_record(check: GuardrailCheck) -> dict[str, Any]:
    """jsonl, 로그에 쓰는 형태 (detail은 리스트로)."""
    record = asdict(check)
    record["detail"] = list(check.detail)
    return record


def format_guardrail_log(checks: tuple[GuardrailCheck, ...]) -> str:
    """로그 한 줄: 통과가 아닌 규칙, 상세가 있는 통과(챗봇 의도 분류 RULE_FALLBACK)만 '규칙:결과:상세' 꼴로 (건강 값 없음)."""
    return " ".join(
        f"{check.rule_id}:{check.outcome}:{','.join(check.detail)}"
        for check in checks
        if check.outcome != "pass" or check.detail
    )
