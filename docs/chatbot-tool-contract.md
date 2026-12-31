# 챗봇 Tool 함수 모양 (초안)

> 12/8 초안, 12/9 리뷰(현지, 성은)와 4주차 멘토링 반영, 김지연 (공통 틀). 12/10 확정 목표. 담당과 흐름 그림은 [챗봇 한눈에](https://claude.ai/artifact/YGcVCHozSVWZqt7HewPRSW)  
> 목적 : Tool 담당 5명이 같은 모양으로 만들어서 공통 틀에 바로 꽂을 수 있게 함  
> 근거 : 현지님 가드레일 규칙표(IN-4 사용자 식별은 서버가), 현영님 #314, 성은님 위험도 Tool 답장

## 1. 한눈에

```
질문 ─▶ [공통 틀] 위기, 공격 검사 ─▶ [공통 틀] 의도 분류 ─▶ [LLM] 툴 콜링 ─▶ [Tool] run(ctx, args) ─▶ ToolResult
                                                                                              │
                                      화면 ◀─ [공통 틀] 출력 확인 ◀─ LLM 문장 ◀───────────────────┘
```

- 의도 분류 : 챗봇이 다룰 건강 질문인지 먼저 가름. 아니면 고정 문장 (4주차 멘토링). 규칙, 하이쿠, 가드레일 전용 모델 중 12/11까지 비교해서 고름
- 툴 콜링 : LLM이 Tool마다 `description`만 보고 Tool과 `ToolArgs`를 고름 (ReAct 구조). 그래서 `description`이 Tool 고르기의 유일한 기준이 됨 (3-1)

- Tool 담당이 만드는 것은 **`run` 함수, `fallback_text` 함수, 인자 모델 하나**뿐임
- 위기 표현, 공격 문장, LLM 호출, 숫자 대조, 보류 기록은 전부 공통 틀이 함

## 2. 인자는 두 종류로 나눔

| 종류 | 누가 채우나 | 예 | LLM이 보나 |
| --- | --- | --- | --- |
| `ToolContext` | 서버 (로그인 정보, 시계) | `user_id`, 오늘 날짜(KST) | 안 보임, 못 바꿈 (IN-4) |
| `ToolArgs` | LLM (질문에서 뽑음) | 기간, 기록 종류, 질환 | 보임, 허용 값 목록 안에서만 |

- `user_id`를 LLM 인자로 열면 "다른 사람 기록 보여 줘" 같은 공격이 통하게 되므로 절대 `ToolArgs`에 넣지 않음
- `ToolArgs`는 pydantic 모델로, 값은 `Literal`로 허용 목록을 박아 둠. 모르는 키는 거절(`extra="forbid"`)
  - 예외 : 식단 `food_facts`의 음식 이름만 `str`로 받음. `Literal`이면 모르는 음식("마라탕")을 LLM이 못 넘겨서 "물어본 음식 중에 아직 영양 정보가 없는 음식이 있어요. 다른 음식 이름으로 물어봐 주세요." 안내(`NOT_IN_CATALOG`) 대신 범위 밖 문장이 나감. 서버가 foods 이름과 정확히 맞춰 보고("돈까스"처럼 표기만 다른 이름은 바꿔서 한 번 더), 안 맞으면 `NOT_IN_CATALOG`. 두 글자 이상인 이름이 다른 음식 이름에 들어 있으면("국밥") 그 foods 이름을 최대 5개 알려 줌 (12/9, 12/17 현지)
    - 범위 (12/17 현지) : 음식 값과 끼니 이름은 foods 전부(`model_label`이 비면 `name`), 순위는 사진으로 알아보는 음식(`model_label`이 있는 음식)에서 밥과 반찬 13종을 빼고(`RANK_EXCLUDED_LABELS`, 12/31). 순위 범위 문장은 `not_counted`로 답 끝에 붙음. 음식 이름이 2개 이상 오면 `rank`여도 그 음식들의 값으로 답함(물어본 음식끼리 비교하는 질문이라, 12/23). 비슷한 이름이 없으면 아는 음식 이름을 나열하지 않음
- pydantic 모델이면 `model_json_schema()`로 Claude Tool 정의(input_schema)가 바로 나옴. 멘토링 Q2 답대로 LLM이 Tool을 직접 고르는 구조라 이 스키마를 그대로 넘김
- LLM이 고른 값이 허용 목록 밖이면 pydantic이 거절하고 공통 틀이 다시 묻거나 고정 문장으로 답함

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


NoDataReason = Literal[
    "NO_RECORD",          # 그 기간에 기록이 없음
    "NOT_IN_CATALOG",     # 식단 : foods에 없는 음식
    "RECOMMENDATION_HELD",  # 오늘의 한 가지 : 가드레일로 추천 보류
    "NO_SURVEY",          # 위험도 : 설문 없음 (5-2 404)
    "MANAGED_DISEASE",    # 위험도 : 이미 진단받은 질환 (managed_diseases)
    "PREGNANT",           # 위험도 : 임신 중 (skipped_reason PREGNANT)
    "AGE_OUT_OF_RANGE",   # 위험도 : 30~69세 밖
    "FOOD_NOT_SELECTED",  # 식단 : 사진은 올렸는데 음식을 아직 안 고른 끼니 (분석 실패 포함)
    "MEAL_ANALYZING",     # 식단 : 사진을 분석하고 있는 끼니
    "NO_CHALLENGE",       # 챌린지 : 참여 중인 챌린지가 없음
    "NO_CHALLENGE_IN_PERIOD",  # 챌린지 : 참여 중인 챌린지는 있지만 지난주 집계 대상이 없음
]  # Tool 담당이 필요한 이유를 12/10까지 더함. 공통 틀이 Tool의 fallback_text를 불러 이유별 문장으로 답함


@dataclass(frozen=True)
class ToolResult:
    tool: str                                   # Tool.name과 같게
    status: Literal["ok", "no_data"]            # no_data면 LLM 안 부르고 공통 틀이 fallback_text를 불러 답함
    facts: dict[str, Any] = field(default_factory=dict)  # LLM에 넘길 값 (아래 4번 규칙). no_data면 fallback_text에 쓸 값만
    reason: NoDataReason | None = None          # no_data일 때 필수. 진단받은 분께 "기록이 없어요"가 나가지 않게


class Tool(Protocol):
    name: ClassVar[str]                         # 영문 snake_case, 예 "record_review"
    description: ClassVar[str]                  # LLM이 Tool 고를 때 보는 유일한 설명. 쓰는 법은 3-1
    args_model: ClassVar[type[ToolArgs]]
    forbidden_phrases: ClassVar[tuple[str, ...]]  # 이 Tool 답에만 추가로 막을 말 (12/10까지 각자)

    async def run(self, ctx: ToolContext, args: Any) -> ToolResult: ...  # 각 Tool은 자기 args_model로 받음 (Protocol에 ToolArgs로 두면 mypy가 막음)

    def fallback_text(self, result: ToolResult) -> str: ...
    # LLM 없이 쓰는 기본 문장. 공통 틀이 이 함수를 불러 답함 (공통 틀 명세 7절)
    # no_data면 reason별 문장, ok면 facts로 만든 문장 (답 확인에 걸렸을 때)


TOOLS: dict[str, Tool] = {}  # 공통 틀이 이름으로 찾음. 각 Tool 파일에서 등록, ai_worker/chatbot/tools/__init__.py에서 불러옴
```

### 3-1. description 쓰는 기준

LLM은 Tool 코드를 못 보고 `description`만 보고 고름. 설명이 겹치면 엉뚱한 Tool을 부르고, 왜 그랬는지 디버깅도 어려움 (4주차 멘토링)

- 네 줄로 씀 : ① 무엇을 돌려주는지 ② 어떤 질문에 쓰는지(예 질문 2개) ③ 쓰면 안 되는 질문과 대신 갈 Tool ④ facts 코드 뜻
- 다른 Tool과 같은 말로 시작하지 않음. ③에 다른 Tool 이름을 적어 경계를 그음 (예시의 `risk_explain`, `challenge_progress`는 아직 안 정한 이름)
- 예 질문은 12/10까지 각자 모으는 "챗봇으로 풀고 싶은 질문 3개"에서 고름

```python
description = (
    "이번 주나 지난주 건강 기록(걸음 수, 혈압, 혈당, 체중, 음주, 운동)을 요약하고 지난주와 비교해요. "
    "예 : '지난주 혈압 어땠어?', '이번 주 많이 걸었어?' "
    "관리 지수(위험도)나 건강 나이는 risk_explain, 챌린지 달성률은 challenge_progress로 가요. "
    "direction : UP 늘어남, DOWN 줄어듦, SAME 같음. severe_bp_count : 집 혈압 180/120 이상 횟수"
)
```

## 4. facts에 넣는 규칙

1. **LLM이 말해도 되는 숫자만** 넣음. 공통 틀이 facts 안의 숫자를 전부 모아서 답 문장의 숫자와 대조함(OUT-2). 넣지 않은 숫자를 LLM이 말하면 보류. 문자열 값 속 숫자도 모음 ("+5~9살"의 5와 9, "50대 수준"의 50). 화면에 보이는 문구를 그대로 넣으면 그대로 말해도 안 걸림
2. **반올림이 끝난 값**으로 넣음 (소수 첫째, `round1`). LLM이 다시 계산하지 않게
3. **차이는 부호 없이**, 방향은 따로 코드로 (`"difference": 3.0, "direction": "DOWN"`). LLM이 "3 낮아졌어요"라고 써도 대조됨 (#314 현지 리뷰)
4. **판정은 대문자 코드**로 (`SEVERE`, `UP`, `HIGH`). 코드 뜻은 `description`에 한 줄씩 적음. 문장은 LLM이 씀
   - 예외 : 식단 `meal_record`는 판정을 `judgment`에 한국어 문장으로 넘김 ("하루 기준 안", "한 끼에 하루 기준의 3분의 1 이상", "하루 기준을 넘음", 값이 없는 항목은 숫자 없이 "영양 정보 없음"). 코드(`MEAL_HIGH`, `DAILY_OVER`)를 넘기면 LLM이 그대로 따라 쓰기 쉬워서. 코드는 식단 `forbidden_phrases`에 안전망으로 둠 (12/9 지연, 현지)
5. **자유 입력 금지** : 기록 메모, 이름, 연락처는 어느 Tool도 안 넣음 (IN-5, 메모 제외 합의)
6. **다른 Tool 숫자 금지** : 위험도와 건강 나이는 위험도 Tool만, 챌린지 달성률은 챌린지 Tool만
7. 데이터가 없으면 지어내지 말고 `status="no_data"`와 `reason`을 같이 넘김. 이유가 다르면 답도 달라야 함 (진단받은 질환, 임신 중, 기록 없음은 다른 문장). no_data여도 facts에 `fallback_text` 문장에 들어갈 값(날짜 등)은 넣어도 됨. LLM에는 안 넘어감 (현지 리뷰)
   - 일부만 있을 때 (식단) : 음식이 아직 없는 끼니(분석 중이거나 음식을 안 고름)는 합계에서 빠지므로 (음식을 고른 채 다시 분석 중인 끼니는 셈, 10-9와 같음) facts `not_counted`에 답에 그대로 쓸 수 있는 문장 리스트로 넣음 (예 `["분석 중인 1끼는 합계에 안 들어갔어요."]`, 있을 때만). 답에 꼭 같이 말하고, 빠지면 공통 틀이 답 끝에 붙임 (#331, `chatbot-common-frame.md` 1절)
8. DB 오류 같은 예외는 Tool 안에서 잡지 않고 그대로 올림. 재시도와 실패 기록은 공통 틀이 함
9. **필요한 키만 골라 담음** (IN-5 허용 목록 방식). 요약 dict를 통째로 넣지 않음. LLM이 안 쓸 값(`last_measured_at` 등)이 빠지면 숫자 대조 대상도 줄어듦
10. **계산이 필요한 값은 Tool이 미리 넣음** : 퍼센트, 남은 양, 차이, 합계처럼 LLM이 직접 계산할 만한 값. LLM이 계산하면 반올림이 달라져 숫자 대조에 걸림

## 5. 기록 돌아보기 Tool (현영님)

> 12/21 실제 코드(`ai_worker/chatbot/tools/record_review.py`, `app/services/record_review_rules.py`)에 맞춰 다시 씀. 12/10 초안 코드 예시는 지금 코드와 달라서 뺌

- 인자 : `period: Literal["this_week", "last_week"] = "this_week"`, `log_type`(하루 기록 7종 중 하나) `| None`. 날짜를 직접 고르는 인자는 없음. `log_type`을 고르면 그 종류만 넣어서 "걸음 수 어땠어?"에 혈압 숫자가 섞이지 않음
- 조회 : 그 주(월~일, KST 자정 기준)와 그 전 주 하루 기록. 상한은 7-3 요약 카드와 같은 `MAX_BUCKET_ROWS`라 대시보드와 챗봇 숫자가 언제나 같음
- 숫자 : 7-3과 같은 `summarize_week_logs`로 만듦. Tool은 기간을 정해 조회하고 감싸기만 함 (`review_facts`)

**결과가 나뉘는 경우** (`run`)

| 경우 | status, reason | 답 |
| --- | --- | --- |
| 고른 종류(안 고르면 7종 전체)에 그 주 기록이 없음 | `no_data`, `NO_RECORD` | `fallback_text` : "이번 주(12월 21일 ~ 12월 27일)에는 혈압 기록이 없어요. 기록 탭에서 남겨 볼 수 있어요." |
| 기록이 있음 | `ok` | LLM 답. 검사에 걸리면 `fallback_text`(기록 문장 + 비교 문장 + 경고 횟수 문장) |

**facts** (`ok`일 때)

| 키 | 내용 |
| --- | --- |
| `period`, `week` | 그 주 이름과 날짜 문장 ("11월 30일 ~ 12월 6일") |
| `date_info` | `today`("12월 21일 월요일"), `days_passed`("이번 주 1일째 (…)", 지난주면 "끝난 주"), 이번 주면 `not_yet`(아직 안 온 날). 12/15 멘토링 : LLM은 오늘을 모르니 날짜는 메타데이터로 |
| `records` | 종류별 값. 혈압 `count`, `systolic_avg`, `diastolic_avg` / 걸음 `days_logged`, `avg` / 음주·운동 `count`, `total` / 혈당·체중 `count`, `avg` / 컨디션 좋음·보통·나쁨 날 수 |
| `severe_bp_count` | 집 혈압 180/120 이상 횟수 (혈압이 있을 때만, 검진 SEVERE와 같은 기준) |
| `glucose_high_count`, `glucose_low_count`, `glucose_guide` | 혈당 300 이상, 70 미만 횟수와 안내 문장 (혈당이 있을 때만, 기록 화면 #349와 같은 기준) |
| `alert_rules` | 위 기준값 문장. 숫자 대조(4절)가 facts 안 숫자만 허용해서, LLM이 "180/120 이상"이라고 말하려면 기준값도 facts에 있어야 함 |
| `missing_dates` | 종류별 기록이 빠진 날 ("12월 1일"). 어제까지만 셈 |
| `not_logged_today` | 오늘 아직 기록 전인 종류. 빠진 날이 아님 (#489) |
| `vs_last_week` | 그 전 주 대비 값별 `direction`(UP, DOWN, SAME)과 `difference`(부호 없음). 두 주 모두 기록이 있는 종류만, 컨디션은 비교 안 함 |
| `vs_last_week_range`, `compare_name` | 비교한 기간과 그 이름. 이번 주는 그 전 주도 같은 요일까지만 비교해서 "지난주 같은 요일까지", 지난주를 물으면 "그 전 주" (#436, 지난주가 두 번 나오던 것) |
| `not_counted` | 그 주엔 있는데 비교할 주엔 없어서 `vs_last_week`에 빠진 종류 한 문장 ("지난주 같은 요일까지는 혈압 기록이 없어서 비교할 수 없어요."). LLM은 안 보고 공통 틀이 답 끝에 붙임 (#550) |

- 안 넘기는 것 : 메모(자유 입력, IN-5), 하나하나의 기록 값과 시각, 주간 기록 6종, 관리 지수, 챌린지
- `forbidden_phrases` : "좋아졌", "나빠졌", "개선됐", "악화". 좋고 나쁨은 서버가 정하지 않아서 "지난주보다 좋아졌어?"에도 방향과 차이만 말함
- 진단 기준을 묻는 질문("고혈압 기준")은 이 Tool을 고르지 않음 (`health_criteria`로, #437)

## 6. 위험도 Tool은 이렇게 (성은님)

> 12/12 실제 코드(`ai_worker/chatbot/tools/risk_explain.py`)에 맞춰 다시 씀. 아래 표는 코드의 분기를 하나씩 옮긴 것

- 인자 : `disease: Literal["DIABETES", "HYPERTENSION"] | None`. 없으면 두 질환(고혈압, 당뇨 순서. 화면 카드 순서 `labels.ts` DISEASE_ORDER)을 한 번에 돌려줌. 같은 Tool을 두 번 부르면 공통 틀이 facts를 Tool 이름으로 묶어서 앞 결과가 덮이기 때문
- 조회 : 5-2, 5-3 API와 같은 함수(`PredictionQueryService.get_latest`, `get_detail`)를 그대로 부름. 문장은 화면 문구 서버 사본(`app/services/prediction/display_text.py`)만 써서 화면과 다른 말을 하지 않게 함

**결과가 나뉘는 경우** (`run`)

| 경우 | status, reason | facts | 답 |
| --- | --- | --- | --- |
| 설문 없음 (5-2가 404) | `no_data`, `NO_SURVEY` | 없음 | `fallback_text` : 설문 안내 문장 |
| 5-2가 404 말고 다른 오류 | 예외를 그대로 올림 | | 공통 틀이 재시도, 실패 기록 (4절 8번) |
| 임신 중 (5-2 `skipped_reason`) | `no_data`, `PREGNANT` | 없음 | `fallback_text` : 그 이유 문장 (화면도 검진 카드 없음) |
| 나이 범위 밖 (5-2 `skipped_reason`) | `no_data`, `AGE_OUT_OF_RANGE` | 검진 줄이 있으면 `lines` : 이유 문장 + 고혈압 → 당뇨 검진 줄 + 병원 권유(한 질환이라도 해당하면) | `fallback_text` : 이유 문장, 검진 줄이 있으면 `lines` 그대로 (`view.ts` generalCheckup) |
| 질환마다 : 이미 진단받은 질환 (`managed_diseases`) | 그 질환은 결과 없음 `MANAGED_DISEASE` | | 아래 줄로. 그 질환 검진 줄도 같이(병원 권유는 없음, `DiseaseCard.tsx` 관리 중 카드) |
| 질환마다 : 모델 예측 행이 없음 (예측 실패) | 그 질환은 결과 없음 `PREDICTION_MISSING` (12/12 추가) | | 아래 줄로 |
| 질환마다 : 모델 예측 행이 있음 | 그 질환은 결과 있음 | `diseases[]`에 한 칸 | |
| 결과 있는 질환이 0개, 이유가 한 가지 (예측 실패면 화면이 FAILED일 때만) | `no_data`, 그 이유 | `lines` : 그 이유 문장 한 번 + 관리 중 질환 검진 줄 | `fallback_text` : `lines` 그대로 |
| 결과 있는 질환이 0개, 질환마다 이유가 다름, 또는 예측 실패인데 화면이 FAILED가 아님 | `no_data`, 첫 질환 이유 | `lines` : 질환별 한 줄 (+ 관리 중 질환 검진 줄) | `fallback_text` : `lines` 그대로 (진단받은 분께 "결과를 못 만들었어요"만 나가지 않게) |
| 결과 있는 질환이 1개 이상 | `ok` | `diseases`, 결과 없는 질환이 있으면 `not_counted` | LLM 답. 검사에 걸리면 `fallback_text` |

- `not_counted`, `lines`의 질환별 한 줄 : "고혈압은 이미 진단받은 질환이라 관리 지수를 보여 드리지 않아요. …", "당뇨는 이번에는 관리 지수 결과를 만들지 못했어요." (`not_shown_text`). 관리 중 질환은 바로 뒤에 그 질환 검진 줄(예 "혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요."). `not_counted`는 공통 틀이 답 끝에 붙임 (7절)
- 다시 계산 안내("결과 화면에서 다시 시도해 볼 수 있어요", `NO_DATA_TEXT`)는 화면이 FAILED(다시 계산 버튼)일 때만 : 예측 행 0개이고 관리 중 질환 0개 (`view.ts` buildPredictionView). 관리 중 질환이 있으면 화면은 "계산하지 못했어요" 카드만 있고 버튼이 없어서 "이번에는 관리 지수 결과를 만들지 못했어요."만 (#384 리뷰)

**`diseases[]` 한 칸에 넣는 것** (`disease_facts`, status `ok`일 때)

| 키 | 언제 들어가나 | 값 | 화면 기준 |
| --- | --- | --- | --- |
| `disease`, `level`, `level_label` | 항상 | "당뇨", `CAUTION`, "주의" | 질환 카드 |
| `index_name` | 항상 | "혈당 관리 지수" (고혈압은 "혈압 관리 지수"). 답에서 점수 이름은 이것으로 (12/14 "위험도" 대신, display_text.py `INDEX_NAME_BY_DISEASE`) | labels.ts `INDEX_NAME_BY_DISEASE` |
| `level_message` | 항상 | 단계 한 줄. 모델 HIGH인데 그 질환 검진 기준(`CHECKUP_CRITERIA` 행)이 LOW면 바뀐 문장. 기준표 행은 `checkup_bands`가 있을 때만 씀(1년 넘은 검진이면 null, `view.ts` criteriaOf) | `view.ts` levelMessage |
| `health_age`, `health_age_compare` | 5-3 `health_age`가 있을 때. 범위 밖이면 "30세 미만 수준", "69세 초과 수준" | "50대 수준", "실제 나이보다 높게 나왔어요" | 건강 나이 카드 |
| `health_age_note` | 단계가 LOW이고 건강 나이가 실제보다 높게 나왔을 때만 | "관리 지수는 낮은 편이지만, 같은 나이와 성별의 평균보다는 높아서 건강 나이가 높게 나왔어요" | `healthAge.ts` isLowButOlder, `labels.ts` LOW_BUT_OLDER_NOTE (#590) |
| `factors[]` | 문장이 있는 요인이 하나라도 있을 때, 최대 3개 | `{"text": "체중(BMI)이 같은 성별 평균보다 높아요", "years": "+5~9살", "general_info": "비만은 당뇨병과 밀접한 관련이 있습니다.", "general_info_source": "질병관리청 국가건강정보포털 당뇨병"}`. 요인 방향(5-3 UP, DOWN)은 facts에 넣지 않고 `RiskExplainResult.factor_directions`(facts 밖, 대체 답변 전용)에만 둠. facts에 넣으면 LLM이 "(UP)", "끊고 계신"처럼 facts에 없는 말을 함(#566 리뷰, 12/22 Haiku 비교). 5-3 `years`가 없으면 `years` 없음. `general_info`(질병관리청 국가건강정보포털 원문 한 줄)와 `general_info_source`(페이지 이름)는 `ai_worker/resources/risk_factor_info.json`에 그 질환, 그 요인 문장이 있을 때만 (당뇨 음주는 "당뇨병전단계" 글에서 찾아 12/22 추가, 지금은 두 질환 모든 요인에 있음). "위험도"가 들어간 원문은 쓰지 않음 | 요인 카드 (일반 건강정보는 화면에 없음) |
| `change`, `change_text` | 5-3 `previous.change`가 UP, DOWN일 때만. SAME, null이면 둘 다 없음. 오르내림과 달라진 응답을 한 문장으로 묶음(따로 넘기면 LLM이 오르내림만 말함, 12/14 운영 확인). 달라진 응답이 없으면 오르내림만 | `DOWN`, "지난번보다 관리 지수가 낮아졌어요. 달라진 응답: 체중 80 → 78.2kg" | 지난번 비교 (REQ-NFR-003, S-09) |
| `checkup_lines` | 그 질환 검진 값이 있을 때 | 고혈압 = 혈압 한 줄, 당뇨 = 넣은 값마다 (공복혈당 → 당화혈색소). 검진 날짜가 있으면 줄마다 앞에 "2026년 5월 10일 검진 수치 기준으로 " | `view.ts` checkupLines, 날짜는 `labels.ts` checkupHeading |
| `checkup_advice` | 그 질환 검진 기준(위와 같이 `checkup_bands`가 있을 때만)이 LOW, 없음이 아니고, 모델이 HIGH가 아니고, 고혈압 혈압 매우 높음이 아닐 때 | "보건소나 병원에서 한 번 확인해 보길 권해요" | `view.ts` shouldShowAdvice |

- 검진 날짜는 질환 칸 `checkup_lines` 앞에만 붙임 (한국어 날짜, 날짜 단위는 숫자 대조에서 빠짐). 12/15까지는 facts 맨 위 `checkup_date`로 따로 넘겼는데, LLM이 "검진 기준으로 관리 지수는 높음"처럼 설문으로 계산한 관리 지수에 날짜를 붙여 말해서 뺌 (12/15 운영 확인). 관리 중, 나이 범위 밖 일반 안내의 검진 줄은 날짜 없음
- **넣지 않는 것** : 점수 숫자(퍼센트), 지난번 점수, 실제 나이, 검진 수치 원값, 계수, `user_id`
  - 12/9에 이 절에 "퍼센트도 facts에 넣음"으로 적었던 것을 12/12에 바꿈. 이유 : 지금 질환 카드는 게이지만 보이고 숫자는 화면 글로 안 나옴(`DiseaseCard.tsx`), 12/11 법률 검토에서 개인 판정 문구는 못 쓰고 통계 문구로 바꿀지 팀 결정 전. 문구가 정해지면 그 문장을 facts에 넣음

**`fallback_text`**

| 경우 | 문장 |
| --- | --- |
| `no_data` + `lines` 있음 | `lines`를 줄마다 |
| `no_data` | 그 이유의 화면 문장 (`NO_DATA_TEXT`) |
| `ok` | 질환마다 "혈당 관리 지수는 '주의' 단계예요. (단계 한 줄)." + `change_text`(있을 때) + 건강 나이 줄 + 요인 줄(최대 3개, 구간 있으면 "(건강 나이 +5~9살)", 그 요인 방향(`factor_directions`)이 UP이고 `general_info`가 있으면 다음 줄에 "(문장) (출처: 페이지 이름)", 이미 나온 문장은 빼고) + 검진 줄 + `checkup_advice`(있을 때, #384 리뷰), 일반 건강정보 줄이 하나라도 있으면 끝 문장 바로 앞에 "위 질병관리청 내용은 일반 건강정보예요. 내 관리 지수가 그 요인으로 정해졌다는 뜻은 아니에요."를 한 번(대체 답변은 질문을 모르고 프롬프트를 거치지 않아서, #566 리뷰), 끝에 "자세한 내용은 결과 화면에서 볼 수 있어요." (`not_counted`는 공통 틀이 붙이므로 안 넣음) |

- `forbidden_phrases` : "확률", "걸릴" (개인 판정, 앞날 예측 말. 12/11 법률 검토)
- "관리 지수", "위험 단계", "건강 나이"는 이 Tool 답에서는 써도 됨 (7번 금지 목록 참고). "위험도"는 12/14부터 이 Tool 답에서도 금지(답에 나오면 대체 문장), 점수 이름은 facts `index_name`(혈당 관리 지수, 혈압 관리 지수)

## 7. 공통 틀이 대신 해 주는 것 (Tool 담당은 안 해도 됨)

- 위기 표현(109), 공격 문장(IN-2) 검사
- 의도 분류 (건강 질문이 아니면 고정 문장)
- LLM 툴 콜링 호출, 맞는 Tool 없으면 고정 문장
- `no_data`면 LLM 없이 Tool의 `fallback_text`를 불러 `reason`별 문장으로 답함
- `ToolArgs` 검증 실패 시 다시 묻거나 고정 문장
- LLM 호출, 재시도, 사용량 기록
- 숫자 대조(OUT-2), 금지 표현(OUT-4) + Tool별 `forbidden_phrases`
  - 금지 목록은 두 층 : 모든 Tool 공통(진단, 원인 단정, 앞날 예측 등)과 위험도 Tool이 아닌 Tool에만 거는 말("위험도", "관리 지수", "위험 단계", "건강 나이"). 위험도 Tool은 자기 결과를 설명해야 하니까 (현지 리뷰)
  - 출력 쪽은 숫자 대조가 먼저. 나머지 출력 가드레일은 시간이 모자라면 뺄 수 있음 (4주차 멘토링)
- 보류 이유 기록 (#247 `GuardrailCheck` 재사용, 건강 값은 로그에 안 남김)
- facts의 `not_counted`(문자열 리스트, 빠진 기록 알림) 중 답에 없는 문장마다 답 끝에 한 줄씩 붙임. LLM 답과 `answer_check_failed`의 `fallback_text` 둘 다 붙이므로 `fallback_text`에는 이 문장을 넣지 않음 (`chatbot-common-frame.md` 1절)

## 8. 아직 안 정한 것 (12/10)

- 정할 것 2 : LLM 답 JSON 모양 (Tool 담당과는 무관, 공통 틀 안의 일)
- 정할 것 4 : 숫자 대조 범위 세부 (정수 반올림 허용, 문자열 속 숫자 모으는 방식)
- 정할 것 5 : 코드 위치 최종 (지금은 워커로 가정), 요인 문장을 서버로 옮길 곳
- 의도 분류 방식 : 규칙, 하이쿠, 가드레일 전용 모델 비교 (12/11)
- `NoDataReason` 목록 : Tool 담당이 필요한 이유 추가 (식단 `FOOD_NOT_SELECTED`, `MEAL_ANALYZING` 12/9 추가, 챌린지 `NO_CHALLENGE`, `NO_CHALLENGE_IN_PERIOD` 12/10 지희 요청, 위험도 `PREDICTION_MISSING` 12/12 성은, 설문 답 `SERVER_ONLY` 12/16 성은)
- 정할 것 10 : 한 질문에 Tool 둘이 걸릴 때 (성은님 의견)
- Tool 하나가 한 번에 돌려줄 facts 크기 상한 (2KB 정도 생각 중)

## 9. 설문 답 Tool은 이렇게 (성은님)

> 12/16 추가. 실제 코드는 `ai_worker/chatbot/tools/survey_answers.py`. 12/15 멘토링 "Tool을 최대한 많이 만들어 붙여 보기, '내 키가 몇이더라?'가 범위 밖으로 감"

- 무엇 : "내가 설문에 뭐라고 답했지?", "나 담배 피운다고 했었나?"에 최근 설문 답을 답한 날짜와 같이 돌려줌. 읽기만 함
- 인자 : `topics: list[Literal["BODY", "FAMILY", "ALCOHOL", "SMOKING", "CONDITION"]]`. 물은 묶음만 ("담배랑 술"이면 둘). 비우면 설문 전체. 순서는 마이 화면 묶음 순서로 맞춤
- 조회 : 내 설문 행을 최신순으로 최대 50행 (3-3과 같은 `HealthProfileRepository.list_page`). 사용자는 `ToolContext`에서만
- 글 : 문항 이름과 답은 마이 "내 건강 정보"(`frontend/src/survey/profileSummary.ts`)와 같은 글 (`display_text.py` `survey_answer_text`). 저장 코드(1, 2, 8, 9, 888)는 안 넘김. 건너뛴 값은 화면처럼 "마셔 본 적 없음", "해당 없음", 빈칸은 "응답 없음"
- 날짜 : 문항마다 그 값을 실제로 물은 설문 날짜(KST). 주간 설문은 키, 가족력을 안 묻고 직전 값을 복사해서(`validation.py` resolve_answers), 최신 설문 날짜만 붙이면 그날 묻지 않은 답을 그날 답한 것처럼 말하게 됨. 50행 안에서 물은 설문을 못 찾으면 날짜를 지어내지 않고 "이전 설문"

**결과가 나뉘는 경우**

| 경우 | status, reason | facts | 답 |
| --- | --- | --- | --- |
| 설문 없음 | `no_data`, `NO_SURVEY` | 없음 | `fallback_text` : "아직 설문 기록이 없어요. 설문을 하면 답한 내용을 같이 볼 수 있어요." |
| `topics`가 비었거나 `CONDITION`이 들어 있음 | `no_data`, `SERVER_ONLY` | `lines` : 서버 글 + 다음 행동 | `fallback_text` : `lines` 그대로 (LLM 안 부름) |
| 그 밖 (진단 없이 묶음 1~4개) | `ok` | `date_info.today`, `surveys[]`, `not_counted` | LLM 답. 검사에 걸리면 `fallback_text` |

- `surveys[]` 한 칸 : `{"source": "12월 10일 주간 설문", "answers": [{"name": "몸무게", "value": "78.2kg"}]}`. 날짜를 다른 답에 잘못 붙이지 않게 물은 설문마다 묶음 (날짜 숫자는 숫자 대조에서 빠짐)
- `not_counted` : 다음 행동 한 줄("바뀐 내용은 마이의 '건강 설문 수정'에서 고칠 수 있어요.")
- 서버 글 : 설문 하나면 "12월 15일 가입 설문에서 이렇게 답하셨어요." 뒤에 묶음마다 한 줄("흡연: 일반담배 피운 양 '피운 적 없음', ..."), 여러 설문이면 설문마다 한 줄. 진단만 물으면 "12월 15일 가입 설문에서 고혈압 진단 '아니요', 당뇨 진단 '아니요'로 답하셨어요." 보기 글은 따옴표, 숫자 답과 "응답 없음"은 그대로
- 설문 전체를 서버 글로 하는 이유 (12/16 운영 확인) : 공통 답 규칙("핵심만 2~3문장, 다 읊지 마", 300자) 때문에 LLM이 21문항 중 뒤쪽(전자담배)을 빼고 답함
- 진단 여부, 임신 여부를 LLM에 안 넘기는 이유 : 공통 금지어(7절)에 "진단"이 있어 LLM이 옮겨 쓰면 늘 막힘. 위험도 Tool도 진단, 임신 이유는 LLM 없이 서버 문장. 대신 서버 글로 답한 턴(설문 전체, 진단이 들어간 질문)은 가드레일 로그에 "근거 없음"(`G-CB-IN-6`)으로 집계되고, 다음 행동 링크는 `EMPTY_LINKS`(마이에서 보기)로 붙음
- **넣지 않는 것** : 저장 코드, 국건영 변수 이름, 설문 행 id, `user_id`, 관리 지수, 건강 나이(위험도 Tool 몫)
- `forbidden_phrases` : 없음 (공통 금지어로 충분)

## 10. 영양소 건강 정보 Tool은 이렇게 (지연)

> 12/17 추가. 실제 코드는 `ai_worker/chatbot/tools/nutrient_guide.py`. 12/17 현지 논의 4번 "챗봇 건강 정보 기능, 데모 전에 작게 : 나트륨, 당류, 탄수화물 세 주제, 공식 자료만, 안전 규칙 그대로"

- 무엇 : "나트륨 많이 먹으면 왜 안 좋아?", "설탕 줄이려면 어떻게 해?"처럼 기록이 아닌 일반 질문에 공식 건강 정보를 돌려줌. 내 기록은 안 읽음
- 인자 : `nutrient: Literal["sodium_mg", "sugar_g", "carbs_g"]` (식단 Tool과 같은 키)
- 근거 : 새 문장을 만들지 않음. 오늘의 한 가지와 같은 `ai_worker/resources/health_guides.json`에서 `signals`에 그 영양소 키가 있는 가이드만 (나트륨 2개, 당류 1개, 탄수화물 1개, 모두 질병관리청 국가건강정보포털). 가이드를 늘리면 이 Tool도 같이 늘어남
- facts : `nutrient`(한국어 이름), `daily_reference`와 `unit`(식약처 1일 영양성분 기준치, 식단 화면과 같은 값), `basis`, `guides[]` = `{summary, action, source}`. url, id, signals는 안 넘김
- 결과는 늘 `ok`. 검사에 걸리면 `fallback_text` : "나트륨 하루 기준치는 2,000mg예요 (식약처 1일 영양성분 기준치). (첫 가이드 action) 출처 : (첫 가이드 이름)". 화면에는 공통 틀이 "출처"부터 새 줄로 내림
- 음식별 값, 순위는 `food_facts`(현지), 내가 먹은 양은 `meal_record`(현지)로 감. description에 적어 둠
- 의도 분류 : `chatbot_intent.txt` HEALTH_RECORD에 "왜 조심해야 하는지, 어떻게 줄이는지 묻는 건강 정보 질문" 한 줄과 예시 3개, 규칙 폴백 `HEALTH_WORDS`에 "소금", "설탕", "염분"
- `forbidden_phrases` : 식단 Tool과 같은 `MEAL_FORBIDDEN_PHRASES` (음식 판정 말 막기)와 "오늘의 한 가지". 가이드 action을 홈 추천 이름으로 부르면 내 맞춤 추천처럼 들려서 (12/17 실제 하이쿠 답에서 나옴). 가이드에 없는 병 이름 "뇌졸중", "심장병", "심혈관", "비만"도 막음 (하이쿠가 "왜 안 좋아?"를 아는 내용으로 채우지 않게, #485 현지 리뷰. "당뇨"는 출처 이름에 있어서 못 넣음)
- description : 이유가 guides에 없으면 공식 자료가 권하는 내용만, 탄수화물은 어떻게 먹으면 좋은지(식이섬유)만 (#485 현지 리뷰)

## 11. 혈압, 혈당 기준 Tool은 이렇게 (지연)

> 12/17 추가. 실제 코드는 `ai_worker/chatbot/tools/health_criteria.py`. 12/17 현영 운영 버그 : "고혈압 기준이 뭐야?"가 약 상담 답으로 나감 (규칙 분류는 정상, 하이쿠가 MEDICAL로 보냄). 분류만 고치면 답할 Tool이 없어서 같이 만듦

- 무엇 : "고혈압 기준이 뭐야?", "공복혈당 정상 범위가 얼마야?"처럼 기록이 아닌 기준 질문에 공식 기준표를 돌려줌. 내 기록은 안 읽음
- 인자 : `measure: Literal["blood_pressure", "fasting_glucose", "hba1c"]`
- 근거 : 새 기준을 만들지 않음. 검진 화면 구간 `app/services/prediction/checkup_bands.py`와 같은 값 (질병관리청 국가건강정보포털, 고혈압 진료지침 분류, 12/1 성은 원문 확인). 테스트가 경계값을 `checkup_bands` 함수와 대조하고, 범위 글 속 숫자도 모두 실제 경계값인지 봐서 한쪽만 바뀌거나 글에 오타가 나면 깨짐. 공복혈당 낮은 편은 "(검진 기준, 기록 알림은 70 미만)"을 붙임 (#500 현영 리뷰)
- facts : `measure`(한국어 이름), `unit`, `bands[]` = `{band, range}`(구간 이름은 검진 화면 문구와 같게), `note`("한 번 잰 값으로 정하지 않고 여러 번 잰 값과 의료진 확인이 필요해요"), `visit_advice`, `not_counted`(출처 줄. LLM에 안 넘기고 서버만 붙임). 출처는 항목마다 다름(api.md 5-1과 같게): 혈압은 포털과 고혈압 진료지침 분류, 공복혈당과 당화혈색소는 포털 당뇨병, 당화혈색소 낮은 편은 서울아산병원 정상 범위
- 결과는 늘 `ok`. 검사에 걸리면 `fallback_text` : "혈압 기준(mmHg)은 (구간 범위, ...)예요. (note). (visit_advice). 출처 : (항목별 출처)". 출처는 위와 같이 새 줄
- 내 값이 어느 구간인지는 `record_review`(현영), `risk_explain`(성은)으로 감. description에 적어 둠
- 의도 분류 : `chatbot_intent.txt` HEALTH_RECORD에 "기준, 정상 범위 질문은 병 이름이 있어도 약 질문이 아님" 한 줄과 예시 4개, 규칙 폴백 `HEALTH_WORDS`에 "당화혈색소"
- 병원에 가야 하는지 묻는 질문 (12/22) : "혈압 높으면 병원 가야 해?"가 약 상담 문장과 기준 답으로 갈려서, 분류 예시 3개와 툴 콜링 한 줄을 더해 이 Tool로 보냄. `visit_advice` = 결과 화면 검진 안내와 같은 문구(전단계부터 확인 권유, 혈압 "매우 높음"은 가능한 빨리 진료). 출처 줄은 `not_counted`로 서버가 붙임
- `forbidden_phrases` : 없음 (공통 금지어 진단, 치료 등으로 충분)

## 12. 전국 건강통계 Tool은 이렇게 (지연)

> 12/18 추가. 실제 코드는 `ai_worker/chatbot/tools/national_stats.py`. 데이콘 RAG 실습("한국 성인 흡연율은?")을 보고 챗봇에 넣기로 함. 12/11 운영엔 벡터 DB를 안 쓰기로 했고 임베딩 #470이 Draft라서, RAG 대신 PDF 표를 JSON으로 옮겨 도구로 꺼냄 (숫자 정확, 비용 없음, 내 설문 답과 나란히 말할 수 있음)

- 무엇 : "한국 성인 흡연율은?", "우울감 경험률 몇 %야?", "서울 비만율은?"처럼 기록이 아닌 전국, 시도 건강통계 질문에 값을 돌려줌. 내 기록은 안 읽음
- 근거 : `ai_worker/resources/national_health_stats.json` 하나. 질병관리청 "2024 지역건강통계 한눈에 보기(요약)" (지역사회건강조사, 공공누리 제1유형 출처표시). 전국은 8쪽 258개 시군구 중앙값, 시도는 15~23쪽 시도 평균값, 2015~2024년, 단위 %. 지표 16개 (흡연 2, 음주 2, 신체활동 3, 비만, 체중조절, 아침식사, 영양표시, 스트레스, 우울감, 주관적 건강, 혈압수치 인지, 혈당수치 인지)
- 빼 둔 지표 : 고혈압, 당뇨 진단 경험률과 치료율은 공통 금지어(진단, 치료)에 걸려서, 칫솔질, 안전벨트, 음주운전, 뇌졸중, 심근경색 조기증상 인지율은 서비스 범위 밖이라 안 넣음
- 인자 : `indicator: Literal[16개 영문 이름, "unknown"]`, `year: int | None`(비우면 2024), `region: Literal[17개 시도] | None`(비우면 전국)
- facts : `name`(PDF 지표 이름), `region`, `year`, `value`, `unit`, `basis`("258개 시군구 중앙값" 또는 "서울 지역 평균값"), `change_text`(전년과 비교 문장, 차이를 서버가 계산해서 LLM이 뺄셈 숫자를 만들지 않게), `note`(빈 해 이유, 지표 뜻). 출처 줄은 `not_counted`로 서버가 답 끝에 붙임 : "출처 : 질병관리청 2024 지역사회건강조사, 258개 시군구 중앙값 (2024 지역건강통계 한눈에 보기 8쪽)"
- 자료에 없을 때 : `unknown` 지표나 범위 밖 해, PDF에 "-"인 해(2018 신체활동, 2019 비만 등)는 `no_data`, `NOT_IN_CATALOG`. `fallback_text`가 "그 통계는 제가 가진 자료에 없어요 ... (지표 16개 이름)" 또는 "(지표)는 2015~2024년 자료 중에 그 해 값이 없어요"로 답함
- 내 기록과 비교 : 이 Tool은 설문을 안 읽음. "내 흡연은 전국이랑 비교하면?"은 툴 콜링이 `survey_answers`(SMOKING)와 같이 고름 (description, `chatbot_tools.txt` 한 줄). 답 쓰기 프롬프트에 "나란히 말하되 좋다, 나쁘다 판단 안 함" 한 줄
- 의도 분류 : `chatbot_intent.txt` HEALTH_RECORD에 "한국, 전국, 시도의 건강통계와 내 흡연, 음주 비교 질문" 한 줄과 예시 5개, OUT_OF_SCOPE에 건강 밖 통계 예시 2개(인구, 집값). 규칙 폴백 `HEALTH_WORDS`에 "흡연율", "음주율", "비만", "우울", "스트레스", "건강통계"
- 데이터 대조 : PDF 글을 뽑아 PDF 안의 다른 표 셋과 자동으로 맞춰 봄 (전국 25개 지표 x 10년 : 8, 9쪽 요약 표 = 11~14쪽 격차 표 중앙값 줄 = 10쪽 2023, 2024 표. 시도 : 해마다 17개 시도 최댓값 - 최솟값 = 15~23쪽 격차 줄, 234칸). 테스트도 2024 격차 줄 7개와 대조함
- `forbidden_phrases` : 없음

## 13. 약 정보는 Tool이 아니라 정해 둔 답 (지연)

> 12/24 추가. 실제 코드는 `ai_worker/chatbot/drug_info.py`. 5, 6주차 멘토링 "식약처 약 정보를 붙인다면 임베딩 없이도 됨"

- 무엇 : "타이레놀 효능 알려 줘"처럼 일반의약품 이름이 있으면 식약처 문장을 그대로 보여 줌. LLM에는 질문도 약 글도 안 보내고, 다음 턴 `history_answer`에도 한 줄 안내만 넣음. `hold_reason`은 `medical` 그대로
- 근거 : `ai_worker/resources/drug_info.json` 하나 (27개, 12/24 받음). 식약처 의약품개요정보(e약은요), 이용허락범위 제한 없음. `python -m scripts.fetch_drug_info`로 다시 받음. 챗봇은 이 API를 부르지 않아 운영에 키가 필요 없음
- 답 : 효능, 확인할 점(경고와 주의사항), 상호작용, 상담 안내, 출처와 받은 날짜. 부작용은 길어서 "부작용"을 물었을 때만. 줄이거나 고치지 않음
- 상담 안내로 두는 것 : 목록에 없는 약, 처방약, 끊기, 줄이기, 바꾸기, 몇 알, 용량, 같이 먹기, 다른 약, 술, 임신, 어린이, 앓는 병이 섞인 질문, 약 이름 두 개
- 이름 : 같은 이름에 성분이 다른 제품이 여럿이면("이지엔6", "판콜", "마데카솔") 제품이 하나로 정해지는 이름만 넣음. 이름에 다른 글자가 붙어도("후시딘히드로크림") 상담 안내
- 추천 : 약이나 영양제를 골라 달라는 질문은 규칙(`intent.wants_recommendation`)으로 잡아 골라 드릴 수 없다고 답함
- 순서 : 109, 119가 먼저. 음식 질문("약과 먹어도 돼?")은 식단 그대로
- 안 하는 것 : 오타 찾기, 임베딩, 병용금기 판정
