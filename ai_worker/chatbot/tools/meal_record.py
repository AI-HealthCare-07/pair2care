"""식단 기록 Tool (여현지). 내가 기록한 오늘이나 어제 식단의 나트륨, 당류, 탄수화물을 돌려줌.

숫자와 판정은 app/services/meal_chat_rules.py가 만들고(10-9 화면과 같은 규칙), 여기서는 읽어서 감싸기만 함.
넘기는 것 = 날짜, 끼니 시간과 음식(같이 먹은 밥, 반찬도) 이름과 양, 합계, 하루 기준치, %, 남은 양 또는 넘은 양, 한국어 판정, 빠진 끼니 문장
안 넘기는 것 = 사진 주소, 메모, 열량, 단백질, 지방, 판정 코드, 위험도
"""

from typing import ClassVar, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.repositories.meal_chat_repository import MealChatRepository
from app.services.meal_chat_rules import (
    MEAL_FORBIDDEN_PHRASES,
    day_window,
    food_names_by_id,
    meal_record_day,
    meal_record_fallback,
    meal_record_last_meal,
    resolve_day,
)
from app.services.prediction.display_text import INDEX_NAME


class MealRecordArgs(ToolArgs):
    # 날짜는 LLM이 계산하지 않고 today, yesterday만 고름. 사용자는 ctx에서 받음 (IN-4)
    day: Literal["today", "yesterday"] = "today"
    scope: Literal["day", "last_meal"] = "day"


class MealRecordTool:
    name: ClassVar[str] = "meal_record"
    description: ClassVar[str] = (
        "내가 기록한 오늘이나 어제 식단의 나트륨, 당류, 탄수화물 합계와 하루 기준치 대비 %, 남은 양이나 넘은 양을 "
        "돌려줘요. scope가 last_meal이면 가장 최근에 먹은 끼니 하나만 봐요. "
        "예 : '오늘 나트륨 얼마나 먹었어?', '방금 먹은 거 짜?' "
        "기록과 상관없는 음식 값 비교, 순위, 기준치 근거는 food_facts, 걸음 수나 혈압 같은 건강 기록은 record_review, "
        f"{INDEX_NAME}(위험도)는 risk_explain으로 가요. "
        "judgment : 판정 문장이라 그대로 써요. over_by : 하루 기준을 넘은 양, remaining : 남은 양, "
        "meal_value, meal_percent : 이 끼니 하나만, total, percent : 이 끼니까지 그날 누적이라 섞어 말하지 않아요. "
        "extra_foods : 그 끼니에 같이 먹은 밥과 반찬. 영양값은 food와 extra_foods를 모두 더한 값이라 "
        "food 하나의 값처럼 말하지 않고 이름을 같이 말해요. portion은 그 음식의 양이에요. "
        "not_counted : 합계에서 빠진 끼니 문장이라 답에 그대로 같이 써요"
    )
    args_model: ClassVar[type[ToolArgs]] = MealRecordArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = MEAL_FORBIDDEN_PHRASES

    async def run(self, ctx: ToolContext, args: MealRecordArgs) -> ToolResult:
        day = resolve_day(ctx.today, args.day)
        repository = MealChatRepository()
        meals = await repository.list_meals_on_day(ctx.user_id, *day_window(day))
        food_names = food_names_by_id(await repository.list_foods())
        build = meal_record_last_meal if args.scope == "last_meal" else meal_record_day
        result = build(meals, food_names, day)
        return ToolResult(self.name, result.status, result.facts, result.reason)

    def fallback_text(self, result: ToolResult) -> str:
        return meal_record_fallback(result)


TOOLS[MealRecordTool.name] = MealRecordTool()
