# ERD·테이블 명세서 (v1 확정)

> 상태: **v1 확정** — 11/17 작성, 11/19 컬럼 초안, 11/20 4종(요구사항·와이어프레임·ERD·API) 교차 확인 후 확정. 이후 변경은 PR로 하고 관련 문서도 같이 고침  
> 기준: [requirements.md](requirements.md)의 `REQ-*`. 컬럼 변경은 PR로 하고 api.md도 같이 고침  
> 담당: 김지연 · 이지희
> 컬럼은 [erd.dbml](erd.dbml)에 채움 → [dbdiagram.io](https://dbdiagram.io)에 붙여넣으면 그림으로 보임

![ERD 전체 (11/18 기준)](images/erd.png)

> 그림은 11/18 기준이라 지금 컬럼과 다를 수 있음. 최신 컬럼은 [erd.dbml](erd.dbml)이 기준

## 1. 공통 규칙
- 테이블명은 snake_case 복수형 (`users`, `health_logs`)
- PK는 `id` (BigInt), FK는 `<대상>_id` (예: `user_id`)
- 모든 테이블에 `created_at`, 수정되는 테이블에만 `updated_at`도 둠 (기록용 테이블은 `created_at`만, 11/17 확정)
- 이름: 불리언은 `is_`로 시작, 날짜+시간은 `_at`, 날짜만은 `_on` (예: `checked_on`), enum 값은 대문자 (11/17 확정)
- 시간은 한국 시간(KST)으로 저장 (11/17 확정)
- 삭제: 회원 탈퇴 시 개인정보(이메일·닉네임 등)는 지우고 나머지는 표시만 하는 방향 (11/17, 세부는 구현 때 정함)
- 고정된 선택지는 CharEnum (예: `status`, `log_type`), 값 목록은 이 문서에 적음
- 형태가 자주 바뀌는 결과(예측 요인, 음식 후보 상위 5개, 영양소, 근거 출처)는 JSON 컬럼
- 개인 건강정보는 로그에 남기지 않음. 짝꿍에게 보이는 건 `challenge_checks`의 완료 여부뿐임 (`REQ-PAIR-003`)
- 템플릿 `users`에서 `phone_number`는 뺌 (11/17 결정, 비밀번호 찾기는 이메일 인증번호 `REQ-USER-004`, 11/19 링크에서 변경)

## 2. 테이블 목록

### 회원·건강 프로필 — 김지연
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `users` | 회원 (템플릿 있음, `phone_number` 제거, 실명 대신 닉네임) | email, hashed_password, nickname, gender(가입 때 필수, 계정 삭제 때만 비움), birthday, quiet_start·quiet_end(방해 금지 시간, null이면 안 씀), region(날씨·미세먼지용 시·도 17개 중 하나, null이면 안 씀 — api.md 11-7 초안), is_active, admin_role(백오피스 역할 `SUPER_ADMIN`/`ADMIN`/`VIEWER`, 일반 회원은 null, 12/17 `is_admin` 대신. `is_admin`은 안 쓰지만 다음 배포까지 남김), role_version(역할이 바뀔 때마다 1씩 오름, 기본 0, 12/22), last_login | USER-001~004, NOTI-001 |
| `user_consents` | 약관·개인정보·민감정보(필수)·모델 개선 활용(선택)·이용 기록(선택) 동의 기록. 동의·철회할 때마다 행을 쌓고, 현재 상태는 종류별 최신 행 | user_id, agreement(TERMS/PRIVACY/SENSITIVE_HEALTH 필수, MODEL_IMPROVEMENT, USAGE_ANALYTICS 선택), version, is_agreed, created_at | USER-005 |
| `account_deletion_requests` | 계정 삭제 요청 (12/22, api.md 2-9, 14-5, 14-6). 한 사람에 한 행, 처리한 뒤에도 기록으로 남음 | user_id(FK, 유니크), erased_at, processed_by_id(FK), processing_started_at, photos_erased_at, mail_started_at, notify_email(완료 메일을 보내면 비움), notified_at, created_at | ADMIN-003 |
| `admin_role_events` | 관리자 역할 변경 이력 (12/22, api.md 14-11, 14-12). 바뀔 때마다 한 행, 고치거나 지우지 않음. 이름과 이메일은 옮겨 적지 않음 | actor_id(FK, 바꾼 총괄), target_id(FK, 대상), old_role, new_role(null은 일반 회원), reason_code(ASSIGN/DUTY_CHANGE/REVOKE/DELETION_REQUEST), resulting_version(바꾼 뒤 `users.role_version`, target_id와 묶어 유니크), changed_at(생성 시각이라 created_at 대신) | ADMIN-007 |
| `admin_access_logs` | 운영진 접속기록 (12/23, api.md 14-13). 관리자 API를 부를 때마다 한 행, 고치거나 지우지 않음. 계정이 지워져도 남게 `users`와 외래키로 묶지 않음. 이름, 이메일, 검색어는 적지 않음 | user_id(요청한 사람, 403이 된 회원 포함), target_id(대상 회원, 없으면 null), action(정해진 이름 16개), ip(최대 45자), status_code(null은 결과 모름), created_at | ADMIN-008 |
| `health_profiles` | 생활습관 설문 응답. 재설문마다 새 행으로 쌓음 | user_id, kind(ONBOARDING/WEEKLY/EDIT), 신체·가족력·음주·흡연·진단 여부 20문항 (코드는 `survey-mapping.md`), is_pregnant(여성만, 예면 예측 안 함), created_at. 재설문에서 안 묻는 항목은 직전 값 복사(허리둘레는 빈칸), 상위 답이 바뀌면 하위 문항만 다시 물음 | PROF-001, PRED-004 |
| `checkup_records` | 검진 수치. 집에서 잰 기록과 따로 둠 | user_id, systolic_bp, diastolic_bp, fasting_glucose, waist_cm, triglyceride, hdl_cholesterol, hba1c(선택), checked_on, source(MANUAL/OCR) | PROF-002, PROF-003 |

### 예측 — 김지연
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `risk_predictions` | 위험도 계산 결과. 추이 그래프의 원천 | user_id, health_profile_id, checkup_record_id(null 가능), disease(HYPERTENSION/DIABETES), method(MODEL/CHECKUP_CRITERIA), score(0~100 정수, 기준표 행은 null), level(LOW/CAUTION/HIGH), factors(JSON 상위 3개), model_version(`diabetes_risk:v1`, 기준표 행은 null), input_snapshot(JSON, 예측 시점 입력값) | PRED-001~004, DASH-003 |

### 챌린지·짝꿍 — 이지희
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `challenge_templates` | 기본 제공 챌린지 목록 (걷기·물·운동·스트레칭·절주·체중·금연, 11/19 체중·금연 추가) | title, category, default_times_per_week | CHAL-001 |
| `challenges` | 만든 챌린지. 1:1 짝꿍 챌린지면 `pair_id` 있음, 1:N은 비움 | created_by(현재 호스트), challenge_template_id, pair_id(null 가능), title, times_per_week, starts_on, ends_on, ended_at(일찍 끝낸 시각), status | CHAL-001, PAIR-002 |
| `challenge_participants` | 챌린지 참여자 (개인 1명, 1:1 짝꿍 2명, 1:N 2~4명) | challenge_id, user_id, status(INVITED/JOINED/LEFT), times_per_week(개인 목표, null이면 챌린지 값), joined_at(수락 시각), hidden_at(내 목록에서 숨긴 시각, null 가능, 12/15 초안) | PAIR-002 |
| `challenge_checks` | 날짜별 완료 체크. 연속 달성·달성률 계산 | challenge_id, user_id, checked_on (challenge_id+user_id+checked_on 유니크), reward_mode(체크할 때의 보상 유형 SOLO/PAIR/GROUP, null 가능, 12/23 확정) | CHAL-002~003, CHAL-005, PAIR-003 |
| `drop_transactions` | 물방울 원장 (받고 쓴 것 전부, 12/23 팀장 확정). 잔액 = 본인 행 `amount` 합 | user_id, source(SIGNUP/CHALLENGE/GARDEN/GAME), amount(받음 0 이상, 씀 음수), idempotency_key(사용자 안에서 유니크, 같은 요청 두 번 막기), challenge_id·reward_date·reward_mode(CHALLENGE만, 나머지 null. challenge_id는 챌린지를 지우면 null), created_at (user_id+idempotency_key 유니크, user_id+challenge_id+reward_date 유니크) | CHAL-005, GAME-001 |
| `pairs` | 짝꿍 관계 | requester_id, partner_id(null 가능), invite_code, pair_key(작은 id:큰 id, unique), status(PENDING/ACCEPTED/ENDED), accepted_at, 이메일 초대용 invitee_user_id·token_hash(SHA-256, unique)·is_email_invite (모두 null 가능, 12/18) | PAIR-001 |
| `cheers` | 짝꿍 응원, 챌린지마다 하루 1번 (12/22) | from_user_id, to_user_id, challenge_id, message, sent_on(보낸 날짜 KST) (challenge_id+from_user_id+sent_on 유니크) | PAIR-004 |
| `gardens` | 내 정원, 사용자당 1행 (12/23) | user_id(유니크), water(물 준 횟수 0~20, 12/24), stage(나무 0~4단계, 서버가 water로 계산), pets(산 펫 번호 목록 JSON, null 가능, 12/24), pet_names(펫 번호 → 지은 이름 JSON, null 가능, 12/24), pet(나무 옆에 둔 펫 번호 0~9, null 가능), has_grown(한 번이라도 다 자랐는지), created_at, updated_at | PAIR-003, GAME-001 |
| `garden_fruits` | 짝꿍 한 쌍의 비밀 열매, 관계당 1행 (12/23) | pair_id(유니크), mode(GIFT/PENALTY, 둘이 같이 씀), requester_gift, requester_penalty, partner_gift, partner_penalty(숨긴 번호 0~2, null 가능), created_at, updated_at | PAIR-003, GAME-001 |
| `game_levels` | 미니게임에서 열린 레벨, 사용자와 게임마다 1행 (12/24) | user_id, game(cats/memory/differences/sudoku), level(열린 가장 높은 레벨 1~5), created_at, updated_at (user_id+game 유니크) | GAME-001 |
| `usage_counts` | 서비스 개선용 이용 기록. 선택 동의를 켠 회원만, 회원과 행동과 날짜마다 1행, 90일 보관 (12/24) | user_id, step(CHALLENGE_TAB_OPENED/CHALLENGE_OPENED/CHALLENGE_HABIT_PICKED/CHALLENGE_CREATED/CHAT_OPENED/CHAT_ASKED/SURVEY_OPENED/SURVEY_COMPLETED), used_on(한국 날짜), use_count (user_id+step+used_on 유니크) | ADMIN-009 |

### 건강 기록 — 이지희
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `health_logs` | 집에서 잰 혈압·혈당, 음주, 운동량(걸음 수), 컨디션, 주간 기록 6종(걷기·근력·앉은 시간·수면·아침식사·스트레스, 그 주 월요일 기준 1행). 한 테이블에 `log_type`으로 구분 | user_id, log_type, value, value2(이완기 혈압 등), intensity(운동 강도, 비어 있어도 됨), unit, measured_at, memo | DASH-001~002, DASH-005 |

### 식단 — 이지희 (여현지 확인)
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `foods` | 식약처 영양 DB에서 가져온 음식. 사진 분류 한식 58종(`model_label` 있음, `food-cls-v4`) + 검색으로만 고르는 음식(`model_label` null, 12/17). 값은 미리 넣어 둠 (API 매번 호출 안 함) | name, serving_size, serving_unit(G/ML), kcal, carbs_g, sugar_g, sodium_mg, protein_g, fat_g(영양값은 null 허용), mfds_code(출처, not null·unique), model_label(모델 클래스명, null 허용·unique) | FOOD-002 |
| `meals` | 식단 사진 기록. 분류는 워커가 비동기로 채움 | user_id, image_url, eaten_at, category, status, retry_count, task_id(UUID, null 가능, 현재 Redis 작업 ID), candidates(JSON), food_id(사용자 선택, null 가능), portion, nutrients(JSON), extra_foods(JSON, null 가능), model_version | FOOD-001~003 |
| `meal_labels` | 백오피스 식단 사진 정답 라벨 (12/17, api.md 14장). 모델이 틀린 사진에 관리자가 정답을 달아 평가, 재학습에 씀. 지금은 팀 테스트 계정 사진만 받음 | meal_id(FK, 유니크, 식단 삭제 시 함께 삭제), name(50자, 분류 음식 밖 음식도), food_id(FK, null 가능, 음식 삭제 시 null), labeled_by_id(FK users, null 가능), created_at, updated_at | ADMIN-001 |
| `food_candidates` | 새 음식 후보 (12/17, api.md 14-3, 14-4). 분류 음식 밖 라벨 이름마다 식약처 식품코드와 1인분 영양값을 한 번. 서비스 화면에는 안 씀, 재학습 때 foods로 옮김 | name(50자, 유니크), mfds_code(필수, 출처), serving_size, serving_unit, kcal, carbs_g, sugar_g, sodium_mg, protein_g, fat_g(없으면 null), updated_by_id(FK users, null 가능), created_at, updated_at | ADMIN-002 |

> 식단 값 (11/18 여현지 의견 반영)  
> - `meals.category`: `MEAL` / `DRINK` / `DESSERT`, 기본값 `'MEAL'`. 학습 데이터는 식사 음식뿐이라 전부 `MEAL`, 음료·디저트 사전 분류 모델은 데이터 생기면 추가  
> - `meals.status`: `PENDING` / `PROCESSING` / `COMPLETED` / `FAILED` — `recommendations.status`와 같은 값으로 통일 (11/18 여현지 동의). 분류 시작 시 `PROCESSING`, 결과 저장 시 `COMPLETED`, 실패 시 `FAILED` + `retry_count` 1 증가  
> - `meals.model_version`: `food-cls-v1` 형식, 재학습하면 `v2`로 올림. v1 = DINOv3 ViT-S/16(`facebook/dinov3-vits16-pretrain-lvd1689m`) 백본 고정 + 선형 헤드, 입력 224px, 한식 18종 5,383장(학습·검증·테스트 8:1:1, seed 42), 테스트 top-1 0.853 · top-5 0.981 (11/19). 학습 데이터: Kaggle "Korean Food Categories"(moimaa)에서 18종을 골라 씀, 라이선스 Unknown·원 출처 설명 없음 → 데모·학습 목적으로만 쓰고 이미지는 저장소·공개 위치에 올리지 않음, 실서비스 전 출처가 분명한 데이터로 교체 검토  
> - v2 = v1과 같은 백본, 입력, 분할(4,306/538/539장)에 선형 헤드만 `ml/meal_train.py`로 다시 학습. 서빙 전처리(`decode_image`, `extract_features`)를 그대로 써서 학습과 서빙이 같음, CPU float32, 백본 revision 고정(`MEAL_BACKBONE_REVISION`), 학습 기록은 MLflow 실험 `pair2care-meal`. 테스트 top-1 0.857 · top-5 0.983 (같은 특징으로 잰 v1 0.853). 12/8 팀 결정으로 v2로 바꾸기로 함, 서버 예전 파일은 `linear_head_v1.pt`로 남김  
> - v3 = v2와 같은 백본, 입력, 학습 설정에 9종(김밥, 돈가스, 떡볶이, 라면, 비빔밥, 제육볶음, 짜장면, 쫄면, 피자)을 더한 27종. 기존 18종의 분할은 v2와 같고, 새 9종은 음식마다 60장(테스트 30장). 새 9종 사진은 AI Hub 음식 이미지와 위키미디어 공용(돈가스, 피자)에서 모음, 사진은 저장소에 올리지 않음. 테스트 809장 top-1 0.852 · top-5 0.986, 기존 18종만 0.853 · 0.981 (12/17 학습, 12/18 서버 반영. 성적과 기록은 `docs/meal-model-evaluation.md`, 모델 설명서 `ml/model_cards/food-cls-v3.md`)  
> - v4 = v3와 같은 백본, 입력, 학습 설정에 31종을 더한 58종 (12/31 학습). 기존 27종의 테스트 809장은 v3와 같음. 새 음식 사진은 AI Hub 음식 이미지와 위키미디어 공용(쌀밥), v3에서 학습 사진이 24장뿐이던 8종은 AI Hub 사진으로 240장까지 늘림. 테스트 1,727장 top-1 0.902 · top-5 0.989, 기존 27종만 0.868 · 0.983 (성적과 기록은 `docs/meal-model-evaluation.md`)  
> - `foods.model_label` 58종 (`food-cls-v4` 체크포인트의 `class_names`와 같음, `scripts/seed_foods.py`의 `EXPECTED_MODEL_LABELS`): 간장게장, 갈비탕, 감자탕, 김밥, 김치찌개, 냉면, 닭개장, 닭볶음탕, 돈가스, 된장찌개, 떡만두국, 떡볶이, 라면, 비빔밥, 삼계탕, 설렁탕, 수제비, 순두부찌개, 육개장, 잔치국수, 제육볶음, 짜장면, 짬뽕, 쫄면, 칼국수, 콩나물국, 피자, 쌀밥, 잡곡밥, 김치볶음밥, 유부초밥, 배추김치, 깍두기, 달걀말이, 달걀프라이, 멸치볶음, 어묵볶음, 콩나물무침, 시금치나물, 두부조림, 장조림, 콩자반, 잡채, 미역국, 북어국, 콩국수, 소불고기, 삼겹살구이, 닭갈비, 족발, 양념치킨, 프라이드치킨, 떡갈비, 고등어구이, 만두, 순대, 김치전, 파전. 처음 18종은 11/19 `label_map.json`과 대조, 9종(12/18)과 31종(12/31)은 검색용 음식 행에 라벨만 붙임  
> - 검색용 음식 (12/17): 분류 모델 클래스가 없어 `model_label`이 null (MySQL UNIQUE는 null 여러 개 허용). `name`과 `model_label`은 달라도 됨 → 나중에 모델이 배우면 그 행에 라벨만 붙임 (예: `콤비네이션피자` 행에 `피자`). `seed_foods.py`의 분류 음식 검증은 라벨이 있는 행에만 적용하고, 라벨이 있던 행을 빈 라벨로 덮는 것은 막음  
> - `meals.candidates`: `[{"food_id": 3, "score": 0.82}, ...]` softmax 확률 내림차순 상위 5개. 음식 사진이 아닌 것 같으면 `[]` (12/23)  
> - `meals.task_id`: 지금 걸려 있는 Redis 작업 ID (`recommendations.task_id`와 같은 방식, `CHAR(36)`, 12/10 여현지 승인). 10-1·10-6이 커밋 전에 채우고, 큐 등록 실패면 null. 워커가 실패로 끝내도 그대로 둠. 워커가 이 값으로 지난 메시지를 거르는 규칙은 후속 작업
> - `meals.portion`: `decimal(2,1)`, 0.5 / 1.0 / 1.5 / 2.0 / 3.0 (2.0·3.0은 12/17 추가), 기본값 1.0  
> - `meals.nutrients`: `foods` 기준값 × `portion` 스냅샷. 키는 `foods` 컬럼명과 같게 (나중에 `foods`가 바뀌어도 과거 기록 유지). 밥과 반찬을 같이 골랐으면 그 값도 더한 합계
> - `meals.extra_foods`: 같이 먹은 밥과 반찬 `[{"food_id": 30, "name": "쌀밥", "nutrients": {...}}, ...]`, 각각 1인분, 없으면 null (12/24 여현지 제안, 김지연, 이지희 동의). 저장할 때 이름과 영양값을 같이 남겨서, 고른 음식 하나의 값 = `nutrients` - 이 값들로 다시 구함 (어느 하나라도 null인 영양소는 구할 수 없어 null)
> - `foods` 영양값 출처 (11/19 여현지): 식약처 식품영양성분DB OpenAPI `FoodNtrCpntDbInfo03`. `kcal`=AMT_NUM1, `protein_g`=AMT_NUM3, `fat_g`=AMT_NUM4, `carbs_g`=AMT_NUM6, `sugar_g`=AMT_NUM7, `sodium_mg`=AMT_NUM13, 1인분 중량=Z10500, 기준량=SERVING_SIZE. `foods`에는 1인분으로 환산한 값을 넣음 (기준량당 값 × 1인분 중량 ÷ 기준량)
> - 18종 ↔ 식약처 행 매칭: 이름이 정확히 같은 음식(D) 행, 여러 개면 식품기원 우선순위(외식 분석 → 외식 → 가정식 → 산업체 → 중고등 → 초등). 점심 외식 사진 기준이라 한 음식에 한 행만 둠. 이름이 다른 4종은 대체 행 사용 — 간장게장→`게장_간장`, 닭개장→`육개장_간편조리세트_닭개장`, 냉면→`냉면_물냉면`(외식 재료량), 순두부찌개→`김치순두부_해물`(외식 재료량, `순두부찌개_해물`은 초등급식 행뿐). 외식 행이 없는 설렁탕은 산업체급식 행(성인 1인분, 간한 값). 결과 18행으로 `model_label`과 1:1, `mfds_code` 중복 없음
> - `foods.serving_size`·`serving_unit`: 1인분 양과 단위(`G`/`ML`). 식약처 기준량 단위를 그대로 따라서 18행 중 10행(갈비탕·감자탕·냉면·삼계탕·설렁탕·순두부찌개·잔치국수·짬뽕·칼국수·콩나물국)은 `ML`. S-22에 "1인분 797mL"처럼 표시. 1인분 근거(11/20): 식약처 통합식품영양성분DB(음식) '식품중량'(API `Z10500`). 영양값 행이 외식(식품기원 2·3·4)이면 그 행의 값, 가정식·급식 행이거나 값이 없으면 같은 음식(이름이 같거나 `이름_`으로 시작) 외식 행들의 중앙값(간편조리세트 제외). 음식별 근거는 시드 생성 때 `serving_source`로 남김. 국물 요리의 단위 근사는 1mL≈1g
>
> | 음식 | 1인분 | kcal | 나트륨(mg) | 근거 (식약처 행 · 식품기원) |
> |---|---|---|---|---|
> | 갈비탕 | 797mL | 390.5 | 518.1 | 갈비탕 · 외식(재료량) |
> | 감자탕 | 650mL | 175.5 | 708.5 | 감자탕 · 외식(재료량) |
> | 김치찌개 | 400g | 244.0 | 1964.0 | 김치찌개 · 외식(분석) |
> | 냉면 | 780mL | 748.8 | 1536.6 | 냉면_물냉면 · 외식(재료량) |
> | 떡만두국 | 700g | 623.0 | 1981.0 | 떡만두국 · 외식(분석) |
> | 삼계탕 | 900mL | 792.0 | 522.0 | 삼계탕 · 외식(재료량) |
> | 순두부찌개 | 270mL | 94.5 | 515.7 | 김치순두부_해물 · 외식(재료량) |
> | 잔치국수 | 800mL | 488.0 | 2176.0 | 잔치국수 · 외식(재료량) |
> | 짬뽕 | 1000mL | 860.0 | 1950.0 | 짬뽕 · 외식(재료량) |
> | 칼국수 | 514.8mL | 499.4 | 947.2 | 칼국수 · 외식(재료량) |
> | 콩나물국 | 250mL | 12.5 | 230.0 | 콩나물국 · 외식(재료량) |
> | 된장찌개 | 380g | 174.8 | 1208.4 | 영양값 가정식, 1인분 = 된장찌개_ 외식(재료량) 7행 중앙값 |
> | 육개장 | 420g | 126.0 | 844.2 | 영양값 가정식, 1인분 = 육개장_ 외식(재료량) 3행 중앙값 |
> | 닭개장 | 420g | 172.2 | 1503.6 | 영양값 육개장_간편조리세트_닭개장(외식 분석, 탄수화물·지방 없음), 1인분 = 육개장_ 외식 3행 중앙값 |
> | 설렁탕 | 550mL | 203.5 | 731.5 | 설렁탕 · 산업체급식 (외식 행 없음, 가정식은 간하기 전 값) |
> | 간장게장 | 250g | 220.0 | 2275.0 | 영양값 게장_간장 외식(분석), 1인분 = 꽃게장_간장 가정식 250g (외식 행은 1인분 정보 없음) |
> | 수제비 | 650g | 377.0 | 923.0 | 수제비 · 가정식 (외식은 김치수제비 1행뿐) |
> | 닭볶음탕 | 300g | 333.0 | 1128.0 | 닭볶음탕 · 가정식 (외식은 간편조리세트뿐) |

### LLM — 김지연 (김민준 확인)
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `recommendations` | LLM 결과 저장. 하루 1번 생성하고 화면은 저장본을 보여줌 (대체 메뉴는 식단마다 1개, 요인 설명은 예측마다 1개) | user_id, rec_type(DAILY_ACTION/MEAL_ALTERNATIVE/WEATHER_TIP/RISK_EXPLANATION/WEEKLY_REPORT), target_on, status, task_id(UUID, null 가능, 현재 Redis 작업 ID), content, sources(JSON), risk_prediction_id(unique, null 가능), meal_id(unique, null 가능), model, prompt_version, guide_version(가이드 파일 버전, 11/27), retry_count, weather(JSON, null 가능 — 생성 때 날씨·미세먼지 판정 스냅샷, api.md 11-7 초안) | LLM-001~005, NFR-002 |
| `llm_usage_logs` | 기능별 토큰 사용량 | user_id(null 가능), recommendation_id(null 가능), meal_id(null 가능), feature(rec_type 5종 + MEAL_VISION·RAG_EMBEDDING·CHATBOT_ANSWER·CHECKUP_OCR), model, input_tokens, output_tokens, cache_creation_tokens, cache_read_tokens, estimated_cost_usd, is_success | NFR-012 |
| `chat_messages` | 챗봇 대화 1턴 = 1행 (12/16 저장 결정, api.md 13-3, 13-4, 13-5). [제안] 30일 지난 행은 하루 1번 지움, `crisis`, `emergency`, `prompt_attack`, `llm_error`, `FAILED` 턴은 저장 안 함 (정할 것 37). 탈퇴(2-8) 때 즉시 삭제. 짝꿍에게 안 보임 | user_id(FK, 탈퇴 시 함께 삭제), task_id(UUID, 유니크, 같은 작업 두 번 저장 막기), question(300자), answer(TEXT), hold_reason(null 가능, `out_of_scope`/`medical`/`no_evidence`/`answer_check_failed`), created_at, (user_id, id) 인덱스 | LLM-006 |
| `recommendation_feedbacks` | 추천에 대한 사용자 반응 (도움 돼요 / 별로예요). 추천당 1행, 다시 누르면 덮어씀. 사용자 만족도이지 팀의 "적절함" 라벨이 아님 (api.md 11-9) | recommendation_id(유니크), user_id, is_helpful, reason(NOT_FIT/ALREADY_DOING/TOO_HARD/WRONG_CONTENT/OTHER, null 가능), created_at, updated_at | NFR-019 |

### 알림 — 김지연
| 테이블 | 설명 | 주요 컬럼 (후보) | 관련 REQ |
|---|---|---|---|
| `notification_settings` | 알림 종류별 켜기와 시각. 요일 없이 매일 (12/18 결정, `days` 컬럼 뺌). 방해 금지 시간은 `users`에 둠 | user_id, noti_type, is_enabled, notify_at ((user_id, noti_type) 유니크) | NOTI-001 |
| `push_subscriptions` | 웹 푸시 구독 정보 (기기마다 1행) | user_id, endpoint(unique), p256dh, auth, user_agent, last_used_at | NOTI-003 |
| `custom_reminders` | 사용자가 직접 만든 리마인더 (영양제·혈압 재기 등). 약 정보는 저장 안 함, `title`은 짝꿍에게 비공개 | user_id, title, days(쉼표 구분 문자열, API는 배열), remind_at, is_enabled | NOTI-009 |
| `notifications` | 보낸 알림 기록 (앱 안 알림 목록·읽음 표시) | user_id, noti_type, title, body, link(바로 이동할 화면), is_read, read_at, is_push_sent, created_at(보낸 시각) | NOTI-002, NOTI-004~007 |

> 총 31개 (김지연 18 · 이지희 13, 11/27 `recommendation_feedbacks` 추가, 12/16 `chat_messages` 추가, 12/17 `meal_labels`, `food_candidates` 추가, 12/22 `account_deletion_requests` 추가, 12/23 빠져 있던 표와 `gardens`, `garden_fruits`까지 다시 셈, 12/24 `game_levels`, `usage_counts` 추가, 김지연은 공통 규칙·합치기 추가). 비동기 작업 상태는 별도 테이블 없이 `meals.status`, `recommendations.status`로 관리하는 안

## 3. 관계 한눈에 보기

```mermaid
erDiagram
  users ||--o{ user_consents : "동의"
  users ||--o{ health_profiles : "설문"
  users ||--o{ checkup_records : "검진"
  users ||--o{ risk_predictions : "예측"
  health_profiles ||--o{ risk_predictions : "입력"
  checkup_records |o--o{ risk_predictions : "입력(선택)"
  users ||--o{ pairs : "초대"
  users |o--o{ pairs : "수락"
  users ||--o{ challenges : "호스트"
  pairs |o--o{ challenges : "짝꿍 챌린지"
  challenge_templates |o--o{ challenges : "기본 목록"
  challenges ||--o{ challenge_participants : "참여"
  users ||--o{ challenge_participants : "참여"
  challenges ||--o{ challenge_checks : "완료"
  users ||--o{ challenge_checks : "완료"
  users ||--o{ cheers : "보낸 응원"
  users ||--o{ cheers : "받은 응원"
  challenges ||--o{ cheers : "응원한 챌린지"
  users ||--o| gardens : "정원"
  users ||--o{ game_levels : "미니게임 레벨"
  users ||--o{ usage_counts : "이용 기록"
  pairs ||--o| garden_fruits : "비밀 열매"
  users ||--o{ drop_transactions : "물방울 원장"
  challenges |o--o{ drop_transactions : "보상한 챌린지"
  users ||--o{ health_logs : "기록"
  users ||--o{ meals : "식단"
  foods |o--o{ meals : "선택한 음식"
  users ||--o{ recommendations : "LLM 추천"
  risk_predictions |o--o| recommendations : "요인 설명"
  meals |o--o| recommendations : "대체 메뉴"
  users |o--o{ llm_usage_logs : "사용량"
  recommendations |o--o{ llm_usage_logs : "호출"
  recommendations ||--o| recommendation_feedbacks : "피드백"
  users ||--o{ recommendation_feedbacks : "남김"
  meals |o--o{ llm_usage_logs : "사진 분석"
  users ||--o{ notification_settings : "설정"
  users ||--o{ push_subscriptions : "구독"
  users ||--o{ custom_reminders : "직접 리마인더"
  users ||--o{ notifications : "알림"
```

## 4. 분담·일정

### 김지연
- 공통 규칙(1번) 확정, 전체 관계도 관리, 최종 합치기
- 회원·프로필·예측·LLM·알림 테이블 컬럼 확정
- API 명세와 테이블·필드 이름 맞추기

### 이지희
- 챌린지·짝꿍·건강 기록·식단 테이블 컬럼 확정
- 짝꿍 공개 범위(완료 여부만)가 조회 쿼리에서 지켜지는지 확인
  - → 12/16 확정 (팀장 답변) : 공개 범위는 합의한 습관의 완료 여부와 각자의 주간 목표 횟수. 건강 수치·검진 결과·관리 지수는 본인만 (REQ-PAIR-003, api.md 8장 공통 원칙). 테이블·컬럼 변경 없음

### 일정
- 11/18(수) 오후: 각자 맡은 테이블 컬럼·타입·NULL 여부 작성
- 11/19(목) 오전: 김지연이 합쳐서 관계도 갱신
  - `health_profiles` 컬럼 → 데이터팀(장성은·김민준·최현영) 확인
  - `foods`·`meals` → 여현지 확인, `recommendations` → 김민준 확인
- 11/20(금): 기획 4종 교차 확인

## 5. 정할 것
- [x] `users.phone_number` → 뺌 (11/17). 비밀번호 찾기 인증번호는 테이블 대신 Redis에 10분 만료로 둠 (api.md 2-7)
- [x] `risk_predictions.disease` → 고혈압·당뇨 각각 (11/18 데이터팀). 대사증후군은 검진 수치 기준표로 판정
- [x] 데이터팀 ERD 요청 반영 (11/19 장성은)
  - `health_profiles.is_pregnant`: 여성만, "예"면 두 질환 모두 예측 안 함
  - `checkup_records`: 중성지방·HDL(대사증후군 판정), 당화혈색소(선택) 추가. 키·몸무게·총콜레스테롤은 받지 않음
  - `risk_predictions.method`: 검진 수치가 있으면 한 질환에 모델 행(`MODEL`) + 기준표 행(`CHECKUP_CRITERIA`). 기준표 행은 `score`·`model_version`이 null, 추이 그래프는 모델 행만
  - 대사증후군 판정은 저장하지 않고 `checkup_records`로 매번 계산 (추이가 없어서 이력 불필요, 기준표 버전은 코드 상수)
  - "혈압약·당뇨약 복용"은 진단 여부 문항으로 대신, 이상지질혈증 진단 문항은 12/4 이후 검토
- [x] 검진 기록 삭제 시 `risk_predictions.checkup_record_id`는 null (ON DELETE SET NULL, 당시 값은 `input_snapshot`에 남음)
- [x] `CHECKUP_CRITERIA` 행의 `input_snapshot`·`factors` (11/19 장성은) — `input_snapshot`에 판정에 쓴 검진 수치 + 검진 날짜 `checked_on` (검진 기록을 지워도 어느 검진으로 판정했는지 남게), `factors`는 null. 예: `{"checked_on": "2026-05-10", "systolic_bp": 134, "diastolic_bp": 86}`
- [x] 짝꿍은 한 사람당 여러 명 가능 (11/17). 같은 두 사람 사이 짝꿍은 하나만
- [x] 짝꿍 해제 시 진행 중인 짝꿍 챌린지 처리 (11/19) — 1:1은 해제할 때 "종료 / 개인 챌린지로 계속" 중 선택, 1:N은 한 명이 나가도(`LEFT`) 나머지는 계속
- [x] 같은 두 사람 짝꿍 중복 방지 (11/19) — `pairs.pair_key` unique로 DB에서 막음

### 짝꿍 챌린지 결정 (11/19, [이지희 제안서](짝꿍챌린지_구체화_제안.md) 기준)
- 1:N 구현함: 1:1 먼저(12/4 테스트 배포), 1:N은 그 다음
- 구조는 안 A: 테이블 추가 없이 `challenge_participants`로 참여자 관리 (안 B 그룹 테이블, 안 C 챌린지 초대 링크는 채택 안 함)
- 참여 자격: 만든 사람의 짝꿍만, 인원 2~4명 (API 검사)
- 미션은 같은 템플릿 1개, 횟수는 각자 (`challenge_participants.times_per_week`)
- 공동 진행률: 함께 채운 칸 ÷ 전체 칸. 개인 목표를 넘긴 체크는 칸에 더하지 않음
- 화면: "이번 주 N회·누적"을 먼저, 연속 일수는 아래
- 호스트(owner) = `challenges.created_by` ("현재 호스트" 뜻). 1:N에서 호스트가 나가면 고른 사람(안 고르면 먼저 들어온 사람)으로 바뀜, 1:1은 호스트를 화면에 표시하지 않음 (11/19 API 리뷰)
- 혼자/1:1/1:N(`mode`)은 저장하지 않고 응답에서 계산 (`pair_id` 있으면 PAIR, 남은 참여자 2명 이상 GROUP, 그 외 SOLO)
- `challenge_templates.category`: 대문자 고정 7종 `WALK`·`WATER`·`EXERCISE`·`STRETCH`·`LESS_ALCOHOL`·`WEIGHT`·`NO_SMOKING`
- [x] `challenge_checks` 중복 기준 — (챌린지, 사용자, 날짜) 유니크. 다른 챌린지는 같은 날 각각 체크 가능 (11/17)
- [x] `health_logs`는 한 테이블 + `log_type` enum. 주간 기록 6종도 enum 추가로 (11/18 이지희)
- [x] 이미지 저장 위치 — S3 제공 안 됨 → 운영 Cloudflare R2, 로컬 디스크. `meals.image_url` 칸에 저장 키를 넣고 응답에서 서명 URL로 바꿈 (칸 이름 그대로, 마이그레이션 없음, 12/4, api.md 10-1 "사진 저장소")
- [x] `PROCESSING`에서 멈춘 작업(`meals`·`recommendations`) 다시 시도 (11/19 AI 워커 #44) — 워커가 처리 중 죽으면 다시 켜질 때 재처리, 5분 넘게 멈춘 작업은 다른 워커가 XAUTOCLAIM으로 가져감, 배달 3번 넘으면 dead-letter + `FAILED`

### 물방울 원장 결정 (12/23 팀장 최종 확정, 이지희 · REQ-CHAL-005 · api.md 8-16)
- 그룹 2개, JOINED만 셈, 소급 없음은 12/23 팀장 확정
- **표 하나 = 원장** `drop_transactions` : 가입 보상(SIGNUP +10), 챌린지 보상(CHALLENGE 0~2), 쓰기(GARDEN·GAME 음수, 김지연 쓰기 API가 넣음)를 모두 한 표에. 잔액 칸은 두지 않고 `amount` 합이 잔액 → 이력과 잔액이 어긋나지 않음
  - 처음 초안의 챌린지 보상 전용 표(`drop_rewards`)를 이 원장으로 바꿈. push·배포 전이라 남는 표나 마이그레이션은 없음
- **중복 막기 = `idempotency_key` NOT NULL + (user_id, idempotency_key) 유니크** : 모든 행이 키를 가져서 MySQL의 "NULL끼리는 유니크로 안 막음"에 걸리지 않음
  - SIGNUP : `signup` → 가입 보상은 사용자당 한 행 (DB가 보장)
  - CHALLENGE : `challenge:{challenge_id}:{reward_date}` → 챌린지가 지워져 `challenge_id`가 null이 돼도 키는 그대로라 다시 줄 수 없음
  - GARDEN·GAME : 화면이 만든 요청 id (예 `garden:water:{uuid}`) → 같은 요청을 다시 보내도 한 번만 빠짐 (김지연 쓰기 API)
  - 챌린지 행은 (user_id, challenge_id, reward_date) 유니크도 그대로 둠 (구조로도 막음. 다른 source는 challenge_id가 null이라 서로 막지 않음)
- **하루 한도** : 같은 사용자·`reward_date`의 CHALLENGE `amount` 합 ≤ 5. 체크 id 순으로 채우고 남은 만큼만 줌, 다 찼으면 `amount = 0` 행. 0 행도 키가 있어 한 번만 생기고, 정산 대상에서 빠짐. 칸 추가 없음
  - DB 제약이 아니라 정산 코드가 지킴. 현재 구현은 **워커 1대가 순차로 정산하는 환경을 전제**로 이 한도를 보장함. 워커를 여러 대로 늘리면 같은 사용자의 정산이 겹쳐 한도를 넘을 수 있다는 분석(코드를 따라간 것, 실제 MySQL에서 재현하지 않음)이 있어, 사용자별 정산 직렬화와 동시성 검증이 먼저 필요함 (api.md 8-16)
- **잠금 규칙** (api.md 8-16) : 원장에 쓰기 전에 그 사용자의 `users` 행을 먼저 잠금. 쓰기(잔액 판단)는 `FOR UPDATE`, 정산은 `FOR SHARE`(체크 API와 교착 피함), 가입은 새 행이라 잠금 없음. 계정 삭제도 `users` 행을 `FOR UPDATE`로 잠가 순서가 정해짐
- 지급 단위 = `challenge_checks` 행 1개(개인의 하루 완료)
- `challenge_checks.reward_mode`는 **보상 금액을 정하려고 체크할 때 한 번 기록**하는 값. 새로 만든 체크에만 채우고 이미 있는 행은 다시 체크해도 그대로
  - 위 "짝꿍 챌린지 결정"의 화면용 `mode`(저장 안 하고 응답에서 계산)는 그대로. 판정 규칙이 달라서 이름을 나눔 : 화면 `mode`는 INVITED도 세지만, `reward_mode`는 **나 말고 JOINED가 있을 때만** PAIR(`pair_id` 있음)·GROUP(`pair_id` 없음), 아니면 SOLO (수락 전 초대만으로 2개를 받지 않게)
  - 배포 전에 생긴 체크는 null → 지급하지 않음 (소급 없음)
- 금액 SOLO 1, PAIR 2, GROUP 2. 원장의 `reward_mode`는 체크 행 값을 복사하고 `amount`는 **실제로 준 개수**(한도 적용 뒤)를 남김 (뒤에 규칙이 바뀌어도 받은 이력은 그대로)
- 지급 = AI 워커가 10분마다 "완료 날짜가 (지금 − 10분)의 KST 날짜 − 2일 이하이고 아직 정산 행이 없는 체크"를 사용자별로 넣음. 체크·취소가 어제까지 가능해서 다다음 날 0시 뒤 최종 상태만 봄. 같은 일을 여러 번 해도 결과가 같아 워커가 멈췄다 켜져도 빠진 날이 없음. 비활성(삭제한) 사용자는 주지 않음
- 계정 삭제 : 14-6은 users 행을 남기는 방식이라 CASCADE가 돌지 않음 → 삭제 처리에서 본인 원장 **전체**를 직접 지움(가입·챌린지·쓰기). `user_id` FK는 CASCADE
- 가입 보상 10개 (12/23 팀장 확정, 하루 한도에 안 셈) : 새 가입은 가입 트랜잭션 안에서, **기존 활성 계정은 27번 마이그레이션**(12/23 이지희 추가 결정)이 표를 만든 뒤 `INSERT … SELECT … FROM users WHERE is_active … ON DUPLICATE KEY UPDATE id = id`로 한 번. 삭제를 마친 계정(`is_active` false) 제외. 배포 중 옛 앱으로 가입한 사람은 AI 워커가 10분마다 같은 키로 채움. 어느 길이든 `signup` 키 유니크라 한 사람에 한 행. 브라우저 잔액은 옮기지 않음
  - `created_at` : 앱은 KST 시각(naive)을 저장하므로 마이그레이션도 `UTC_TIMESTAMP(6) + INTERVAL 9 HOUR`로 넣음 (MySQL 서버 시간대에 기대지 않음)
  - 27번 downgrade는 표를 지워 지급 이력이 사라짐 → 운영에서는 이미지 롤백만 하고 27번 downgrade는 따로 승인 (operations.md 3-3)
- 챌린지 삭제 : `challenge_id`는 **null 허용 + ON DELETE SET NULL** (12/23 지희 결정). 이미 정당하게 준 물방울은 챌린지가 지워져도 이력과 잔액을 남김 (물방울 사용·나무 성장으로 넓힐 때 잔액이 줄거나 음수가 되지 않게)
  - 지금은 챌린지를 지우는 API가 없고, 명세 초안(api.md 8-8 `DELETE`)도 체크 0개일 때만이라 실제로 null이 되는 일은 없음. 기록 있는 챌린지 삭제를 허용하는 경우를 미리 막아 둔 것
  - 유니크 (user_id, challenge_id, reward_date)에 주는 영향 : MySQL 유니크는 NULL끼리 겹친다고 보지 않아서 지워진 챌린지의 행은 서로 막지 않음. 챌린지를 지우면 그 체크 행도 CASCADE로 같이 지워져 다시 줄 대상이 없고, `idempotency_key`가 그대로 남아 있어 중복 지급은 생기지 않음

### 식단 테이블 결정 (11/19, PR #32 리뷰 의견 반영 — 이지희 복귀 후 확인)
- [x] 한 음식에 한 행 — `foods` 18행, `model_label` unique 그대로 (냉면 = 물냉면, 순두부찌개 = 해물). 식단이 P2라 종류 고르기는 1차에서 뺌. 나중에 붙이면 `variant_name varchar(50) null` + `is_default bool` 추가, unique를 `(model_label, variant_name)`으로 바꾸는 안 (리뷰 찬성)
- [x] 1인분 단위 — `serving_size_g` → `serving_size decimal(10,2)` + `serving_unit` enum(`G`/`ML`). S-22에 g·mL를 표시해야 해서 단위를 저장함
- [x] 닭개장 — 일반 음식 행이 없어 간편조리세트 제품 행 사용. 탄수화물·지방은 null → S-23에서 "정보 없음"으로 표시. 1인분은 육개장 외식(재료량) 3행 중앙값 420g (11/20, 임시값 440g 대체)
- [x] 순두부찌개 1인분 — 초등학교급식 `순두부찌개_해물`(190mL) 대신 외식 `김치순두부_해물` 270mL로 영양값·1인분을 같은 행에서 가져옴 (11/20, 노트북 v0.7)
- [ ] `foods.mfds_code`·`model_label` NOT NULL + UNIQUE, `meals.food_id` 삭제 정책 ON DELETE RESTRICT (11/30 이지희 백엔드 제안, 여현지 리뷰 예정) — 18행 모두 두 값이 있고 매칭 1:1이라 NOT NULL. 고른 기록이 있는 음식은 지우지 못하게 해서 스냅샷과 음식 이름 연결을 지킴. 직접 검색(정할 것 19)으로 모델 클래스 없는 음식을 넣게 되면 `model_label` null 허용을 다시 검토 → 12/17 검색용 음식을 넣기로 해서 `model_label`은 null 허용으로 바꿈 (마이그레이션 17, UNIQUE는 그대로). `mfds_code`는 NOT NULL 유지
