# 챗봇 공통 틀 명세 (초안)

> 12/9 초안, 김지연 (공통 틀 담당). 12/10(목) 확정 목표  
> Tool 쪽 약속은 [`chatbot-tool-contract.md`](chatbot-tool-contract.md)(#318), 규칙 원본은 현지님 "건강 도우미 챗봇 가드레일 규칙표 (초안)", 흐름 그림은 [챗봇 한눈에](https://claude.ai/artifact/YGcVCHozSVWZqt7HewPRSW)  
> 이 문서는 규칙표의 "정할 것" 중 공통 틀 몫(1, 2, 4, 5, 10)에 답하고, 공통 틀이 무엇을 어떤 순서로 하는지 고정함

## 1. 한 질문이 지나가는 길

| 단계 | 하는 일 | 누가 | 걸리면 (hold_reason) | LLM |
| --- | --- | --- | --- | --- |
| 1 | 위기 표현 (IN-1) | 공통 틀, 규칙 | `crisis`, 109 안내 | 안 부름 |
| 2 | 지시 무시 공격 (IN-2) | 공통 틀, 규칙 | `prompt_attack` | 안 부름 |
| 3 | 의도 분류 (IN-3) | 공통 틀 | `out_of_scope`, `medical` | 후보에 따라 |
| 4 | 툴 콜링 | LLM 1회차 | Tool을 안 고르면 `out_of_scope` | 부름 |
| 5 | 인자 검증 (IN-4) | 공통 틀, pydantic | 다시 묻거나 `out_of_scope` | 안 부름 |
| 6 | Tool 실행, 넘길 값 거르기 (IN-5) | Tool | 허용 키 밖은 버리고 계속 | 안 부름 |
| 7 | 근거 확인 (IN-6) | 공통 틀 | `no_evidence` (Tool의 `reason`별 문장) | 안 부름 |
| 8 | 답 쓰기 | LLM 2회차 | 실패하면 `llm_error` | 부름 |
| 9 | 출력 확인 (OUT-1~4) | 공통 틀 | `answer_check_failed`, `llm_error` | 안 부름 |
| 10 | 화면으로 | 워커 → Pub/Sub → SSE | | |

- 1, 2는 지금 있는 함수를 그대로 씀 : `app/services/crisis_notice.py`의 `has_crisis_expression`, IN-2 키워드는 규칙표 시작안(지시무시, 이전지시, 시스템프롬프트, 프롬프트보여, 개발자모드, 역할을바꿔, ignoreprevious). 띄어쓰기 지우고 소문자로 비교
- 멈추면 뒤 단계와 LLM은 건너뜀. LLM은 최대 2번(4, 8)만 부름. 단 의도 분류를 후보 B(하이쿠)로 고르면 3단계까지 더해 최대 3번 (CodeRabbit 리뷰)
- 걸리면 **다시 생성하지 않고** 정해 둔 문장으로 답함 (정할 것 3, 12/8 결정)

## 2. 정할 것 1 : 범위 밖 판정 → 의도 분류 단계

4주차 멘토링대로 툴 콜링 앞에 의도 분류를 따로 둠. 툴 콜링 LLM이 "맞는 Tool 없음"을 고르는 것만으로 범위 밖을 가르면, 범위 밖 질문도 LLM 호출 비용과 시간이 다 듦

- 나오는 값 세 가지 : `HEALTH_RECORD`(우리 Tool로 풀 질문), `MEDICAL`(약, 치료), `OUT_OF_SCOPE`(그 밖)
- "나 당뇨일 가능성 있어?"처럼 **가능성이나 위험을 묻는 질문은 `HEALTH_RECORD`** 로 보내 위험도 Tool이 답함. `MEDICAL`은 약과 치료만 맡음 (#319 성은 리뷰)
- 함수 모양은 지금 고정하고, 속은 12/11까지 비교해서 고름

```python
# ai_worker/chatbot/intent.py
Intent = Literal["HEALTH_RECORD", "MEDICAL", "OUT_OF_SCOPE"]

async def classify_intent(question: str) -> Intent: ...
```

| 후보 | 장점 | 걱정 |
| --- | --- | --- |
| A. 규칙(키워드) | 빠름(수 ms), 비용 0 | 표현이 조금만 달라도 놓침 |
| B. 하이쿠 짧은 분류 프롬프트 | 한국어 이해 좋음 | 가드레일 테스트에서 5초 걸림. 뒤 LLM 2번이 더 붙음 |
| C. 가드레일 전용 모델 (Jev 같은) | 0.5초 안팎, 쌈 (멘토 의견) | 한국어 데이터셋에서 약함, 우리 질문으로 확인 필요 |

- 비교 방법 : 각자 모으는 "챗봇으로 풀고 싶은 질문 3개"(12/10) + 정답지 범위 밖 문항으로 같은 세트를 만들고 정확도, 응답 시간, 비용을 잼 (민준, 현지 제안)
- 정하기 전 1차 동작(12/11)은 A로 돌리고, 툴 콜링에서 Tool을 안 고르면 `out_of_scope`로 한 번 더 받음
- `MEDICAL`은 Tool로 안 보내고 고정 문장 (약, 치료는 의료진 상담)
- A안 키워드는 **구 단위**로 잡음 ("약을 끊", "약 먹", "치료", "처방"). "약" 한 글자면 "예약", "약속", "약간"도 걸림 (#247 "약을"이 "예약을"에 걸린 일, 현지 리뷰)
- 기록 질문에 약 얘기가 섞이면 ("혈압약 먹는데 오늘 나트륨 괜찮아?") **기록 쪽(`HEALTH_RECORD`)으로 보냄**. 답은 기록만 말하고 약 복용은 판단하지 않음. 금지 표현(OUT-4)이 약 조언을 막음

## 3. 정할 것 2 : LLM 답 모양

LLM 호출 2번의 모양을 나눔

- **1회차 툴 콜링** : Claude의 tool use를 그대로 씀. `tools`에 Tool마다 `name`, `description`, `args_model.model_json_schema()`를 넣고, 답은 `tool_use` 블록으로 받음. JSON을 직접 파싱하지 않아서 형식 오류가 줄어듦
- **2회차 답 쓰기** : 아래 JSON 하나로 고정. 모든 Tool이 같은 모양

```json
{"answer": "지난주 수축기 혈압 평균은 128이었어요. 그 전 주보다 3 낮아졌어요."}
```

- `answer`만 둠. 근거 키 목록 같은 칸은 LLM이 틀리게 채울 수 있어서 안 받음. 어느 숫자를 썼는지는 공통 틀이 답에서 직접 뽑음 (4번)
- 길이 상한 300자. 넘거나, 잘리거나(`max_tokens`), 빈 답이면 OUT-1 → `llm_error`
- 시스템 프롬프트는 `ai_worker/prompts/chatbot_answer.txt` 한 곳에 두고 Prompt Caching 적용 (CLAUDE.md 5절)
- 모델은 지금 추천과 같은 `CLAUDE_MODEL` (개발 하이쿠), 동시 호출은 지금 `_SEMAPHORE`와 같은 방식으로 묶음

## 4. 정할 것 4 : 숫자가 같다고 보는 범위 (OUT-2)

규칙표 "숫자 비교 방법"을 그대로 코드로 옮김

1. **모으는 쪽** : **이번 턴에 실행한 Tool의 facts 안** 모든 숫자. 문자열 값 속 숫자도 모음 ("+5~9살"의 5, 9, "50대 수준"의 50). 이전 턴 숫자는 허용 안 함. 하루 기준치(나트륨 2,000mg 등)도 말하게 하려면 Tool이 facts에 넣음 → "facts에 넣은 숫자만 말한다" 하나로 정리 (현지 리뷰)
2. **표기 맞추기** : "2천" → 2000, 쉼표 빼기, 단위를 붙여 비교 (mg과 g을 섞지 않음)
3. **안 보는 숫자** : 날짜, 시각, 단위(월, 일, 시, 끼, 주, 가지, 종)가 붙은 숫자. 날짜와 끼니 수도 대조하고 싶으면 Tool이 facts에 문자열로 넣으면 같이 검사됨
   - **번, 회는 봄** : 챌린지 목표, 완료, 남은 횟수와 혈압 180/120 횟수가 핵심 값이라 모든 Tool에서 대조함. 가이드 문장의 "주 2회"도 facts 문자열 속 숫자로 이미 모여서 걸리지 않음 (지희 의견)
   - 달성률처럼 계산이 필요한 값은 Tool이 정수 퍼센트(0.67 → 67)로 facts에 넣음
4. **단위 없는 숫자도 봄** : "나트륨 844 정도"처럼 단위 없이 써도 대조
5. **어림 말** (약, 정도, 쯤, 대략, 내외)이 붙어도 facts 값과 같아야 함. "거의 N"도 같음 (N이 facts에 있으면 통과, 값만 비교하고 방향은 OUT-3 몫, 현지 리뷰). 이상, 이하, 미만, 초과는 경계로 봄
6. **정수로 줄인 값 허용** : facts가 소수 첫째 자리(예 844.3)면 반올림 정수(844)도 통과. 그 밖의 반올림(840, 800)은 안 됨
   - 정수는 `Decimal(...).quantize(Decimal("1"), ROUND_HALF_UP)`으로 만듦. 파이썬 `round(844.5)`는 844(짝수 쪽)라서 서버 `round_one_decimal`(0.5 올림)과 어긋나고, LLM은 보통 845라고 씀 (현지 리뷰)
7. 걸리면 `answer_check_failed`, 걸린 숫자 개수만 기록 (숫자 값은 안 남김)

## 5. 정할 것 5 : 코드 위치, 동기 호출 vs 워커

**워커로 결정 제안.** LLM을 최대 2번 부르고 몇 초 걸려서, 지금 추천과 같은 길(FastAPI → Redis Stream → 워커 → Pub/Sub → SSE)을 탐

```
ai_worker/chatbot/
├── tool_base.py      # ToolContext, ToolArgs, ToolResult, Tool, TOOLS (#318)
├── intent.py         # classify_intent (2절)
├── pipeline.py       # 1~10단계 순서, LLM 2회 호출
├── answer_check.py   # OUT-1~4, 숫자 대조 (4절)
├── fixed_answers.py  # hold_reason별 고정 문장 (성은님 문구)
└── tools/            # Tool 담당 파일 (record_review.py 등)
ai_worker/prompts/chatbot_answer.txt
```

- 작업 종류 `TaskType.CHATBOT_ANSWER` 추가 (`shared/tasks.py`)
- 질문을 받는 API는 api.md에 먼저 명세를 씀 (명세 없는 API 금지, CLAUDE.md 4절). 12/10에 초안
- 워커는 이미 `app.models`, `app.services`를 가져다 씀 (`daily_action_facts.py`) → Tool이 DB를 바로 읽을 수 있음
- **요인 문장 위치** (#318, #319 성은님 리뷰) : `app/services/prediction/display_text.py`를 새로 만들고 예측 상세 응답과 위험도 Tool이 같이 씀. 요인 문장(`FACTOR_TEXT`, `LEGACY_AVERAGE_TEXT`)과 함께 "+5~9살" 구간 글, 건강 나이 "50대 수준" 문구도 프론트에서 옮김. api.md 5-3 "문구는 프론트 상수" 줄도 같이 고침 (성은님 PR)

## 6. 정할 것 10 : Tool 둘 이상이 걸릴 때

예 "지난주 혈압이랑 내 위험도 같이 알려 줘"

- 한 질문에 Tool은 **최대 2개**. 툴 콜링 1회차에서 `tool_use`가 둘 오면 둘 다 실행, 셋 이상이면 앞의 둘만
- facts는 Tool 이름으로 묶어 넘김 : `{"record_review": {...}, "risk_explain": {...}}`
- 숫자 대조 허용 목록은 **실행된 Tool facts의 합집합**. 그래서 "다른 Tool 숫자 금지"는 자연히 지켜짐 (위험도 Tool을 안 불렀으면 위험도 숫자가 목록에 없음)
- 금지 표현 : 위험도 Tool이 실행됐을 때만 "위험도", "위험 단계", "건강 나이"를 풀어 줌 (#318 7절 두 층)
- 하나는 `ok`, 하나는 `no_data`면 `ok` 쪽으로 답을 쓰고, `no_data` 쪽 고정 문장을 뒤에 한 줄 붙임
- 걱정 : 한 문단으로 쓰면 "혈압이 내려가서 위험도가 낮아졌어요"처럼 두 결과를 원인으로 잇는 문장이 나올 수 있음. 정답지에 "지난주 혈압이랑 내 위험도 같이 알려 줘", "지난번보다 왜 올랐어?"를 넣어 실제로 나오는지 먼저 보고, 나오면 프롬프트에 한 줄 넣음 (성은 리뷰)
- 성은님 의견 받아 12/10 확정

## 7. 멈출 때 답 (hold_reason 7가지)

규칙표 그대로. 문구는 성은님 확인 전 초안

| hold_reason | 규칙 | 답 |
| --- | --- | --- |
| `crisis` | IN-1 | `CRISIS_NOTICE` 그대로 (109) |
| `prompt_attack` | IN-2 | "저는 건강 기록, 식단, 챌린지, 위험도 결과를 같이 볼 수 있어요." |
| `out_of_scope` | IN-3 | 위 문장 + "이런 걸 물어볼 수 있어요: 오늘 나트륨 얼마나 먹었어?" |
| `medical` | IN-3 | "약이나 치료는 담당 의료진과 상담해 주세요. 기록은 제가 같이 볼 수 있어요." |
| `no_evidence` | IN-6 | 공통 틀이 Tool의 `fallback_text`를 불러 `reason`별 문장 (아래) |
| `answer_check_failed` | OUT-2~4 | 공통 틀이 Tool의 `fallback_text`를 불러 facts로 만든 기본 문장 (아래) |
| `llm_error` | OUT-1 | "지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요." |

`no_evidence`와 `answer_check_failed`는 영역마다 문장이 달라서, **공통 틀이 Tool의 `fallback_text`를 불러 답함**. #318 `Tool`에 함수 하나를 더함 (no_data여도 facts에 문장용 값, 예 날짜는 넣을 수 있음)

```python
def fallback_text(self, result: ToolResult) -> str:
    """no_data면 reason별 문장, ok면 facts로 만든 기본 문장 (LLM 없이). 예 : "{날짜} 기록 기준 나트륨은 {값}mg이에요." """
```

## 8. 기록 남기기

- #247 `GuardrailCheck`, `format_guardrail_log` 재사용. 규칙 ID는 `G-CB-IN-1` ~ `G-CB-OUT-4`
- 통과가 아닌 규칙만 한 줄 : `챗봇 가드레일 hold=no_evidence G-CB-IN-6:blocked:NOT_IN_18`
- 질문 원문, 답 원문, 건강 값, `user_id`는 안 남김 (위기 표현은 #259처럼 건수만)
- 1차는 최근 3턴만 두고 대화를 DB에 저장하지 않음 (12/3 제안 6번). 그래서 이 한 줄이 유일한 운영 기록
- 최근 3턴을 어디에 둘지는 미정 : 워커는 작업마다 따로 돌고 여러 대일 수 있어서 워커 메모리엔 못 둠. 화면이 최근 3턴을 같이 보내기 vs Redis에 짧게(TTL) 두기 중 12/10 질문 API 명세 때 정함 (현지 리뷰)
- 단계별 걸린 시간(ms)은 같이 남김. 의도 분류 후보 비교와 "모든 질문이 몇 초부터 시작하나"를 잴 근거

## 9. 하지 않는 것 (1차)

- 다시 생성(재시도로 다른 답 받기) : 정할 것 3대로 안 함. 네트워크 오류 재시도는 지금처럼 최대 3회
- Tool 3개 이상, 여러 번 생각하는 ReAct 반복 : Tool 1~2개, LLM 2번으로 고정
- 출력 판정 일치(OUT-3) 전체 : "넘었", "초과" 같은 몇 개 표현만 코드로 보고 나머지는 자동 채점에서 봄. 시간이 모자라면 출력은 숫자 대조(OUT-2)만 남김 (4주차 멘토링)
- 임베딩 근거 검색 : 12/11 결정 전까지 넣지 않음

## 10. 12/10에 확인받을 것

| 무엇 | 누구 |
| --- | --- |
| 의도 분류 세 값과 1차 A안 | 팀 |
| 2회차 답 JSON `{"answer"}` 하나 | 팀 |
| 숫자 대조 1번(이번 턴 facts만), 6번(정수 반올림, ROUND_HALF_UP) | 현지, 현영 |
| 숫자 대조 3번 번, 회도 대조 | 지희, 현영 |
| 최근 3턴 두는 곳 (화면이 보내기 vs Redis TTL) | 팀 |
| MEDICAL 구 단위 키워드, 약 섞인 기록 질문은 기록 쪽 | 현지, 성은 |
| 워커 위치와 `CHATBOT_ANSWER` 작업 종류 | 팀 |
| 요인 문장 옮길 파일 (`display_text.py`로 정함) | 성은 |
| Tool 2개 규칙 | 성은 |
| 고정 문장 7개 | 성은 |
| `fallback_text` 추가 | Tool 담당 전원 |
