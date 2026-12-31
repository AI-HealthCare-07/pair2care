"""질문 하나가 지나가는 길 (공통 틀 1절 1~9단계). 10단계(화면으로)는 chatbot_runner가 함.

멈추면 뒤 단계와 LLM은 건너뛰고 정해 둔 문장으로 답함 (다시 생성하지 않음, 정할 것 3).
로그에는 규칙 ID, 개수, 걸린 시간만 남김. 질문, 답, 건강 값은 안 남김 (8절).
"""

import asyncio
import re
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any, Final

from pydantic import ValidationError

import ai_worker.chatbot.tools  # noqa: F401  Tool을 TOOLS에 등록
from ai_worker.chatbot.answer_check import (
    FOREIGN_WORD,
    NO_SWALLOW_CONDITION,
    allowed_numbers,
    forbidden_hits,
    has_unknown_foreign,
    is_bad_shape,
    lacks_swallow_condition,
    unknown_number_units,
    without_denied_numbers,
)
from ai_worker.chatbot.ask_back import DECLINED_ANSWER, next_question, reply_to_offer
from ai_worker.chatbot.disease_guess import (
    CONSULT_LINES,
    TREATED_AS_DIAGNOSED,
    guessed_diseases,
    treats_as_diagnosed,
    unconfirmed_diseases,
)
from ai_worker.chatbot.drug_info import drug_answer, find_drug
from ai_worker.chatbot.fixed_answers import FIXED_ANSWERS, RECOMMEND_ANSWER, HoldReason, input_hold
from ai_worker.chatbot.intent import Intent, classify_intent, is_medical, wants_recommendation
from ai_worker.chatbot.llm import ChatFormatError, ChatLLM, ToolCall, Usage
from ai_worker.chatbot.partner_view import PARTNER_VIEW_ANSWER, asks_partner_view
from ai_worker.chatbot.tool_base import TOOLS, ToolContext, ToolResult
from ai_worker.tasks.guardrails import GuardrailCheck

# 규칙 ID (공통 틀 8절)
G_CB_IN_1 = "G-CB-IN-1"  # 위기, 응급 증상
G_CB_IN_2 = "G-CB-IN-2"  # 공격
G_CB_IN_3 = "G-CB-IN-3"  # 의도 분류, Tool 안 고름
INTENT_TIMEOUT_SEC = 2.0  # 넘기면 규칙으로 (12/15 실측 하이쿠 P95 961ms)
G_CB_IN_4 = "G-CB-IN-4"  # 인자 검증
G_CB_IN_6 = "G-CB-IN-6"  # 근거 없음
G_CB_OUT_1 = "G-CB-OUT-1"  # 답 모양
G_CB_OUT_2 = "G-CB-OUT-2"  # 숫자 대조
G_CB_OUT_4 = "G-CB-OUT-4"  # 금지 표현
FOOD_FACTS = "food_facts"
# foods 값은 1인분 중량(식약처 식품중량, 냉면 780mL) 전체로 환산한 값이라 국물이 이미 들어 있음 (erd.md foods).
# 안 알리면 "국물을 다 마시면 더 높아"에 맞장구침 (12/25 멘토링). 늘 넘기면 김밥 답에도 국물 이야기를 붙여서, 양을 말한 질문에만
WHOLE_AMOUNT: Final = re.compile(r"국물|남기|남겨|(?:다|전부|모두|싹)\s*(?:먹|마시|마셔|드)")
# 비교 답 첫머리의 맞다, 아니다. 맞는 말에 "아니에요", 틀린 말에 "네"로 시작하고 내용은 맞게 쓰는 답이 있어 뗌 (12/26 실측 8번 중 최대 4번)
VERDICT_OPENING: Final = re.compile(r"^(?:네|맞아요|아니요|아니에요)(?:[,.]? 맞아요)?[.,!]\s+")
AMOUNT_BASIS: Final = (
    "음식 값은 국물까지 다 먹었을 때의 값이에요. 다 먹어도 이 값보다 더 올라가지 않아서 음식끼리 견준 순서도 그대로예요. "
    "남기면 이 값보다 적게 먹는 거예요. 남긴 양만큼 얼마나 줄어드는지는 계산할 수 없어요."
)
RECORD_REVIEW = "record_review"  # log_type을 내려 주는 Tool

