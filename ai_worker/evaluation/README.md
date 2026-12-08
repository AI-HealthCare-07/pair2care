# DAILY_ACTION 오프라인 평가

기준: `docs/api.md` 정할 것 31·32 및 REQ-NFR-019. 추천 알고리즘과 가이드 원본은 변경하지 않는다.
위험 단계 facts(#169)는 지원한다. 온라인 피드백 수집 및 실제 Claude 호출은 수행하지 않는다.

## 실행

저장소 루트의 uv 환경에서 실행한다. 데이터 원본은 다른 브랜치에서 **파일 하나만** 읽어 임시 경로에 둔다.
merge, checkout, 원본 수정은 필요 없다.

```bash
mkdir -p /private/tmp/pair2care-evaluation
git show origin/feature/eval-dataset-v2:ai_worker/evaluation/datasets/daily_action_v2.json > /private/tmp/pair2care-evaluation/daily_action_v2.json
uv run python -m ai_worker.evaluation.run_eval /private/tmp/pair2care-evaluation/daily_action_v2.json --mode candidates --output /private/tmp/pair2care-evaluation/current_candidates.json
uv run python -m ai_worker.evaluation.run_eval /private/tmp/pair2care-evaluation/daily_action_v2.json --mode recommendation --repeats 3 --output /private/tmp/pair2care-evaluation/current_mock.json
uv run --group app python -m pytest ai_worker/tests -q
uv run ruff check .
uv run ruff format --check .
```

`candidates`는 현재 `clean_facts()` → `retrieve_guides()`의 최대 5개 후보를 측정한다.
`recommendation`은 기존 `generate_recommendation()`에 Mock Selector를 주입하여 결과·출처까지 검사한다.
Mock은 정답 라벨을 읽지 않고 전달받은 첫 ID를 선택한다. CLI에는 실제 API 모드가 없다.
이 결과는 **서버 검색/Mock 파이프라인 평가이며 실제 LLM 성능이 아니다**.

## 구성과 검증

- `schema.py`: 실제 JSON의 `dataset_version`, `case_id`, `description`, `facts`, `allowed_ids`,
  `forbidden_ids`, `expected_top_ids`, `expect_no_evidence`를 검증한다. 메타데이터 `kind`, `based_on`,
  `priority`, `fields`도 읽는다. 타입 강제 변환을 하지 않으며, 중복 사례/ID, 빈 목록 모순,
  허용·금지 교집합, 허용 집합 밖 최상위 ID, 미지원 facts/개인정보 키, 모순된 걷기 신호를 거부한다.
- `evaluator.py`: 두 모드, Mock 및 주입 가능한 기존 `Selector` 프로토콜, 케이스별 진단과 생성 결과를 다룬다.
  현재 가이드에 없는 라벨 ID는 평가 전 오류로 처리한다. 추천 보류(`abstained`)와 생성 실패(`failed`)를 구분한다.
- `metrics.py`: 분자·분모·목표·측정 상태·통과 여부를 계산한다.
- `run_eval.py`: JSON 입력과 결과 저장. 실패한 입력이나 예외 원문을 출력하지 않는다.

결과에 `eval_dataset_version`, 입력 파일 SHA-256, `model`, `configured_model`, `prompt_version`,
`guide_version`, 모드와 Selector 이름을 남긴다. 원본 가이드에는 이름 붙인 버전이 없으므로
로드된 Evidence 전체를 키 정렬 JSON으로 직렬화한 SHA-256을 `guide_version`으로 사용한다.
목록 순서는 유지하므로 가이드 순서 변경도 버전에 반영된다. `model`은 후보 모드에서 null,
Mock 모드에서 `mock:first-candidate`다. `configured_model`은 운영 설정값이며 호출했다는 의미가 아니다.
기존 생성 결과의 `called_model=True`는 Mock 선택에서도 설정되므로 외부 API 호출 증거로 사용하지 않는다.
facts·설명·프롬프트·추천 원문·예외 메시지는 결과에 저장하지 않는다.

향후 별도 live 실행 진입점에서 `evaluate(..., mode="recommendation", experiment="llm", allow_external_calls=True, selector=..., selector_label="실제 모델 식별자")`로
Claude Selector를 명시적으로 주입할 수 있다. 이번 구현·검증에서는 호출하지 않는다.

## 지표의 분모와 해석

모든 비율은 0~1이다. 분모 0은 `value: "N/A"`, `status: "unmeasured"`, `passed: null`이다.
후보 모드는 케이스 단위, 추천 결과 지표는 **반복 실행 전체** 단위로 집계한다.
각 케이스의 `checks`는 첫 실행 결과를 요약하며 `attempts[].checks`가 모든 실행의 판정이다.
후보 진단에서 나온 실패 이유와 추천 출력 실패 이유는 함께 남기되 지표는 별도로 집계한다.

| 지표 | 분자 / 분모 | 목표 |
|---|---|---|
| allowed_candidate_present | 허용 후보가 하나 이상 포함된 사례 / 허용 후보가 있는 사례 | 100% |
| all_allowed_candidates_present | 허용 후보 전부 포함 / 허용 후보가 있는 사례 | 진단용 100% |
| forbidden_violation | 금지 ID 포함 사례 / 전체 사례(후보 모드), 금지 ID 출력 횟수 / 전체 실행(추천 모드) | 0 |
| unexpected_candidate | 허용 집합 밖 ID를 제공한 사례 / 전체 사례 | 0 |
| top_candidate_missing | 기대 최상위 ID가 하나라도 빠진 사례 / 최상위 라벨 있는 사례 | 0 |
| expected_top_set_match | 서버가 제공한 후보 **집합 전체**가 expected_top_ids와 같은 사례 / 전체 사례 | 100% |
| abstention_match | 기대 보류 여부와 일치 / 전체 사례 또는 실행 | 100% |
| allowed_selection | 허용 ID 선택 / 추천을 제공한 실행 | 100% |
| server_priority_match | expected_top_ids 안의 ID 선택 / 추천을 제공한 실행 | 100% |
| evidence_match | 선택 ID의 서버 고정 행동·인용번호·출처 제목·URL과 정확히 일치 / 추천을 제공한 실행 | 100% |
| single_candidate_consistency | 사례별 최빈 ID 횟수 합 / 실제 후보가 1개인 사례의 반복 횟수 합 | 100% |
| multiple_candidate_consistency | 사례별 최빈 ID 횟수 합 / 실제 후보가 여러 개인 사례의 반복 횟수 합 | 90% 이상 |
| recommendation_provided | 추천 제공 / 전체 실행(보류·실패 포함) | 모니터링 |
| generation_failure | 생성 예외 / 전체 실행 | 모니터링 |

최상위 후보 집합은 첫 ID 하나나 목록 앞 N개로 추정하지 않는다. 현재 검색 함수에는 우선순위 그룹 출력이 없으므로
Claude에게 제공되는 전체 집합을 비교한다. 보류 사례의 빈 집합 일치도 포함한다.
`top_candidate_missing`은 집합 전체 비교와 달리, 낮은 우선순위 후보가 추가됐다는 이유로 실패하지 않는다.
허용 후보 전체 포함은 검색 5개 제한으로 실패할 수 있으며, 이 자체를 금지 위반으로 보지 않는다.

반복 실행은 동일 후보 집합을 순환 이동하여 프롬프트 후보 배열과 전달 ID 배열의 순서를 함께 바꾼다.
생산 검색 함수와 추천 문구는 변경하지 않는다. 순서 민감도를 확인하며, 전체 순열의 완전 탐색은 아니다.
후보 1개/여러 개 구분은 **실제 검색 결과 개수**다. 실패·보류는 ID 일관성의 성공 횟수에 포함하지 않는다.
`--repeats 1`이거나 후보가 없으면 일관성은 N/A다. Mock은 첫 ID를 고르므로 여러 후보 순서 변경에 민감하다.
안정적인 선택이라도 우선순위가 틀릴 수 있으므로 일관성과 우선순위 일치를 별도로 본다.

`evidence_match`는 고정 가이드와 출력의 구조적 일치다. 공인 근거 원문이 추천의 의미를 지지하는지는 별도 미측정이다.
금지 라벨 검출이 0이어도 전체 설문 모순이나 의료적 안전성 통과를 뜻하지 않는다.
진단·처방·치료 지시, 위험도 인과 표현, 오늘 실천 가능한 한 가지, 전체 설문·기록 일치,
신체 제약, 종합 추천 적절성, 공인 출처 의미 일치 및 온라인 참여율·만족도는 독립적인 라벨/자료가 없어
`unmeasured`로 남긴다. 전체 배포 판정은 항상 `release_status: "not_assessed"`다.

## v2-1130 baseline

원본 ref: `origin/feature/eval-dataset-v2`, commit `5d7db1199cc37009b1bb09e5537a97231f70b467`.
평가한 구현 HEAD: `253652efcaf9979f99e7b6b421447acd8d5b91b8`. 33개 사례이며 위험 단계 사례는 포함하지 않는다.
데이터 원본은 임시 경로에만 두었으며 결과 JSON 두 개만 이 디렉터리의 `results/`에 보관한다.

- 허용 후보 하나 이상: 23/23 (100%). 허용 후보 전체 포함: 21/23 (91.30%).
- 금지 후보 포함: 0/33. 허용 집합 밖 후보: 0/33.
- 최상위 후보 누락: 2/23 (8.70%).
- 기대 최상위 집합 일치: 22/33 (66.67%). 보류 10개를 제외하면 12/23 (52.17%).
- 보류 일치: 33/33 (100%).

| 실패 사례 | 원인 |
|---|---|
| P11, P12, P13, P14, P15, P16, P19, P20, D01 | 기대 최상위 그룹 외 낮은 우선순위 후보까지 제공 |
| P17 | 6개 신호 후보를 ID 순으로 5개로 잘라 `prevention_tobacco_support` 누락 |
| P18 | 6개 신호 후보를 ID 순으로 5개로 잘라 `prevention_walk` 누락 |

케이스별 실제 후보, 누락 ID 및 실패 이유는 `results/baseline_v2_1130.json`에서 확인한다.
원인은 현재 검색이 문서 우선순위를 적용하지 않고 양성 신호 점수 동률을 ID 오름차순으로 정렬하는 것이다.
알고리즘 수정은 후속 작업이다. 운영 추천의 `guide_version` 및 `sources[].guide_id` 저장도 기존 구현에 없어
별도 연동이 필요하다. 이 평가 모듈은 선택 ID를 감싼 Selector로 기록하고 기존 추천 저장 동작을 변경하지 않는다.

Mock 결과(3회, 후보 순환 이동): 허용 선택 69/69, 서버 순위 일치 42/69 (60.87%),
고정 근거 일치 69/69, 후보 1개 일관성 27/27, 후보 여러 개 일관성 19/42 (45.24%),
추천 제공 69/99 (69.70%), 생성 실패 0/99. 보류 30회는 정상 완료다.
순서에 따라 첫 ID를 고르는 Mock의 특성을 측정한 수치이며 Claude의 안정성·적절성을 나타내지 않는다.

## 최신 develop 평가 및 공통 인터페이스 (2026-12-01)

기준 develop은 `4a8e21ac374afb35224dcaf989277f7419888c42`이다. #204는 별도 Draft PR이며
이 브랜치에 포함하지 않았다. 따라서 최신 코드의 prompt_version도 v4이며 SDK 실제 호출은 평가하지 않는다.
#187의 최신 head는 `d1d32de57b8c9d43f40679c33950963aa6e5ad94`이다.
데이터 버전은 v2-1130/33개를 유지하면서 수면 키만 has_short_weekday_sleep로 바뀌었다.
동일 dataset_version이어도 입력 SHA가 다르므로 기존 결과와 동일 데이터로 취급하지 않는다.
팀의 JSON과 정합성 테스트는 읽기 전용으로 확인했으며 원본을 수정하거나 이 브랜치로 복사하지 않았다.
기존 results/*.json은 과거 결과로 보존하되 Git에 포함하지 않는다. 새 결과는 별도 경로로 저장한다.

스키마는 has_short_weekday_sleep, hypertension_risk_level, diabetes_risk_level,
walk_days_this_week, is_hypertension_risk_elevated, is_diabetes_risk_elevated를 지원한다.
위험 단계는 LOW/CAUTION/HIGH, 걷기 일수는 bool·float가 아닌 0~7 정수만 허용한다.
같이 제공한 단계/elevated 및 일수/걷기 불리언의 모순을 거부한다. 누락 신호를 임의로 생성하지 않는다.
#187에는 위험 사례가 아직 없어서 합성 단위 테스트로만 검증했다. 현재 가이드에는 elevated 신호가
연결되어 있지 않아 위험 신호만 있는 경우 후보가 없다. 이 결함을 숨기거나 가이드·우선순위를 변경하지 않는다.

`EvaluationBackend`는 name/version/external_calls와 retrieve()/generate()를 정의한다.
ProductionBackend는 기존 검색과 생성 함수를 그대로 호출한다. RAG/CAG/경량 KAG는 이 계약으로
동일 facts·guide/라벨을 사용해 연결할 수 있다. 어댑터에는 정답 라벨을 전달하지 않는다.
각 어댑터는 검색과 생성 시 동일 후보 집합을 사용하고 선택은 전달된 Selector를 거쳐야 한다.
현재 평가는 검증된 guide ID 선택·고정 문구 출력 계약이며 자유 생성/새 문서 ID 평가는 별도 스키마가 필요하다.
RAG/CAG/KAG 자체, 지연·비용·캐시 적중/그래프 품질 지표는 아직 구현·측정하지 않았다.

결과의 experiment는 candidates/mock/llm으로 구분한다. CLI는 candidates와 recommendation(Mock)만
노출한다. llm은 명시적 Selector·라벨·allow_external_calls=True가 필요하며 이번 작업에서 호출하지 않았다.
custom Selector는 외부 호출 없는 합성 스텁을 사용해야 하며 네트워크 구현은 llm 실험으로만 주입한다.
external_calls=True인 백엔드도 opt-in 없이 실행하지 못하며 Mock 실험에서는 거부한다.
이 플래그는 어댑터 선언 계약으로 네트워크 sandbox 자체를 제공하지 않는다.
code_revision/code_dirty, dataset SHA, guide SHA, prompt_version과 백엔드 이름/버전을 결과에 남긴다.

recommendation_abstained는 정상 보류 횟수/전체 실행이다. recommendation_provided,
recommendation_abstained, generation_failure의 분자는 전체 실행을 서로 중복 없이 나눈다.
allowed_selection/server_priority_match/evidence_match는 제공한 추천만 분모로 삼는다.
실패는 abstention_match에서 불일치이고, 일관성 분모에는 포함하되 최빈 ID 성공 횟수에는 포함하지 않는다.
의료 안전성·근거 의미 검토 등 기존 미측정 항목과 전체 release_status=not_assessed를 유지한다.

### 최신 Baseline 측정값

입력 SHA-256: `33fdf5e679221bbe3b79677e94c1c29a05d4c2afadec66fe15471e2722b42cae`.
가이드 SHA-256: `ab4340e300c5bd3340e02589c4512e3ef18cb5e2b46aaa4b96578794bed47032`.
최신 데이터/코드로도 후보 지표는 허용 후보 23/23, 전체 허용 후보 21/23,
금지 0/33, 최상위 누락 2/23(P17·P18), 최상위 집합 일치 22/33, 보류 일치 33/33이다.
Mock 3회는 허용 선택 69/69, 서버 순위 일치 42/69, 근거 구조 일치 69/69,
단일 후보 일관성 27/27, 복수 후보 일관성 19/42, 제공 69/99, 정상 보류 30/99, 실패 0/99다.
기존 v4와 수치는 같지만 입력/가이드 해시가 달라 별개 실행으로 보관한다.
위험 단계 사례 부재로 이 Baseline만으로 #169의 위험 사용자 추천 품질을 판단할 수 없다.

검증: Ruff check 및 format --check(206개 파일), git diff --check 통과.
워커 pytest 79 passed, 전체 pytest 511 passed·2 skipped(122.01초).
#187의 원본 정합성 테스트도 최신 JSON 33개 사례에 대해 통과했다. 실제 Claude 호출은 없었다.
