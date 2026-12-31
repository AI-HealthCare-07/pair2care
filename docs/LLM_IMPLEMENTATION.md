# Pair2Care LLM 추천 구현

API 명세 11장의 오늘의 한 가지(`DAILY_ACTION`)와 다음 끼니에 바꿀 한 가지(`MEAL_ALTERNATIVE`)를 지원한다. 로그인한 사용자는 생성 요청 후 저장된 결과를 조회할 수 있다. 새 작업은 202, 기존 작업이나 저장본은 200을 반환한다.

## 처리 흐름

- FastAPI는 같은 사용자의 요청을 DB에서 직렬화하고 Redis Stream에 `TaskMessage`를 등록한다. 큐 등록에 실패하면 503을 반환하고 재생성 횟수를 차감하지 않는다.
- 작업 UUID와 Redis의 만료 가능한 잠금으로 중복 호출을 막는다. Claude 응답을 기다리는 동안 DB 트랜잭션을 열어두지 않으며, 결과 저장 시 현재 작업 UUID와 상태를 행 잠금으로 다시 확인한다. 워커는 결과와 사용량을 저장한 뒤 Pub/Sub에 알린다. DB에 결과를 남기기 전에 워커가 종료되면 재배달 과정에서 Claude를 다시 호출할 수 있다.
- RAG는 질병관리청 등 한국어 공인 자료의 행동 후보 11개를 유형과 저장된 입력으로 규칙 매칭한다(벡터 검색은 아님). Claude는 후보 ID를 선택하며 API에 표시할 행동과 인용은 서버가 확정한다. 근거가 없으면 Claude 호출 없이 근거 부족 안내를 저장한다.
- 외부 호출에는 허용된 숫자형 식단 값과 고정된 근거 후보만 사용한다. 메뉴 이름, 진단 여부, 설문 코드, 생활 기록 원값 및 내부 검색 신호는 서버 내부 검색에만 사용한다. DAILY_ACTION의 meal_facts는 항상 빈 객체다. 전달되는 후보 자체가 건강 관련 맥락을 간접적으로 나타낼 수 있으므로 후보 이외의 개인 건강 데이터는 전달하지 않는다. 프롬프트와 응답 원문은 사용량 로그에 저장하지 않는다.

## DAILY_ACTION 입력 (v4)

