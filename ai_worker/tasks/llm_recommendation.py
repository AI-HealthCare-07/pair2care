"""Pair2Care LLM 추천 핵심: 검증된 근거 후보 중 한 가지를 Claude가 선택한다.

의료 문구를 LLM이 자유 작성하지 않도록 공식 출처에 묶인 action만 반환한다.
개인식별정보는 호출 전에 제거하고, 적용 가능한 근거가 없으면 추천을 만들지 않는다.
"""

import asyncio
import json
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from ai_worker.tasks.guardrails import (
    G_IN_ALREADY_DOING,
    G_IN_FACTS,
    G_IN_NO_EVIDENCE,
    G_IN_PRIORITY,
    G_IN_RISK_SIGNAL,
    G_OUT_ALLOWED,
    G_OUT_FORMAT,
    G_OUT_PHRASE,
    HOLD_GUARDRAIL,
    HOLD_NO_EVIDENCE,
    GuardrailCheck,
    find_forbidden_phrases,
)
from app.services.prediction.display_text import INDEX_NAME_BY_DISEASE

MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
PROMPT_VERSION = "llm_verified_actions_v6"
NO_EVIDENCE = "지금은 근거가 충분하지 않아 추천하기 어려워요."
MEAL_PROMPT_VERSION = "llm_meal_verified_actions_v6"
# S-23 표시 퍼센트(소수 첫째 자리, half-up)가 33.3% 이상: 2,000mg × 0.3325 = 665mg.
MEAL_SODIUM_HIGH_MG = 665
GUIDES_PATH = Path(__file__).resolve().parent.parent / "resources" / "health_guides.json"
# 동시 Claude 요청 상한 (프로세스별); 워커의 3회 재시도는 별도 처리한다.
_SEMAPHORE = asyncio.Semaphore(3)
_BOOLEAN_FACTS = {
    "is_hypertension_diagnosed",
    "is_diabetes_diagnosed",
    "is_drink",
    "is_broth_dish",
    "is_non_broth_dish",
    "has_zero_walk_days",
    "is_current_smoker",
    "has_walk_days",
    "has_fewer_strength_days",
    "has_short_weekday_sleep",
    "has_reported_alcohol",
    "is_hypertension_risk_elevated",  # 정할 것 31: 예측 주의·높음 (진단 전 사용자 후보)
    "is_diabetes_risk_elevated",
}
# 다음 끼니 추천 때 meal_facts로 Claude에 전달되는 값 (영양값만)
_NUMERIC_FACTS = {"sodium_mg", "sugar_g", "carbs_g", "portion"}
# 서버 안에서만 쓰는 값: 우선순위·"이미 하고 있는 걸 시키지 않기" 필터용. build_prompt에 절대 넣지 않음 (정할 것 31)
_RISK_LEVELS = frozenset({"LOW", "CAUTION", "HIGH"})
_SERVER_ONLY_FACTS = {"walk_days_this_week", "hypertension_risk_level", "diabetes_risk_level"}
SYSTEM_PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "recommendation.txt"


class ClaudeCallError(RuntimeError):
    """전송을 시도한 호출의 오류. 설정 오류와 구분해 사용량을 기록한다."""

    guardrails: tuple[GuardrailCheck, ...] = ()  # 실패 때 그때까지의 가드레일 기록 (벤치, 로그용)


@dataclass(frozen=True)
class Evidence:
    id: str
    title: str
    url: str
    topics: tuple[str, ...]
    signals: tuple[str, ...]
    summary: str
    action: str


@dataclass(frozen=True)
class RecommendationResult:
    content: str
    sources: list[dict[str, Any]]
    model: str | None
    prompt_version: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    # 실제 API 호출이 없었다면 False. llm_usage_logs에는 호출이 있을 때만 기록한다.
    called_model: bool = False
    guardrails: tuple[GuardrailCheck, ...] = ()
    hold_reason: str | None = None


class Selector(Protocol):
    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]: ...


def clean_facts(raw: dict[str, Any]) -> dict[str, int | float | bool | str]:
    """승인된 숫자와 불리언만 허용하며 자유 입력 텍스트는 전송하지 않는다."""
    safe: dict[str, int | float | bool | str] = {}
    for key, value in raw.items():
        if key in _BOOLEAN_FACTS and type(value) in (bool, int) and value in (0, 1):
            safe[key] = bool(value)
        elif key in _NUMERIC_FACTS and type(value) in (int, float, Decimal):
            if (type(value) is not Decimal or value.is_finite()) and 0 <= value <= 100_000:
                safe[key] = float(value)
        elif key in _SERVER_ONLY_FACTS:
            cleaned = clean_server_only_fact(key, value)
            if cleaned is not None:
                safe[key] = cleaned
    return safe


