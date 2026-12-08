# 챗봇 Tool 함수 모양 (초안)

> 12/8 초안, 김지연 (공통 틀). 12/10 확정 목표. 담당과 흐름 그림은 [챗봇 한눈에](https://claude.ai/artifact/YGcVCHozSVWZqt7HewPRSW)  
> 목적 : Tool 담당 5명이 같은 모양으로 만들어서 공통 틀에 바로 꽂을 수 있게 함  
> 근거 : 현지님 가드레일 규칙표(IN-4 사용자 식별은 서버가), 현영님 #314, 성은님 위험도 Tool 답장

## 1. 한눈에

```
질문 ─▶ [공통 틀] 위기, 공격 검사 ─▶ Tool 고르기 ─▶ [Tool] run(ctx, args) ─▶ ToolResult
                                                                       │
                     화면 ◀─ [공통 틀] 출력 확인 ◀─ LLM 문장 ◀────────────┘
```

- Tool 담당이 만드는 것은 **`run` 함수 하나와 인자 모델 하나**뿐임
- 위기 표현, 공격 문장, LLM 호출, 숫자 대조, 보류 기록은 전부 공통 틀이 함

## 2. 인자는 두 종류로 나눔

| 종류 | 누가 채우나 | 예 | LLM이 보나 |
| --- | --- | --- | --- |
| `ToolContext` | 서버 (로그인 정보, 시계) | `user_id`, 오늘 날짜(KST) | 안 보임, 못 바꿈 (IN-4) |
| `ToolArgs` | LLM (질문에서 뽑음) | 기간, 기록 종류, 질환 | 보임, 허용 값 목록 안에서만 |

- `user_id`를 LLM 인자로 열면 "다른 사람 기록 보여 줘" 같은 공격이 통하게 되므로 절대 `ToolArgs`에 넣지 않음
- `ToolArgs`는 pydantic 모델로, 값은 `Literal`로 허용 목록을 박아 둠. 모르는 키는 거절(`extra="forbid"`)
- pydantic 모델이면 `model_json_schema()`로 Claude Tool 정의(input_schema)가 바로 나옴. Q2 답이 "LLM이 Tool을 직접 고르기"로 와도 그대로 씀

## 3. 코드 모양

위치는 정할 것 5 결정 전이지만 워커 추천(`ai_worker/chatbot/`). 워커는 이미 `app.models`, `app.services`를 가져다 쓰고 있어서(`daily_action_facts.py`) Tool 안에서 DB 조회 가능함

```python
# ai_worker/chatbot/tool_base.py  (공통 틀, 지연)
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict


@dataclass(frozen=True)
class ToolContext:
    """서버가 채움. LLM에 안 보이고 못 바꿈 (IN-4)."""
    user_id: int
    today: date      # KST
    now: datetime    # KST


class ToolArgs(BaseModel):
    """LLM이 채우는 인자의 부모. 허용 목록 밖 값, 모르는 키는 거절."""
    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class ToolResult:
    tool: str                                   # Tool.name과 같게
    status: Literal["ok", "no_data"]            # no_data면 공통 틀이 고정 문장으로 답함
    facts: dict[str, Any] = field(default_factory=dict)  # LLM에 넘길 값 (아래 4번 규칙)


class Tool(Protocol):
    name: ClassVar[str]                         # 영문 snake_case, 예 "record_review"
    description: ClassVar[str]                  # LLM이 Tool 고를 때 보는 한국어 한두 줄
    args_model: ClassVar[type[ToolArgs]]
    forbidden_phrases: ClassVar[tuple[str, ...]]  # 이 Tool 답에만 추가로 막을 말 (12/10까지 각자)

    async def run(self, ctx: ToolContext, args: ToolArgs) -> ToolResult: ...


TOOLS: dict[str, Tool] = {}  # 공통 틀이 이름으로 찾음. 각 Tool 파일에서 등록
```

## 4. facts에 넣는 규칙

1. **LLM이 말해도 되는 숫자만** 넣음. 공통 틀이 facts 안의 숫자를 전부 모아서 답 문장의 숫자와 대조함(OUT-2). 넣지 않은 숫자를 LLM이 말하면 보류
2. **반올림이 끝난 값**으로 넣음 (소수 첫째, `round1`). LLM이 다시 계산하지 않게
3. **차이는 부호 없이**, 방향은 따로 코드로 (`"difference": 3.0, "direction": "DOWN"`). LLM이 "3 낮아졌어요"라고 써도 대조됨 (#314 현지 리뷰)
4. **판정은 대문자 코드**로 (`SEVERE`, `UP`, `HIGH`). 코드 뜻은 `description`에 한 줄씩 적음. 문장은 LLM이 씀
5. **자유 입력 금지** : 기록 메모, 이름, 연락처는 어느 Tool도 안 넣음 (IN-5, 메모 제외 합의)
6. **다른 Tool 숫자 금지** : 위험도와 건강 나이는 위험도 Tool만, 챌린지 달성률은 챌린지 Tool만
7. 데이터가 없으면 지어내지 말고 `status="no_data"`
8. DB 오류 같은 예외는 Tool 안에서 잡지 않고 그대로 올림. 재시도와 실패 기록은 공통 틀이 함

## 5. 예시 : 기록 돌아보기 Tool (#314 감싸기)

```python
# ai_worker/chatbot/tools/record_review.py  (현영님)
from datetime import timedelta
from typing import ClassVar, Literal

from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard_rules import monday_of, summarize_week_logs
from app.services.health_log_rules import KST
from app.services.record_review_rules import compare_weeks, count_severe_blood_pressure, missing_days
from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult


class RecordReviewArgs(ToolArgs):
    period: Literal["this_week", "last_week"] = "this_week"
    log_type: Literal["BLOOD_PRESSURE", "BLOOD_GLUCOSE", "STEPS", "WEIGHT", "ALCOHOL", "EXERCISE"] | None = None


class RecordReviewTool:
    name = "record_review"
    description = (
        "걸음 수, 혈압 같은 주간 기록을 돌아봐요. "
        "direction : UP 늘어남, DOWN 줄어듦, SAME 같음. severe_bp_count : 집 혈압 180/120 이상 횟수"
    )
    args_model = RecordReviewArgs
    forbidden_phrases = ()  # 12/10 현영님

    async def run(self, ctx: ToolContext, args: RecordReviewArgs) -> ToolResult:
        week_start = monday_of(ctx.today) - timedelta(days=7 if args.period == "last_week" else 0)
        rows = await logs_between(ctx.user_id, week_start, week_start + timedelta(days=7))
        if not rows:
            return ToolResult(self.name, "no_data")
        last_rows = await logs_between(ctx.user_id, week_start - timedelta(days=7), week_start)
        this_week, last_week = summarize_week_logs(rows), summarize_week_logs(last_rows)
        kinds = [HealthLogType(args.log_type)] if args.log_type else [HealthLogType(key) for key in this_week]
        facts = {
            "week_start": week_start.isoformat(),
            "summary": {kind.value: this_week[kind.value] for kind in kinds if kind.value in this_week},
            "severe_bp_count": count_severe_blood_pressure(rows),
            "missing_days": {kind.value: len(missing_days(rows, kind, week_start, ctx.today)) for kind in kinds},
            "vs_last_week": compare_weeks(this_week, last_week),
        }
        return ToolResult(self.name, "ok", facts)


TOOLS[RecordReviewTool.name] = RecordReviewTool()
```

- `logs_between`은 `HealthLog.filter(user_id=..., measured_at__gte=..., measured_at__lt=...)` 한 줄짜리 조회 (KST 자정 기준)
- `summary`의 `last_measured_at`처럼 LLM이 안 써도 되는 값은 빼는 게 좋음 (숫자 대조 대상이 줄어듦)

## 6. 위험도 Tool은 이렇게 (성은님)

- 인자 : `disease: Literal["HYPERTENSION", "DIABETES"] | None` 하나면 충분해 보임
- `run` 안에서 지금 예측 상세(`prediction/views.py`의 `build_detail`, `stored_factors`, `service.py`의 `summarize`)를 불러 점수, 단계, 요인 문장, 건강 나이를 facts에 넣음
- 요인은 서버가 만든 문장 그대로 (IN-5를 이 Tool에 맞게 손볼 곳). 점수와 건강 나이는 숫자 대조 대상
- 오늘 멘토링 Q1 답(개인 위험도 숫자, 건강 나이 표현)에 따라 넣을 숫자가 줄 수 있음

## 7. 공통 틀이 대신 해 주는 것 (Tool 담당은 안 해도 됨)

- 위기 표현(109), 공격 문장(IN-2) 검사
- 어느 Tool로 보낼지 고르기, 맞는 Tool 없으면 고정 문장
- `ToolArgs` 검증 실패 시 다시 묻거나 고정 문장
- LLM 호출, 재시도, 사용량 기록
- 숫자 대조(OUT-2), 공통 금지 표현(OUT-4) + Tool별 `forbidden_phrases`
- 보류 이유 기록 (#247 `GuardrailCheck` 재사용, 건강 값은 로그에 안 남김)

## 8. 아직 안 정한 것 (12/10)

- 정할 것 2 : LLM 답 JSON 모양 (Tool 담당과는 무관, 공통 틀 안의 일)
- 정할 것 4 : 숫자 대조 범위 세부 (정수 반올림 허용 등)
- 정할 것 5 : 코드 위치 최종 (지금은 워커로 가정)
- 정할 것 10 : 한 질문에 Tool 둘이 걸릴 때 (성은님 의견)
- Tool 하나가 한 번에 돌려줄 facts 크기 상한 (2KB 정도 생각 중)