- HealthProfileRepository에서 본인의 최신 설문을 읽는다. 기존 진단 여부 및 현재 흡연(일반담배 BS3_1 또는 궐련형 전자담배 BS12_47이 1, 2, 또는 액상형 전자담배 BS12_2가 1. 액상은 예측 점수엔 안 들어감)을 유지한다. 음주 경험 BD1=2이고 최근 1년 음주 빈도 BD1_11=3~6(월 1회 정도 이상)이면 음주 상황 대처 계획 후보를 연결한다. 음주량, 의존 여부를 추정하지 않으며 일일 음주 기록과는 별개다.
- HealthLogRepository에서 WALK_DAYS, STRENGTH_DAYS, SLEEP 각각 KST 기준 target_on이 속한 주를 우선 조회하고 누락 시 지난주만 조회한다. 날짜 범위는 반개구간으로 제한하고 미래 측정 기록은 제외한다.
- WALK_DAYS=0은 걷기 시작 후보, 1~7일은 기존 습관 유지 후보에 연결한다. 걷기 일수만으로 활동량 부족을 판정하지 않는다.
- STRENGTH_DAYS=0~1은 주 2일 이상 근력 활동을 권고하는 공인 자료에 따라 무리하지 않는 운동 계획 후보로 연결한다. SLEEP은 주중·주말 값이 유효하고 주중 수면 시간이 7시간 미만인 경우 규칙적인 기상 습관 후보를 연결한다. 수면 시간만으로 장애나 부족 여부를 판정하지 않는다.
- 출처: [질병관리청 운동](https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=5293), [금연길라잡이 금연상담전화](https://www.nosmokeguide.go.kr/helpness/counsel), [질병관리청 위험음주](https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=5355), [국가정신건강정보포털 수면 습관](https://www.mentalhealth.go.kr/portal/bbs/bbsDetail.do?bbsId=BBSINIT_2&nttId=244). 모든 후보는 원문을 참고한 독자적인 요약·행동 문구다.
- 후보가 없으면 기존 근거 부족 안내와 빈 출처로 COMPLETED 처리하며 Claude 사용량을 기록하지 않는다. 같은 날짜에 이미 COMPLETED 추천이 있으면 재사용한다. 개선 검증 시 새 가상 사용자로 요청한다.
- 일일 운동량·음주 기록, 혈압·혈당 등 나머지 기록의 추천 연결은 적용 근거·조건을 확정한 뒤 추가한다.

## 로컬 설정과 검증

워커에서 `ANTHROPIC_API_KEY`와 `CLAUDE_MODEL`을 설정한다. 키는 로컬 `.env`나 배포 환경의 시크릿으로 관리한다. Docker 밖에서 워커를 실행할 때는 `uv run --env-file .env --group ai --group app python -m ai_worker.main`을 사용한다. 선택 설정인 `CLAUDE_INPUT_USD_PER_MILLION` 및 `CLAUDE_OUTPUT_USD_PER_MILLION`이 없거나 캐시 토큰이 사용된 경우 추정 비용은 NULL로 저장하고 토큰 수는 별도 필드에 기록한다.

테스트 전용 MySQL과 Redis를 사용한다.

```bash
uv sync --group app --frozen
uv run --group app aerich upgrade
uv run --group app python -m pytest app ai_worker/tests -q
uv run ruff check .
uv run ruff format --check .
```

## 연동 범위

- 건강 설문 및 건강 기록 ORM은 연동되었다. 식단 테이블을 조회할 수 없으면 식단 API가 503을 반환한다. 테스트는 실제 Food·Meal ORM 모델로 소유권, 음식 선택 여부와 영양 스냅샷을 검증한다.
- 워커는 `ai:results`를 발행한다. 공통 SSE가 연결되기 전에는 GET으로 상태를 조회할 수 있다.
- 파일 기반 가이드는 고혈압, 당뇨 식이요법, 걷기, 근력 운동, 수면, 음주 대처 및 금연 상담 일부를 지원한다. 라이브 모델의 접근 권한과 프롬프트 캐시 적중 여부는 운영 계정에서 확인해야 한다.

## SDK 호환성 핫픽스 (2026-11-30, v5)

두 추천 유형의 공통 AnthropicSelector에 적용한다. 후보 검색·우선순위 및 #142 식단 신호 변경은 포함하지 않는다.

| 설정 | 변경 전 v4 | 변경 후 v5 |
| --- | --- | --- |
| temperature | 0 전달 | 전달하지 않음 (모델 기본값) |
| max_tokens | 128 | 1024 (thinking과 최종 text의 출력 예산) |
| output_config.effort | 미전달 | 미전달 |
| 모델 | CLAUDE_MODEL, 기본 claude-haiku-5-5 | 동일 |
| 시스템/사용자 프롬프트 본문 | 기존 본문 | 동일 |

uv.lock과 로컬 설치 SDK 모두 anthropic 2.10.0이다. 실제 AsyncMessages.create
시그니처에는 temperature가 없고 max_tokens, system, messages, model, output_config가 있다.
따라서 기존 temperature 전달은 네트워크 요청 전 TypeError를 일으킨다.
OutputConfigParam에는 effort 필드가 있지만 이것만으로 모델별 지원을 보장하지 않는다.
운영·개발의 실제 CLAUDE_MODEL 및 양쪽 모델의 effort 지원을 확인하지 못했으므로 적용하지 않는다.
의존성과 lock 파일은 변경하지 않는다.

thinking/redacted_thinking 블록은 무시하고 text 블록만 결합해 기존 selected_id JSON 파싱,
허용 ID 검증을 수행한다. stop_reason=max_tokens는 유효한 JSON이 있어도 실패로 처리하고,
text가 없거나 공백뿐인 경우도 별도 ClaudeCallError로 처리한다.
기존 워커 재시도 및 실패 사용량 기록 경로를 유지하며 원문을 로그에 추가하지 않는다.
성공 응답의 입력·출력·캐시 토큰 집계도 유지한다.
기존 실패 사용량 로그는 성공 플래그만 기록하고 응답 토큰 수를 보존하지 않는 한계가 있다.

api.md 11장 정책에 따라 생성 설정이 바뀌면 prompt_version도 올린다.
이번 변경은 llm_verified_actions_v4 → llm_verified_actions_v5로 구분한다.
평가 시 SDK 버전, 실제 모델, 위 요청 설정, prompt_version, 평가 세트 버전을 함께 기록하고
v4와 v5 결과를 같은 설정의 결과로 합치지 않는다. 1024는 초기 완화값이며 복수 후보 사례의
실제 API 재검증 후 실패율·토큰 사용량을 확인해야 한다. 모델 기본 생성 설정으로 바뀌므로
선택 결과와 비용이 달라질 수 있다.

### 외부 호출 없는 검사

ai 그룹이 설치된 환경에서 다음 명령을 실행하면 실제 SDK 시그니처와 호출 인자도 검사한다.
기본 CI처럼 ai 그룹이 없으면 해당 검사만 skip한다. 다른 단위 검사는 SDK 스텁을 사용한다.

```bash
uv run --group ai --group app python -m pytest ai_worker/tests -q
uv run ruff check .
uv run ruff format --check .
```

### 명시적 유료 smoke test

live_claude_smoke.py는 일반 pytest 파일 탐색 대상이 아니다. API 키와 RUN_LIVE_LLM_TESTS=1이
모두 있어야 하며 CI/GitHub Actions에서는 실행하지 않는다. 키 값은 출력하지 않는다.
두 종류 각각 단일·복수 후보의 합성 facts로 총 4번 호출하며 DB 저장은 하지 않는다.
운영·개발 모델 각각 CLAUDE_MODEL을 지정해 별도로 검증한다.

```bash
RUN_LIVE_LLM_TESTS=1 uv run --group ai --group app python -m pytest ai_worker/tests/live_claude_smoke.py -q
```

이번 작업 환경에는 ANTHROPIC_API_KEY가 없어 실제 API 검증은 수행하지 않았다.
보고된 평가 v2의 복수 후보 11개 전체 재실행은 평가 브랜치에서 별도로 수행해야 한다.

검증 결과: Ruff 전체 check 통과, format --check 200개 파일 통과.
ai_worker/tests는 35 passed (11 subtests passed), 별도 live 파일은 4 skipped.
기존 추천 API 통합 회귀 테스트는 로컬 .env의 DB/Redis 설정만 로드하여 7 passed.
사용량 기록, 실패 재시도, 개인정보 제거 회귀를 포함하며 외부 Claude 호출은 없었다.

### develop 반영 및 버전 충돌 확인 (2026-12-01)

핫픽스는 origin/develop 4a8e21ac374afb35224dcaf989277f7419888c42 위로 rebase했다.
#142 관련 origin/feature/meal-alternative-sodium-alignment는 식단에
`llm_meal_verified_actions_v5`, 일일 행동에 `llm_verified_actions_v3`를 사용한다.
이번 `llm_verified_actions_v5`와 전체 문자열 충돌은 없다. 두 브랜치를 나중에 통합할 때는
식단 전용 버전을 유지하면서 SDK 생성 설정 변경도 구분하도록 식단 버전을 새로 올려야 한다.
실제 API smoke는 일반 pytest 수집 대상이 아니며 명시적 활성화와 API 키가 모두 필요하다.

2026-12-01 재검증: Docker MySQL·Redis healthy. 기존 설치 의존성을 변경하지 않도록
`UV_PROJECT_ENVIRONMENT`와 `uv run --no-sync`를 사용했고 DB·Redis 설정만 별도로 로드했다.
Ruff check 및 format --check(200개 파일), git diff --check 통과.
워커 35 passed (11 subtests passed), 추천 API 19 passed,
전체 467 passed, 2 skipped (11 subtests passed, 126.21초).
명시적 live 파일은 RUN_LIVE_LLM_TESTS=0으로 4 skipped. 실제 Claude API 호출은 수행하지 않았다.

## 서버 추천 우선순위 (v6, #169 후속)

DAILY_ACTION의 서버 선택 순위는 흡연 → 걷기 0일 → 진단 또는 HIGH → CAUTION →
음주 → 근력 → 주중 수면 → 걷기 유지 순이다. 모든 검색 후보를 구한 뒤 같은 최상위
순위만 남기고 최대 5개로 제한한다. 기존 `retrieve_guides`는 전체 허용 후보를 평가하는
인터페이스로 남기며 실제 LLM 입력은 `select_recommendation_candidates`를 사용한다.
#187의 허용 후보 라벨과 최상위 후보 라벨을 각각 이 두 인터페이스로 평가해야 한다.

기존 고혈압·당뇨 가이드 4개에 #169 위험 신호를 연결한다. HIGH/CAUTION 단계와
elevated 불리언이 일치할 때만 위험 기반 일일 후보를 열며, MEAL_ALTERNATIVE의
검색과 영양소 필터에는 해당 신호를 적용하지 않는다. 이번 주 걷기 기록이 양성이면
새로 걷기를 시작하라는 후보를 제외하고, 0일인데 걷기 유지 신호가 있으면 제외한다.
미기록은 0일로 간주하지 않는다. 위험 수준·내부 facts는 프롬프트에 전달하지 않는다.

기본 예방 가이드 신규 문장은 근거 및 미기록 정책 합의 후 별도 작업으로 남긴다.
현재 근거가 없는 경우 기존 보류 동작을 유지한다. 프롬프트 후보 구성 변경을
`llm_verified_actions_v6`로 구분한다. #204 이후를 기준으로 하며 실제 API 성능은 미측정이다.

## MEAL_ALTERNATIVE 나트륨 및 국물 음식 기준

- 분류 모델 라벨 58종(docs/erd.md)을 foods.model_label로 판별한다. 식약처 표시명과 다른 냉면·닭개장·순두부찌개도 포함한다. 국물 음식은 20종(수제비, 라면, 미역국, 북어국, 콩국수 포함), 비국물 음식은 38종(밥, 김치, 반찬, 구이, 전 등)이다. 목록은 `ai_worker/tasks/meal_recommendation_facts.py`에 있고 모델 음식 수(`MODEL_CLASS_COUNT`)도 여기서 센다. 새 음식은 모델을 바꾸고 foods.model_label을 채운 뒤부터 쓰인다. 등록되지 않은 라벨은 어느 쪽으로도 추정하지 않는다.
- S-23 리뷰에서 합의한 표시 퍼센트(소수 첫째 자리, half-up) 33.3% 이상은 나트륨 665mg 이상과 같다. 최신 API 10-9의 나트륨 경계와 일치한다. 이는 서비스 기준이며 의학적 진단 기준이 아니다. nutrients는 이미 섭취량이 적용된 스냅샷이므로 portion을 다시 곱하지 않는다. 같이 먹은 밥과 반찬을 더한 값이므로 `extra_foods`를 빼고 고른 음식 하나의 값만 쓴다. 미기록은 근거 없음으로 취급한다.
- 나트륨 기준을 충족한 국물 음식에는 국물 남기기, 비국물 음식에는 간을 연하게 하는 행동 후보를 연결한다. 미등록 라벨과 음료는 두 나트륨 후보에서 제외한다. 새 후보 근거: [질병관리청 고혈압 환자의 식이요법](https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=6855).
- 식단 추천 프롬프트 버전은 llm_meal_verified_actions_v6이다. 기존 DAILY_ACTION 및 당류·탄수화물 후보는 변경하지 않는다. #197의 실제 Food·Meal ORM 테스트에 국물·비국물 사례를 통합했다. 최신 CI 결과는 PR에서 확인한다.


#204의 SDK 호환성 핫픽스(temperature 제거, max_tokens=1024)는 유지한다. #207 일일 추천 우선순위 및 위험 신호 연결과 DAILY_ACTION v6 버전도 유지한다.