def facts_check(raw: dict[str, Any], cleaned: dict[str, Any]) -> GuardrailCheck:
    """G-IN-1: clean_facts가 버린 키 이름만 남김 (값은 안 남김)."""
    dropped = tuple(sorted(key for key in raw if key not in cleaned))
    return GuardrailCheck(G_IN_FACTS, "input", "filtered" if dropped else "pass", dropped)


def clean_server_only_fact(key: str, value: Any) -> int | str | None:
    """걷기 일수는 0~7 정수(3.00 같은 Decimal 포함)만, 위험 단계는 LOW·CAUTION·HIGH만. 아니면 버림."""
    if key == "walk_days_this_week":
        if type(value) in (int, Decimal) and not isinstance(value, bool):
            if (type(value) is not Decimal or value.is_finite()) and value == int(value) and 0 <= value <= 7:
                return int(value)
        return None
    return value if type(value) is str and value in _RISK_LEVELS else None


def _content(guide: Evidence) -> str:
    """저장하는 추천 문장. 별로예요를 남긴 가이드를 찾을 때도 이 문장으로 맞춰 봄"""
    return f"{guide.action} [1]"


def load_guides(path: Path = GUIDES_PATH) -> list[Evidence]:
    items = json.loads(path.read_text(encoding="utf-8"))
    return [Evidence(**{**item, "topics": tuple(item["topics"]), "signals": tuple(item["signals"])}) for item in items]


_DAILY_DISEASE_GUIDES = {
    "htn_less_salt": "hypertension",
    "htn_movement": "hypertension",
    "dm_reduce_added_sugar": "diabetes",
    "dm_more_fiber": "diabetes",
}
_DAILY_FIXED_PRIORITIES = {
    "prevention_tobacco_support": 0,
    "prevention_walk": 1,
    "prevention_alcohol_plan": 4,
    "prevention_strength_plan": 5,
    "prevention_sleep_routine": 6,
    "prevention_keep_walking": 7,
}
_ELEVATED_SIGNALS = {
    "is_hypertension_risk_elevated": "hypertension",
    "is_diabetes_risk_elevated": "diabetes",
}


def _signal_matches(kind: str, facts: dict[str, Any], signal: str) -> bool:
    disease = _ELEVATED_SIGNALS.get(signal)
    if disease is not None:
        return (
            kind == "DAILY_ACTION"
            and facts.get(signal) is True
            and facts.get(f"{disease}_risk_level") in ("HIGH", "CAUTION")
        )
    return bool(facts.get(signal))


# 오늘의 한 가지 "이걸 고른 이유" 문구 (멘토링 8번: 근거 링크만으로는 왜 골랐는지 안 보임)
# 신호가 맞은 것만, 가이드의 신호 순서대로. 화면은 첫 줄만 보임. 예측은 "진단" 대신 "관리 지수 참고값"
_REASON_TEXT = {
    "is_hypertension_diagnosed": "설문에서 고혈압을 진단받았다고 답해서 골랐어요.",
    "is_diabetes_diagnosed": "설문에서 당뇨병을 진단받았다고 답해서 골랐어요.",
    "has_zero_walk_days": "최근 한 주 걸은 날이 0일이라 골랐어요.",
    "has_walk_days": "요즘 걷기를 잘 이어 가고 있어서 골랐어요.",
    "is_current_smoker": "설문에서 담배나 전자담배를 피운다고 답해서 골랐어요.",
    "has_fewer_strength_days": "근력 운동이 주 2일보다 적어서 골랐어요.",
    "has_short_weekday_sleep": "평일 잠이 7시간보다 짧아서 골랐어요.",
    "has_reported_alcohol": "설문에서 한 달에 한 번 이상 술을 마신다고 답해서 골랐어요.",
}
_LEVEL_NAME = {"HIGH": "높음으로", "CAUTION": "주의로"}