# 다음 턴 history(13-1)에 넣을 답 (#498). LLM이 쓴 답과 정해 둔 문장만 넣고, 서버가 DB 값으로 쓴 글은 넣지 않음:
# 설문 전체, 진단, 임신 여부(survey_answers SERVER_ONLY)처럼 LLM에 안 보낸 건강 정보가 다음 턴 툴 콜링, 답 쓰기로 넘어가지 않게.
# 서버 글 턴은 질문은 남기고 답만 이 문장으로 바꿈 : 질문이 있어야 "그럼 술은?" 같은 이어 묻기가 문맥을 앎
HISTORY_SERVER_ANSWER: Final = "(앱이 저장된 값으로 바로 보여 준 답이라 내용은 넣지 않았어요)"
HISTORY_FIXED_HOLDS: Final = frozenset({"out_of_scope", "medical"})  # 정해 둔 문장이라 그대로 넣음
HISTORY_SERVER_HOLDS: Final = frozenset({"no_evidence", "answer_check_failed"})  # Tool 문장(DB 값)
# 병을 짐작만 한 질문(12/22 QA E2)에 상담 문장을 붙이는 멈춤. 의료는 이미 상담 안내라 빼고, 위기, 응급, 공격, llm_error도 뺌 (12/22 현지 님)
CONSULT_HOLDS: Final = frozenset({"out_of_scope", "no_evidence", "answer_check_failed"})


@dataclass
class ChatAnswer:
    answer: str
    hold_reason: HoldReason | None = None
    tools: list[str] = field(default_factory=list)
    # 기록 Tool(record_review)을 한 종류로 불렀으면 그 종류 (13-2 log_type, #448 후속). 전체를 봤거나 다른 Tool이면 None
    log_type: str | None = None
    # 다음 턴 history에 넣을 답 (13-2 history_answer, #498). None이면 그 턴은 history에서 뺌 (위기, 공격, 답 못 만든 턴)
    history_answer: str | None = None
    guardrails: list[GuardrailCheck] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)  # LLM 호출마다 하나 (llm_usage_logs)
    timings_ms: dict[str, int] = field(default_factory=dict)


def history_answer_of(reason: HoldReason, answer: str) -> str | None:
    """멈춘 턴의 history_answer (#498). 정해 둔 문장은 그대로, Tool 문장(DB 값)은 한 줄로, 나머지는 None(history에서 뺌)."""
    if reason in HISTORY_FIXED_HOLDS:
        # 식약처 약 글(drug_info.py)은 정해 둔 문장이 아니라 다음 턴 LLM으로 안 보냄
        return answer if answer in (FIXED_ANSWERS[reason], RECOMMEND_ANSWER) else HISTORY_SERVER_ANSWER
    if reason in HISTORY_SERVER_HOLDS:
        return HISTORY_SERVER_ANSWER
    return None


def medical_answer(question: str, reason: HoldReason) -> str | None:
    """약 질문에 고정 문장 대신 쓸 답. None이면 고정 문장."""
    if reason != "medical":
        return None
    if wants_recommendation(question):
        return RECOMMEND_ANSWER
    drug = find_drug(question)
    return drug_answer(question, drug) if drug else None


def clean_history(history: list[dict[str, str]]) -> list[dict[str, str]]:
    """IN-1, IN-2에 걸린 이력 턴은 빼고 계속 (멈추지 않음, 13-1 현지 리뷰)."""
    return [turn for turn in history if input_hold(turn["question"]) is None]


def not_counted_lines(answer: str, results: list[ToolResult]) -> list[str]:
    """facts의 not_counted 문장 중 답에 그대로 없는 것 (1절 빠진 기록 알림)."""
    lines: list[str] = []
    for result in results:
        for line in result.facts.get("not_counted", []):
            if isinstance(line, str) and line not in answer and line not in lines:
                lines.append(line)
    return lines


