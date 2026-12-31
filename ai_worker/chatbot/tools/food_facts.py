"""음식 값 Tool (여현지). 내 기록 없이 음식의 1인분 값, 순위, 하루 기준치를 돌려줌.

숫자는 app/services/meal_chat_rules.py가 만들고(10-5 저장값, 10-9 기준치와 같은 규칙), 여기서는 읽어서 감싸기만 함.
음식 이름만 str로 받음 (#318 2절 예외): Literal이면 모르는 음식을 LLM이 못 넘겨서 "아직 영양 정보가 없어요" 안내를 못 함.
서버가 foods 이름과 맞춰 보고(표기만 다른 이름은 바꿔서) 안 맞으면 NOT_IN_CATALOG. 비슷한 foods 이름이 있으면 같이 알려 줌.
넘긴 이름은 facts와 문장에 다시 넣지 않음 (#318 4장 5번).
값은 foods 전부에서 찾고, 순위는 사진으로 알아보는 음식(model_label이 있는 음식)에서 밥과 반찬을 빼고 셈.
"""

from decimal import Decimal
from typing import Annotated, ClassVar, Final, Literal, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.dtos.meals import PORTION_ERROR, PORTIONS
from app.repositories.meal_chat_repository import MealChatRepository
from app.services.meal_chat_rules import (
    MEAL_FORBIDDEN_PHRASES,
    catalog_from_foods,
    food_facts_fallback,
    food_rank,
    food_reference,
    food_values,
)

FOOD_VALUES_LIMIT: Final = 3  # 한 번에 비교할 음식 수 (facts 크기를 작게)
COMPARE_MIN_FOODS: Final = 2  # rank라도 음식이 이만큼 오면 그 음식끼리 비교하는 질문
FoodName = Annotated[str, StringConstraints(min_length=1, max_length=20)]


class FoodFactsArgs(ToolArgs):
    ask: Literal["values", "rank", "reference"]
    foods: list[FoodName] = Field(default_factory=list, max_length=FOOD_VALUES_LIMIT)
    # 식단 기록과 같은 값 (10-5 PORTIONS). float는 Literal에 못 넣어서 검사기로 막고, LLM에는 enum으로 보임
    portion: Decimal = Field(
        default=Decimal("1.0"),
        json_schema_extra={"enum": [float(value) for value in PORTIONS], "default": 1.0},
    )
    nutrient: Literal["sodium_mg", "sugar_g", "carbs_g"] | None = None
    order: Literal["low", "high"] = "low"

    @field_validator("portion")
    @classmethod
    def check_portion(cls, value: Decimal) -> Decimal:
        if value not in PORTIONS:
            raise ValueError(PORTION_ERROR)
        return value

    @model_validator(mode="after")
    def check_foods_for_values(self) -> Self:
        """values는 음식이 1개 이상 있어야 함. 비면 거절 → 공통 틀이 다시 묻거나 고정 문장."""
        if self.ask == "values" and not self.foods:
            raise ValueError("ask가 values면 foods에 음식 이름이 1개 이상 있어야 해요")
        return self


class FoodFactsTool:
    name: ClassVar[str] = "food_facts"
    description: ClassVar[str] = (
        "음식의 1인분 나트륨, 당류, 탄수화물 값과 순위, 하루 기준치와 그 근거를 돌려줘요. 내 기록은 읽지 않아요. "
        "예 : '짬뽕이랑 칼국수 중에 뭐가 덜 짜?', '나트륨 하루 기준이 왜 2,000mg이야?' "
        "내가 먹은 양, 남은 양, 방금 먹은 끼니는 meal_record로 가요. 모르는 음식도 foods에 그대로 넣으면 서버가 안내해요. "
        "'찌개 종류 중에 어떤 게 좋아?'처럼 음식 종류 이름을 물으면 foods에 그 종류 이름을 그대로 넣어요(서버가 비슷한 음식 이름을 알려 줘요). "
        "ask : values 음식 값(foods 1~3개, portion 인분), rank 사진으로 알아보는 음식 중 1인분 기준 상위 3개(order low 적은 순, high 많은 순), "
        "reference 하루 기준치와 그 뜻(예 : '기준치 120%면 어떤 의미야?', '한 끼에 얼마부터 강조돼?', '고혈압이면 기준이 낮아져?'), "
        "notes에서 질문에 맞는 문장만 골라 뜻을 바꾸지 말고 써요. 한 끼 기준은 '넘으면'이 아니라 '이상이면'으로 말해요. percent : 하루 기준치 대비 %"
    )
    args_model: ClassVar[type[ToolArgs]] = FoodFactsArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = MEAL_FORBIDDEN_PHRASES

    async def run(self, ctx: ToolContext, args: FoodFactsArgs) -> ToolResult:
        # ctx는 쓰지 않음: 개인 기록과 상관없는 값만 돌려줌
        if args.ask == "reference":
            result = food_reference()
        else:
            catalog = catalog_from_foods(await MealChatRepository().list_foods())
            # 두 음식을 비교하는 질문에 LLM이 가끔 rank를 고름 (12/23 반복 시험 25번 중 10번). 순위는 물어본 음식을 안 봐서 값으로 답함
            if args.ask == "values" or len(args.foods) >= COMPARE_MIN_FOODS:
                result = food_values(args.foods, args.portion, args.nutrient, catalog)
            else:
                result = food_rank(args.nutrient or "sodium_mg", args.order, catalog)
        return ToolResult(self.name, result.status, result.facts, result.reason)

    def fallback_text(self, result: ToolResult) -> str:
        return food_facts_fallback(result)


TOOLS[FoodFactsTool.name] = FoodFactsTool()