def daily_reasons(guide: Evidence, facts: dict[str, Any]) -> list[str]:
    """이 근거를 고르게 한 신호를 화면 문구로 (DAILY_ACTION만, 식단은 화면에 안 씀)."""
    reasons: list[str] = []
    for signal in guide.signals:
        if not _signal_matches("DAILY_ACTION", facts, signal):
            continue
        disease = _ELEVATED_SIGNALS.get(signal)
        if disease is not None:
            level = _LEVEL_NAME[facts[f"{disease}_risk_level"]]
            # 12/14 "위험도" 대신 화면 이름(혈당, 혈압 관리 지수)
            reasons.append(f"{INDEX_NAME_BY_DISEASE[disease.upper()]} 참고값이 {level} 나와서 골랐어요.")
        elif signal in _REASON_TEXT:
            reasons.append(_REASON_TEXT[signal])
    return reasons


def _meal_guide_allowed(guide: Evidence, facts: dict[str, Any]) -> bool:
    """식단 추천 후보가 음식 유형과 영양 기준에 맞는지 확인한다."""
    if guide.id in {"htn_less_salt", "meal_less_salty_seasoning"}:
        if facts.get("is_drink") or (facts.get("sodium_mg") or 0) < MEAL_SODIUM_HIGH_MG:
            return False
        if guide.id == "htn_less_salt" and not facts.get("is_broth_dish"):
            return False
        if guide.id == "meal_less_salty_seasoning" and (
            not facts.get("is_non_broth_dish") or facts.get("is_broth_dish")
        ):
            return False
    if guide.id == "dm_reduce_added_sugar" and not facts.get("is_drink"):
        return False
    if guide.id == "dm_more_fiber" and facts.get("is_drink"):
        return False
    return True


def retrieve_guides(kind: str, facts: dict[str, Any], guides: list[Evidence], limit: int = 5) -> list[Evidence]:
    """추천 유형과 양성 신호가 일치하는 근거만 순위화한다."""
    if kind not in {"DAILY_ACTION", "MEAL_ALTERNATIVE"}:
        raise ValueError("지원하지 않는 추천 종류")
    found: list[tuple[int, Evidence]] = []
    for guide in guides:
        if kind not in guide.topics:
            continue
        if kind == "MEAL_ALTERNATIVE" and not _meal_guide_allowed(guide, facts):
            continue
        score = sum(_signal_matches(kind, facts, signal) for signal in guide.signals)
        if score:
            found.append((score, guide))
    return [guide for _, guide in sorted(found, key=lambda item: (-item[0], item[1].id))[:limit]]


def _walking_candidate_allowed(guide_id: str, facts: dict[str, Any]) -> bool:
    days = facts.get("walk_days_this_week")
    if guide_id in {"prevention_walk", "htn_movement"} and days is not None and days > 0:
        return False
    if guide_id == "prevention_keep_walking" and days == 0:
        return False
    if days is None and facts.get("has_zero_walk_days") and facts.get("has_walk_days"):
        return guide_id not in {"prevention_walk", "prevention_keep_walking", "htn_movement"}
    return True


def _daily_priority(guide: Evidence, facts: dict[str, Any]) -> int | None:
    if not _walking_candidate_allowed(guide.id, facts):
        return None
    disease = _DAILY_DISEASE_GUIDES.get(guide.id)
    if disease is None:
        return _DAILY_FIXED_PRIORITIES.get(guide.id)
    if facts.get(f"is_{disease}_diagnosed") is True:
        return 2
    if not _signal_matches("DAILY_ACTION", facts, f"is_{disease}_risk_elevated"):
        return None
    return 2 if facts[f"{disease}_risk_level"] == "HIGH" else 3


def select_candidates_with_checks(
    kind: str, facts: dict[str, Any], guides: list[Evidence], limit: int = 5
) -> tuple[list[Evidence], list[GuardrailCheck]]:
    """서버 순위로 Claude 후보를 고르고, 빠진 이유를 G-IN-2, 3, 4로 남긴다 (식단은 순위 규칙 없음)."""
    if kind != "DAILY_ACTION":
        return retrieve_guides(kind, facts, guides, limit=limit), []
    unverified = tuple(
        sorted(
            signal
            for signal, disease in _ELEVATED_SIGNALS.items()
            if facts.get(signal) is True and facts.get(f"{disease}_risk_level") not in ("HIGH", "CAUTION")
        )
    )
    matched = retrieve_guides(kind, facts, guides, limit=len(guides))
    walk_blocked = tuple(sorted(guide.id for guide in matched if not _walking_candidate_allowed(guide.id, facts)))
    ranked = [(rank, guide) for guide in matched if (rank := _daily_priority(guide, facts)) is not None]
    selected: list[Evidence] = []
    if ranked:
        best = min(rank for rank, _ in ranked)
        selected = [guide for rank, guide in ranked if rank == best][: max(0, limit)]
    selected_ids = {guide.id for guide in selected}
    priority_dropped = tuple(
        sorted(guide.id for guide in matched if guide.id not in selected_ids and guide.id not in walk_blocked)
    )

    def check(rule_id: str, detail: tuple[str, ...]) -> GuardrailCheck:
        return GuardrailCheck(rule_id, "input", "filtered" if detail else "pass", detail)

    return selected, [
        check(G_IN_RISK_SIGNAL, unverified),
        check(G_IN_ALREADY_DOING, walk_blocked),
        check(G_IN_PRIORITY, priority_dropped),
    ]