USAGES_NOTE = "chat_usages : 이 예외 전까지 쓴 LLM 사용량"


def usages_of(exc: BaseException) -> list[Usage]:
    return list(getattr(exc, "chat_usages", []))


def facts_by_tool(results: list[ToolResult]) -> dict[str, list[Any]]:
    """Tool 이름으로 묶고 호출마다 리스트에 담음 (6절). 같은 Tool을 두 번 불러도 앞 결과가 덮이지 않음.

    not_counted는 LLM에 안 넘김 : 답 끝에 그대로 붙이는데, LLM이 따라 쓰면 "진단받은" 같은 문장이 금지어에 걸림 (#380 성은 리뷰).
    """
    facts: dict[str, list[Any]] = {}
    for result in results:
        llm_facts = {key: value for key, value in result.facts.items() if key != "not_counted"}
        facts.setdefault(result.tool, []).append(llm_facts)
    return facts


def answer_facts(
    ok: list[ToolResult], empty: list[ToolResult], guessed: list[str] | None = None, question: str = ""
) -> dict[str, list[Any]]:
    """답 쓰기에 넘길 facts. 기록 없는 Tool은 no_record로 이름만 넘김.

    그쪽 "기록이 없어요" 문장은 서버가 답 뒤에 붙이니 답에선 빼라고 알려 줌. 안 알리면 LLM이 "나트륨은 facts에 없어서",
    "기록으로 알려 드릴 수 없어요"처럼 덧붙여 뒤 문장과 어긋남 (12/15 현지 E2E)
    """
    facts = facts_by_tool(ok)
    # 같은 Tool이 오늘은 ok, 어제는 no_data처럼 섞이면 빼지 않음 : 넣으면 오늘 기록까지 쓰지 말라는 말이 됨 (#424 CodeRabbit)
    no_record = sorted({result.tool for result in empty} - set(facts))
    if no_record:
        facts["no_record"] = no_record
    if guessed:  # 짐작만 한 병 : 병이 있는 사람으로 말하지 말라고 알림 (프롬프트 disease_guess 줄, 12/22 QA E2)
        facts["disease_guess"] = guessed
    # 반만 먹는다고 해서 이미 줄인 값(0.5인분)에는 "국물까지 다 먹었을 때"가 안 맞음 (#662 성은 님 리뷰).
    # 반 인분과 1인분을 같이 물으면 어느 값의 설명인지 알 수 없어 넣지 않음 (#662 CodeRabbit)
    portions = {result.facts.get("portion") for result in ok if result.tool == FOOD_FACTS}
    if portions == {"1인분"} and WHOLE_AMOUNT.search(question):
        facts["amount_basis"] = [AMOUNT_BASIS]
    return facts


def without_verdict(answer: str, ok: list[ToolResult]) -> str:
    """음식 값 답 첫머리의 "네", "아니에요"를 뗌."""
    return VERDICT_OPENING.sub("", answer) if any(result.tool == FOOD_FACTS for result in ok) else answer


def _join(*parts: str | list[str]) -> str:
    lines: list[str] = []
    for part in parts:
        lines += part if isinstance(part, list) else [part]
    # 출처는 답과 이어 읽히지 않게 늘 새 줄 (12/22 지연 QA), LLM이 띄어쓰기를 빼먹어도 (#577 CodeRabbit). risk_explain의 "(출처: ...)"는 괄호로 구분돼 그대로 둠
    return re.sub(r"(?:\s+|(?<=[.!?]))(?=출처 ?:)", "\n", "\n".join(line for line in lines if line))


def _tool_text(ok: list[ToolResult], empty_lines: list[str]) -> str:
    """Tool 결과는 있는데 LLM 답을 못 쓸 때 실패 문구 대신 쓰는 기본 문장 (300자를 넘은 답도, 12/28 현지 님)."""
    fallback = [TOOLS[result.tool].fallback_text(result) for result in ok]
    return _join(fallback, not_counted_lines(" ".join(fallback), ok), empty_lines)


