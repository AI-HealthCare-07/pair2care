"""영양소 건강 정보 Tool (김지연, 12/17 현지 논의 4번). 내 기록 없이 나트륨, 당류, 탄수화물의 공식 건강 정보를 돌려줌.

"나트륨 많이 먹으면 왜 안 좋아?", "당 줄이려면 어떻게 해?"처럼 기록이 아닌 일반 질문용.
근거는 오늘의 한 가지와 같은 ai_worker/resources/health_guides.json (질병관리청 국가건강정보포털)만 씀.
새 문장을 만들지 않고 가이드의 summary, action, 출처 이름만 넘김. 하루 기준치는 식단 화면과 같은 식약처 값.
음식별 값, 순위는 food_facts, 내가 먹은 양은 meal_record가 맡음.
"""

from typing import ClassVar, Final, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from ai_worker.tasks.llm_recommendation import load_guides
from app.services.meal_chat_rules import MEAL_FORBIDDEN_PHRASES
from app.services.meal_feedback_rules import DAILY_REFERENCE

Nutrient = Literal["sodium_mg", "sugar_g", "carbs_g"]

NUTRIENT_NAMES: Final[dict[str, tuple[str, str]]] = {
    "sodium_mg": ("나트륨", "mg"),
    "sugar_g": ("당류", "g"),
    "carbs_g": ("탄수화물", "g"),
}
REFERENCE_BASIS: Final = "식약처 1일 영양성분 기준치"

# 영양소마다 가이드 (health_guides.json의 signals에 그 영양소 키가 있는 것). 파일은 워커가 뜰 때 한 번 읽음
GUIDES_BY_NUTRIENT: Final = {key: [guide for guide in load_guides() if key in guide.signals] for key in NUTRIENT_NAMES}


class NutrientGuideArgs(ToolArgs):
    nutrient: Nutrient


class NutrientGuideTool:
    name: ClassVar[str] = "nutrient_guide"
    description: ClassVar[str] = (
        "나트륨, 당류, 탄수화물을 왜 조심해야 하는지, 어떻게 줄이는지 공식 건강 정보(질병관리청)를 돌려줘요. 내 기록은 읽지 않아요. "
        "예 : '나트륨 많이 먹으면 왜 안 좋아?', '당 줄이려면 어떻게 해?', '탄수화물은 어떻게 먹는 게 좋아?' "
        "음식별 값이나 순위는 food_facts, 내가 먹은 양은 meal_record로 가요. "
        "nutrient : sodium_mg 나트륨(소금, 짠 음식), sugar_g 당류(설탕, 단 음식), carbs_g 탄수화물. "
        "돌려주는 값 : daily_reference 하루 기준치, guides 공식 자료 요약(summary), 해 볼 만한 행동(action), 출처 이름(source). "
        "guides에 없는 효능, 병 이름, 숫자는 말하지 않아요. 왜 안 좋은지 이유가 guides에 없으면 지어내지 말고 공식 자료가 권하는 내용만 말해요. "
        "탄수화물은 어떻게 먹으면 좋은지(식이섬유)만 답해요. action은 일반 예시라 '오늘의 한 가지'(내 추천)라고 부르지 않아요"
    )
    args_model: ClassVar[type[ToolArgs]] = NutrientGuideArgs
    # 가이드 action을 홈 추천 이름으로 부르면 내 맞춤 추천처럼 들림 (12/17 실제 하이쿠 답에서 나옴)
    # 가이드에 없는 병 이름 : 하이쿠가 "왜 안 좋아?"를 아는 내용으로 채우면 막음 (#485 현지 리뷰). "당뇨"는 출처 이름에 있어 못 넣음
    forbidden_phrases: ClassVar[tuple[str, ...]] = (
        *MEAL_FORBIDDEN_PHRASES,
        "오늘의 한 가지",
        "뇌졸중",
        "심장병",
        "심혈관",
        "비만",
    )

    async def run(self, ctx: ToolContext, args: NutrientGuideArgs) -> ToolResult:
        # ctx는 쓰지 않음: 개인 기록과 상관없는 공식 정보만 돌려줌
        name, unit = NUTRIENT_NAMES[args.nutrient]
        facts = {
            "nutrient": name,
            "daily_reference": float(DAILY_REFERENCE[args.nutrient]),
            "unit": unit,
            "basis": REFERENCE_BASIS,
            "guides": [
                {"summary": guide.summary, "action": guide.action, "source": guide.title}
                for guide in GUIDES_BY_NUTRIENT[args.nutrient]
            ],
        }
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        """답 확인에 걸렸을 때. facts 값만 이어 붙임 (숫자 대조에 다시 걸리지 않게)."""
        facts = result.facts
        reference = f"{facts['daily_reference']:,.0f}{facts['unit']}"
        lines = [f"{facts['nutrient']} 하루 기준치는 {reference}예요 ({facts['basis']})."]
        lines += [guide["action"] for guide in facts["guides"][:1]]
        lines += [f"출처 : {guide['source']}" for guide in facts["guides"][:1]]
        return " ".join(lines)


TOOLS[NutrientGuideTool.name] = NutrientGuideTool()