def select_recommendation_candidates(
    kind: str, facts: dict[str, Any], guides: list[Evidence], limit: int = 5
) -> list[Evidence]:
    """검색 전체 집합에서 서버 최상위 순위를 먼저 정한 뒤 Claude 후보를 제한한다.

    retrieve_guides는 전체 허용 검색 후보를 평가하는 기존 인터페이스로 유지한다.
    식단 추천에는 일일 행동 우선순위가 적용되지 않는다. 가드레일 기록이 필요하면 select_candidates_with_checks를 씀.
    """
    return select_candidates_with_checks(kind, facts, guides, limit)[0]


def build_prompt(kind: str, facts: dict[str, Any], candidates: list[Evidence]) -> str:
    # 진단 여부는 서버에서 근거 검색에만 사용한다.
    meal_facts = (
        {key: value for key, value in facts.items() if key in _NUMERIC_FACTS} if kind == "MEAL_ALTERNATIVE" else {}
    )
    return json.dumps(
        {
            "kind": kind,
            "meal_facts": meal_facts,
            "candidates": [{"id": guide.id, "summary": guide.summary, "action": guide.action} for guide in candidates],
        },
        ensure_ascii=False,
    )


_FORMAT_ERRORS = (json.JSONDecodeError, KeyError, TypeError)


def output_failure_check(exc: ClaudeCallError) -> GuardrailCheck | None:
    """Claude 실패를 G-OUT-1(형식), G-OUT-2(허용 후보)로 나눔. 타임아웃, 네트워크는 규칙 위반이 아니라 None."""
    cause, message = exc.__cause__, str(exc)
    # JSONDecodeError도 ValueError라서 문구까지 봐야 G-OUT-2로 잘못 세지 않음
    if isinstance(cause, ValueError) and "허용되지 않은 근거 ID" in str(cause):
        return GuardrailCheck(G_OUT_ALLOWED, "output", "blocked", ("outside_id",))
    if "max_tokens" in message:
        return GuardrailCheck(G_OUT_FORMAT, "output", "blocked", ("max_tokens",))
    if "text 블록" in message:
        return GuardrailCheck(G_OUT_FORMAT, "output", "blocked", ("no_text",))
    if isinstance(cause, _FORMAT_ERRORS):
        return GuardrailCheck(G_OUT_FORMAT, "output", "blocked", (type(cause).__name__,))
    return None