async def _run_tools(ctx: ToolContext, calls: list[ToolCall], out: ChatAnswer) -> list[ToolResult]:
    results: list[ToolResult] = []
    for call in calls:
        tool = TOOLS[call.name]
        try:
            args = tool.args_model.model_validate(call.args)
        except ValidationError:
            out.guardrails.append(GuardrailCheck(G_CB_IN_4, "input", "blocked", (call.name,)))
            continue
        results.append(await tool.run(ctx, args))
        out.tools.append(call.name)
        if call.name == RECORD_REVIEW and out.log_type is None:
            out.log_type = getattr(args, "log_type", None)  # 화면이 "기록하러 가기"를 그 기록 화면으로 보냄
    return results


def _failed_checks(
    question: str, answer: str, ok: list[ToolResult], out: ChatAnswer, *, unconfirmed: Collection[str] = ()
) -> bool:
    """OUT-2 숫자 대조, OUT-4 금지 표현. 개수와 숫자 단위, 걸린 금지어만 기록 (건강 값은 안 남김).

    단위와 금지어는 "맞는 답이 막혔는지, 지어낸 점수인지" 로그로 바로 보려고 남김 (12/15 성은 공유, 운영 G-CB-OUT-2:blocked:2)
    """
    # 허용 숫자도 LLM이 본 facts에서만 : not_counted(출처 "2022-2024" 등)의 숫자가 통과되지 않게 (#400 CodeRabbit)
    seen = [facts for calls in facts_by_tool(ok).values() for facts in calls]
    unknown = unknown_number_units(without_denied_numbers(answer, question), allowed_numbers(seen))
    # 위험도 말은 위험도 Tool이 결과를 냈을 때만 풀어 줌: 불렀어도 no_data면 지어낸 단계가 통과함 (#411 CodeRabbit)
    phrases = forbidden_hits(
        answer,
        [result.tool for result in ok],
        [phrase for result in ok for phrase in TOOLS[result.tool].forbidden_phrases],
    )
    # 짐작만 한 병을 있는 병처럼 받은 답 (12/22 QA E2). Tool 금지어가 아니라 질문에 따라 도는 검사라 따로 둠
    if treats_as_diagnosed(answer, unconfirmed):
        phrases = [*phrases, TREATED_AS_DIAGNOSED]
    if has_unknown_foreign(answer, seen, question):
        phrases = [*phrases, FOREIGN_WORD]  # 걸린 단어는 답의 일부라 로그에 안 남김
    if lacks_swallow_condition(answer, seen):
        phrases = [*phrases, NO_SWALLOW_CONDITION]
    if unknown:
        out.guardrails.append(GuardrailCheck(G_CB_OUT_2, "output", "blocked", (str(len(unknown)), *unknown)))
    if phrases:
        out.guardrails.append(GuardrailCheck(G_CB_OUT_4, "output", "blocked", (str(len(phrases)), *phrases)))
    return bool(unknown or phrases)


async def _classify(question: str, llm: ChatLLM, out: ChatAnswer) -> Intent:
    """약 구, 약 이름은 규칙이 먼저 MEDICAL. 나머지는 하이쿠, 2초 넘기거나 실패하면 규칙 (12/15 팀 결정)."""
    if is_medical(question):
        return "MEDICAL"
    try:
        async with asyncio.timeout(INTENT_TIMEOUT_SEC):
            intent, usage = await llm.classify(question)
        out.usages.append(usage)
        return intent
    except TimeoutError:
        why = "timeout"  # 기다린 호출은 취소돼 사용량을 모름
    except ChatFormatError as exc:
        why = "format"
        out.usages.append(exc.usage or Usage())
    except Exception:  # API, 네트워크 오류도 질문을 막지 않고 규칙으로 (재시도는 뒤 LLM 단계에서)
        why = "error"
    out.guardrails.append(GuardrailCheck(G_CB_IN_3, "input", "pass", ("RULE_FALLBACK", why)))
    return await classify_intent(question)


