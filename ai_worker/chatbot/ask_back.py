"""챗봇이 답 끝에 먼저 되묻기 (12/22 멘토링 꼬리 질문, 12/24 지연).

물을 말은 LLM이 짓지 않고 여기 정해 둔 것에서 서버가 고름 : 답할 Tool이 있는 것만 묻고, 진단처럼 들리는 말이 없게.
"응"은 규칙으로 알아보고 그 Tool을 바로 부름 (의도 분류, 툴 콜링 LLM을 건너뜀).
"""

import re
from dataclasses import dataclass
from typing import Any, Final, Literal

from ai_worker.chatbot.llm import ToolCall
from ai_worker.chatbot.tool_base import ToolResult
from ai_worker.chatbot.tools.nutrient_guide import NUTRIENT_NAMES
from app.services.meal_feedback_rules import DAILY_OVER_PERCENT
from app.services.prediction.display_text import BLOOD_PRESSURE_BAND_TEXT


@dataclass(frozen=True)
class Offer:
    topic: str  # 최근 대화에서 같은 주제를 이미 물었으면 다시 안 물음 (줄이는 방법 ↔ 오늘 식단처럼 되돌아가지 않게)
    text: str  # 답 끝에 붙는 말. 이 글로 "응"이 무엇에 대한 답인지 찾으니 서로 달라야 함
    question: str  # "응"이면 이 질문을 한 것으로 봄
    call: ToolCall

    @property
    def accept(self) -> str:
        """화면이 되묻기 아래에 두는 버튼 글 (frontend nextActions.ts askReply와 같은 규칙). 누르면 "응"과 같음."""
        text = self.text.replace("드신", "먹은")
        return text.replace("알려 드릴까요?", "알려 주세요").replace("볼까요?", "볼래요")


# meal_record items의 key → 줄이는 방법. 탄수화물은 가이드가 "어떻게 먹으면 좋은지"만 답함
REDUCE: Final[dict[str, Offer]] = {
    key: Offer("meal", text, question, ToolCall("nutrient_guide", {"nutrient": key}))
    for key, text, question in (
        ("sodium_mg", "나트륨 줄이는 방법도 알려 드릴까요?", "나트륨 줄이려면 어떻게 해?"),
        ("sugar_g", "당류 줄이는 방법도 알려 드릴까요?", "당류 줄이려면 어떻게 해?"),
        ("carbs_g", "탄수화물은 어떻게 먹으면 좋은지도 알려 드릴까요?", "탄수화물은 어떻게 먹는 게 좋아?"),
    )
}
EATEN_TODAY: Final[dict[str, Offer]] = {
    name: Offer(
        "meal", f"오늘 드신 {name}도 볼까요?", f"오늘 {name} 얼마나 먹었어?", ToolCall("meal_record", {"day": "today"})
    )
    for name, _ in NUTRIENT_NAMES.values()
}
LOW_FOODS: Final[dict[str, Offer]] = {
    name: Offer(
        "food_rank",
        f"{name} 적은 음식도 알려 드릴까요?",
        f"{name} 적은 음식 3개 알려 줘",
        ToolCall("food_facts", {"ask": "rank", "nutrient": key, "order": "low"}),
    )
    for key, (name, _) in NUTRIENT_NAMES.items()
    if name != "탄수화물"  # 가이드가 줄이라고 하지 않고 먹는 방법만 알려 줌 (#663 성은 님 리뷰)
}
CRITERIA: Final[dict[str, Offer]] = {
    "BLOOD_PRESSURE": Offer(
        "blood_pressure",
        "혈압 기준도 알려 드릴까요?",
        "혈압 기준이 어떻게 돼?",
        ToolCall("health_criteria", {"measure": "blood_pressure"}),
    ),
    "BLOOD_GLUCOSE": Offer(
        "blood_glucose",
        "공복혈당 기준도 알려 드릴까요?",
        "공복혈당 기준이 어떻게 돼?",
        ToolCall("health_criteria", {"measure": "fasting_glucose"}),
    ),
}
BP_RECORD: Final = Offer(
    "blood_pressure",
    "이번 주 혈압 기록도 볼까요?",
    "이번 주 혈압 어땠어?",
    ToolCall("record_review", {"log_type": "BLOOD_PRESSURE"}),
)
GLUCOSE_RECORD: Final = Offer(
    "blood_glucose",
    "이번 주 혈당 기록도 볼까요?",
    "이번 주 혈당 어땠어?",
    ToolCall("record_review", {"log_type": "BLOOD_GLUCOSE"}),
)
CHALLENGE: Final = Offer(
    "challenge",
    "이번 주 챌린지를 얼마나 했는지도 볼까요?",
    "이번 주 챌린지 얼마나 했어?",
    ToolCall("challenge_progress", {"period": "this_week"}),
)
WEEK_RECORD: Final = Offer(
    "week_record",
    "이번 주 건강 기록도 볼까요?",
    "이번 주 건강 기록 어땠어?",
    ToolCall("record_review", {"period": "this_week"}),
)
DAILY: Final = Offer(
    "daily_action", "오늘의 한 가지도 볼까요?", "오늘의 한 가지랑 그 이유 알려 줘", ToolCall("daily_action", {})
)
# 답과 이어지는 되묻기를 다 했을 때. 오늘의 한 가지만 되풀이하지 않게 맨 뒤에 둠 (12/25 멘토링)
COMMON: Final = (CHALLENGE, WEEK_RECORD, DAILY)
OFFERS: Final = (
    *REDUCE.values(),
    *EATEN_TODAY.values(),
    *LOW_FOODS.values(),
    *CRITERIA.values(),
    BP_RECORD,
    GLUCOSE_RECORD,
    *COMMON,
)