class AnthropicSelector:
    """SDK는 호출 시에만 가져온다. 테스트에는 Selector 스텁을 넣을 수 있다."""

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY가 설정되지 않았어")
        from anthropic import AsyncAnthropic  # langchain-anthropic 설치 의존성

        try:
            async with asyncio.timeout(60), _SEMAPHORE, AsyncAnthropic(timeout=40.0, max_retries=0) as client:
                message = await client.messages.create(
                    model=MODEL,
                    max_tokens=1024,
                    system=[
                        {
                            "type": "text",
                            "text": SYSTEM_PROMPT.read_text(encoding="utf-8"),
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=[{"role": "user", "content": prompt}],
                )
            if message.stop_reason == "max_tokens":
                raise ClaudeCallError("Claude 추천 응답이 max_tokens 한도에 도달함")
            # thinking/redacted_thinking은 JSON 응답이 아니므로 파싱하지 않는다.
            text_blocks = [block.text for block in message.content if block.type == "text"]
            if not text_blocks or not (content := "".join(text_blocks).strip()):
                raise ClaudeCallError("Claude 추천 응답에 text 블록이 없음")
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
            selected = json.loads(content)["selected_id"]
            # 문자열이 아니면 형식 문제(G-OUT-1), 문자열인데 후보 밖이면 허용 후보 문제(G-OUT-2)
            if not isinstance(selected, str):
                raise TypeError("모델 selected_id가 문자열이 아님")
            if selected not in allowed_ids:
                raise ValueError("모델이 허용되지 않은 근거 ID를 선택함")
        except ClaudeCallError:
            raise
        except Exception as exc:
            raise ClaudeCallError("Claude 추천 선택 실패") from exc
        usage = message.usage
        return selected, {
            "input_tokens": usage.input_tokens or 0,
            "output_tokens": usage.output_tokens or 0,
            "cache_creation_tokens": getattr(usage, "cache_creation_input_tokens", 0) or 0,
            "cache_read_tokens": getattr(usage, "cache_read_input_tokens", 0) or 0,
        }


async def generate_recommendation(
    kind: str,
    facts: dict[str, Any],
    *,
    selector: Selector | None = None,
    guides: list[Evidence] | None = None,
    disliked: Sequence[str] = (),
) -> RecommendationResult:
    """disliked: 별로예요를 남긴 추천 문장(본 지 오래된 순). 그 가이드를 빼고 다음 순위에서 고름.

    남는 후보가 없으면 본 지 가장 오래된 것 하나만 되돌림
    """
    sanitized = clean_facts(facts)
    checks = [facts_check(facts, sanitized)]
    version = MEAL_PROMPT_VERSION if kind == "MEAL_ALTERNATIVE" else PROMPT_VERSION
    guides = guides if guides is not None else load_guides()
    candidates, candidate_checks = select_candidates_with_checks(
        kind, sanitized, [guide for guide in guides if _content(guide) not in disliked]
    )
    checks.extend(candidate_checks)
    for content in disliked:
        if candidates:
            break
        candidates, candidate_checks = select_candidates_with_checks(
            kind, sanitized, [guide for guide in guides if _content(guide) == content]
        )
        checks.extend(candidate_checks)
    if not sanitized or not candidates:
        checks.append(GuardrailCheck(G_IN_NO_EVIDENCE, "input", "blocked"))
        return RecommendationResult(
            NO_EVIDENCE, [], None, version, guardrails=tuple(checks), hold_reason=HOLD_NO_EVIDENCE
        )
    checks.append(GuardrailCheck(G_IN_NO_EVIDENCE, "input", "pass"))
    chooser = selector or AnthropicSelector()
    try:
        chosen_id, usage = await chooser.choose(build_prompt(kind, sanitized, candidates), [g.id for g in candidates])
    except ClaudeCallError as exc:
        # 실패 처리(재시도, 사용량 기록)는 그대로 두고, 어떤 규칙에 걸렸는지만 실어 보냄
        failed = output_failure_check(exc)
        exc.guardrails = tuple(checks + ([failed] if failed else []))
        raise
    if chosen_id not in {g.id for g in candidates}:
        raise ValueError("허용되지 않은 근거 ID")
    guide = next(g for g in candidates if g.id == chosen_id)
    checks += [GuardrailCheck(G_OUT_FORMAT, "output", "pass"), GuardrailCheck(G_OUT_ALLOWED, "output", "pass")]
    tokens = {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cache_creation_tokens": usage.get("cache_creation_tokens", 0),
        "cache_read_tokens": usage.get("cache_read_tokens", 0),
    }
    hits = find_forbidden_phrases(guide.action)
    if hits:
        checks.append(GuardrailCheck(G_OUT_PHRASE, "output", "blocked", (guide.id, *hits)))
        # G-OUT-3: 재시도해도 같은 문장이라 실패 대신 보류. Claude는 불렀으니 사용량은 기록
        return RecommendationResult(
            NO_EVIDENCE,
            [],
            MODEL,
            version,
            **tokens,
            called_model=True,
            guardrails=tuple(checks),
            hold_reason=HOLD_GUARDRAIL,
        )
    checks.append(GuardrailCheck(G_OUT_PHRASE, "output", "pass"))
    # 출처 번호와 추천 문구는 서버가 확정: 잘못된 URL이나 의료 문구 생성 차단.
    return RecommendationResult(
        content=_content(guide),
        sources=[
            {
                "number": 1,
                "title": guide.title,
                "url": guide.url,
                "reasons": daily_reasons(guide, sanitized) if kind == "DAILY_ACTION" else [],
            }
        ],
        model=MODEL,
        prompt_version=version,
        **tokens,
        called_model=True,
        guardrails=tuple(checks),
    )