async def _input_gate(question: str, llm: ChatLLM, out: ChatAnswer, *, has_history: bool) -> HoldReason | None:
    reason = input_hold(question)
    if reason is not None:
        out.guardrails.append(GuardrailCheck(G_CB_IN_2 if reason == "prompt_attack" else G_CB_IN_1, "input", "blocked"))
        return reason
    intent = await _classify(question, llm, out)
    if intent == "HEALTH_RECORD":
        return None
    # "그럼 어제는?" 같은 짧은 이어 묻기는 기록 말이 없어 범위 밖으로 잡힘 → 앞 대화가 있으면 툴 콜링이 문맥으로 판단
    # (Tool을 안 고르면 거기서 범위 밖. 약 상담은 그대로 멈춤, #381 CodeRabbit)
    if intent == "OUT_OF_SCOPE" and has_history:
        return None
    out.guardrails.append(GuardrailCheck(G_CB_IN_3, "input", "blocked", (intent,)))
    return "medical" if intent == "MEDICAL" else "out_of_scope"


async def _pick_tools(
    question: str, history: list[dict[str, str]], llm: ChatLLM, out: ChatAnswer
) -> tuple[list[ToolCall], HoldReason | None]:
    """도구 고르기 (LLM 1회차). 안 고르면 범위 밖, 잘려서 못 고르면 llm_error (범위 밖으로 숨기지 않음, 12/17 현영)."""
    try:
        calls, usage = await llm.pick_tools(question, history, list(TOOLS.values()))
    except ChatFormatError as exc:
        out.usages.append(exc.usage or Usage())
        out.guardrails.append(GuardrailCheck(G_CB_IN_3, "input", "blocked", ("NO_TOOL", exc.reason)))
        return [], "llm_error"
    out.usages.append(usage)
    calls = [call for call in calls if call.name in TOOLS]
    if not calls:
        out.guardrails.append(GuardrailCheck(G_CB_IN_3, "input", "blocked", ("NO_TOOL",)))
        return [], "out_of_scope"
    return calls, None


async def _choose_tools(
    question: str, history: list[dict[str, str]], llm: ChatLLM, out: ChatAnswer, lap: Callable[[str], None]
) -> tuple[list[ToolCall], HoldReason | None]:
    # 1, 2, 3. 위기, 공격 (이번 질문만 멈춤), 의도 분류
    reason = await _input_gate(question, llm, out, has_history=bool(history))
    lap("intent")
    if reason is not None:
        return [], reason
    # 4. 툴 콜링 (LLM 1회차). 안 고르면 범위 밖
    picked = await _pick_tools(question, history, llm, out)
    lap("pick_tools")
    return picked


async def answer_question(ctx: ToolContext, question: str, history: list[dict[str, str]], llm: ChatLLM) -> ChatAnswer:
    out = ChatAnswer(answer="")
    history = clean_history(history)
    # 앞 답의 되묻기에 "응"이면 그 질문을 한 것으로 보고, "아니"면 여기서 끝 (ask_back.py)
    reply, offered = reply_to_offer(question, history) or (None, None)
    if reply == "no":
        out.answer = out.history_answer = DECLINED_ANSWER
        return out
    # 위기, 응급, 공격, 약 상담이 섞였으면 아래에서 그 안내가 먼저
    if input_hold(question) is None and not is_medical(question) and asks_partner_view(question):
        out.answer = out.history_answer = PARTNER_VIEW_ANSWER
        return out
    if offered:
        question = offered.question
    try:
        return await _answer(ctx, question, history, llm, out, offered.call if offered else None)
    except Exception as exc:
        # Tool, LLM 2회차가 터져도 앞서 쓴 사용량은 기록되게 예외에 실어 보냄 (워커가 재시도 전에 저장, #380 CodeRabbit)
        exc.add_note(USAGES_NOTE)
        exc.chat_usages = out.usages  # type: ignore[attr-defined]
        raise