DECLINED_ANSWER: Final = "알겠어요. 궁금한 게 생기면 편하게 물어봐 주세요."
# 바로 진료나 다시 재기를 권하는 답 뒤에는 다른 이야기를 꺼내지 않음 (record_review facts)
ALERT_COUNTS: Final = ("severe_bp_count", "glucose_high_count", "glucose_low_count")
SEVERE_CHECKUP: Final = BLOOD_PRESSURE_BAND_TEXT["SEVERE"]  # risk_explain 검진 줄의 "가능한 빨리 진료" (#638 성은 리뷰)

# 문장 전체가 이 말일 때만. "응 근데 어제는?"처럼 다른 말이 붙으면 지금처럼 LLM이 문맥으로 봄
_YES: Final = re.compile(
    r"(?:응+|웅+|어+|네+|넵|넹|예|ㅇㅇ|ㅇㅋ|좋아요?|그래요?)?"
    r"(?:알려(?:줘요?|주세요)|보여(?:줘요?|주세요)|볼래요?|볼게요?|해줘요?|부탁해요?|궁금해요?|좋아요?)?"
)
_NO: Final = re.compile(
    r"(?:아니요?|아니오|아니야|아니에요|아니예요|아뇨|아냐|싫어요?|ㄴㄴ)?(?:괜찮아요?|괜찮습니다|됐어요?|안볼래요?|안할래요?|나중에(?:요|볼게요?)?|필요없어요?)?"
)


def _asked_nutrient(facts: dict[str, Any]) -> str:
    """답이 다룬 영양소 이름. 건강 정보는 이름("당류"), 순위는 key("sugar_g"), 음식 값은 items의 key로 옴. 여러 개면 나트륨."""
    nutrient = facts.get("nutrient")
    if nutrient is None:
        keys = {item["key"] for food in facts.get("foods", []) for item in food.get("items", [])}
        nutrient = keys.pop() if len(keys) == 1 else "sodium_mg"
    return NUTRIENT_NAMES[nutrient][0] if nutrient in NUTRIENT_NAMES else str(nutrient)


def _offers_after(result: ToolResult, log_type: str | None) -> list[Offer]:
    """답과 이어지는 되묻기. 앞에 있는 것부터 물음."""
    if result.tool == "meal_record":
        over = {item["key"] for item in result.facts.get("items", []) if item.get("percent", 0) > DAILY_OVER_PERCENT}
        reduce = [offer for key, offer in REDUCE.items() if key in over][:1]
        # 기준을 넘은 영양소를 따라감. 넘은 게 없으면 나트륨 (#663 현지 님 리뷰)
        low = [LOW_FOODS[name] for key, (name, _) in NUTRIENT_NAMES.items() if key in over and name in LOW_FOODS]
        return [*reduce, *(low or [LOW_FOODS["나트륨"]])]
    if result.tool in ("food_facts", "nutrient_guide"):
        name = _asked_nutrient(result.facts)
        name = name if name in EATEN_TODAY else "나트륨"
        return [EATEN_TODAY[name], *([LOW_FOODS[name]] if name in LOW_FOODS else [])]
    # 혈압은 나트륨, 혈당은 당류 이야기로 이어짐
    if result.tool == "record_review" and log_type in CRITERIA:
        return [CRITERIA[log_type], EATEN_TODAY["나트륨" if log_type == "BLOOD_PRESSURE" else "당류"]]
    if result.tool == "health_criteria":
        is_bp = result.facts.get("measure") == "혈압"
        return [BP_RECORD, EATEN_TODAY["나트륨"]] if is_bp else [GLUCOSE_RECORD, EATEN_TODAY["당류"]]
    return []


def next_question(results: list[ToolResult], log_type: str | None, history: list[dict[str, str]]) -> list[str]:
    """이번 답 뒤에 물을 말 한 줄 (없으면 빈 리스트). 이번 턴에 부른 Tool, 최근 대화에서 물은 주제는 빼고, 없으면 COMMON에서 고름."""
    if any(result.facts.get(key) for result in results for key in ALERT_COUNTS):
        return []
    # 관리 중인 질환의 검진 줄은 not_counted나 기록 없는 Tool의 줄로 답에 붙으므로 facts 전체를 봄
    if any(SEVERE_CHECKUP in str(result.facts) for result in results):
        return []
    tools = {result.tool for result in results}
    asked = {offer.topic for turn in history for offer in OFFERS if offer.text in turn["answer"]}
    related = [offer for result in results if result.status == "ok" for offer in _offers_after(result, log_type)]
    return [o.text for o in (*related, *COMMON) if o.topic not in asked and o.call.name not in tools][:1]


def reply_to_offer(question: str, history: list[dict[str, str]]) -> tuple[Literal["yes", "no"], Offer] | None:
    """바로 앞 답이 되물었고 이번 말이 "응"이나 "아니"뿐이거나 버튼 글이면 그 되묻기. 아니면 None (평소 질문)."""
    if not history:
        return None
    offer = next((offer for offer in OFFERS if history[-1]["answer"].endswith(offer.text)), None)
    if offer is not None and question.strip() == offer.accept:
        return "yes", offer
    word = re.sub(r"[\s.,!~^ㅎㅠㅜ]|ㅋㅋ+", "", question)  # 물음표는 남김 : "네?"는 되묻는 말이라 "네"로 안 봄
    if offer is None or not word:
        return None
    if _YES.fullmatch(word):
        return "yes", offer
    return ("no", offer) if _NO.fullmatch(word) else None