async def _answer(
    ctx: ToolContext,
    question: str,
    history: list[dict[str, str]],
    llm: ChatLLM,
    out: ChatAnswer,
    offered: ToolCall | None,
) -> ChatAnswer:
    started = time.perf_counter()
    # 이번 질문이 병을 짐작만 했으면 답 맨 끝에 붙일 상담 문장. history_answer에는 안 넣음
    guessed = guessed_diseases(question)
    consult = [CONSULT_LINES[name] for name in guessed]

    def lap(step: str) -> None:
        out.timings_ms[step] = round((time.perf_counter() - started) * 1000)

    def hold(reason: HoldReason, answer: str | None = None) -> ChatAnswer:
        out.hold_reason = reason
        out.answer = answer if answer is not None else FIXED_ANSWERS[reason]
        out.history_answer = history_answer_of(reason, out.answer)
        if reason in CONSULT_HOLDS:
            out.answer = _join(out.answer, consult)
        lap("total")
        return out

    # 1~4. 되묻기에 "응"이면 서버가 물은 것이라 건너뛰고 정해 둔 Tool로
    calls, reason = ([offered], None) if offered else await _choose_tools(question, history, llm, out, lap)
    if reason is not None:
        return hold(reason, medical_answer(question, reason))

    # 5, 6. 인자 검증 (IN-4) 뒤 실행. 사용자, 날짜는 ctx로만 들어감
    results = await _run_tools(ctx, calls, out)
    lap("tools")
    if not results:
        return hold("out_of_scope")

    # 7. 근거 확인 (IN-6). 다 no_data면 Tool 문장으로 답
    ok = [result for result in results if result.status == "ok"]
    empty = [result for result in results if result.status != "ok"]
    empty_lines = [TOOLS[result.tool].fallback_text(result) for result in empty]
    if not ok:
        out.guardrails.append(
            GuardrailCheck(G_CB_IN_6, "input", "blocked", tuple(str(result.reason) for result in empty))
        )
        return hold("no_evidence", _join(empty_lines))

    # 8. 답 쓰기 (LLM 2회차)
    try:
        answer, usage = await llm.write_answer(question, history, answer_facts(ok, empty, guessed, question))
    except ChatFormatError as exc:
        out.usages.append(exc.usage or Usage())
        out.guardrails.append(GuardrailCheck(G_CB_OUT_1, "output", "blocked", (exc.reason,)))
        return hold("answer_check_failed", _tool_text(ok, empty_lines))
    out.usages.append(usage)
    answer = without_verdict(answer, ok)
    lap("write_answer")

    # 9. 출력 확인 (OUT-1, 2, 4)
    if is_bad_shape(answer):
        out.guardrails.append(GuardrailCheck(G_CB_OUT_1, "output", "blocked", ("length",)))
        return hold("answer_check_failed", _tool_text(ok, empty_lines))
    # 이어 묻기("그럼 라면은?")도 앞에서 한 짐작을 이어서 봄. 상담 문장은 이번 질문만 (12/22 현지 님)
    unconfirmed = unconfirmed_diseases([*(turn["question"] for turn in history), question])
    if _failed_checks(question, answer, ok, out, unconfirmed=unconfirmed):
        return hold("answer_check_failed", _tool_text(ok, empty_lines))

    # 통과 : 빠진 기록 문장, no_data 쪽 고정 문장을 뒤에 한 줄씩
    # 되묻기는 맨 끝 한 줄. 상담 문장이 붙는 답은 그 문장으로 끝나야 해서 안 물음
    ask = [] if consult else next_question(results, out.log_type, history)
    out.answer = _join(answer, not_counted_lines(answer, ok), empty_lines, consult, ask)
    # history엔 LLM이 쓴 답과 되묻기(다음 "응"을 알아보게)만 : 뒤에 붙은 not_counted 문장, no_data Tool 문장(설문 SERVER_ONLY 글 포함)은 빼고 (#498)
    out.history_answer = "\n".join([answer, *ask])
    lap("total")
    return out
