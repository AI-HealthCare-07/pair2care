# API 명세서 (v1 확정)

> 상태: **v1 확정** — 11/20 4종(요구사항·와이어프레임·ERD·API) 교차 확인 후 확정. 이후 변경은 PR로 하고 관련 문서도 같이 고침. 9장 '정할 것'의 남은 항목은 결정되는 대로 반영함  

> 기준: [erd.dbml](erd.dbml) · [survey-mapping.md](survey-mapping.md) · [requirements.md](requirements.md) · [wireframe.md](wireframe.md) (2026-11-19 develop 기준)
> 담당: 1·3·4·6·7장 최현영 · 8장 이지희 (초안 최현영) · 2·12장 김지연 · 5장 명세·학습 장성은 / 서빙 구현 최현영 · 10장 여현지 · 11장 김민준 (장마다 제목에도 표기)
> ⚕️ 표시 응답은 화면에 의료 안내 문구(C-01)를 붙임 (REQ-NFR-001)

## 0. 목차
1. 공통 규칙
2. **인증·회원** — 김지연
3. **건강 프로필(설문)** — 최현영
4. **검진 수치** — 최현영
5. **예측·습관 시뮬레이션** — 명세·학습 장성은 / 서빙 구현 최현영
6. **건강 기록** — 최현영
7. **대시보드** — 최현영
8. **챌린지·짝꿍** — 이지희 (11/20 담당 확정, 초안 최현영 · 11/19 PR #30·#31 반영)
10. **식단** — 여현지
11. **LLM 추천** — 김민준
12. **알림 (+ 공통 SSE)** — 김지연
13. **챗봇** — 김지연
14. **백오피스 (식단 사진 라벨링)** — 김지연
15. **운영 확인 (헬스 체크)** — 최현영
9. 정할 것 (맨 끝에 둠, 장마다 생긴 미결 항목을 한 표로 모음)

---

## 1. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 기본 주소 | `/api/v1` (기존 `v1_routers` 그대로) |
| 인증 | `Authorization: Bearer <access_token>`. 아래 예외를 빼고 모두 로그인 필요 → 없거나 만료되면 401<br>**예외(로그인 없이)**: 회원가입 2-1, 로그인 2-2, 토큰 갱신 2-3(refresh 쿠키로 판단), 로그아웃 2-4, 비밀번호 찾기 2-7, 운영 확인 15-1<br>**유효 시간**: access 30분, refresh 14일. 종류가 다른 토큰(refresh를 access 자리에 등)은 401<br>SSE(12-6)는 헤더 대신 1회용 티켓(`?ticket=`)으로 인증 |
| 내 데이터만 | 경로에 `user_id`를 받지 않음. 토큰의 사용자 기준으로만 읽고 씀. 남의 리소스 id로 접근하면 **404** (존재 여부를 숨김) |
| 필드 이름 | 요청·응답 JSON은 **ERD 컬럼 이름 그대로** snake_case |
| enum | ERD와 같은 대문자 (`ONBOARDING`, `HYPERTENSION`, `BLOOD_PRESSURE` …) |
| 시간 | ISO 8601 + KST 오프셋. datetime `2026-11-19T09:30:00+09:00`, date `2026-11-19`, 하루 중 시각(알림·리마인더·방해 금지) `HH:MM` 24시간제 `19:00` |
| 숫자 | decimal 컬럼(체중·허리둘레·기록 값)은 JSON number로 주고받음 (소수 둘째 자리까지) |
| 목록 | `?limit=20&cursor=<마지막 id>` 커서 방식, 최신순. 응답 `{ "items": [...], "next_cursor": 123 \| null }` |
| 에러 | 기존 코드처럼 FastAPI 기본 형식 `{ "detail": "한국어 메시지" }`. 입력 검사 실패는 FastAPI 기본 422 (`detail`이 배열)<br>**프론트가 종류로 갈라 처리해야 하는 에러에만** `code`를 붙임: `{ "detail": "한국어 메시지", "code": "SURVEY_VERSION_MISMATCH" }` → 프론트는 문구 글자가 아니라 `code`로 분기 (문구는 바뀔 수 있음)<br>구현: `app/core/exceptions.py`의 `AppError` + 전용 핸들러 (`HTTPException(detail={...})`는 `detail`이 한 번 더 감싸져서 쓰지 않음). `code` 목록은 아래 표와 `ErrorCode`를 같이 고침 |
| 에러 code 목록 | `SURVEY_VERSION_MISMATCH` 409 (3-1, 설문 버전 다름 → 3-6 다시 불러오기) · `ONBOARDING_REQUIRED` 409 (3-1·3-6, 가입 설문 없이 WEEKLY·EDIT → S-06) · `ONBOARDING_ALREADY_DONE` 409 (3-1, 가입 설문 두 번 → 홈) · `SURVEY_FIELD_INVALID` 422 (3-1 문항 규칙 위반, `field`에 문항 이름 → 그 문항으로 이동) · `SIGNUP_UNDER_14` 422 (2-1, `field: birthday`) · `SIGNUP_TERMS_REQUIRED` 422 (2-1, `field: consents`) · `TERMS_VERSION_MISMATCH` 409 (2-1, 2-6 공통, 약관 버전이 서버와 다름 → 새로고침) · `CRISIS_TITLE_SHARED` 422 (8-7, 함께하는 챌린지 제목에 위기 표현 → 같은 높이의 `crisis_notice`로 109 카드, REQ-NFR-015) · `CRISIS_CHEER` 422 (8-12, 응원에 위기 표현, `crisis_notice` 같이 → 보내지 않고 상담 안내) · `CRISIS_PET_NAME` 422 (8-14, 펫 이름에 위기 표현, `crisis_notice` 같이 → 저장하지 않고 상담 안내) · `PAIR_STATUS_CHANGED` 409 (8-6, 화면에서 본 상태와 지금 상태가 다름 → 목록 다시 불러오기, #306), `CHAT_DAILY_LIMIT` 429 (13-1, 챗봇 하루 질문 수 [제안]), `CHECKUP_OCR_DAILY_LIMIT` 429 (4-6-1, 결과지 인식 하루 10번), `PAIR_INVITE_DAILY_LIMIT` 429 (8-2, 이메일 초대 하루 10번), `MEAL_UPLOAD_DAILY_LIMIT` 429 (10-1, 식단 사진 하루 20장), `REAUTH_FAILED` 403, `REAUTH_LOCKED` 429 (같은 높이에 `retry_after` 초), `PROTECTED_ROLE`, `DELETION_PENDING`, `ROLE_CONFLICT` 409 (모두 14-11) · `MEAL_QUEUE_FAILED` 503 (10-1, 큐 등록 실패, 같은 높이에 `meal_id` → 10-4로 `FAILED`인지 본 뒤 10-6. 10-6도 같은 응답 예정. **[팀 리뷰 후 확정]** 이름) |
| 상태 코드 | 200 조회·수정 / 201 생성 / 204 삭제 / 401 인증 / 403 권한 없음(예: 호스트만 가능), 본인 확인 실패(현재 비밀번호, 인증번호) / 404 없음 / 409 지금 저장된 상태와 맞지 않음(중복, 순서, 내 초대, 음식 먼저 고르기) / 410 만료(예: 초대 링크 7일) / 422 보낸 값이 잘못됨(형식, 범위 밖, 미래 날짜, 문항 규칙 위반) / 429 횟수 제한(예: 응원 하루 1번) |
| 400 대신 422 | **12/10 기준 바꿈 (4주차 멘토링 7번)** : 상태 코드만 보고 뜻이 보이게 400은 안 씀. **보낸 값만 봐도 틀린 걸 알면 422**, **저장된 내 데이터나 서버의 지금 상태(약관 버전, 설문 버전)와 비교해야 알면 409**, 본인 확인 실패는 403. FastAPI 기본 입력 검사도 422라 같은 뜻이 됨. 조회 결과가 너무 많아 기간을 줄이라는 것도 요청 값 문제라 422. 코드는 담당별로 따라 바꾸는 중이라 그동안은 400이 나올 수 있음 (프론트는 400, 422를 같이 받기) |
| 로그 | 요청·응답 본문의 건강 수치는 서버 로그에 남기지 않음 (REQ-NFR-006) |
| 요청 횟수 제한 | nginx가 IP마다 셈 (4주차 멘토링 13번, `infra/nginx/*.conf`). 모든 `/api/` 초당 50번(순간 150번까지, 토큰 갱신 2-3과 로그아웃 2-4는 뺌), 로그인 2-2와 비밀번호 찾기 2-7은 합쳐서 분당 30번(순간 10번), 회원가입 2-1 분당 10번(순간 20번), 초대 수락 8-4·8-4b·8-4d와 이메일 초대 미리보기 8-3b, 연결 8-4c 분당 10번(순간 3번). 넘으면 **429** `{ "detail": "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.", "code": "RATE_LIMITED" }` (앱 `ErrorCode`가 아니라 nginx가 줌). 로그인 5번 실패 잠금(2-2)과는 따로 |
| 오래 걸리는 작업 | LLM·식단 사진·결과지 OCR은 `202 + task_id` (AI 워커 TaskMessage·SSE와 같은 이름) → Redis Stream 워커 → 공통 SSE(12-6)의 `event: task`로 결과 알림 → 프론트가 해당 조회 API로 다시 가져옴 (REQ-NFR-005). 결과 내용은 이벤트에 넣지 않음 |

---

## 2. 인증·회원 — `users`, `user_consents` (김지연)
S-01~S-05, S-27 · REQ-USER-001~005

### 2-0. 기존 코드와 바꿀 점 (S2 구현 때)
명세는 ERD 기준(1장 "필드 이름 = ERD 컬럼"). 지금 코드(`app/apis/v1/auth_routers.py`·`user_routers.py`, `app/dtos/`)와 다른 곳
| 항목 | 지금 코드 | 바꿀 것 |
|---|---|---|
| 닉네임 | `name` (20자) | `nickname` (ERD varchar(50), 화면은 2~20자) |
| 휴대폰 번호 | `phone_number` 필수 | 삭제 (11/17 결정, REQ-USER-001) |
| 생년월일 | 가입 `birth_date` / 수정 `birthday` | `birthday` 하나로 |
| 이메일 길이 | 최대 40자 | 최대 255자 (ERD) |
| 회원가입 응답 | `{"detail": "회원가입이 성공적으로 완료되었습니다."}` | 2-1처럼 토큰 + 회원 요약 |
| 토큰 갱신 | `GET /auth/token/refresh` | `POST` (상태를 바꾸는 요청, 11/25 코드 반영) |
| 로그아웃 | 없음 | 2-4 추가 |
| 약관 동의 | 없음 | 가입 요청에 같이 받음 (2-1), 2-6 추가 |
| 비밀번호 규칙 | 8자 이상 + 대·소문자·숫자·특수문자 각 1개 (`validate_password`) | **8자 이상 + 영문·숫자·특수문자 각 1개 이상** (11/20 변경. 11/19엔 가입 부담을 줄이려고 영문·숫자만 받기로 했으나 보안을 위해 특수문자 추가, 대·소문자 구분은 안 함) |
| 로그인 실패 잠금 | 없음 | 2-2: 5번 틀리면 10분 잠금 |
- 그대로 쓰는 것: 만 14세 미만 가입 불가(`validate_birthday`), access 토큰은 본문 / refresh 토큰은 httpOnly 쿠키

### 2-1. 회원가입 `POST /api/v1/auth/signup` → 201
> 12/23 (이지희) : 가입이 성공하면 같은 트랜잭션에서 물방울 10개(`SIGNUP`)를 한 번 넣음 (8-16). 요청·응답은 그대로
S-02, S-03 · REQ-USER-001·005 · 로그인 필요 없음
```json
{
  "email": "minsu@example.com",
  "password": "Pair2care!",
  "nickname": "민수",
  "gender": "MALE",
  "birthday": "1972-03-15",
  "consents": [
    { "agreement": "TERMS", "version": "v1.4", "is_agreed": true },
    { "agreement": "PRIVACY", "version": "v1.4", "is_agreed": true },
    { "agreement": "SENSITIVE_HEALTH", "version": "v1.4", "is_agreed": true },
    { "agreement": "MODEL_IMPROVEMENT", "version": "v1.4", "is_agreed": false },
    { "agreement": "USAGE_ANALYTICS", "version": "v1.4", "is_agreed": false }
  ]
}
```
| 필드 | 규칙 |
|---|---|
| email | 이메일 형식(영문, 숫자, 기호만), 최대 255자. 이미 있으면 **409** `"이미 가입된 이메일이에요."` |
| password | 8자 이상 128자 이하, 영문·숫자·특수문자 각 1개 이상. 특수문자는 키보드 기호(ASCII 문장부호 `!@#$%^&*` 등 32자), 공백·한글은 안 됨. 아니면 422. 화면은 칸 아래 안내 문구 "8자 이상, 영문+숫자+특수문자(!@#$ 등)"로 미리 알려 줌 (체크 목록 없음, S-02) |
| nickname | 2~20자. 중복 허용 (짝꿍 화면엔 닉네임만 보여서 같은 이름이 있어도 됨) |
| gender | `MALE` / `FEMALE` (예측 입력 sex, 설문 임신 문항, 대사증후군 기준에 씀) |
| birthday | 만 14세 미만이면 422 `"만 14세 미만은 가입할 수 없어요."` + `code: SIGNUP_UNDER_14`, `field: birthday` (날짜 형식이 틀리면 422) |
| consents | **필수 3종(TERMS·PRIVACY·SENSITIVE_HEALTH) 모두 `is_agreed: true` 필수**, 아니면 422 `"필수 약관에 모두 동의해 주세요."` + `code: SIGNUP_TERMS_REQUIRED`, `field: consents`. `version`은 서버의 현재 약관 버전과 같아야 함 → 아니면 409 `"약관 버전이 바뀌었어요. 새로고침해 주세요."` + `code: TERMS_VERSION_MISMATCH`, `field: consents` (2-6과 같음, 화면은 약관 칸 아래에 띄움). 검사 순서: 나이 → 약관 → 이메일 중복(409) |

- 선택 동의 `MODEL_IMPROVEMENT`(예측 모델과 식단 사진 분류 개선에 내 데이터 활용, REQ-NFR-018 · `docs/feedback-loop.md`): 안 보내거나 `false`여도 가입됨. 보낼 땐 `version`도 현재 버전이어야 함 (아니면 같은 409). 화면은 기본 체크 해제
- 같은 `agreement`를 두 번 보내면 422

**처리 (한 트랜잭션)**: `users` 저장 → `user_consents`에 받은 항목 그대로 저장(필수 3행 + 선택은 보냈을 때만, `created_at` = 동의 시각) → 토큰 발급
- 동의는 화면 S-03에서 받지만 저장은 가입과 한 번에 (동의 없이 가입만 된 계정이 생기지 않게)

**응답 201** (바로 S-06 설문으로 넘어가도록 로그인 상태로 줌, refresh 토큰은 쿠키)
```json
{
  "access_token": "eyJ...",
  "user": { "id": 3, "email": "minsu@example.com", "nickname": "민수", "gender": "MALE", "birthday": "1972-03-15", "created_at": "2026-11-19T10:00:00+09:00" },
  "has_health_profile": false
}
```
- `has_health_profile`: 가입 설문(ONBOARDING)을 했는지 → 프론트가 S-06으로 보낼지 결정 (로그인 응답에도 같은 값)

### 2-2. 로그인 `POST /api/v1/auth/login` → 200
S-04 · REQ-USER-002 · 로그인 필요 없음
```json
{ "email": "minsu@example.com", "password": "Pair2care!" }
```
- 응답: `{ "access_token": "...", "has_health_profile": true }` + refresh 토큰 httpOnly 쿠키 (`Secure`는 운영만)
- 이메일이 없거나 비밀번호가 틀리거나 탈퇴한 계정(`is_active = false`)이면 모두 **401** `"이메일 또는 비밀번호가 맞지 않아요. (N/5회)"` (어느 쪽이 틀렸는지 알려 주면 가입된 이메일을 알아낼 수 있어서 같은 문구, N은 10분 안에 그 이메일로 틀린 횟수 — 12/1 추가)
- 성공 시 `users.last_login` 갱신
- **5번 틀리면 10분 잠금**: 이메일별 실패 횟수를 Redis에 10분 저장, 5번째 실패부터 그 이메일은 10분 동안 **429** `"로그인을 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."`. 성공하면 횟수 초기화
  - 잠금 429에는 남은 초를 `Retry-After` 헤더로 같이 줌 (12/23, 6주차 멘토링). 화면은 남은 시간을 1초마다 보여 주고 로그인 버튼을 막음. 잠긴 이메일일 때만 막고, 비밀번호를 새로 만들면(2-7) 바로 풀림. nginx의 횟수 제한 429에는 이 헤더가 없어 타이머가 안 나옴
  - 가입 안 된 이메일도 똑같이 셈 (잠금 여부로 가입된 이메일을 알아낼 수 없게)
  - 화면은 401 문구(횟수 포함) 아래 "(5회 틀리면 10분 잠금)"을 같이 보여 줌 (S-04)
  - 가입 안 된 이메일도 횟수를 똑같이 세서 보여 주므로 횟수로도 가입 여부가 드러나지 않음
- 토큰 유효 시간은 기존 설정 그대로 (`config`의 access·refresh 만료값)

### 2-3. 토큰 갱신 `POST /api/v1/auth/token/refresh` → 200
- 요청 본문 없음, refresh 토큰 쿠키로 판단. 응답 `{ "access_token": "..." }`
- 쿠키가 없거나 만료·위조면 **401** `"다시 로그인해 주세요."` → 프론트는 S-04로 (GET은 405)
- 토큰이 맞아도 사용자가 없거나 막힌 계정(`is_active = false`)이면 같은 **401** `"다시 로그인해 주세요."` (가입 상태를 알려 주지 않게 만료와 같은 문구)
- 프론트는 API가 401을 주면 한 번 갱신하고 원래 요청을 다시 보냄 (갱신도 401이면 로그아웃 처리. 502, 429 같은 다른 실패는 로그아웃이 아니라 "다시 시도"를 보여 줌)

### 2-4. 로그아웃 `POST /api/v1/auth/logout` → 204
- **로그인 필요 없음, 항상 204** (access 토큰이 만료된 뒤에도 refresh 쿠키를 지울 수 있게, 11/23 최현영 리뷰)
- refresh 토큰 쿠키 삭제
- 요청에 `push_endpoint`가 있으면 그 기기의 웹 푸시 구독도 삭제 (ERD `push_subscriptions` Note "로그아웃 시 그 기기 구독 삭제", 12-5) → 토큰이 있을 때만 그 사용자의 구독을 삭제 (토큰 없이 지우면 endpoint만 알면 남의 구독도 지워짐)
```json
{ "push_endpoint": "https://fcm.googleapis.com/fcm/send/..." }
```
- access 토큰은 서버에서 막지 않음(블랙리스트 없음) → 만료 시간 30분으로 대신 (정할 것 23번, 11/23 확정). 로그아웃 뒤에도 이미 발급한 access 토큰은 최대 30분 살아 있음

### 2-5. 내 정보 `GET /api/v1/users/me` · `PATCH /api/v1/users/me`
S-27 · REQ-USER-003
**GET 응답 200**
```json
{ "id": 3, "email": "minsu@example.com", "nickname": "민수", "gender": "MALE", "birthday": "1972-03-15", "has_health_profile": true, "region": "서울", "admin_role": null, "created_at": "2026-11-19T10:00:00+09:00" }
```
- `admin_role` : 백오피스 역할 `SUPER_ADMIN`, `ADMIN`, `VIEWER`, 일반 회원은 `null` (14장, 12/17). 화면은 홈 오른쪽 위에 "백오피스" 링크를 보일지에만 씀 (12/24 마이에서 옮김). 막는 건 서버(14장 API의 403)
**PATCH** `{ "nickname": "민수아빠" }` 또는 `{ "region": "경기" }`
- 바꿀 수 있는 건 **`nickname`** (2~20자)과 **`region`** (날씨·미세먼지용 시·도, 11-7). `region`은 11-7의 17개 값 중 하나 또는 `null`(날씨 안 씀), 그 밖의 값은 422
- `email`: 로그인 아이디라 바꾸지 않음 (1차)
- `gender`·`birthday`: 예측 입력(성별·나이)이라 바꾸면 지난 예측과 기준이 달라짐 → 사용자는 직접 수정 불가, 보내면 422 `"성별과 생년월일은 바꿀 수 없어요. 고치려면 관리자에게 요청해 주세요."` 잘못 넣은 경우 관리자에게 요청해 관리자가 고침 (11/20 확정, 정할 것 24번)
- 방해 금지 시간(`quiet_start`·`quiet_end`)은 `users` 컬럼이지만 12-2 알림 설정에서 다룸
- 설문·검진 수정은 3·4장 API (S-27은 입구만)

**비밀번호 변경** `PATCH /api/v1/users/me/password` → 200
```json
{ "current_password": "Pair2care!", "new_password": "Pair2care!!" }
```
- 현재 비밀번호가 틀리면 403 `"현재 비밀번호가 맞지 않아요."`, 새 비밀번호는 2-1 규칙
  - 5번 틀리면 10분 동안 429 `"현재 비밀번호를 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."` (Redis, 2-2와 같은 규칙이지만 횟수는 따로 셈 → 로그인은 안 막힘. 잠긴 동안 다시 눌러도 10분이 새로 시작되지 않음). 바꾸거나 비밀번호 찾기(2-7)를 마치면 횟수를 지움
- **다른 기기의 로그인은 모두 끊김** : 토큰에 비밀번호 지문(`pw`, 서버 키로 섞은 값)을 넣고 요청마다 지금 비밀번호와 비교 → 바꾸기 전에 받은 access, refresh 토큰은 다음 요청부터 401 (블랙리스트나 표는 없음)
- 바꾼 기기는 로그인 유지 : 응답 `{ "access_token": "..." }` + 새 refresh 쿠키 (2-2와 같음)
- 지문이 없는 옛 토큰도 401 → 이 기능을 처음 배포하면 모두 한 번 다시 로그인함

### 2-6. 약관 동의 `GET /api/v1/users/me/consents` · `POST /api/v1/users/me/consents`
S-27 "동의 내역" · REQ-USER-005
- `user_consents`는 동의·철회할 때마다 새 행을 쌓고, 현재 상태는 종류별 최신 행
**GET 응답 200** (종류별 최신 상태 + 지금 약관 버전)
```json
{
  "items": [
    { "agreement": "TERMS", "version": "v1.4", "is_agreed": true, "agreed_at": "2026-11-19T10:00:00+09:00", "current_version": "v1.4" },
    { "agreement": "PRIVACY", "version": "v1.4", "is_agreed": true, "agreed_at": "2026-11-19T10:00:00+09:00", "current_version": "v1.4" },
    { "agreement": "SENSITIVE_HEALTH", "version": "v1.4", "is_agreed": true, "agreed_at": "2026-11-19T10:00:00+09:00", "current_version": "v1.4" },
    { "agreement": "MODEL_IMPROVEMENT", "version": null, "is_agreed": false, "agreed_at": null, "current_version": "v1.4" },
    { "agreement": "USAGE_ANALYTICS", "version": null, "is_agreed": false, "agreed_at": null, "current_version": "v1.4" }
  ],
  "needs_reconsent": false
}
```
- 5종 항상 이 순서로 줌. 한 번도 답하지 않은 선택 동의는 `version`·`agreed_at`이 `null`, `is_agreed: false`
- `agreed_at`: 그 최신 행의 `created_at` (철회 행이면 철회한 시각)
- `needs_reconsent`: **필수 3종** 중 하나라도 최신 행이 현재 버전이 아니면 true → 프론트가 동의 화면을 띄움 (선택 동의는 안 셈)
- **재동의 화면에서는 선택 동의도 다시 물음** (12/22, 기본 체크 해제, 안 해도 넘어감). v1.2에서 `MODEL_IMPROVEMENT`에 식단 사진이 더해져, v1.1에서 켠 사람은 식단 사진에 동의한 것이 아님. 식단 사진은 v1.2 이후 동의만 인정함 (`docs/operations.md` 1-3)
- **재동의 화면** (12/23): 로그인이 필요한 화면을 열 때 `needs_reconsent`가 true면 그 화면 대신 보여 줌 (주소는 그대로, 동의하면 이어서 열림). POST는 선택 동의 → 필수 3종 순서로 5번. 필수가 먼저 끝나면 `needs_reconsent`가 꺼져, 실패한 선택 동의를 다시 물을 수 없어서. 이 GET이 실패하면 막지 않고 들여보내고 다음에 앱을 열 때 다시 확인함
**POST** (재동의·선택 동의 켜기·끄기) `{ "agreement": "MODEL_IMPROVEMENT", "version": "v1.4", "is_agreed": false }` → 201, 응답은 GET `items`의 그 종류 한 줄
- 새 행을 쌓음 (기존 행은 안 고침)
- 필수 3종은 철회(`is_agreed: false`)를 받지 않고 탈퇴(2-8)로 안내 → 422 `"필수 동의는 철회할 수 없어요. 탈퇴로 진행해 주세요."` → 정할 것 22번
- **선택 `MODEL_IMPROVEMENT`는 켜기·끄기 둘 다 받음** (마이 S-27 토글). 끄면 다음 재학습부터 빠짐 (`docs/feedback-loop.md` ①, 뽑을 때 최신 행 확인)
- **선택 `USAGE_ANALYTICS`**(서비스 개선을 위한 이용 기록, 12/24)도 가입, 재동의, 마이에서 켜고 끔. 이 항목을 더할 때는 약관 버전을 v1.3 그대로 뒀음 : 이미 받은 동의의 글은 안 바뀌고 선택 항목만 늘어서 전체 재동의를 띄우지 않음 (#643 현영 리뷰). 이미 v1.3에 동의한 회원은 행이 없어 꺼진 상태이고, 마이에서 켜기 전에는 세지 않음. **끄면 쌓인 `usage_counts`를 같은 트랜잭션에서 지움** (2-10)
- `version`이 현재 버전이 아니면 409 `"약관 버전이 바뀌었어요. 새로고침해 주세요."` + `code: TERMS_VERSION_MISMATCH`
- 약관 문구는 정적 페이지, 버전은 서버 상수

### 2-7. 비밀번호 찾기 (P2)
S-05 (Figma M15, M15-b) · REQ-USER-004 · 로그인 필요 없음 · **이메일 인증번호 방식** (11/19 확정, 정할 것 25번)
1. `POST /api/v1/auth/password-reset` `{ "email": "..." }` → **항상 202** `"가입된 이메일이면 인증번호를 보냈어요."` (가입 여부를 알려 주지 않음)
   - 가입된 이메일이면 6자리 숫자 인증번호(`secrets.randbelow`)를 **Redis에 10분**(테이블 없음, ERD 결정) 저장하고 메일 발송
   - 메일 제목에도 번호를 넣음 → 알림만 보고도 확인 가능
   - 같은 이메일 요청은 1분에 1번, 하루 10번 → 넘으면 429 `"잠시 후 다시 시도해 주세요."` (가입 안 된 이메일도 똑같이 셈). 다시 요청하면 이전 번호는 폐기
2. `POST /api/v1/auth/password-reset/confirm` `{ "email": "...", "code": "123456", "new_password": "..." }` → 204
   - 번호가 없거나 10분이 지났으면 **410** `"인증번호가 만료됐어요. 다시 요청해 주세요."`
   - 번호가 틀리면 403 `"인증번호가 맞지 않아요."`, **5번 틀리면 번호 폐기** → 429 `"인증번호를 다시 요청해 주세요."` (6자리라 맞혀 보기 막음)
   - 맞으면 비밀번호 변경 후 번호 바로 삭제(1회용). 새 비밀번호는 2-1 규칙
   - 가입 안 된 이메일도 번호를 만들어 두고 메일만 안 보냄 → 번호를 틀렸을 때 답(403, 429)이 같아 가입 여부가 드러나지 않음
   - 바꾸면 그 이메일의 로그인 실패 횟수(2-2 잠금)도 지워서 바로 로그인할 수 있음
   - 비밀번호를 바꾸면 그 사용자가 로그인한 모든 기기가 끊김 (2-5와 같은 방식). 새 비밀번호로 다시 로그인
- 링크 방식 대신 인증번호를 고른 이유: 모바일 PWA가 기본인데, 아이폰 홈 화면 앱에서 메일 링크를 누르면 사파리로 열려 흐름이 끊김. 번호는 앱 안에서 끝남
- 화면: 번호 칸은 붙여넣기 가능(6자리 한 번에)
- 메일은 초대 메일과 같은 Gmail SMTP (`app/services/mail.py`), 응답을 준 뒤 보냄. 못 보내도 화면에 알리지 않고 1분 뒤 다시 요청할 수 있음 (REQ-USER-004)

### 2-8. 탈퇴 `DELETE /api/v1/users/me` → 204
S-27 · REQ-USER-003
```json
{ "password": "Pair2care!" }
```
- 비밀번호 확인 (틀리면 403)
- **처리 (한 트랜잭션)**
  1. 짝꿍 관계는 8-6 "끊기"와 같이 처리 (모든 짝꿍 ENDED, 1:1 챌린지는 상대가 "종료 / 혼자 계속" 고르기, 1:N은 LEFT + 호스트 넘기기)
  2. 건강 정보(`health_profiles`·`checkup_records`·`risk_predictions`·`health_logs`·`meals`·`recommendations`·`chat_messages`), 본인이 쓴 응원(`cheers.from_user_id`, 직접 쓴 글이라 지움, 12/23), 정원(`gardens`), 미니게임 레벨(`game_levels`), 이용 기록(`usage_counts`), 짝꿍과의 비밀 열매(`garden_fruits`), 알림·푸시 구독·리마인더, 물방울 원장(`drop_transactions` 전체, 12/23 팀장 확정, 8-16) **즉시 삭제**
  3. `users`는 `is_active = false`, 이메일·닉네임을 지워서(예: `deleted_3@invalid`, "탈퇴한 사용자") 같은 이메일로 다시 가입 가능하게 함. 비밀번호와 생년월일은 알아볼 수 없는 값으로 바꾸고 성별, 지역, 방해 금지 시간은 비움 (성별은 12/22 추가, 약관 v1.2와 맞춤). 상대에게 남는 체크 기록은 "탈퇴한 사용자"로 보임. 상대가 써 준 응원은 상대 것이라 남음
- **식단 사진**: 트랜잭션 커밋 뒤 `meal_storage.delete_user(user_id)`로 `meals/{user_id}/` 아래 사진을 모두 지울 예정 (R2는 DB 트랜잭션 밖이라 커밋 뒤에. 실패하면 경고 로그만, 응답은 204). **연동은 14-6에서 함 (12/22)**, 실패하면 완료 처리하지 않고 다시 누르게 함
- **업로드와 겹칠 때**: 탈퇴 트랜잭션은 맨 앞에서 `users` 행을 `SELECT … FOR UPDATE`로 잠금. 10-1도 `meals` 저장 트랜잭션에서 같은 행을 잠그고 `is_active`를 확인함 → 두 흐름이 한 줄로 서서, 탈퇴가 커밋된 뒤에는 새 `meals` 행이 생기지 않음. 사진은 위 "식단 사진"처럼 남을 수 있음 (10-1 "사진 저장소" 참고)
- **이미 로그인한 기기**: `is_active = false`가 커밋되면 다음 요청부터 로그인이 필요한 모든 API와 토큰 갱신(2-3)이 401. 이미 열린 실시간 연결(12-6 SSE)은 끊지 않음 (작업 ID와 상태만 보냄)
- 삭제 범위·보관 기간은 개인정보 처리방침과 맞춰야 함 → 정할 것 26번. DB 백업과 팀 Gmail의 발송 메일(반송 포함)은 30일 (12/22 결정, `docs/operations.md` 1-4)
- 응답 뒤 refresh 쿠키 삭제
- **구현하지 않음** (12/15 멘토링). 대신 2-9로 요청을 받아 총괄 관리자가 백오피스에서 처리함 (14-6)

### 2-9. 계정 삭제 요청 `POST /api/v1/users/me/deletion-request` → 204
S-27, 재동의 화면 · REQ-USER-003 · 본문 없음
- 계정을 바로 지우거나 막지 않음. 요청을 `account_deletion_requests`에 저장하고(한 사람에 한 행), 지우는 일은 총괄 관리자가 14-6으로 함
- 처음 요청일 때만 응답을 보낸 뒤 팀 Gmail로 `user_id`만 적은 알림 메일을 보냄. 다시 눌러도 204이고 메일은 더 안 감. 메일이 실패해도 요청은 목록(14-5)에 남음

### 2-10. 이용 기록 `POST /api/v1/usage-events` → 204
화면 공통 (RequireAuth) · REQ-ADMIN-009 (12/24, 6주차 멘토링 "사용자가 무엇을 누르는지 알 방법이 없음")
```json
{ "step": "CHAT_OPENED" }
```
- 화면이 보내는 `step` 5개 : `CHALLENGE_TAB_OPENED`(챌린지 탭), `CHALLENGE_OPENED`(만들기 화면), `CHALLENGE_HABIT_PICKED`(습관을 골라 다음 단계로), `CHAT_OPENED`, `SURVEY_OPENED`(가입 설문). 그 밖의 이름은 422
  - 챌린지 탭에서 습관을 누르면 `/challenges/new?template=`으로 바로 가서 `CHALLENGE_OPENED`와 `CHALLENGE_HABIT_PICKED`가 같이 세어짐. 그래서 탭을 연 것을 첫 단계로 두고 비율을 계산함 (#643 성은 리뷰)
- 나머지 3개는 서버가 저장에 성공한 뒤 직접 셈 : `CHALLENGE_CREATED`(8-7), `CHAT_ASKED`(13-1, 횟수만), `SURVEY_COMPLETED`(3-1 `ONBOARDING`)
- **선택 동의 `USAGE_ANALYTICS`를 켠 회원만 저장함.** 안 켰어도 204라 화면은 구분하지 않음. 화면은 실패해도 알리지 않음
- 저장 : `usage_counts`에 회원, `step`, 한국 날짜마다 한 행, 횟수만 더함. 누른 시각, 고른 습관, 챌린지 이름, 질문 내용, 건강 정보, 이메일은 담지 않음
- 90일이 지나면 워커가 새벽에 지움 (13-3과 같은 때). 동의를 끄거나 계정을 삭제하면 바로 지움
- 밖으로 보내는 분석 도구(GA4, Clarity)는 쓰지 않음 (국외 이전 고지가 필요하고 건강 화면이 나갈 수 있음)

---

## 3. 건강 프로필 (설문) — `health_profiles`

설문 한 번 = 한 행. 가입 설문(`ONBOARDING`)과 주간 재설문(`WEEKLY`)이 같은 API를 씀.

### 3-1. 설문 저장 `POST /api/v1/health-profiles` ⚕️
S-06(가입 설문), S-11(주간 재설문 앞부분), `/survey/edit`(마이에서 고치기, 3-4) · REQ-PROF-001, PRED-004

**요청**
```json
{
  "kind": "ONBOARDING",
  "survey_version": "v1.3",
  "height_cm": 172.5,
  "weight_kg": 78.2,
  "waist_cm": null,
  "father_diabetes_history": 1,
  "mother_diabetes_history": 0,
  "sibling_diabetes_history": 8,
  "father_hypertension_history": 9,
  "mother_hypertension_history": 1,
  "sibling_hypertension_history": null,
  "alcohol_ever": 2,
  "alcohol_frequency": 5,
  "alcohol_amount": 3,
  "binge_frequency": 2,
  "smoking_lifetime": 3,
  "smoking_current": null,
  "cigarettes_per_day": null,
  "heated_tobacco": 8,
  "liquid_ecig": 8,
  "is_hypertension_diagnosed": false,
  "is_diabetes_diagnosed": false,
  "is_pregnant": null
}
```

**문항별 입력 규칙** (값·코드는 survey-mapping.md 그대로)

| 필드 | 허용 값 | ONBOARDING | WEEKLY |
|---|---|---|---|
| height_cm | 100.0~230.0 | 필수 | 보내지 않음 → 직전 값 복사 |
| weight_kg | 25.0~300.0 (일일 기록 체중과 같게, 11/23) | 필수 | 필수 |
| waist_cm | 40.0~200.0 또는 null | 선택 | 선택 (**복사 안 함**, 안 보내면 null) |
| father/mother_*_history | 1 / 0 / 9 | 필수 | 보내지 않음 → 복사 |
| sibling_*_history | 1 / 0 / 9 / 8 | 필수 | 보내지 않음 → 복사 |
| alcohol_ever | 1(없다) / 2(있다) | 필수 | 필수. 단 직전 답이 2(있다)면 안 물음 → 보내지 않음, 직전 값 복사 (보내도 무시) |
| alcohol_frequency | 1~6 | 해당자 필수 | 해당자 필수 |
| alcohol_amount | 1~5 | 해당자 필수 | 해당자 필수 |
| binge_frequency | 1~5 | 해당자 필수 | 상위 답이 바뀌어 **새로 해당되면 필수**, 계속 해당이면 복사 |
| smoking_lifetime | 3(없음) / 1(5갑 미만) / 2(5갑 이상) | 필수 | 필수. 단 직전 답이 2(5갑 이상)면 안 물음 → 보내지 않음, 직전 값 복사 (보내도 무시) |
| smoking_current | 1 / 2 / 3 | 해당자 필수 | 해당자 필수 |
| cigarettes_per_day | 1~60 | 해당자 필수 | 상위 답이 바뀌어 **새로 해당되면 필수**, 계속 해당이면 복사 |
| heated_tobacco | 8 / 1 / 2 / 3 | 필수 | 필수 (v3 모델부터 흡연에 들어가서 매주 물음, 12/16) |
| liquid_ecig | 8 / 1 / 2 | 필수 | 필수 (12/16부터 매주 물음, 점수엔 안 씀) |
| is_hypertension_diagnosed / is_diabetes_diagnosed | true / false | 필수 | 필수 |
| is_pregnant | 여성: true / false 필수, 남성: null (보내면 422) | 필수(여성) | 필수(여성) |

**건너뛰기 처리 (서버가 채움)**
- 화면에서 건너뛴 문항은 클라이언트가 `null`로 보내고, **비해당 코드(8 / 888)는 서버가 채움**. 건너뛰기로 생기는 8·888은 클라이언트가 직접 보내지 않음 (11/23 7번 결정)
  - 건너뛰기로 서버가 채움 (프론트는 null): 9번 → 8 (6번 "형제자매 없음", v1.1), 11·12·13번 → 8, 15번 → 8, 16번 → 888. 프론트가 이 8·888을 직접 보내면 모두 보기 범위 밖이라 **422**. 단 9번은 8이 보기 안이라, 6번이 8인데 9번에 어떤 값이든 오면 보기 범위가 아니라 건너뛰기 위반으로 **422** `SURVEY_FIELD_INVALID`
  - 사용자가 고른 보기라 **그대로 보냄**: 6번 형제자매 없음 `8`(→ 9번은 숨겨서 null, v1.1), 9번은 6번에서 형제자매가 있을 때만 물음, 17·18번 사용한 적 없음 `8`, 11번 전혀 `1`, 15번 지금은 안 피움 `3`
  - `alcohol_ever = 1` → alcohol_frequency·alcohol_amount·binge_frequency = 8
  - `alcohol_frequency = 1` → alcohol_amount·binge_frequency = 8
  - `smoking_lifetime = 3` → smoking_current = 8, cigarettes_per_day = 888
  - `smoking_current = 3` → cigarettes_per_day = 888
- 건너뛸 조건인데 값을 보냄(예: `alcohol_ever = 1`인데 `alcohol_frequency = 4`) → **422** `"술을 1잔 이상 마셔 본 적이 없으면 음주 횟수는 보낼 수 없어요."` (서버가 조용히 덮어쓰지 않음, 프론트 버그를 드러내기 위함)
- **보내면 안 되는 문항에 값이 왔을 때 두 갈래** (11/23 여현지 리뷰)
  - 앞 답 때문에 **비해당**이 된 문항 (건너뛰기) → **422** `SURVEY_FIELD_INVALID` (위 줄)
  - 이번 설문에서 **안 묻는** 문항 (WEEKLY의 키, 가족력, `ask_when_applicable: false`인 10, 13, 14, 16번) → **무시하고 직전 값 복사**. 10, 14번을 복사하면 11, 15, 16번 건너뛰기도 복사한 값 기준으로 판단
- 해당자인데 값이 빠짐(예: `alcohol_frequency = 5`인데 `alcohol_amount = null`) → **422** `"한 번에 마시는 양을 골라 주세요."`
- 문항별 전체 문구·검사 순서(형식 422 → 버전·순서 409 → 성별 422 → 문항 번호 순 422, 첫 에러 하나만)는 3-1 구현 PR에서 코드 상수와 같이 정리 (11/23 최현영 목록)
- **문항 규칙 위반 422(`SURVEY_FIELD_INVALID`)에는 어느 문항인지 최상위 `field`를 같이 줌** (형식 오류는 FastAPI 기본 422라 `detail`이 배열이고 최상위 `field` 없음) → 프론트가 문구를 해석하지 않고 그 문항으로 이동 (11/23 여현지 리뷰)
  ```json
  { "detail": "한 번에 마시는 양을 골라 주세요.", "code": "SURVEY_FIELD_INVALID", "field": "alcohol_amount" }
  ```
  - 성별 조건(21번) 422도 같은 모양, `field: "is_pregnant"`. `code`·`field`는 1장 `AppError` 규칙으로 내려줌 (3-1 구현 때 `field` 추가)
- WEEKLY의 `binge_frequency`·`cigarettes_per_day` (survey-mapping.md 재설문 규칙): 직전에 비해당(8 / 888)이었는데 이번 답으로 해당되면(예: 비흡연 → 매일 흡연) 다시 받음 → 빠지면 422 `SURVEY_FIELD_INVALID` + 그 문항 `field` (직전 설문과 비교하지만 프론트가 그 문항으로 이동해야 해서 문항 오류로 통일하는 예외). 이번 답으로 비해당이 되면 8 / 888 자동 저장. 그 외엔 직전 값 복사
  - 프론트는 직전 값을 따로 조회하지 않고, 3-6 `kind=WEEKLY` 응답의 `ask_when_applicable`로 다시 물을지 앎
  - `ask_when_applicable: false`인 문항에 값이 오면: 이번 답으로 해당이면 **무시하고 직전 값 복사**(안 묻는 문항과 같음), 이번 답으로 비해당이면 건너뛰기 위반이라 **422**. 판단은 요청에 온 플래그가 아니라 **서버가 직전 행으로 다시** 함 (11/23 최현영 리뷰)
- 나이는 이 행의 `created_at`(KST) 기준 만 나이로 계산 (survey-mapping.md)

**공통 규칙**
- `survey_version`이 서버의 현재 버전과 다르면 **409** `code: SURVEY_VERSION_MISMATCH` `"설문 문항이 바뀌었어요. 다시 불러올게요."` → 프론트가 3-6을 다시 받아 화면을 새로 그림 (11/23 7번 결정)
- 409 세 가지는 프론트 처리가 달라서 문구가 아니라 `code`로 가름 (1장 에러 code 목록)

**WEEKLY·EDIT 추가 규칙**
- ONBOARDING 행이 없으면 **409** `code: ONBOARDING_REQUIRED` `"가입 설문을 먼저 해 주세요."` → S-06으로
- ONBOARDING을 두 번 보내면 **409** `code: ONBOARDING_ALREADY_DONE` → 홈으로 `"가입 설문은 이미 했어요. 바뀐 내용은 마이에서 고쳐 주세요."` (고치기는 3-4)
- (WEEKLY만) 안 묻는 문항은 클라이언트가 보내도 무시하고 직전 행에서 복사 (위 표). EDIT는 21문항을 다 받으므로 복사 없음

**처리 순서 (한 트랜잭션)**
1. 검사 → 건너뛰기 코드 채움 → (WEEKLY) 직전 값 복사 → `health_profiles` 저장
2. 예측 서비스 호출 (FastAPI 안에서 바로 추론, REQ-PRED-001) → 질환별 `risk_predictions` 저장. 진단 "예"인 질환은 예측 행을 만들지 않음. **`is_pregnant = true`면 두 질환 모두 예측 안 함** (모델이 임신부를 빼고 학습)
   - 유효한 검진 수치가 있으면 같은 질환에 **모델 점수 행(MODEL) + 기준표 판정 행(CHECKUP_CRITERIA) 둘 다** 저장 (11/19 데이터팀 ERD 요청 ②)
   - 진단 "예"·나이 범위 밖이라 모델 행이 없는 질환도 **기준표 행은 저장** (12/1, 혈압 190/115를 넣어도 아무 말이 없던 문제). 임신 중만 기준표 행도 없음 (5-0)
3. 예측 실패 시 설문은 저장하고 응답의 `predictions`를 빈 배열 + `prediction_error: true`로 줌 (설문을 다시 받게 하지 않기 위함) → 화면 "다시 계산" 버튼은 5-5

> 2번 예측 호출의 세부(입력 변환·검진 수치 기준표·응답 상세)는 **5장 예측 API(명세·학습 장성은 / 서빙 구현 최현영)** 와 맞춤

**응답 201**
```json
{
  "health_profile": {
    "id": 31,
    "kind": "ONBOARDING",
    "survey_version": "v1.3",
    "height_cm": 172.5,
    "weight_kg": 78.2,
    "waist_cm": null,
    "...": "요청 필드 전부 + 서버가 채운 코드",
    "smoking_current": 8,
    "cigarettes_per_day": 888,
    "created_at": "2026-11-19T10:40:00+09:00"
  },
  "predictions": [
    { "id": 51, "disease": "DIABETES", "method": "MODEL", "score": 34, "level": "CAUTION" },
    { "id": 52, "disease": "HYPERTENSION", "method": "MODEL", "score": 21, "level": "LOW" }
  ],
  "managed_diseases": [],
  "skipped_reason": null,
  "prediction_error": false
}
```
- `managed_diseases`: 진단 "예"라서 예측 안 한 질환 → S-09 "관리 중" 카드
- `method`: `MODEL`(설문 모델) / `CHECKUP_CRITERIA`(검진 수치 기준표, 이때 `score`·`model_version`은 null) — 데이터팀 ERD 요청 중. 검진 수치가 있으면 한 질환에 두 행이 같이 옴
- `skipped_reason`: 예측을 아예 안 했을 때 이유 (`PREGNANT` / `AGE_OUT_OF_RANGE`) → S-09에서 일반 안내
- 프론트는 받은 뒤 S-09로 이동해 예측 상세(5장)를 조회

### 3-2. 최근 설문 조회 `GET /api/v1/health-profiles/latest`
S-11 재설문 기본값 채우기, S-27 마이
- 응답 200: 3-1의 `health_profile`과 같은 형태
- 설문이 없으면 **404** `"아직 설문 기록이 없어요."` → 프론트는 S-06으로 보냄

### 3-3. 설문 이력 `GET /api/v1/health-profiles?kind=WEEKLY&limit=20&cursor=`
- `kind` 생략 시 전체. 응답은 공통 목록 형식. 각 항목은 `id, kind, weight_kg, waist_cm, created_at`만(가벼운 목록), 상세는 3-5
- 응답 시각 최신순, 같은 시각이면 나중에 넣은 것 먼저. `limit` 1~50(기본 20). 커서는 마지막 행의 id
- 내 설문이 아니거나 없는 id를 커서로 보내면 처음부터가 아니라 **404** `"설문 기록을 찾을 수 없어요."` (4-2와 같음)

### 3-4. 마이에서 설문 고치기 `POST /api/v1/health-profiles` `kind: "EDIT"` ⚕️
마이(M18·S-27) "고치기" → 화면 `/survey/edit` (3-2로 답을 미리 채운 목록에서 누른 줄만 펼쳐 고침, 12/24) · **정할 것 1번 11/26 확정** (현영·현지·지연)
- 행을 고치지 않고 **새 행을 쌓는 원칙** 그대로 (예측 이력의 `health_profile_id`가 가리키는 값이 바뀌면 안 됨)
- 재설문(WEEKLY)에서 안 묻는 키, 가족력까지 **21문항 전부** 받음. 요청 모양, 검사(건너뛰기, 성별, 범위)는 ONBOARDING과 같음 (숨겨지는 문항은 null → 서버가 8/888, 사용자가 고른 보기 8은 그대로)
- 가입 설문 뒤에만: 없으면 **409** `ONBOARDING_REQUIRED`. `SURVEY_VERSION_MISMATCH`는 3-1과 같음. EDIT를 여러 번 해도 됨
- 저장하면 예측도 다시 함 (키가 바뀌면 BMI·위험도가 바뀜) → 응답은 3-1과 같고, 화면은 가입 설문처럼 S-09로. 예측 실패면 S-09 다시 계산(5-5)
- 다음 WEEKLY는 이 행 값을 복사함 (고친 키·가족력이 이어짐)
- 재설문 주기(알림·주차 계산)에는 **안 셈**: 주기는 마지막 ONBOARDING·WEEKLY 기준 (지연 11/26). 대신 관리 지수 추이(7-1)에는 점으로 들어가고 `survey_kind: "EDIT"`로 "수정" 표시
- 3-3 이력에서 `kind=WEEKLY`로 거르면 EDIT는 빠짐

### 3-5. 설문 한 건 `GET /api/v1/health-profiles/{id}`
- 응답 200: `health_profile` 형태. 남의 것이거나 없으면 **404** `"설문 기록을 찾을 수 없어요."`

### 3-6. 설문 문항 정의 `GET /api/v1/health-profiles/questions?kind=ONBOARDING`
S-06, S-11, `/survey/edit` · 로그인 필요 · **11/23 7번 결정으로 확정 (P2 아님)**
- 문항 문구·보기·저장값·건너뛰기 조건의 **기준은 서버 상수 한 곳**, 이 API가 그대로 내려줌 → 학습 코드(survey-mapping.md)와 어긋나지 않게
- 프론트는 같은 JSON 모양 상수로 먼저 시작하고, **S-11(주간 재설문) 구현 전에 이 API fetch로 바꿈** (그전까지 규칙이 두 곳이라 오래 두지 않음)
- 대응표 코드가 바뀌면 `survey-mapping.md` + 서버 상수를 **같은 PR**에서 고치고 `survey_version`을 올림 (형식은 ERD와 같은 `v1.0` → `v1.1`, 409 비교는 문자열 그대로)
- 질문 문장, 보기, 건너뛰기 조건이 바뀌어 답의 뜻이 달라질 때도 `survey_version`을 올림 (v1.1 형제자매 없음 → 9번 건너뜀, v1.2 제9기 조사표 문구, v1.3 14, 15번 "일반담배"와 17번 제품 예시로 둘을 구분). `help` 문구만 바뀌면 그대로 (아래 `help` 설명)
- 담당: 문항 정의 내용 장성은(대응표 담당) / 서버 상수 위치·3-1 검사·건너뛰기 로직은 3-1 구현 담당과 함께

**문항 타입**
| type | 쓰는 문항 | 추가 필드 |
|---|---|---|
| `SINGLE` | 가족력·음주·흡연 등 보기 고르기 | `options: [{label, value}]` |
| `NUMBER` | 키·몸무게·허리둘레·하루 흡연량 | `min`, `max`, `unit`, `step`, `required` (범위는 3-1 입력 규칙 표와 같은 값) |
| `BOOLEAN` | 고혈압·당뇨 진단, 임신 | `options: [{"label": "예", "value": true}, {"label": "아니요", "value": false}]` — 다른 타입처럼 **서버가 내려줌** (프론트 고정값 없음) |

**공통 필드**
- `skip`: `[{when, fields}]` — 이 문항 값이 `when`이면 `fields` 문항은 화면에서 건너뛰고 null로 보냄 (3-1 건너뛰기 처리와 같은 규칙)
- `only_for`: `"FEMALE"` 등 성별 조건. 없으면 모두에게 물음 (예: `is_pregnant`)
- `text`: 기본 문구 (모든 문항에 있음). `text_by_gender`: 성별마다 문구가 다를 때 `{ "MALE": "...", "FEMALE": "..." }` → 사용자 성별 값이 있으면 이걸, 없으면 `text`를 씀 (예: 13번 폭음 남 7잔 / 여 5잔)
- `help`: 질문 아래 보조 설명 (선택). 없으면 안 보여줌. 지금은 3번 `waist_cm`(재는 위치 안내, 그림 대신 11/30 팀 합의)·12번 `alcohol_amount`(캔맥주 환산은 국건영 제9기 조사표 기준, 장성은 확정 12/1 v1.2) 두 개. 표시용 문구라 바뀌어도 `survey_version`은 그대로
- **사용자 성별은 `users.gender`** (`"MALE"` / `"FEMALE"`): 가입 응답(2-1)의 `user.gender` 또는 내 정보 `GET /api/v1/users/me`(2-5)의 `gender`로 받음. `only_for`·`text_by_gender`의 키와 같은 값
- `ask_when_applicable` (**`kind=WEEKLY`에서만**): 서버가 사용자의 직전 행을 보고 채움. `true`면 직전에 비해당(8 / 888)이었다는 뜻 → 이번 답으로 해당되면 물음. `false`면 해당돼도 묻지 않음(서버가 직전 값 복사). 13·16번에 붙음. 10·14번은 직전 답이 다시 바뀔 수 없는 값(10번 2 "있다", 14번 2 "5갑 이상")일 때만 `false`가 붙고, 물을 때는 키가 없음 (12/4 팀 결정) → 직전 프로필 조회 API는 따로 만들지 않음
- `kind=ONBOARDING`은 설문 프로필이 없어도 **정상 200** (S-06 가입 설문이 바로 이 호출, `ask_when_applicable` 없음)
- `kind=EDIT`는 ONBOARDING과 **같은 21문항·같은 `survey_version`** (`kind` 값만 `EDIT`), `ask_when_applicable` 없음. 가입 설문 전이면 아래 WEEKLY와 같은 409
- 가입 설문(ONBOARDING) 없이 `kind=WEEKLY`·`kind=EDIT`를 부르면(WEEKLY는 직전 행이 없어 `ask_when_applicable`을 못 채우고, EDIT는 고칠 설문이 없음) → 3-1과 같은 **409** `code: ONBOARDING_REQUIRED` `"가입 설문을 먼저 해 주세요."` (프론트는 같은 code로 S-06 이동)
- WEEKLY는 재설문에서 묻는 문항만 내려줌 (survey-mapping.md "재설문: 물음"). 응답이 사용자마다 달라서(`ask_when_applicable`) **캐시하지 않음**, ONBOARDING은 `survey_version`이 같으면 캐시해도 됨
- `questions` 배열 순서 = 화면 순서, `options` 배열 순서 = 보기 순서
- 필수 여부: 11·12·13·15·16번은 상위 답에 따라 묻는 조건부 문항이라 `skip`으로 정해짐 (`required`는 NUMBER에만)

```json
{
  "survey_version": "v1.3",
  "kind": "WEEKLY",
  "questions": [
    { "no": 2, "field": "weight_kg", "text": "몸무게를 알려 주세요.",
      "type": "NUMBER", "min": 25.0, "max": 300.0, "step": 0.1, "unit": "kg", "required": true },
    { "no": 10, "field": "alcohol_ever", "text": "지금까지 술을 1잔 이상 마셔 본 적이 있나요?",
      "type": "SINGLE", "options": [{"label": "없다", "value": 1}, {"label": "있다", "value": 2}],
      "skip": [{"when": 1, "fields": ["alcohol_frequency", "alcohol_amount", "binge_frequency"]}] },
    { "no": 13, "field": "binge_frequency",
      "text": "한 번에 많이 마시는 날이 얼마나 되나요?",
      "text_by_gender": { "MALE": "한 번에 7잔 이상 마시는 날이 얼마나 되나요?", "FEMALE": "한 번에 5잔 이상 마시는 날이 얼마나 되나요?" },
      "type": "SINGLE", "options": [{"label": "전혀 없음", "value": 1}, "..."], "ask_when_applicable": true },
    { "no": 21, "field": "is_pregnant", "text": "지금 임신 중인가요?", "type": "BOOLEAN", "only_for": "FEMALE",
      "options": [{"label": "예", "value": true}, {"label": "아니요", "value": false}] }
  ]
}
```
- 문구·보기는 예시. 실제 내용은 survey-mapping.md 기준으로 장성은이 채움

---

## 4. 검진 수치 — `checkup_records`
S-07(직접 입력), S-08(결과지 인식, P2) · REQ-PROF-002·003

### 4-1. 저장 `POST /api/v1/checkup-records` ⚕️
```json
{
  "checked_on": "2026-05-10",
  "systolic_bp": 134,
  "diastolic_bp": 86,
  "fasting_glucose": 108,
  "waist_cm": 91.0,
  "triglyceride": 162,
  "hdl_cholesterol": 44,
  "hba1c": 5.8,
  "source": "MANUAL"
}
```
| 필드 | 규칙 |
|---|---|
| checked_on | 필수. 오늘(KST) 이후 날짜 불가 → 422 |
| systolic_bp | 60~260 또는 null |
| diastolic_bp | 30~160 또는 null. 둘 다 있으면 수축기 > 이완기 아니면 422 |
| fasting_glucose | 40~600 또는 null |
| waist_cm | 40.0~200.0 또는 null |
| triglyceride | 20~2000 또는 null (mg/dL) — **ERD 추가 요청 중** |
| hdl_cholesterol | 10~150 또는 null (mg/dL) — **ERD 추가 요청 중** |
| hba1c | 3.0~15.0 또는 null (%) — **ERD 추가 요청 중** |
| source | `MANUAL`(기본) / `OCR` (4-6 결과지 인식으로 채운 값) |
| 공통 | 수치 중 **최소 1개** 필요 → 없으면 422 `"검진 수치를 하나 이상 입력해 주세요."` |

- 저장 후 최근 설문 + 이 검진 기록으로 **예측을 다시 계산**(5장, `checkup_record_id` 채움)
  - 모델 점수 행(`MODEL`)은 항상 저장하고, 검진 수치가 있는 질환은 **기준표 판정 행(`CHECKUP_CRITERIA`)을 하나 더 저장** (정할 것 9번)
  - "관리 중"은 설문에서 진단 "예"일 때만 씀. 검진 수치가 기준 범위여도 "관리 중"으로 바꾸지 않음
- `source`: `MANUAL`(기본, 생략 가능) / `OCR`(4-6으로 채운 값을 사용자가 확인해 저장할 때 화면이 보냄, 12/12)
- 응답 201: `{ "checkup_record": { 저장된 행 }, "predictions": [...], "managed_diseases": [...], "skipped_reason": null, "prediction_error": false }` (예측 필드는 3-1과 같음)
- `prediction_error: true`면 검진은 저장됐고 예측만 실패 → S-07 안내 "검진을 다시 저장하면 다시 계산돼요" (5-5 다시 계산은 3-1 실패용)
  - 다시 예측은 **최근 설문 + 지금 가장 최근 검진(검진 날짜 기준)**으로 함. 예전 날짜 검진을 넣으면 기준표 행은 더 최근 검진으로 판정됨
  - 설문이 아직 없으면 검진만 저장하고 `predictions: []` → 나중에 3-1을 저장할 때 이 검진을 읽어 같이 판정
  - 검진 저장으로 같은 설문에 `MODEL` 행이 다시 생기므로, 5-3의 `previous`·`changed_inputs`는 **이전 설문**의 `MODEL` 행과 비교 (같은 설문끼리는 변화가 없어 보여서)
- 422 문구: 날짜가 오늘 이후 `"검진 날짜는 오늘 이후로 입력할 수 없어요."` / 혈압 `"수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요."` / 수치 없음 위 문구. 검사 순서: 날짜 → 혈압 → 최소 1개, 첫 위반 하나만
- 화면 표현은 "진단"이 아니라 "수치가 고혈압 범위예요, 병원 확인을 권해요" (S-09)

### 4-2. 목록 `GET /api/v1/checkup-records?limit=20&cursor=`
- `checked_on` 최신순 (같은 날이면 나중에 넣은 것 먼저). `limit` 1~50
- 응답 `{ "items": [ 행 ], "next_cursor": 12 | null }`. 커서는 마지막 행의 id, 다음 페이지는 (검진 날짜, id)가 그 행보다 앞선 것
- 남의 기록 id를 커서로 보내면 404

### 4-3. 한 건 `GET /api/v1/checkup-records/{id}`
- 행 모양: `{ "id", "checked_on", "systolic_bp", "diastolic_bp", "fasting_glucose", "waist_cm", "triglyceride", "hdl_cholesterol", "hba1c", "source", "created_at", "updated_at" }`
- 남의 것이면 404 `"검진 기록을 찾을 수 없어요."` (4-4·4-5도 같음)

### 4-4. 수정 `PATCH /api/v1/checkup-records/{id}`
- 보낸 필드만 바꿈, 규칙은 4-1과 같음(수정 후에도 최소 1개). `updated_at` 갱신
- 수정해도 **지난 예측 행은 그대로** 두고(`input_snapshot`에 당시 값이 있음), 이 기록이 가장 최근 검진이면 예측을 새로 한 번 계산
- 수치에 null을 보내면 그 값을 지움. `checked_on`에 null이면 422 `"검진 날짜를 입력해 주세요."`, `source`는 못 바꿈
- 응답 200: 4-1과 같은 모양. **수정 전이나 후에** 가장 최근 검진이면 다시 예측 (가장 최근 검진의 날짜를 예전으로 옮기면 다른 기록이 최근이 되므로), 아니면 `predictions: []`

### 4-5. 삭제 `DELETE /api/v1/checkup-records/{id}` → 204
- 이 기록을 참조한 `risk_predictions.checkup_record_id`는 null로 (FK `ON DELETE SET NULL` 필요 → **정할 것 2번**)
- 지운 기록이 가장 최근 검진이었으면 남은 최근 검진으로 다시 예측 (남은 검진이 없거나 1년이 지났으면 기준표 행 없이 → 5-2에서 지난 판정이 안 보임)

### 4-6. 결과지 인식 (REQ-PROF-003, 12/12 김지연)
S-07 "사진으로 입력" · REQ-PROF-003, REQ-NFR-010

요즘 결과지는 국민건강보험 앱(건강in) 등에서 **PDF**로 받는 경우가 많아서 사진과 PDF 둘 다 받음 (12/12)

흐름 : 사진이나 PDF 올리기(4-6-1, 202) → 워커가 읽음 → SSE `task` 이벤트(`CHECKUP_OCR`) → 읽은 값 받기(4-6-2) → 화면이 칸을 채우고 사용자가 원본과 비교해 고친 뒤 4-1로 저장(`source: "OCR"`). **읽은 값은 DB에 저장하지 않음** (사용자가 확인한 값만 4-1로 저장)

#### 4-6-1. 사진이나 PDF 올리기 `POST /api/v1/checkup-records/ocr` → 202 / 413 / 422 / 429 / 503
- `multipart/form-data`, `image` 필수 (PDF도 같은 이름). jpg / png / webp / **pdf**, 최대 10MB (10-1과 같음). 아이폰 HEIC는 iOS가 jpg로 바꿔 올림. 형식이 아니거나 열 수 없는 파일은 422 `"jpg, png, webp 사진이나 PDF만 올릴 수 있어요."`, 크기 초과 413 `"파일은 10MB까지 올릴 수 있어요."`
- `pdf_password` 선택 (12/26) : 비밀번호가 걸린 PDF를 열 때만. 128자까지(넘으면 422, 응답에 넣은 값은 싣지 않음). Redis `ocr:pw:{task_id}`에 사진과 같이 10분만 두고 워커가 결과를 쓰면 바로 지움. DB, 큐 메시지, 로그에 남기지 않음
- 형식별 픽셀 상한 (12/26) : PNG 1,000만, WebP 500만, 프로그레시브 JPEG 1,250만, 일반 JPEG 6,000만. 헤더만 보고 거절하고, 넘으면 422 `"사진이 너무 커요. 더 작은 사진을 골라 주세요."`. 형식과 상관없이 6,000만을 넘으면 422 `"jpg, png, webp 사진이나 PDF만 올릴 수 있어요."`
- PDF는 서버(API)가 파일 앞부분(`%PDF-`)만 확인하고 그대로 둠. 여는 건 워커 (비밀번호 걸린 PDF도 워커가 알려 줌, 4-6-2 `reason`)
- 하루 횟수 : 사용자당 KST 하루 10번. 넘으면 429 `"오늘 결과지 인식은 10번까지 할 수 있어요. 직접 입력해 주세요."` + `code: CHECKUP_OCR_DAILY_LIMIT` (CLOVA OCR과 LLM 비용 보호). 큐 등록 실패(503)는 세지 않음
- 처리
  1. 사진은 열어 EXIF 방향을 적용하고, 긴 변이 2,000px보다 크면 줄인 뒤 jpg로 다시 저장 (GPS 같은 EXIF가 빠짐). PDF는 그대로
  2. **파일은 Redis `ocr:img:{task_id}`에 10분만** 둠. 결과지에는 이름, 주민번호, 연락처가 있어서 R2나 디스크에 남기지 않음. 워커가 결과를 쓰거나 3번 다 실패하면 바로 지움 (CLOVA 실패 재시도 때 다시 읽어야 해서 읽은 직후엔 안 지움). 늦어도 10분
  3. `ocr:a:{task_id}`에 `{user_id, status: PENDING}`(10분)을 두고 `TaskMessage(task_type = CHECKUP_OCR, user_id, target_id = 0)`을 `ai:tasks`에 등록 (메시지에 사진 없음)
  4. 큐 등록 실패면 503 `{ "detail": "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요." }`, 둔 키를 지우고 횟수를 되돌림
- 응답 202 `{ "task_id": "...", "status": "PENDING" }`

#### 4-6-2. 읽은 값 받기 `GET /api/v1/checkup-records/ocr/{task_id}` → 200 / 404
- 지났거나(10분) 남의 `task_id`면 404 `"결과를 찾을 수 없어요. 사진을 다시 올려 주세요."`
```json
{
  "task_id": "...",
  "status": "COMPLETED",
  "values": {
    "checked_on": "2026-11-20", "systolic_bp": 134, "diastolic_bp": 86, "fasting_glucose": 108,
    "waist_cm": 91.0, "triglyceride": 162, "hdl_cholesterol": 44, "hba1c": 5.8
  },
  "needs_check": ["hba1c"],
  "found_count": 8,
  "reason": null
}
```
| 필드 | 값 |
|---|---|
| `status` | `PENDING` / `COMPLETED` / `FAILED`(워커 3번 실패, 화면은 "사진을 읽지 못했어요. 다시 올리거나 직접 입력해 주세요.") |
| `values` | 4-1 요청과 같은 이름. 결과지에서 못 찾았거나 4-1 범위 밖이면 null (**추정해서 채우지 않음**). `PENDING`, `FAILED`면 null |
| `needs_check` | 화면이 "원본과 한 번 더 확인해 주세요"로 강조할 칸. 정규식과 LLM 값이 다르거나 한쪽만 찾은 칸. 정규식이 값을 읽은 항목 줄에 범위 안 후보 숫자가 2개 이상인 칸도 둘이 같아도 넣음 (정정 발급의 취소값, 최종값 등. 혈압은 범위에 맞는 "134/86" 쌍 개수로 셈). 이전 결과 열이 있는 종합검진 표는 숫자가 둘인 게 정상이라 이 규칙에서 뺌 (정정, 취소, 수정 발급 같은 말이 있으면 다시 적용) |
| `found_count` | 읽은 칸 수 (0이면 화면은 "결과지에서 수치를 찾지 못했어요. 직접 입력해 주세요.") |
| `reason` | 읽지 못한 까닭이 정해져 있을 때만. `PDF_LOCKED` : 비밀번호가 걸린 PDF인데 비밀번호 없이 올림 → 화면이 비밀번호 칸을 보여 주고 같은 파일을 `pdf_password`와 다시 올림. `PDF_WRONG_PASSWORD` : 넣은 비밀번호로 안 열림 → 비밀번호 칸에 "비밀번호가 맞지 않아요. 다시 확인해 주세요." (12/26). `PDF_UNREADABLE` : 글자가 깨진 PDF라 수치를 못 찾음 (화면 "이 PDF는 글자를 꺼낼 수 없게 만들어져 있어요. 수치 표가 있는 쪽을 캡처해서 한 장씩 올려 주세요."). 그 밖엔 null |

#### 4-6-3. 워커 처리 `CHECKUP_OCR` (API 아님)
1. `ocr:img:{task_id}`를 읽음. 없으면(10분 지남) `ocr:a`를 지우고 `FAILED` 발행 → 4-6-2는 404
2. 글자와 좌표 얻기
   - 사진 : **CLOVA OCR**(General)
   - **텍스트 PDF**(건강in 등에서 받은 것) : OCR 없이 PDF 안의 글자와 좌표를 그대로 꺼냄 (PyMuPDF, 더 정확하고 CLOVA 비용 없음). 앞 20쪽까지 (종합검진은 수치가 6쪽, 14쪽처럼 흩어져 있음)
   - **글자가 깨진 쪽** : 화면엔 멀쩡해도 폰트의 글자 대응표가 빠져 꺼내면 엉뚱한 글자가 나오는 쪽 (실제 병원 종합검진 PDF에서 확인, 복사해 붙여도 깨짐). 한글, 영숫자, 기호 비율로 알아보고 버림. 남은 쪽에서 아무것도 못 찾으면 `reason: PDF_UNREADABLE` (쪽마다 OCR은 비용 때문에 안 함). 하루 횟수는 그대로 셈 (LLM은 안 부름)
   - **스캔 쪽**(글자가 거의 없고 그림만) : 쪽마다 따로 판정해서, 앞 3쪽 안의 스캔 쪽만 그림으로 바꿔 CLOVA (글자 쪽과 섞인 PDF도 둘 다 읽음). 깨진 쪽이 있는 PDF는 OCR 안 함. 그림은 긴 변 3,000px 아래로
   - 비밀번호 걸린 PDF : `ocr:pw:{task_id}`의 비밀번호로 엶. 없으면 `COMPLETED` + `reason: PDF_LOCKED`, 안 열리면 `PDF_WRONG_PASSWORD` (둘 다 하루 횟수는 되돌림)
   - 표는 열 단위로 읽힐 수 있어서 **y좌표로 같은 줄끼리 묶어** 줄을 복원함 ("공복혈당 108 mg/dL <100"). 사진이 기울었으면 글자 상자 각도의 가운데값만큼 좌표를 먼저 바로 세움 (사진은 그대로, CLOVA도 한 번). 쪽이 바뀌면 다른 줄
3. **마스킹** (REQ-NFR-010) : 성명, 주민등록번호, 연락처, 주소, 수검자 번호 줄과 주민번호, 전화번호 꼴(구분자 없이 붙은 13자리, 010 번호, 띄어 쓴 `900101 1234567`, `010 1234 5678` 포함)은 LLM 전에 지움. 라벨 없는 머리말 이름("홍길동 님의 건강검진 결과", "검진결과홍길동님", "홍길동 귀하")이 있는 줄도 `님`, `귀하`로 알아보고 통째로 뺌 (검진일 조각만 남김). 결과지 머리말처럼 "성명 … 생년월일 … 검진일 …"이 한 줄이면 줄은 빼되 **검진일 조각만** 남김 (생년월일은 안 남김). **알려진 한계** : 라벨도 `님`, `귀하`도 없이 이름만 있는 줄(`홍길동 2026.11.20`)은 숫자가 있어서 LLM까지 감. 규칙으로 이름을 가려내기 어려워 방식은 기능 동결 뒤에 정함 (#392 CodeRabbit)
4. **정규식 후보** : 항목 이름 사전(혈압, 공복혈당, 허리둘레, 중성지방, HDL, 당화혈색소, 검진일)으로 줄에서 값을 뽑음. 참고치 열(`<100`, `< 100`, `90 미만`, `70 ~ 99`, `70-99`)은 값으로 안 씀. `현재결과 이전결과 참고치`가 나란히 있으면 이름 바로 뒤 첫 숫자(현재결과). 혈압은 이름 있는 줄에서 못 찾으면 이름 없는 "134 / 86 mmHg" 줄도 봄 (공단 결과지, 그런 값이 하나뿐일 때만)
5. **LLM 형식 맞춤** (하이쿠, 멘토링 11/17) : 마스킹된 줄 중 숫자가 있는 줄과 검사 이름, 표 머리글(결과, 참고)이 있는 줄만 보고 `values` 8칸 JSON을 채움 (이름과 값이 다른 줄에 있는 표 때문. 그래서 "판정결과 : 고혈압 의심" 같은 소견 줄도 갈 수 있음. 이름, 연락처, 주민번호는 3번 마스킹에서 이미 빠짐) (이전결과 말고 현재결과). 없는 칸은 null
6. **숫자 대조** : LLM 값이 마스킹된 원문 숫자에 없으면 그 칸은 LLM 값을 버림 (챗봇 OUT-2와 같은 생각). 날짜는 원문의 날짜 꼴(`2026.11.20`, `2026-11-20`, `2026년 11월 20일`)과 대조
7. **합치기** : 둘 다 같으면 그 값. 다르면 숫자 대조를 통과한 LLM 값을 쓰고 `needs_check`에 넣음. LLM이 못 찾은 칸만 정규식 값 (벤치 : 정규식 먼저 0.923 → LLM 먼저 1.000, `oz-final/docs/bench/ocr/README.md`)
8. **범위 검사** : 4-1 범위와 날짜(오늘 이후 불가), 수축기 > 이완기. 밖이면 null
9. 결과를 `ocr:a:{task_id}`(10분)에 쓰고 사진 키를 지운 뒤 `ai:results` 발행. LLM 호출은 `llm_usage_logs`(`feature = CHECKUP_OCR`). 원문 글자, 읽은 수치는 로그에 안 남김 (몇 칸 읽었는지, 단계별 ms만)
- LLM이 실패하면(응답 모양 오류, 시간 초과, 요청 오류) 정규식 값만으로 결과를 냄 (정규식이 읽은 칸은 모두 `needs_check`). CLOVA가 실패하면 워커 재시도 3번 뒤 `FAILED`
  - LLM은 **재시도 없이** 바로 정규식 값으로 넘어감 (AGENTS.md 5장 재시도 3번의 예외). 사용자가 화면에서 기다리고 있고(화면은 1분에 끊음) 정규식 값이 이미 있어서, 다시 부르는 시간보다 바로 보여 주고 확인받는 쪽을 택함 (#382 현지 리뷰)

---
## 5. 예측·습관 시뮬레이션 — 명세·학습 장성은 / 서빙 구현 최현영
S-09(예측 결과), S-10(습관 시뮬레이션) · REQ-PRED-001~004 · 근거: 데이터셋 진행 상황, survey-mapping.md, erd.dbml
> 모든 응답은 "관리 지수 참고값" (화면 이름 혈당 관리 지수, 혈압 관리 지수. 12/14 "위험도"에서 바꿈, 복지부 비의료 건강관리서비스 가이드라인 2차 20쪽). "진단", "발병 확정" 표현 금지 (C-01)

### 5-0. 예측 서비스 (API 아님, 3-1·4-1·4-4에서 호출)
`predict(user, health_profile, checkup_record | None) -> list[RiskPrediction]`

**처리 순서**
1. 나이(`health_profile.created_at` 기준 만 나이)가 30~69세 밖 → 두 질환 모두 모델 행 없음, `skipped_reason = AGE_OUT_OF_RANGE`
2. `is_pregnant = true` → 두 질환 모두 행 없음(기준표 행도), `skipped_reason = PREGNANT`
3. 진단 "예"인 질환 → 모델 행 없음, `managed_diseases`에 넣음
4. 나머지 질환 → 모델 행(`MODEL`) 저장
5. 유효한 검진 수치로 판정이 되면 같은 질환에 기준표 행(`CHECKUP_CRITERIA`) 추가 저장 (5-1). **1·3번처럼 모델 행이 없는 질환도 저장** (12/1 팀 결정: 넣은 검진 수치에 맞는 말은 누구에게나). 임신 중(2번)만 제외: 임신 중엔 혈당·혈압 판단 기준이 따로 있어 성인 기준 "정상"이 틀린 안심이 될 수 있음

**모델 행 (`method = MODEL`)**
| 필드 | 규칙 |
|---|---|
| score | 모델 확률 × 100, 0.5 올림 정수 0~100 (model.py `to_score`: floor(확률 × 100 + 0.5), 파이썬 round 아님) |
| level | `LOW` / `CAUTION` / `HIGH`. 두 질환 같은 기준: score 30 미만 `LOW` / 30–59 `CAUTION` / 60 이상 `HIGH` (11/24 확정, 학습 세트 out-of-fold 점수로 정함). 판정은 반올림한 score로 함 (확률 0.296 → score 30 → `CAUTION`, 화면 숫자와 단계가 어긋나지 않게). 30/60을 고른 이유: 점수와 실제 위험 비율이 비슷해서 "같은 점수 = 같은 단계"로 두 질환을 같이 설명할 수 있음. 평가 세트로 확인해도 단계마다 평균 점수와 실제 위험 비율(%)의 차이가 5 안 (단계별 표는 [ml/README](../ml/README.md) 평가). 질환별 같은 비율(하위 50% / 중간 30% / 상위 20%)로 자르면 같은 점수가 질환마다 다른 단계가 되고, 고혈압은 실제 위험 40%대도 `HIGH`가 돼서 쓰지 않음 |
| factors | 저장값은 예측 때 기록용(옛 기준). **응답의 factors는 5-3 조회 때 `input_snapshot.model_inputs`로 다시 계산** (#114, 기준을 바꿔도 예전 행까지 한 번에 맞춤). 후보는 건강 나이와 같은 7문항(`bmi`, `smoking_current`, `alcohol_frequency`, `alcohol_amount`, 그 질환 가족력 3개). 성별·나이는 바꿀 수 없는 값이고 나이 비교는 건강 나이가 따로 보여 줌, 다른 질환 가족력은 v2부터 모델에서 빠져 계수 0 (11/26, 그 전 v1에서는 계수가 작은 음수라 "위험을 낮춤"처럼 보여서 후보에서만 뺐음). 가족력 "모름"(9) 문항은 v4부터 후보에서 뺌 (저장값은 모델 입력이 0, 1이 아닌 값, 조회는 원래 답 9로 찾음. 5-2 health_age와 같음). 항목마다 가감 나이 = 계수 × (내 값 − 같은 성별 평균) ÷ 나이 계수 (BMI는 17–35로 자른 값, 11/30) → **반올림 전 값의 절댓값 큰 순으로 정렬 → `years` = 절댓값 기준 0.5 올림 정수(부호 대칭: +2.5 → +3, −2.5 → −3, to_score의 floor(x + 0.5)와 다름) → 0살은 빼고 앞에서 3개** (반올림 후 정렬하면 같은 살 수가 많아 순서가 흔들림), 양수 `UP` / 음수 `DOWN`. `[{"feature": "bmi", "direction": "UP", "years": 5}]`. 같은 성별 평균은 모델 JSON `means_by_sex` (5-2 `health_age`와 같은 기준이라 요인과 건강 나이가 항상 같은 말을 함). 최종 모델은 로지스틱으로 확정 (11/24, XGBoost와 유의한 차이 없음) |
| model_version | MLflow 등록 이름:버전 (`diabetes_risk:v4`, `hypertension_risk:v4`). v4(12/21): 가족력 모름(9)을 0 대신 그 문항의 "예" 비율로 넣고 다시 학습 (5-0 표), 모름 문항은 요인과 건강 나이에서 가감 0. v3(12/16): 현재 흡연에 궐련형 전자담배(17번)를 합침, 액상형(18번)은 기록만 (prediction-story.md 6절). v2(11/26): 질환마다 다른 질환 가족력 3개를 빼고 입력 9개로 학습, JSON은 12개 틀을 유지하고 그 3개만 계수 0 (v1과 성능 같음, 노트북 셀 22–29, MLflow). 버전이 바뀌면 옛 행은 그 버전 모델 파일(`model_files/archive/`, 이름은 `diabetes_risk_v1.json`처럼 `:` → `_`)로 건강 나이, `years`를 설명하고, 파일이 없으면 null (점수와 설명이 같은 모델, 11/27 지연, 성은, 현영). 배포 모델을 바꿀 때 예전 JSON을 git 기록 그대로 보관 폴더로 옮김(다시 만들면 run id, 평균이 달라짐). 모델 JSON(`app/services/prediction/model_files/`)에 절편, 계수(`coefficients`), 평균(`means`)을 입력 이름 키로, 같은 성별 평균(`means_by_sex`: `MALE`, `FEMALE`마다 건강 나이, 요인 7문항, #118)과 `mlflow_run_id`를 같이 저장. 위험 단계 기준값 30 / 60은 서버 코드 상수 |
| checkup_record_id | null |
| input_snapshot | `inputs`(변환 전: 설문 값 12개 — height_cm, weight_kg, 가족력 6개, alcohol_frequency, alcohol_amount, smoking_current, heated_tobacco(v3부터, v1, v2 행은 마이그레이션 15번이 그 설문 행 값으로 채움) — + sex(users.gender 그대로), age) + `model_inputs`(모델에 넣은 값, 변환 후 12개). 예: `{"inputs": {"height_cm": 172.5, "weight_kg": 78.2, "father_diabetes_history": 1, ..., "smoking_current": 8, "heated_tobacco": 8, "sex": "MALE", "age": 45}, "model_inputs": {"sex": 1, "age": 45, "bmi": 26.3, ...}}` |

**입력 변환**
- 모델 입력 12개: sex, age, bmi(키·몸무게로 계산), 가족력 6개, alcohol_frequency, alcohol_amount, smoking_current
  - v2부터 질환별 모델은 다른 질환 가족력 3개의 계수가 0 → 실제로 점수에 쓰는 입력은 9개. 변환·`input_snapshot.model_inputs`는 그대로 12개
- 변환은 학습 전처리와 같은 함수를 씀 (학습·서빙 따로 짜지 않음)
- 변환 규칙 (11/23 확정, 근거: 입력 변환 실험)

| 입력 | 저장값 | 모델 입력 |
|---|---|---|
| sex | 1 남 / 2 여 (users.gender에서 변환, 대응표) | 그대로 |
| age | 만 나이 | 그대로 |
| 키·몸무게 | cm / kg | bmi = 몸무게 ÷ (키/100)², 소수 첫째 자리 반올림 (features.py `calculate_bmi`의 파이썬 `round(x, 1)` 그대로, 학습도 같은 함수 사용) (키·몸무게는 따로 안 넣음) |
| 가족력 6개 | 0 / 1 / 9 / 8 | 1은 1, 0·8은 0. 9(모름)는 학습 대상에서 그 문항에 예/아니요로 답한 사람 중 "예" 비율 (v4, 12/21: 당뇨 아버지 0.1381, 어머니 0.1497, 형제자매 0.0793 / 고혈압 아버지 0.2415, 어머니 0.2761, 형제자매 0.1012, features.py `UNKNOWN_FAMILY_RATES_BY_VERSION`). v3까지는 9도 0이었고, 옛 버전 행을 다시 계산할 때(5-3 지난번 비교)는 그 행의 버전 규칙을 씀. 두 모델 모두 6개 |
| alcohol_frequency | 1~6 / 8 | 8 → 1, 숫자 그대로 |
| alcohol_amount | 1~5 / 8 | 8 → 0, 숫자 그대로 |
| smoking_current + heated_tobacco | 둘 다 1, 2, 3 / 8 | 둘 중 하나라도 1, 2(지금 매일, 가끔)면 1, 아니면 0 (v3, 12/16. v1, v2는 smoking_current만) |

- 원칙: 계수 방향이 진료지침과 반대로 나오면 원인을 확인하고, 데이터 특성(한 시점 조사의 상관관계 등)으로 설명되면 그 변환은 쓰지 않음 (예: 음주 빈도를 범주로 넣으면 금주 시 고혈압 점수가 올라가서 제외)
- 체중 요인은 factors에 `bmi`로 나옴 (화면 문구 "체중")

### 5-1. 기준표 판정 (`method = CHECKUP_CRITERIA`)
검진 수치는 모델 입력에 넣지 않고, 기준표로만 판정

| 필드 | 규칙 |
|---|---|
| score · model_version · factors | null |
| level | 아래 기준표 |
| checkup_record_id | 판정에 쓴 검진 기록 |
| input_snapshot | 판정에 쓴 검진 수치 + 검진 날짜 `{"checked_on": "2026-05-10", "systolic_bp": 134, "diastolic_bp": 86}` (검진 기록을 지워도 남도록) |

| 질환 | LOW (정상) | CAUTION (전단계 이상, 정답 기준과 같음) | HIGH (질환 범위) |
|---|---|---|---|
| 고혈압 | 수축기 130 미만 그리고 이완기 80 미만 | 수축기 130 이상 또는 이완기 80 이상 | 수축기 140 이상 또는 이완기 90 이상 |
| 당뇨 | 공복혈당 100 미만 그리고 당화혈색소 5.7 미만 | 공복혈당 100 이상 또는 당화혈색소 5.7 이상 | 공복혈당 126 이상 또는 당화혈색소 6.5 이상 |

- 출처: 대한고혈압학회·대한당뇨병학회 진료지침 (보고서에 지침 연도 표기)
- **쓰는 검진**: `checked_on`이 가장 최근인 날짜의 검진 기록. 같은 날 따로 넣은 기록은 값마다 나중에 넣은 기록 우선으로 합침 (12/1, 혈압만 넣고 같은 날 혈당을 따로 넣으면 전엔 혈압 판정이 사라졌음). 기준표 행의 `checkup_record_id`는 그날 마지막으로 넣은 기록
- **유효기간**: 그 검진의 `checked_on`이 예측 시점(`health_profile.created_at`) 기준 1년 이내일 때만. 지나면 기준표 행 없음 (모델 행만). **검진일(`checked_on`)이 설문 날짜보다 늦은 검진은 기간 상관없이 유효** (등록한 날이 아니라 검진일 기준. 설문 뒤에 등록해도 검진일이 설문보다 1년 넘게 앞이면 유효하지 않음) (`criteria.py` `is_checkup_valid`, prediction-pipeline.md ⑥)
- **수치가 일부만 있을 때**
  - 있는 값 중 하나라도 기준 이상 → 그 값으로 판정 (가장 높은 단계)
  - `LOW`(정상)는 그 질환 항목이 모두 있고 모두 정상일 때만 (고혈압: 수축기·이완기 / 당뇨: 공복혈당·당화혈색소)
  - 그 외(있는 값은 정상인데 항목이 빠짐, 또는 그 질환 수치가 없음) → 기준표 행 없음 (모델 행만)
  - 이유: 일부 수치만으로 "정상"을 내면 빠진 수치가 높은 사람을 안심시킬 수 있음
- 화면 표현: "진단"이 아니라 "○○은 ○○ 범위예요". 검진 줄 문장은 5-2 `checkup_bands`(넣은 값마다 구간 코드)로 만들고, 질환 `level`(기준표 행)은 병원 권유·아래 카드 문구·대사증후군용 (12/1 팀 결정, 기준값은 서버 `checkup_bands.py` 한 곳)
- **항목별 구간** (`checkup_bands`, 12/1)

| 항목 | `LOW` | `NORMAL` | `ELEVATED` | `PRE` | `HIGH` | `SEVERE` |
|---|---|---|---|---|---|---|
| 수축기 혈압 | 90 미만 | 90–119 | 120–129 | 130–139 | 140–179 | 180 이상 |
| 이완기 혈압 | 60 미만 | 60–79 | — | 80–89 | 90–119 | 120 이상 |
| 공복혈당 | 70 이하 | 71–99 | — | 100–125 | 126 이상 | — |
| 당화혈색소 | 4.0 미만 | 4.0–5.6 | — | 5.7–6.4 | 6.5 이상 | — |

- 혈압 `band`: 넣은 값의 구간 중 높은 쪽 (`SEVERE` → `HIGH` → `PRE` → `ELEVATED` → `LOW` → `NORMAL`). 예: 125/78 주의혈압, 125/80 전단계(주의혈압은 이완기 80 미만일 때만), 150/55 고혈압, 110/55 낮음
- 출처: 질병관리청 국가건강정보포털 고혈압(정상 120/80 미만, 고혈압 140/90 이상, 180/120 이상이면서 장기 손상이면 응급)·저혈압(수축기 90 미만 또는 이완기 60 미만)·당뇨병(공복혈당 100/126, 당화혈색소 5.7/6.5, 저혈당 "약 70 이하"), 주의혈압·전단계는 2022 고혈압 진료지침 분류(질병관리청). 당화혈색소 낮음 4.0은 공식 기준이 없어 대학병원 정상 범위 하한(서울아산병원 4.0–6.0%). 180/110(외국 요약)은 쓰지 않음
- **검진 줄 문구** (화면은 코드에 문구만 붙임)

| 코드 | 혈압 | 공복혈당 | 당화혈색소 |
|---|---|---|---|
| `LOW` | 혈압은 낮은 편이에요. 어지럼 같은 증상이 있으면 확인해 보세요 | 공복혈당은 낮은 편이에요. 어지럼이나 식은땀 같은 증상이 있으면 확인해 보세요 | 당화혈색소는 낮게 나왔어요. 다른 수치와 같이 확인해 보세요 |
| `NORMAL` | 혈압은 정상 범위예요 | 공복혈당은 정상 범위예요 | 당화혈색소는 정상 범위예요 |
| `ELEVATED` | 혈압은 주의혈압 범위예요 | — | — |
| `PRE` | 혈압은 고혈압 전단계 범위예요 | 공복혈당은 당뇨 전단계 범위예요 | 당화혈색소는 당뇨 전단계 범위예요 |
| `HIGH` | 혈압은 고혈압 범위예요 | 공복혈당은 당뇨 범위예요 | 당화혈색소는 당뇨 범위예요 |
| `SEVERE` | 혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요 | — | — |

- 혈압은 `band`로 한 줄. 한쪽만 넣었으면 "혈압은" 대신 넣은 값 이름 ("수축기 혈압은 정상 범위예요", "이완기 혈압은 고혈압 전단계 범위예요")
- 혈당은 넣은 값마다 한 줄. 공복혈당만 넣었으면 공복혈당 한 줄만 (안 잰 당화혈색소는 말하지 않음). 혈압·혈당 모두, 그 질환 넣은 값에 `PRE` 이상이 없고 빠진 항목이 있으면 넣은 값 줄 아래 S-07 링크(더 넣기). 기준표 행 유무가 아니라 `checkup_bands`로 정함 (기준표 행은 설문 날짜, `checkup_bands`는 오늘 기준이라 드물게 한쪽만 와서)
- 병원 권유 "보건소나 병원에서 한 번 확인해 보길 권해요"는 그 질환 기준표 `level`이 `CAUTION`·`HIGH`일 때 (= 넣은 값 중 하나라도 `PRE` 이상, 더 나쁜 쪽 기준). 모델도 `HIGH`면 단계 한 줄과 같은 말이라 생략 (#157). `SEVERE`·관리 중 카드는 아래 규칙
- `SEVERE` 줄은 모델 단계와 상관없이 항상 보임 (모델 `HIGH`라 병원 권유를 생략해도 숨기지 않음, 12/1). `SEVERE`면 병원 권유는 붙이지 않음 ("가능한 빨리 진료"보다 약한 말이 뒤에 나오지 않게)
- 진단 "예"(관리 중 카드)·나이 범위 밖(일반 안내)도 검진 줄을 보임 (12/1). 관리 중 카드는 병원 권유 없이 검진 줄(+`SEVERE` 줄)만 (관리 중 문구 "담당 의료진과 꾸준히 관리해 보세요"와 겹쳐서), 나이 범위 밖은 병원 권유도 붙임. 임신 중은 `checkup_bands`가 null이라 검진 줄 없이 "임신 중에는…" 안내만
- 기준표 행만 오고 `checkup_bands`가 null이면(설문 땐 1년 안이었지만 오늘은 1년 넘은 검진) 검진 줄을 안 보이고, 그 기준표 행으로 병원 권유·아래 카드 문구도 쓰지 않음 ("최근 검진" 문구가 1년 넘은 검진에 붙지 않게)
- 같은 질환에 모델 행과 기준표 행이 같이 있을 때 S-09 카드 문구 (점수·단계·건강 나이 계산은 그대로, 화면 문구만)
  - 모델 `HIGH` + 기준표 `LOW`: 단계 한 줄을 병원 권유 대신 "최근 검진 수치는 전단계 기준 아래예요. 다만 지금 습관이 이어지면 위험이 높아질 수 있어요" (빨강 대신 주의 톤, 11/30 팀 합의, 12/1 문구: 기준표 `LOW`에는 주의혈압·낮은 수치도 들어가서 "정상 범위" 대신). 배지가 '높음'이라 왜 높은지가 문구에 남아 있어야 함. 기준표 `LOW`는 그 질환 항목이 다 있고 다 정상일 때만이라, 공복혈당만 넣은 분에게는 안 나옴 (안 잰 당화혈색소까지 괜찮다는 뜻이 되지 않게)
  - 모델 `LOW`: 기준표와 상관없이 단계 한 줄은 "상대적으로 낮은 편이에요"까지만 (12/1, "지금처럼 유지해도 좋아요"는 흡연·과음해도 나와서 뺌 → #157의 기준표 `CAUTION`·`HIGH` 분기는 같은 문장이 돼서 없어짐, #206)
  - 그 외 조합(모델 `CAUTION`, 모델 `HIGH` + 기준표 `CAUTION`·`HIGH` 등)은 단계별 한 줄 그대로
  - 검진 줄이 보이는 카드에만 건강 나이 줄 바로 아래 작은 회색 한 줄 "설문 답(체중, 습관, 가족력)으로 계산한 나이예요. 검진 수치는 안 들어가요". 건강 나이 줄이 숨겨지면 같이 숨김. 검진 수치와 같이 보일 때만 헷갈리고, 화면 위에 "지금 생활습관을 기준으로 계산한 참고값이에요" 문구가 이미 있어서 다른 카드엔 안 넣음 (11/30 팀 합의, 12/1 기준표 행 없이 검진 줄만 있는 경우도 포함 #211)
  - 이유: 설문만으로는 실제 혈압·혈당을 몰라, 습관은 나쁘지만 수치는 정상인 사람에게도 단계·건강 나이가 높게 나옴 (국건영 실제 정상 중 건강 나이 높게: 고혈압 27.6%, 당뇨 20.5%, 장성은 health_age HA 16). 의학의 심장 나이도 잰 혈압을 입력으로 쓰므로, 검진 수치가 있으면 잰 값을 먼저 보여 줌

**대사증후군 (저장 안 함, 5-2 응답에서 매번 계산, 11/19 ERD 확정)**
- 기준 5개 중 3개 이상: 허리둘레 남 90·여 85 이상 / 중성지방 150 이상 / HDL 남 40·여 50 미만 / 혈압 130/85 이상 또는 고혈압 진단 / 공복혈당 100 이상 또는 당뇨 진단
- 약 복용은 진단 여부로 대신 (진단 없이 약 먹는 사람 데이터에 0명)
- 이상지질혈증 약은 설문에 없어 중성지방·HDL은 수치로만 판정
- 쓰는 검진·유효기간은 기준표 판정과 같음 (가장 최근 날짜의 기록을 합친 값, 1년. 같은 날 따로 넣은 기록은 값마다 나중 기록 우선, #205)
- 허리둘레는 검진 값(`checkup_records.waist_cm`)만 씀. 설문 허리둘레(`health_profiles.waist_cm`)는 기록용 (다른 4개 기준과 같은 날 잰 값이고, 직접 잰 값은 오차가 커서)
- 빠진 항목이 있으면: 해당 3개 이상 → `MET` / 빠진 항목이 모두 해당이어도 3개 미만 → `NOT_MET` / 그 외 → `UNKNOWN`
- 기준표 버전은 코드 상수로 관리
- 출처: 수정 NCEP-ATP III + 대한비만학회 허리둘레 기준

### 5-2. 최근 예측 `GET /api/v1/risk-predictions/latest` ⚕️
S-09, S-12 홈 카드
```json
{
  "health_profile_id": 31,
  "predictions": [
    { "id": 51, "disease": "DIABETES", "method": "MODEL", "score": 34, "level": "CAUTION",
      "health_age": { "decade": 50, "actual_age": 45, "out_of_range": null }, "created_at": "2026-11-19T10:40:00+09:00" },
    { "id": 53, "disease": "DIABETES", "method": "CHECKUP_CRITERIA", "score": null, "level": "CAUTION", "checkup_record_id": 8,
      "health_age": null, "created_at": "2026-11-19T10:40:00+09:00" },
    { "id": 52, "disease": "HYPERTENSION", "method": "MODEL", "score": 21, "level": "LOW",
      "health_age": { "decade": 30, "actual_age": 45, "out_of_range": null }, "created_at": "2026-11-19T10:40:00+09:00" }
  ],
  "managed_diseases": [],
  "skipped_reason": null,
  "metabolic_syndrome": { "status": "UNKNOWN", "met_count": 2, "missing": ["triglyceride", "hdl_cholesterol"] },
  "checkup_bands": {
    "checked_on": "2026-05-10", "bands_version": "2026-12-01",
    "blood_pressure": { "band": "PRE", "systolic_bp": "ELEVATED", "diastolic_bp": "PRE" },
    "fasting_glucose": "PRE", "hba1c": null
  }
}
```
- 질환별 가장 최근 `MODEL` 행 1개 + (있으면) `CHECKUP_CRITERIA` 행 1개
- 설문이 없으면 **404** `"아직 설문 기록이 없어요."`
- `metabolic_syndrome`: 유효한 검진이 없거나 **임신 중이면 null** (임신 중엔 허리둘레·지질이 원래 달라져서 판정 안 함, 12/1). 나이 범위 밖·진단 "예"여도 계산함
- `checkup_bands`: 넣은 검진 값마다 구간 코드 (12/1 팀 결정). 화면은 이 코드에 문구만 붙임 → 기준값은 서버 한 곳(`checkup_bands.py`)에만. 기준·문구 표는 5-1
  - 쓰는 검진·유효기간은 `metabolic_syndrome`과 같음 (가장 최근 날짜의 기록을 합친 값, 1년). 유효한 검진이 없거나 임신 중이면 null. 진단 "예"·나이 범위 밖도 줌
  - **넣은 값만** 코드, 안 넣은 값은 null → "공복혈당은 정상 범위예요"처럼 넣은 값마다 한 줄 (안 잰 당화혈색소까지 정상이라고 하지 않음)
  - `blood_pressure`: 넣은 쪽 값의 구간(`systolic_bp`·`diastolic_bp`) + 합친 `band`(높은 쪽: SEVERE → HIGH → PRE → ELEVATED → LOW → NORMAL). 둘 다 없으면 null
  - 혈압 코드 `LOW`(낮은 편) / `NORMAL` / `ELEVATED`(주의혈압) / `PRE`(전단계) / `HIGH`(고혈압 범위) / `SEVERE`(매우 높음, 180 또는 120 이상). 공복혈당·당화혈색소 `LOW` / `NORMAL` / `PRE`(전단계) / `HIGH`(당뇨 범위)
  - 질환 `level`(기준표 행)과 따로: 기준표 행은 병원 권유·대사증후군·추이용으로 지금 규칙 그대로 (LOW는 그 질환 항목이 다 있고 다 정상일 때만)
- **5-2의 검진 1년은 조회한 날(오늘, KST) 기준** : 예측을 만들 때(5-1)는 설문 날짜 기준으로 유효했어도, 지금 보면 1년이 지난 검진은 구간(`checkup_bands`), 대사증후군, 기준표 행(판정)을 모두 숨김 (아래 줄, 12/11 #371 리뷰에서 판정도 같이 숨기기로). 다음 설문으로 다시 예측해도 1년 지난 검진은 빠져서 같은 결과 (`service.py` `get_latest`, `views.py` `drop_stale_criteria`)
- 기준표 행(`CHECKUP_CRITERIA`)은 같은 질환의 최신 `MODEL` 행과 같은 예측 때 만든 것만 보여줌 (더 오래됐으면 지난 판정이라 숨김: 가장 최근 검진을 지웠거나 1년이 지나 기준표 없이 다시 예측한 경우)
- 기준표 행은 **판정에 쓴 검진이 지금 가장 최근이고 오늘 기준 1년 이내일 때만** 보여줌 (검진 id로 거름). 모델 행이 없는 질환(진단 "예"·나이 범위 밖)은 비교할 MODEL 행이 없어서 이 기준만으로 거르고(12/1), 모델 행이 있는 질환도 같은 기준을 더함 (12/11, 1년 지난 검진은 구간이 숨는데 판정만 남지 않게). 그래서 `skipped_reason = AGE_OUT_OF_RANGE`이거나 `managed_diseases`에 있는 질환도 `predictions`에 기준표 행이 올 수 있음 → 화면은 관리 중·일반 안내 카드에 검진 문구를 붙임
- `health_age`: 건강 나이 (11/25 멘토링 후 재결정, 성은·현영·지연). 자가검진 7문항으로 **같은 성별 평균인 사람**보다 몇 살 많거나 적은지 더해서 **10살 단위**로
  - 산식: `건강 나이 = 실제 나이 + Σ 항목 가감 나이`, `항목 가감 나이 = 계수 × (내 값 − 같은 성별 평균) ÷ 나이 계수` (새로 학습하지 않고 예측 모델 계수 그대로). **BMI는 학습 데이터가 있는 17–35로 잘라서 계산**(17 미만·35 초과 1.6%, 밖으로 직선을 늘리지 않음. 점수는 원래 BMI 그대로), **±15 제한 없음** (11/30, 11/25 ±15는 근거 없이 정한 값이라 바꿈). 근거: 국건영 30–69세 진단자 제외 5겹 교차 적합에서 실제 위험과의 차이 당뇨 1.91 → 1.25, 고혈압 2.75 → 1.44%p (장성은 health_age HA 10–13). 11/27 안건의 BMI 꺾은선은 쓰지 않음 (같은 날 논의에서 v2 계수 그대로 + 범위로 변경. 꺾은선과 정확도가 거의 같고 새 학습·모델 파일이 필요 없음)
  - 7문항: `bmi`, `smoking_current`, `alcohol_frequency`, `alcohol_amount`, 그 질환의 `father_*`·`mother_*`·`sibling_*_history`. 다른 질환 가족력은 v2부터 계수 0이라 가감 0. 성별은 같은 성별 평균과 비교하니 문항에서 뺌
  - 가족력 "모름"(원래 답 9)인 문항은 v4부터 가감 0 → 요인(`factors`)에도 안 나옴. 모름은 있다·없다 어느 쪽 이유도 아니어서 (모델 입력의 "예" 비율과 같은 성별 평균이 조금 달라 남는 ±0.4살 정도를 0으로 맞춤). v3 이하 행은 그때처럼 모름 = 0(없음)으로 계산
  - 같은 성별 평균: 모델 JSON의 `means_by_sex`(`MALE`·`FEMALE`마다 7문항 평균, 장성은). 남녀 합친 `means`를 쓰면 한쪽 성별이 일괄 많게·적게 나와서 안 씀
  - `decade`: 건강 나이를 반올림한 정수의 10살 단위. 40 = "40대 수준". 범위 밖이면 null
  - `actual_age`: 예측할 때 만 나이 (`input_snapshot.inputs.age`)
  - `out_of_range`: null / `BELOW`(반올림한 건강 나이 30 미만, "30세 미만 수준") / `ABOVE`(69 초과, "69세 초과 수준") — 학습 범위(30~69) 밖이라 숫자 대신 이 문구. ±15 제한이 없어서 30대도 `ABOVE`, 60대도 `BELOW`가 나올 수 있음 (국건영 30대 `ABOVE` 당뇨 0.2%·고혈압 2.2%). 계산한 건강 나이 값(음수·100 넘는 값 포함)은 응답에 내보내지 않고 `decade`·`out_of_range`만
  - 항목별 가감 나이는 따로 내려 주지 않고 5-3 `factors[].years`로 보여 줌 (같은 7문항·같은 기준, #114 합의). 건강 나이는 7문항 전부의 합(반올림 전)이라 화면의 요인 3개 합과 다를 수 있음 → 화면은 합계 숫자를 안 쓰고 10살 단위 줄만
  - null인 경우: `CHECKUP_CRITERIA` 행, 모델 JSON에 `means_by_sex`가 없거나 읽지 못함(에러 로그만 남기고 점수·단계는 그대로), 행의 `model_version`이 지금 모델과 다르고 그 버전 보관 파일도 없음 → 화면은 건강 나이 줄을 숨김
  - 문구는 프론트: 실제 나이와 같은 10살 구간이면 "비슷한 수준", 다를 때만 "높게 / 낮게". S-09는 질환별, S-12 홈은 하나만: 단계 높은 쪽 → 건강 나이 높은 쪽(69세 초과 > 60대 … > 30세 미만) → 점수 → 당뇨 (12/4 팀 결정, 프론트 `pickHomeHealthAge`. 7-3 `priority_disease`와는 따로), 진단받은 질환은 행이 없어서 안 보임
  - S-12 홈: `checkup_bands.blood_pressure.band`가 `SEVERE`면 건강 나이 유무·진단 여부와 상관없이 건강 나이 카드에 S-09와 같은 혈압 문장(`bloodPressureText`, 한쪽만 넣었으면 "수축기 혈압이 매우 높아요…")을 빨강으로 보여 줌. 건강 나이가 없으면 카드 제목은 S-09 검진 줄 머리와 같은 "검진 수치(날짜) 기준", 임신 중이면 S-09처럼 안 보임 (두 질환 다 관리 중이면 건강 나이 카드가 숨어서 안전 문구도 같이 숨던 문제, 12/1, #225 리뷰)
  - 옛 버전 행도 같은 규칙: 그 버전 보관 파일의 계수·`means_by_sex` + BMI 17–35 + ±15 없음 (11/30, v1에서도 v2와 정확도·연령별 차이가 거의 같음)

### 5-3. 예측 상세 `GET /api/v1/risk-predictions/{id}` ⚕️
S-09 상세
```json
{
  "id": 51, "disease": "DIABETES", "method": "MODEL", "score": 34, "level": "CAUTION",
  "factors": [
    { "feature": "bmi", "direction": "UP", "years": 5 },
    { "feature": "father_diabetes_history", "direction": "UP", "years": 5 },
    { "feature": "alcohol_frequency", "direction": "DOWN", "years": -1 }
  ],
  "model_version": "diabetes_risk:v4",
  "changed_inputs": [ { "feature": "weight_kg", "before": 80.0, "after": 78.2, "direction": "DOWN" } ],
  "previous": {
    "id": 40, "score": 37, "level": "CAUTION",
    "comparable_score": 36, "change": "DOWN",
    "created_at": "2026-11-12T09:10:00+09:00"
  },
  "health_age": { "decade": 50, "actual_age": 45, "out_of_range": null },
  "created_at": "2026-11-19T10:40:00+09:00"
}
```
- `changed_inputs`: 같은 질환, **이전 설문**의 가장 최근 `MODEL` 행 `input_snapshot.inputs`와 비교한 값 (검진 저장으로 같은 설문에 생긴 행은 건너뜀, 4-1) (설문 값 12개만 비교, sex, age는 제외 — 생일이 지나도 나이가 변화로 안 보이게. 변환 전 값이라 몸무게 등 사용자 단위). "지난번보다 관리 지수가 낮아졌어요" / "높아졌어요"는 아래 `previous.change`로 정하고, 이 값과 같이 보여줌 (REQ-NFR-003, #271)
  - **그 질환 점수에 들어가는 값만** (모델 계수가 0이 아닌 값, 키, 몸무게는 BMI로 셈). v2 고혈압은 당뇨 가족력 3개, v2 당뇨는 고혈압 가족력 3개를 안 쓰므로 빠짐 → 고혈압 카드에 "아버지 당뇨"가 나와 그 값 때문에 낮아진 것처럼 읽히지 않게 (12/1 성은 리뷰). `heated_tobacco`는 흡연 계수로 셈(v3부터, v1, v2 행에서는 빠짐). 옛 버전 행은 보관한 그 버전 모델 기준, 모델을 못 찾으면 12개 전부. 화면은 따로 거르지 않음
  - `direction` (#271): 그 응답이 위험을 올렸는지. 직전 응답(지금 나이)에서 **그 항목 하나만** 이번 값으로 바꿔 이 행의 모델로 다시 계산한 확률이 오르면 `UP`, 내리면 `DOWN`, 그대로면 `NONE`(모델 입력이 같거나 계수가 0. 예: v3 행의 가족력 아니요 → 모름. v4 행에서는 모름이 "예" 비율이라 `UP`). 설문 코드는 크기 순서가 아니라서(흡연 3 지금은 안 피움 → 1 매일은 코드가 줄어도 위험은 오름) 코드 차이로 정하지 않음. 모델을 못 찾으면 null. 화면은 `UP` 빨강, `DOWN` 파랑, `NONE`·null은 기본 색
- `previous.comparable_score`·`previous.change` (#271): 직전 응답을 **지금 나이 + 이 행의 모델**로 다시 계산한 점수와 지금 `score`를 비교. `UP`(높아짐) / `DOWN`(낮아짐) / `SAME`. 나이만 올랐거나(생일) 모델 버전만 바뀐 경우는 응답이 같아서 `SAME` → 화면은 높아짐·낮아짐 문구를 안 띄움. 모델을 못 찾으면 둘 다 null(문구 없음). `previous.score`는 저장된 그때 점수 그대로이고 화면엔 안 씀 (S-09, 추이 카드 모두 숫자 없이 문구 + 달라진 응답만, 12/4 지연)
  - 화면은 `change`가 `UP`·`DOWN`일 때만 문구와 항목 색을 씀. `SAME`·null이면 문구도 색도 안 씀 (`change`는 정수 점수, `direction`은 확률로 정해서 `SAME`인데 항목이 `UP`일 수 있음)
  - 7-1 추이 카드도 같은 기준: 직전 예측이 있으면 마지막 점의 5-3을 불러 `previous.change`로 문구를 정함 (프론트, 서버 7-1은 그대로)
- `health_age`: 5-2와 같은 값·규칙
- `CHECKUP_CRITERIA` 행이면 `factors`·`changed_inputs`·`previous`·`health_age`는 null(`score`·`model_version`도 null), 대신 `input_snapshot`의 판정 수치를 **최상위 키** `used_values`(판정에 쓴 수치만)·`checked_on`(검진 날짜)으로 내려줌. `MODEL` 행에는 두 키가 없음
```json
{
  "id": 52, "disease": "DIABETES", "method": "CHECKUP_CRITERIA", "score": null, "level": "CAUTION",
  "factors": null, "model_version": null, "changed_inputs": null, "previous": null, "health_age": null,
  "used_values": { "fasting_glucose": 108, "hba1c": 5.5 }, "checked_on": "2026-05-10",
  "created_at": "2026-11-19T10:40:00+09:00"
}
```
- `factors`의 feature → 화면 문구(예: `bmi` → "체중")는 지금 프론트 상수(`labels.ts`). 같은 문구를 서버 `app/services/prediction/display_text.py`에도 둠 (요인, 구간 글, 건강 나이, 지난번 비교, 달라진 응답, 검진 줄): 챗봇 위험도 Tool이 화면과 같은 문장을 말하게 (docs/chatbot-common-frame.md). 화면이 서버 문구를 쓰게 바뀌기 전까지 문구를 고치면 두 곳을 같은 PR에서 고침
- 요인 크기는 `years`(가감 나이 정수)만 내려 줌. 확률·계수 같은 숫자는 안 내려 줌 (11/25 #114: 건강 나이 항목과 합침). 화면은 "영향을 준 요인" 카드 줄 오른쪽에 **구간으로** 보여 줌: |years| 1–4 / 5–9 / 10–19 / 20 이상 → "+1~4살", "+5~9살", "+10~19살", "+20살 이상", 낮추는 쪽은 "−5~9살"처럼 (11/27 합의, #168 `labels.ts` `yearsText`). 서버 반올림 경계(4.5·9.5·19.5)와 구간 경계가 같아서 정수 `years`로 나눠도 결과가 같음
- `model_version`이 지금 모델과 다른데 그 버전 보관 파일이 없거나, `means_by_sex`를 읽지 못하면 저장된 factors를 그대로 내려 주고 `years`는 null (방향만)
- 남의 것이면 404

### 5-4. 습관 시뮬레이션 `POST /api/v1/risk-predictions/simulate` ⚕️
S-10 · **저장하지 않음** (`risk_predictions`에 행 안 생김)

**요청**
```json
{ "changes": { "weight_kg": 75.0, "alcohol_frequency": 3, "alcohol_amount": 2, "smoking_current": 3, "heated_tobacco": 3 } }
```
- 바꿀 수 있는 값: `weight_kg`, `alcohol_frequency`, `alcohol_amount`, `smoking_current`, `heated_tobacco` (위험도를 바꾸는 생활 요인 = 체중, 음주, 흡연). v3(12/16)부터 흡연은 일반담배와 궐련형 전자담배 둘 다라, 하나만 끊고 다른 하나를 계속하면 점수는 그대로
- 검사 순서: ① 필드 422 → ② 형식 422 → ③ 설문 없음 404 → ④ 해당 여부·음주 규칙 409 (최근 설문과 비교해야 알아서)
  - ① `changes`가 비었거나 그 외 필드가 있으면 **422** `"체중, 음주, 흡연만 바꿔 볼 수 있어요."`
  - ② 값 범위는 3-1과 같음 (체중 25.0~300.0 소수 한 자리, 음주 빈도 1~6, 음주량 1~5, 현재 흡연 1~3, 궐련형 전자담배 1~3). 비해당, 사용한 적 없음 8은 보낼 수 없음. 틀리면 **422**
  - ③ 설문이 없으면 **404**
  - ④ 최근 설문에서 비해당인 문항은 바꿀 수 없음 → **409** `"지금 해당하지 않는 습관은 바꿔 볼 수 없어요."` (예: 음주 경험 "없다"인 사람이 `alcohol_frequency`를 보냄, 흡연한 적 없는 사람이 `smoking_current`를 보냄, 궐련형 전자담배를 사용한 적 없는(8) 사람이 `heated_tobacco`를 보냄). S-10 화면은 해당하는 습관만 보여줌
- 보낸 값만 최근 설문 값 위에 덮어서 계산. 음주는 3-1 건너뛰기 규칙과 같음
  - 덮은 뒤 음주 빈도가 1이면 양은 서버가 8로 채움. 양을 같이 보내면 **409** `"최근 1년간 술을 마시지 않았다면 한 번 음주량은 보낼 수 없어요."`
  - 최근 설문의 음주 빈도 1을 2 이상으로 바꾸면 `alcohol_amount`도 같이 보내야 함. 없으면 **409** `"한 번에 마시는 양을 골라 주세요."`

**응답 200**
```json
{
  "results": [
    { "disease": "DIABETES", "before": { "score": 34, "level": "CAUTION" }, "after": { "score": 29, "level": "LOW" } },
    { "disease": "HYPERTENSION", "before": { "score": 21, "level": "LOW" }, "after": { "score": 21, "level": "LOW" } }
  ],
  "managed_diseases": [],
  "skipped_reason": null
}
```
- `before` = 최근 `MODEL` 행 점수. 없거나(예측 실패 등) 그 행의 `model_version`이 지금 모델과 다르면 최근 설문으로 그 자리에서 계산 (같은 모델끼리 비교)
- 진단 "예"·임신·나이 밖은 5-0과 같이 빠짐
- 고혈압은 금연해도 점수가 거의 안 바뀜 → 화면에서 "혈압 관리 지수엔 변화가 거의 없어요" 안내 (흡연은 모델 입력에 들어가지만 고혈압 쪽 영향이 작음, 금연 효과가 없다는 뜻이 아님). S-10 와이어프레임과 같은 문구
- 운동은 직접 바꾸지 않고 체중 변화로 보여줌 (variables.md 2장 논의 B)

---

### 5-5. 다시 계산 `POST /api/v1/risk-predictions/retry` ⚕️
S-09 "다시 계산" 버튼(C-02) · REQ-PRED-001
- **3-1**에서 `prediction_error: true`였을 때(모델 파일 오류 등) 최근 설문으로 예측만 다시 함. 요청 본문 없음
- 4-1·4-4 실패용이 아님: 그 설문에는 이미 3-1 때의 `MODEL` 행이 있어서 409가 나고, 기준 날짜도 다름(4-1은 오늘, 5-5는 설문 날짜) → 4-1·4-4 실패는 S-07에서 "검진을 다시 저장하면 다시 계산돼요"로 안내
- 계산은 5-0 그대로: 최근 설문 + 지금 가장 최근 검진. 나이와 검진 유효 기간(1년)은 3-1과 같이 **설문 날짜 기준** (설문 때 했어야 할 예측을 다시 하는 것)
- 응답 200: `{ "predictions": [...], "managed_diseases": [...], "skipped_reason": null }` (3-1의 예측 필드와 같은 모양, `prediction_error` 없음)
- 예측할 질환이 없으면(진단 "예"·임신·나이 범위 밖) 200, `managed_diseases`·`skipped_reason`. 이때 `predictions`는 유효한 검진이 있으면 기준표 행만(임신 중은 항상 빈 배열, 12/1)
- 설문이 없으면 **404** `"아직 설문 기록이 없어요."`
- 최근 설문에 이미 모델 예측(`MODEL` 행)이 있으면(예측할 질환이 없는 설문은 기준표 행이 있으면) **409** `"이미 계산된 관리 지수가 있어요."` → 화면은 5-2를 다시 불러옴. 예측은 질환 전부를 한 트랜잭션으로 저장해서 실패하면 행이 하나도 없음 → "행 없음 = 실패"로 판단 (같은 결과가 쌓이지 않게)
- 또 실패하면 **503** `"관리 지수를 계산하지 못했어요. 잠시 후 다시 시도해 주세요."` (아무것도 저장 안 함, 로그엔 설문 id만)
- 버튼은 요청 중 비활성화 (409가 거의 막지만 동시에 두 번 보낸 요청은 둘 다 저장될 수 있음, 5-2는 최신 행만 보여서 화면엔 영향 없음)

## 6. 건강 기록 — `health_logs`
S-19(일일 기록), S-11 뒷부분(주간 기록 6종), S-12 컨디션 · REQ-DASH-001·005

### 6-0. 종류별 값 규칙
일일 기록 값 규칙은 11/23 확정 (**정할 것 3번**). 주간 기록은 ERD 그대로.

| log_type | value | value2 | unit | 범위 | 주기 |
|---|---|---|---|---|---|
| BLOOD_PRESSURE | 수축기 | 이완기 (필수) | `mmHg` | 60~260 / 30~160 | 수시 (하루 여러 번 가능) |
| BLOOD_GLUCOSE | 혈당 | — | `mg/dL` | 40~600 | 수시 |
| ALCOHOL | 마신 잔 수, 술 종류 상관없이 한 칸 (안내: "술 종류 상관없이 마신 잔 수로 넣어 주세요 (캔맥주 1개는 1.5잔)", 설문 12번 v1.2와 같은 기준, 12/1) | — | `drinks` | 0~50 | 하루 1행 권장 |
| EXERCISE | 운동 시간 | — | `minutes` | 1~600 | 수시. 강도 `intensity`는 선택 (6-0-1) |
| STEPS | 걸음 수 (직접 입력) | — | `steps` | 0~100000 | 하루 1행, 다시 입력하면 덮어씀 |
| CONDITION | 좋음 2 · 보통 1 · 나쁨 0 | — | null | 0~2 | 하루 1행, 덮어씀 |
| WEIGHT | 체중 | — | `kg` | 25~300 | 수시 |
| WALK_DAYS | 0~7 | — | `days_per_week` | | 주 1행 |
| STRENGTH_DAYS | 0~5 (5 = 5일 이상) | — | `days_per_week` | | 주 1행 |
| SITTING_HOURS | 0~24 | — | `hours_per_day` | | 주 1행 |
| SLEEP | 주중 시간 | 주말 시간 (필수) | `hours_per_day` | 0~24 | 주 1행 |
| BREAKFAST | 0~3 | — | null | | 주 1행 |
| STRESS | 0~3 | — | null | | 주 1행 |

- `unit`은 **서버가 종류에 맞게 채움** (클라이언트가 보내도 무시)
- 소수점: `ALCOHOL`·`WEIGHT`·`SITTING_HOURS`·`SLEEP`은 소수 첫째 자리까지, 나머지는 정수 (`132.0`처럼 소수가 0이면 정수로 봄)
- 범위·소수점은 종류마다 달라서 **422** + 종류별 문구 (`"체중은 25~300 사이로 입력해 주세요."`, `"체중은 소수 첫째 자리까지 입력해 주세요."`). 타입이 틀리면 FastAPI 기본 422
- `value2`는 혈압(이완기 필수)·수면(주말 필수)만. 다른 종류에 오면 422 `"이 기록에는 두 번째 값을 넣을 수 없어요."`
- 혈압은 수축기 > 이완기 (4-1과 같음) → 아니면 422 `"수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요."`
- 실천 기록만으로 "위험이 줄었다"는 문구를 만들지 않음 (REQ-NFR-003). 이 API는 값만 저장

### 6-0-1. 운동 강도와 칼로리 어림값 (12/28 팀 합의, 12/31 서버 구현)
운동 기록에 강도를 고르면 칼로리를 어림해서 보여 줌. 심박수 없이 강도·체중·시간만 씀
- `intensity`: `LIGHT`(가볍게) / `MODERATE`(보통) / `VIGOROUS`(힘들게), 선택. 운동이 아닌 기록에 값을 보내면 422 `"운동 기록에만 강도를 넣을 수 있어요."`. `null`은 어느 종류든 통과 (`value2`처럼, 화면이 같은 폼으로 null을 보내도 422가 안 나게, 12/31). 모르는 값은 FastAPI 기본 422
- 강도는 `value2`가 아니라 따로 둔 칸에 저장 (`value2`는 "있으면 필수, 평균, 값/값 표시"로 묶여 있어서 강도 없는 예전 운동 기록을 고칠 때 422가 남, 12/28 지연)
- 강도별 계수(MET): 미국스포츠의학회 기준 범위 안에서 칼로리를 부풀리지 않는 값을 씀. 보통·힘들게는 범위 하한 쪽(3.5, 6.0), 가볍게는 범위 안의 흔한 가벼운 활동 값(2.5, 2024 목록의 느리게 걷기 2.3(17151, 시속 3.2km 미만)과 2.8(17152, 시속 3.2~3.9km) 사이 값. 하한 1.6은 앉아 있기에 가까워 운동으로 적는 값과 안 맞음). 계수는 `app/services/health_log_rules.py` 한 곳에만 둠

| intensity | 화면 | MET 범위 | 쓰는 값 |
|---|---|---|---|
| LIGHT | 가볍게 | 1.6~2.9 | 2.5 |
| MODERATE | 보통 | 3.0~5.9 | 3.5 |
| VIGOROUS | 힘들게 | 6.0 이상 | 6.0 |

  - 출처: ACSM's Guidelines for Exercise Testing and Prescription 12판 1장(강도 범위), 2024 Adult Compendium of Physical Activities (Herrmann et al., J Sport Health Sci 2024, 활동별 MET)
- 계산: `estimated_kcal = MET × 체중(kg) × 운동 시간(분) ÷ 60`, 정수로 반올림, 0.5는 올림 (예: 보통 3.5 × 70kg × 30분 ÷ 60 = 122.5 → 123)
- 체중은 **운동한 날(KST)까지**의 값만 씀 (운동한 날 뒤의 주간 설문이나 체중 기록으로 예전 칼로리가 바뀌지 않게, 12/28 현지). 다만 운동한 날까지의 체중 기록을 나중에 넣거나 고치면 그 값으로 다시 계산됨 (6-1은 지난 시각 기록도 받음)
  1. 그날까지의 체중 기록(`WEIGHT`) 중 가장 최근
  2. 없으면 그날까지의 설문(가입·주간·수정) 중 가장 최근 몸무게
  3. 둘 다 없으면 `estimated_kcal: null` (화면은 시간만)
- 강도가 없는 기록(예전 기록 포함)도 `estimated_kcal: null`
- 칼로리는 **저장하지 않고** 조회할 때 서버가 계산 (계수나 체중 규칙이 바뀌어도 데이터를 고치지 않게)
- 어림값이라 화면은 "약 120kcal"처럼 "약"과 "참고값"을 함께 표시. 챌린지 체크, 물방울 보상과는 연결하지 않음 (스스로 적는 값이라 부풀릴 수 있음)

### 6-1. 일일 기록 저장 `POST /api/v1/health-logs`
```json
{ "log_type": "BLOOD_PRESSURE", "value": 132, "value2": 84, "measured_at": "2026-11-19T07:40:00+09:00", "memo": "아침 약 먹기 전" }
```
- 주간 6종(`WALK_DAYS` 등)을 여기로 보내면 422 `"주간 기록은 주간 기록 API로 저장해 주세요."`
- `measured_at` 미래 불가(5분 여유) → 422 `"아직 오지 않은 시각으로는 기록할 수 없어요."`, 생략하면 지금, 시간대가 없으면 KST로 봄
- STEPS·CONDITION은 같은 날(KST)에 이미 있으면 **덮어쓰고 200**, 없으면 201. 덮어쓸 때 `memo`를 **안 보내면 기존 메모 유지**, 보내면(`null` 포함) 그 값으로 바뀜 (#281: 걸음 수만 다시 저장해도 메모가 안 지워지게)
- 운동은 `intensity`를 같이 보낼 수 있음 (6-0-1). 예: `{ "log_type": "EXERCISE", "value": 30, "intensity": "MODERATE" }`
- 응답: 저장된 행 `{ id, log_type, value, value2, intensity, estimated_kcal, unit, measured_at, memo, created_at, crisis_notice }` (`intensity`·`estimated_kcal`은 운동이 아니면 늘 null)
- `crisis_notice` (REQ-NFR-015, 12/3): 메모에 자해·자살 관련 표현이 있으면 서버 키워드 목록(`app/services/crisis_notice.py`, 띄어쓰기 무시)으로 찾아 안내를 붙임, 없으면 `null`. LLM을 거치지 않음
  - 메모는 그대로 저장함 (막거나 지우지 않음). 화면은 저장 완료와 함께 안내 카드를 띄움 (강조 색·경고 말투 없이)
  - 값: `{ "title": "혹시 마음이 힘드신가요?", "message": "혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.", "phone": "109" }`. "피곤해 죽겠다" 같은 일상 표현에 걸려도 어색하지 않게 막는 느낌 없이 (12/3 지연 님)
  - "위기 표현 있음"은 **DB에 저장하지 않고 응답에만** (그 자체가 민감정보). 로그엔 내용·기록 id 없이 건수만. 6-2 조회 응답에는 붙이지 않음 (저장할 때 한 번만 안내)
  - 검사는 공통 모듈 `app/services/crisis_notice.py` 하나로: 나중에 식단 챗봇·짝꿍 응원 메시지도 LLM에 보내기 전에 같은 함수로 검사

### 6-2. 기록 조회 `GET /api/v1/health-logs?log_type=BLOOD_PRESSURE,EXERCISE&from=2026-11-01&to=2026-11-19`
- `log_type` 필수(여러 개는 쉼표), `from`·`to`는 KST 날짜(양끝 포함), 최대 366일
- `measured_at` 오름차순(그래프용), 최대 1000건 → 넘으면 422으로 기간 줄이기 안내
- 422 문구: 모르는 종류 `"알 수 없는 기록 종류예요."` / from > to `"시작 날짜가 끝 날짜보다 늦어요."` / 366일 초과 `"한 번에 366일까지 조회할 수 있어요."` / 1000건 초과 `"기록이 너무 많아요. 기간을 줄여 주세요."`
```json
{ "items": [ { "id": 901, "log_type": "BLOOD_PRESSURE", "value": 132, "value2": 84, "intensity": null, "estimated_kcal": null, "unit": "mmHg", "measured_at": "2026-11-19T07:40:00+09:00", "memo": "아침 약 먹기 전" },
             { "id": 902, "log_type": "EXERCISE", "value": 30, "value2": null, "intensity": "MODERATE", "estimated_kcal": 123, "unit": "minutes", "measured_at": "2026-11-19T19:10:00+09:00", "memo": null } ] }
```
- `estimated_kcal`: 6-0-1 계산. 강도나 체중이 없으면 null

### 6-3. 수정 `PATCH /api/v1/health-logs/{id}` / 삭제 `DELETE /api/v1/health-logs/{id}` → 204
- 수정 가능: `value`, `value2`, `intensity`(운동만, `null`을 보내면 강도를 지움), `measured_at`, `memo` (`log_type`은 못 바꿈 → 지우고 새로)
- 수정 허용 (**정할 것 4번**, 11/23 확정) → ERD `health_logs.updated_at` 추가
- 보낸 필드만 바꾸고, 기존 값과 합친 뒤 6-0 규칙 검사. 응답 200: 6-1과 같은 행 (`crisis_notice` 포함, 저장된 메모 기준)
- 수정에서 `measured_at: null`은 422 `"측정 시각을 입력해 주세요."` (6-1처럼 "지금"으로 바꾸지 않음 → 기록이 조용히 오늘로 옮겨지지 않게)
- `log_type`을 보내면 422 `"기록 종류는 바꿀 수 없어요. 지우고 새로 저장해 주세요."`, 주간 기록 행은 409 `"주간 기록은 주간 기록 API로 고쳐 주세요."`
- 걸음 수·컨디션의 `measured_at`을 이미 기록이 있는 날로 옮기면 409 `"그 날짜에는 이미 기록이 있어요. 그 기록을 고쳐 주세요."`
- 남의 것이면 404 `"기록을 찾을 수 없어요."`

### 6-4. 주간 기록 저장 `PUT /api/v1/health-logs/weekly/{week_start}`
S-11 뒷부분. `week_start` = 그 주 **월요일** 날짜 (`2026-11-16`). 월요일이 아니면 422
```json
{
  "walk_days": 3,
  "strength_days": 1,
  "sitting_hours": 9,
  "sleep_weekday_hours": 6.5,
  "sleep_weekend_hours": 8,
  "breakfast": 2,
  "stress": 1
}
```
- 모두 선택. **보낸 항목만** 그 주 1행으로 저장·덮어씀(`measured_at` = 월요일 00:00 KST), `null`을 보내면 그 항목 삭제, 안 보낸 항목은 그대로
- 수면은 주중·주말 둘 다 있어야 저장 (한쪽만 오면 422 `"수면 시간은 주중과 주말을 함께 입력해 주세요."`), 둘 다 null이면 삭제
- 이번 주·지난주만 저장 가능 (더 과거·미래는 422 `"주간 기록은 이번 주와 지난주만 저장할 수 있어요."`) → 늦게 하는 사람 배려
- 월요일이 아니면 422 `"주간 기록은 그 주 월요일 날짜로 보내 주세요."`. 범위 밖 값은 422 (필드가 고정이라 DTO에서 막음)
- 응답 200: 아래 6-5와 같은 형태

### 6-5. 주간 기록 조회 `GET /api/v1/health-logs/weekly/{week_start}`
```json
{ "week_start": "2026-11-16", "walk_days": 3, "strength_days": 1, "sitting_hours": 9,
  "sleep_weekday_hours": 6.5, "sleep_weekend_hours": 8, "breakfast": 2, "stress": 1 }
```
- 없는 항목은 null (404 아님). 조회는 지난 주도 됨 (월요일이 아니면 422)

---

## 7. 대시보드
S-18, S-12 일부 · REQ-DASH-002·003·004

### 7-1. 관리 지수 추이 `GET /api/v1/dashboard/risk-trend?weeks=12` ⚕️
- 질환별로 **주(월~일)마다 마지막 예측 1개**, 최근 N주(기본 12, 최대 52)
```json
{
  "series": [
    { "disease": "DIABETES", "managed": false,
      "points": [ { "week_start": "2026-11-16", "score": 34, "level": "CAUTION", "prediction_id": 51, "criteria_level": "CAUTION", "survey_kind": "WEEKLY",
                  "health_age": { "decade": 50, "actual_age": 45, "out_of_range": null } } ] },
    { "disease": "HYPERTENSION", "managed": true, "points": [] }
  ]
}
```
- `managed: true` = 최근 설문에서 진단 "예" → 추이 대신 "관리 중" 카드
- 예측이 없는 주는 점을 빼고 보냄(0으로 채우지 않음). 두 질환은 항상 내려줌 (설문 전이면 둘 다 빈 `points`)
- 주는 KST 월요일 기준, 이번 주 포함 N주. `weeks`는 1~52 (밖이면 422)
- `criteria_level`: 그 주 마지막 기준표 판정 단계, 없으면 null. 그 주 마지막 MODEL 행보다 오래된 기준표(최근 검진을 지웠거나 1년이 지나 기준표 없이 다시 예측)는 지난 판정이라 null (5-2와 같은 규칙)
- `survey_kind`: 그 점을 계산한 설문의 종류 `ONBOARDING` / `WEEKLY` / `EDIT`. `EDIT`면 화면이 "수정"으로 표시 (3-4). 검진 저장으로 다시 예측한 점은 그때의 최근 설문 종류. 연결된 설문이 없는 점(설문이 지워진 경우 등)은 `null`
- `health_age`: 그 점(MODEL 행)의 건강 나이, 5-2와 같은 계산·같은 모양 (조회 때 계산, 옛 버전 행은 보관한 그 버전 모델로). 계산할 수 없으면 null (12/1, "가입 때 60대 → 지금 50대"를 추이에서 보이게: 데모 시드는 두 질환 모두 첫 점 60대·마지막 점 50대)
- 추이는 `method = MODEL`인 점만 이어 그림. 기준표 판정(`CHECKUP_CRITERIA`, score 없음)은 그 주에 표시만 따로 (`criteria_level`) → 정할 것 9번
- "지난번보다 관리 지수가 낮아졌어요"는 **직전 점보다 실제로 내려갔을 때만**, 바뀐 입력값과 같이 보여줌 (REQ-NFR-003) → 바뀐 입력값은 예측 상세(5장)의 `input_snapshot` 비교로

### 7-2. 항목별 그래프 `GET /api/v1/dashboard/logs?log_type=BLOOD_PRESSURE&from=&to=&bucket=day`
- `bucket`: `raw`(그대로, 기본) / `day` / `week`. 묶을 때는 평균, 혈압은 수축기·이완기 각각 평균
- 혈압 그래프는 **집에서 잰 값(health_logs)만**, 검진 수치는 섞지 않음 (REQ-DASH-002)
- `log_type`은 일일 기록 한 종류만 (주간 기록은 422 `"주간 기록은 주간 기록 API로 조회해 주세요."`, 모르는 종류 422). 기간은 6-2와 같음 (KST 양끝 포함, 366일까지)
- 평균은 소수 첫째 자리 (0.05 올림). `raw`는 점마다 `{ "measured_at", "value", "value2", "count": 1 }`, `day`는 `date` = 그날, `week`는 `date` = 그 주 월요일
- 점 한도: `raw` 1000개 / `day`·`week`는 원래 기록 20000개 → 넘으면 422 `"기록이 너무 많아요. 기간을 줄이거나 day나 week로 묶어 주세요."`
```json
{ "log_type": "BLOOD_PRESSURE", "unit": "mmHg", "bucket": "day",
  "points": [ { "date": "2026-11-18", "value": 131.5, "value2": 83.0, "count": 2 } ] }
```

### 7-3. 요약 카드 `GET /api/v1/dashboard/summary?week_start=2026-11-16`
대시보드 첫 화면 한 번에. `week_start` 생략 시 이번 주
```json
{
  "week_start": "2026-11-16",
  "priority_disease": "DIABETES",
  "latest_risk": [ { "disease": "DIABETES", "score": 34, "level": "CAUTION", "created_at": "2026-11-19T10:40:00+09:00" } ],
  "logs": {
    "BLOOD_PRESSURE": { "count": 4, "avg_value": 131.2, "avg_value2": 83.5, "last_measured_at": "2026-11-19T07:40:00+09:00",
      "vs_last_week": { "systolic": { "direction": "DOWN", "difference": 3.5 }, "diastolic": { "direction": "SAME", "difference": 0.0 } } },
    "STEPS": { "days_logged": 3, "avg_value": 6120, "vs_last_week": { "average": { "direction": "UP", "difference": 820.0 } } }
  },
  "managed_diseases": [],
  "weekly_record_done": true,
  "weekly_survey_done": false,
  "challenge": { "achieved_checks": 4, "target_checks": 6, "achievement_rate": 0.67 },
  "meal": { "days_logged": 3, "kcal_avg": 1450.5, "sodium_avg_mg": 2310.0, "sugar_avg_g": 42.3 }
}
```
- `priority_disease`: 먼저 보여줄 카드(S-18 "고혈압·당뇨에 따라 먼저 보여줄 카드가 다름"). 최근 예측 level이 더 높은 질환, 같으면 score가 높은 쪽, "관리 중"이면 그 질환 우선
- `latest_risk`: 5-2와 같은 기준 (최근 설문의 질환별 최신 `MODEL` 행), 당뇨 → 고혈압. `managed_diseases`도 같이 내려줌
- `logs`: 이번 주(월 00:00 ~ 다음 주 월 00:00, KST) 일일 기록. 기록이 없는 종류는 뺌
  - 걸음 수·컨디션(하루 1행): `{ "days_logged", "avg_value" }`
  - 나머지: `{ "count", "avg_value", "last_measured_at" }` + 혈압 `avg_value2`, 음주·운동 `total_value`(주간 합계)
  - 운동은 `estimated_kcal`(칼로리를 낼 수 있는 기록의 합, 6-0-1)과 `kcal_log_count`(그 기록 수)도. 합은 **기록마다 반올림한 `estimated_kcal`(6-2 목록 값)을 더한 것** (목록 숫자를 더한 값과 요약이 같게, 12/28 지연). 낼 수 있는 기록이 없으면 `estimated_kcal: null`, `kcal_log_count: 0`. 화면은 `kcal_log_count`가 `count`와 다를 때만 "강도와 체중이 있어 계산할 수 있는 기록만 더했어요"를 띄움 (강도를 골라도 그날까지 체중이 없으면 빠짐)
  - `vs_last_week` (12/15 추가, M07 "지난주보다", 지연): 그 전 주와 비교. 챗봇 기록 Tool(record_review)과 같은 함수라 그래프 위 숫자와 챗봇 답이 같음
    - 값 이름: 혈압 `systolic`·`diastolic`, 음주·운동 `total`(합계), 나머지 `average`(평균). 값마다 `{ "direction": "UP" | "DOWN" | "SAME", "difference" }` (차이는 부호 없이 소수 첫째 자리)
    - 진행 중인 주(이번 주)는 그 전 주도 **같은 요일까지만** 비교 (수요일이면 월~수끼리). 다 끝난 주는 그 전 주 7일 전체. 두 주 모두 오늘 이후 기록은 뺌
    - 그 전 주에 같은 종류 기록이 없으면 `null`. 컨디션은 코드(0~2) 평균이라 늘 `null`
    - 좋아졌다·나빠졌다는 화면이 정하지 않음 (늘었다·줄었다만, REQ-NFR-003)
- `weekly_record_done`: 그 주 주간 기록(6-4)을 **하나라도** 저장했으면 true
- `weekly_survey_done`: 그 주(월~일, KST)에 가입 설문(`ONBOARDING`)이나 주간 재설문(`WEEKLY`)을 했으면 true. `EDIT`(정보 수정)는 안 셈 (12-3 재설문 알림 기준과 같게). S-11 진입 카드가 "이번 주 설문 완료"로 바뀌는 기준 (12/1). 같은 주에 두 번 해도 막지 않음
- `week_start`가 월요일이 아니면 422 `"week_start는 그 주 월요일 날짜로 보내 주세요."`. 설문 전이어도 200 (`priority_disease: null`, `latest_risk: []`)
- `challenge`: 내가 JOINED인 챌린지 중 **그 주에 진행 중이던 것**(8-9 "진행 중 / 지난 챌린지 나누기" 기준: 끝난 날이 그 주 월요일 이후면 넣음, 끝난 날은 `ended_at` 날짜, 없으면 `ends_on`)들의 그 주 `Σ filled ÷ Σ target` (8-11과 같은 계산: 챌린지마다 `filled = min(그 주 체크 수, 개인 목표)`, 개인 목표가 없으면 챌린지 목표). `achievement_rate`는 % 정수를 0.5 올림으로 반올림한 뒤 ÷100 (`achieved_checks × 100 ÷ target_checks`, 23/40 = 57.5% → 0.58). 화면에 %로 보여 줄 땐 `achievement_rate × 100`이 아니라 **`achieved_checks × 100 ÷ target_checks`를 반올림**(기록 탭 #172와 같은 식, 부동소수점 오차 없음). 넣을 챌린지가 없으면 **null** (카드 숨김)
  - **12/16 확정 (팀장 답변) : "종료 / 혼자 계속"을 고르는 중인 1:1 챌린지(`decision_required = true`)는 고르기 전까지 이 집계에서 뺌** → 8-8 "남은 사람이 고르기". 12/17 구현 (최현영) : 지금 고르는 중이면 어느 `week_start`를 봐도 뺌 (고르고 나면 다시 들어감). 1:1이 있을 때만 참여 상태와 짝꿍 상태를 한 번씩 더 읽음
- `meal`: 그 주 식단 영양 요약 (REQ-DASH-004, 12/2). 식단을 기록한 날마다 하루 합계(10-3 `daily_total`과 같은 계산: 음식을 고른 식단 `nutrients` 합, null은 0으로 더함)를 내고 그 평균. 기록한 날이 없으면 null
  - `days_logged`: 음식을 고른 식단이 하나라도 있는 날 수 (KST 날짜). 안 찍은 날을 0으로 넣지 않음 (넣으면 평균이 실제보다 낮아짐)
  - `kcal_avg`·`sodium_avg_mg`·`sugar_avg_g`: 하루 평균, 소수 첫째 자리 (0.05는 올림). 나트륨 기준 2,000mg, 당류 기준 100g(10-9 표)과 비교는 화면에서
  - `sugar_avg_g`: 기록 탭 맞춤 카드의 당뇨 식단 줄용 (12/11 추가, #359 후속). 고혈압 → 나트륨, 당뇨 → 당류만 (10-9 `focus`의 탄수화물은 7-3에 없음). `sugar_g`는 첨가당이 아니라 총당류
- 문구는 "~를 달성했어요!" 같은 달성률로만 (REQ-NFR-003)

---

## 8. 챌린지·짝꿍 — 이지희 (초안 최현영)
S-13~S-17 · REQ-CHAL-001~005, PAIR-001~004 · 근거: erd.dbml, erd.md "짝꿍 챌린지 결정(11/19)", [짝꿍챌린지_구체화_제안.md](짝꿍챌린지_구체화_제안.md)

**공통 원칙**
- 짝꿍(같은 챌린지 참여자)에게 보이는 건 **닉네임 + 합의한 습관의 날짜별 완료 여부(`checked_on`) + 각자의 주간 목표 횟수(`times_per_week`)**. 건강 수치·검진 결과·관리 지수(위험도)·건강 기록은 본인에게만 보이고 어떤 응답에도 넣지 않음 (REQ-PAIR-003, 12/16 팀장 답변으로 주간 목표 횟수 공개 확정). 체중 챌린지도 "쟀다/안 쟀다"만
- 참여자가 아닌 챌린지·남의 짝꿍 관계는 404
- 범위: 12/4까지 **혼자(SOLO)·1:1(PAIR)**, 1:N(GROUP)은 그 다음. 같은 API에 `mode`만 추가하는 구조라 12/4 이후 엔드포인트가 늘지 않음
- **`mode`는 DB에 저장하지 않고 응답에서 계산** (ERD 컬럼 추가 없음): `pair_id`가 있으면 `PAIR` / 아니고 남은 참여자(INVITED·JOINED)가 2명 이상이면 `GROUP` / 그 외 `SOLO` → `continue-solo` 뒤엔 `pair_id`가 비어 `SOLO`로 보임. 8-7 요청의 `mode`는 초대 인원 검사에만 씀
- **호스트(owner)** = `challenges.created_by` ("현재 호스트" 뜻, ERD Note에 표기 예정). 방장·리더 대신 이 용어로 통일 (짝꿍 사이에 위아래가 생기지 않게)

### 8-1. 기본 목록 `GET /api/v1/challenge-templates`
```json
{ "items": [ { "id": 1, "title": "10분 걷기", "category": "WALK", "default_times_per_week": 3 },
             { "id": 6, "title": "주 N회 체중 재기", "category": "WEIGHT", "default_times_per_week": 2 },
             { "id": 7, "title": "금연", "category": "NO_SMOKING", "default_times_per_week": 7 } ] }
```
- 걷기·물·운동·스트레칭·절주·체중·금연 (PR #31)
- `category`: 대문자 7종 `WALK`·`WATER`·`EXERCISE`·`STRETCH`·`LESS_ALCOHOL`·`WEIGHT`·`NO_SMOKING` (11/19 확정)

### 8-2. 짝꿍 초대 만들기 `POST /api/v1/pairs/invites` → 201
요청 본문 없음. `pairs` 1행 생성: `requester_id = 나`, `partner_id = null`, `status = PENDING`, `invite_code` = 추측 불가능한 랜덤 문자열(`secrets.token_urlsafe(32)`)
```json
{ "pair_id": 12, "invite_code": "Xk3...", "invite_url": "https://<도메인>/invite/Xk3...", "status": "PENDING", "created_at": "2026-11-19T11:50:00+09:00" }
```
- 초대 링크는 `created_at` 기준 **7일 지나면 만료** (11/19 확정, 컬럼 추가 없음) → 8-3·8-4에서 만료로 응답
  - 경계: **만든 지 정확히 7일이 되는 순간부터 만료** (`created_at + 7일 <= 지금`). 8-2 개수 세기·8-3 `EXPIRED`·8-4 410·8-5 PENDING 목록이 모두 같은 기준
- `invite_url` = `{FRONTEND_BASE_URL}/invite/{invite_code}` (프론트 라우트 `/invite/:code`). `FRONTEND_BASE_URL`은 서버 설정(배포 주소는 배포 `.env`에만), 끝 `/`는 있어도 없어도 같은 링크
  - 기본 배포는 프론트가 도메인 루트(`/`)에서 열리므로 **스킴·호스트·(필요하면) 포트까지만** 넣음 (예: `https://example.com/`). 경로 접두사(예: `https://example.com/app`)를 넣으면 링크가 `/app/invite/{invite_code}`가 되어 지금 프론트 라우트 `/invite/:code`와 맞지 않음 → 프론트도 같은 접두사로 배포할 때만 씀. 서버 설정 검사는 URL 형식만 보고 경로 접두사는 막지 않음
- 보내 놓고 아무도 안 받은 초대(PENDING, 만료 전)는 1인당 최대 5개 → 넘으면 409 `"보낸 초대가 많아요. 안 쓰는 초대를 먼저 취소해 주세요."`
  - 만료된 PENDING·ACCEPTED·ENDED는 세지 않음. 동시에 여러 번 눌러도 5개를 넘지 않음 (세기와 만들기를 한 트랜잭션에서, 내 회원 행을 잠근 뒤)
- **이메일 초대 (12/18 팀장 승인, 12/21 가입 전인 사람에게도 보냄)**: 본문 `{ "email": "friend@example.com" }`을 보내면 그 사람에게 초대 메일을 보냄. 본문이 없거나 `{}`면 위의 공유 링크 그대로 (짝꿍 탭의 링크 복사·8-5 재복사·데모 시드는 바뀌지 않음)
  - `email`: 이메일 형식, 255자 이하, 앞뒤 공백은 지움. 형식 오류·`"email": null`·모르는 키는 422. **내 이메일이면 409** `"내 이메일로는 초대할 수 없어요."`
  - 판단 순서: 내 이메일 409 → 5개 409(공유 링크·이메일 초대를 합쳐 셈) → 하루 상한 429. 모두 받는 사람의 가입 여부를 보기 전에 판단
  - **하루 상한**: 보낸 사람마다 KST 날짜 하루에 이메일 초대 10번 (취소한 초대도 셈, 공유 링크는 안 셈). 넘으면 429 `{ "detail": "오늘 보낼 수 있는 초대 메일을 다 보냈어요. 내일 다시 보내 주세요.", "code": "PAIR_INVITE_DAILY_LIMIT" }`. 5개 상한과 같은 잠금 안에서 세서 동시에 보내도 10번을 넘지 않음
  - 받는 사람이 가입한 활성 회원이면 초대 대상(`invitee_user_id`)으로 저장함. 아니면(미가입·비활성) 대상 없이 저장함. **어느 쪽이든 응답을 보낸 뒤 메일을 보냄** : 가입 전인 사람은 메일의 링크로 가입하고 설문을 마치면 화면이 초대로 이어 주고, 거기서 직접 수락함 (가입만으로 자동 연결하지 않음). **응답 상태·모양은 가입 여부와 상관없이 같음** (가입 여부가 드러나지 않게). 메일 실패도 응답에 안 나옴 (서버 로그에 가린 주소로만)
  - 응답: `invite_code`, `invite_url` 모두 `null` (12/21부터). 링크 `{FRONTEND_BASE_URL}/invite#t={token}`은 메일 본문에만 있음 (12/22부터 글자 본문과 버튼이 있는 HTML 본문을 같이 보냄, 두 본문의 링크는 같음. 토큰이 `#` 뒤라 서버 접근 로그·Referer에 안 남음). 보낸 사람이 링크를 알면 다른 계정으로 열어 보고 받는 사람의 가입 여부를 알 수 있어서
  - 토큰 원문은 저장하지 않고 SHA-256 해시(`token_hash`)만 저장. 서버도 다시 만들 수 없어서 8-5에서는 이 링크를 다시 내려주지 않음
```json
{ "pair_id": 14, "invite_code": null, "invite_url": null, "status": "PENDING", "created_at": "2026-12-18T11:50:00+09:00" }
```

### 8-3. 초대 미리보기 `GET /api/v1/pairs/invites/{invite_code}`
초대 링크를 연 사람에게 "○○님이 짝꿍 초대를 보냈어요" 화면용
```json
{ "requester_nickname": "현영", "status": "PENDING", "expires_at": "2026-11-26T11:50:00+09:00" }
```
- 로그인 필요 (닉네임 외 정보 없음). 없는 코드 404, PENDING이 아니면 `status`로 알려 줌 → 프론트가 "이미 사용된 초대예요" 표시
- 7일이 지난 PENDING은 `status: "EXPIRED"`로 내려줌 (DB 값은 PENDING 그대로, 응답에서만 계산)
  - `status`: `PENDING` / `EXPIRED` / `ACCEPTED` / `ENDED`(보낸 사람이 취소했거나 끊긴 관계). 없는 코드 404 `"초대를 찾을 수 없어요."`
  - `expires_at` = `created_at + 7일` (상태와 관계없이 같은 계산). 조회만 하고 DB는 바꾸지 않음

### 8-4. 초대 수락 `POST /api/v1/pairs/invites/{invite_code}/accept` → 200
처리 (한 트랜잭션)
1. 행 잠금(`select_for_update`) 후 `status = PENDING` 확인. 아니면 409 `"이미 사용된 초대예요."` / 7일 지났으면 410 `"초대 링크가 만료됐어요. 새 링크를 받아 주세요."`
2. `requester_id = 나`면 400 `"내가 보낸 초대는 수락할 수 없어요."` (구현과 테스트 기준, 12/18 대조)
3. `partner_id = 나`, `status = ACCEPTED`, `accepted_at = 지금`, **`pair_key = "작은 id:큰 id"`** 채움
4. 이미 같은 두 사람이 ACCEPTED면 `pair_key` 유니크 위반 → 409 `"이미 짝꿍이에요."` (A→B·B→A 동시 수락도 DB가 막음)
```json
{ "pair_id": 12, "partner": { "user_id": 7, "nickname": "현영" }, "status": "ACCEPTED", "accepted_at": "2026-11-19T12:00:00+09:00" }
```
- 검사 순서: 없는 코드 404 `"초대를 찾을 수 없어요."` → PENDING 아님(ACCEPTED·ENDED) 409 → 만료 410 → 내 초대 400 → 이미 짝꿍 409. 그래서 **내가 보낸 만료된 초대는 410**
- 만료 판단의 "지금"은 행 잠금을 얻은 뒤에 재고, 같은 값을 `accepted_at`에 씀 (잠금을 기다리는 사이 만료되면 410)
- `partner`: 수락한 나 기준 상대방(초대한 사람)의 `user_id`·`nickname`만
- "이미 짝꿍이에요."는 미리 조회하지 않고 `pair_key` 유니크 충돌(MySQL 1062, `pairs.pair_key`)로만 판단. 다른 DB 오류는 409로 바꾸지 않음
- 수락에 실패하면(4xx) 트랜잭션이 롤백되어 이번 요청으로 바뀌는 값이 없음 → 초대 행은 요청 전 상태와 이력 그대로 (PENDING이면 PENDING, 이미 ACCEPTED·ENDED면 그 값 그대로). 같은 초대를 두 사람이 동시에 수락하면 한 명만 200, 다른 한 명은 409 `"이미 사용된 초대예요."`
- 거절 API는 따로 두지 않음 (링크를 무시하면 됨). 보낸 사람은 8-6으로 취소
- 8-3·8-4의 경로 `{invite_code}`로는 **이메일 초대를 찾지 않음** (없는 코드와 같은 404). 이메일 초대는 아래 8-3b·8-4b로만

### 8-3b. 이메일 초대 미리보기 `POST /api/v1/pairs/invites/preview` (12/18)
메일 링크 `/invite#t={token}` 화면용. 토큰이 경로·접근 로그에 남지 않게 본문으로 받음 → 응답은 8-3과 같음
```json
{ "token": "Q2w..." }
```
- 로그인 필요. `token`은 1~128자 문자열, 빈 값·모르는 키는 422
- **메일을 받은 사람만** 볼 수 있음. 보낼 때 이미 회원이었으면 그 회원 본인만, 가입 전이었으면(대상 없음) 메일의 링크를 가진 사람 (공유 링크와 같은 수준, 어느 이메일로 가입했는지는 보지 않음, 12/21). 없는 토큰, 대상이 아닌 사람, 보낸 본인은 모두 같은 404 `"초대를 찾을 수 없어요."` (상태·만료보다 먼저 봐서 남의 초대 상태가 드러나지 않음)
- 그 뒤는 8-3과 같음 (`status`에 `EXPIRED`·`ACCEPTED`·`ENDED`, 조회만)

### 8-4b. 이메일 초대 수락 `POST /api/v1/pairs/invites/accept` → 200
본문 `{ "token": "Q2w..." }` (8-3b와 같은 검사). 응답·처리는 8-4와 같음
- 검사 순서: 초대 행 잠금 → 없음·대상 아님·보낸 본인 404 → PENDING 아님 409 → 만료 410 → 이미 짝꿍 409. 대상 확인은 잠근 행 값으로 함
- 수락하면 `partner_id` = 수락한 사람 (대상이 있는 초대는 그 대상). 한 번 쓰면 끝이라 가입 전 초대의 링크를 둘이 열어도 먼저 수락한 사람만 됨 (나머지 409)
- 요청 횟수 제한은 8-4와 같은 묶음 (nginx 분당 10번)

### 8-4c. 받은 초대를 내 계정에 연결 `POST /api/v1/pairs/invites/claim` → 204 (12/22)
본문 `{ "token": "Q2w..." }` (8-3b와 같은 검사). 가입 전에 받은 메일 초대는 대상(`invitee_user_id`)이 비어 있어서, 이 회원으로 채움. **수락은 아님** (`status`는 PENDING 그대로)
- 연결하면 탭을 닫거나 다시 로그인해도 8-5b에 남음. 전에는 초대 주소를 그 탭에만 저장해서, 가입한 뒤 다시 들어오면 받은 초대가 안 보였음
- 화면이 부르는 때 : 메일 링크로 가입한 직후, 초대 화면에서 "다음에 할게요"를 누를 때. **초대 화면을 열거나 이미 있던 계정으로 로그인하기만 했을 땐 부르지 않음** (다른 계정이면 진짜 받을 사람이 못 열게 되므로)
- 연결된 뒤에는 그 회원만 8-3b, 8-4b로 열 수 있음 (보낼 때 이미 회원이었던 초대와 같음). 둘이 동시에 불러도 한 명만 연결됨
- 이미 내 것이면 204. 없는 토큰, 다른 회원 것, 보낸 본인, 끝난 초대, 만료는 모두 같은 404 `"초대를 찾을 수 없어요."`
- 공유 링크(`/invite/{code}`)는 누구나 받을 수 있는 초대라 연결하지 않음
- 요청 횟수 제한은 8-4와 같은 묶음 (nginx 분당 10번)

### 8-4d. 연결된 초대 수락 `POST /api/v1/pairs/invites/received/{pair_id}/accept` → 200 (12/22)
본문 없음. 8-5b에 나온 초대를 토큰 없이 수락함. 응답·처리는 8-4와 같음
- 내 계정에 연결된 이메일 초대가 아니면 404 `"초대를 찾을 수 없어요."` → 그 뒤 PENDING 아님 409 → 만료 410 → 이미 짝꿍 409

### 8-5. 내 짝꿍 목록 `GET /api/v1/pairs?status=ACCEPTED`
```json
{ "items": [ { "pair_id": 12, "partner": { "user_id": 7, "nickname": "현영" }, "status": "ACCEPTED", "accepted_at": "..." } ] }
```
- `status=PENDING`: 내가 보낸 미수락 초대 (`invite_url` 포함)
- `partner`는 내가 requester든 partner든 "상대방"으로 내려줌
- `status`: `ACCEPTED`(생략하면 이것) / `PENDING`만. 그 밖의 값(`ENDED`·`EXPIRED`·소문자·빈 값 등)은 422
- 페이지 없이 전부 내려줌: `{ "items": [...] }`만, `next_cursor` 없음 (1장 "목록" 규칙의 예외 — 보낸 초대는 최대 5개, 짝꿍 수도 적음). 없으면 `{ "items": [] }`
- `ACCEPTED`: 내가 속한 ACCEPTED 관계만 (남의 관계·ENDED 제외). 최근 수락 먼저, 같으면 `pair_id` 큰 것 먼저
- `PENDING`: **내가 보낸 만료 전** PENDING만 (만료 기준은 8-2와 같음. 만료된 초대·남의 초대 제외). 최근에 만든 것 먼저, 같으면 `pair_id` 큰 것 먼저. 받는 사람이 아직 없어서 `partner: null`, `invite_url`은 8-2와 같은 값, 프론트는 `created_at + 7일`로 만료일을 표시
  - 이메일 초대(8-2 `email`)도 같은 목록에 나오지만 `invite_url: null` (토큰 원문을 저장하지 않아 재복사 불가). 받는 사람 정보는 내려주지 않음. 취소는 8-6 그대로
```json
{ "items": [ { "pair_id": 13, "partner": null, "status": "PENDING", "invite_url": "https://<도메인>/invite/Ab9...", "created_at": "2026-11-20T09:00:00+09:00" } ] }
```
- 조회만 하고 DB는 바꾸지 않음

### 8-5b. 내가 받은 초대 `GET /api/v1/pairs/invites/received` (12/22)
홈과 S-09의 "짝꿍 초대가 와 있어요" 카드용
```json
{ "items": [ { "pair_id": 14, "requester_nickname": "현영", "status": "PENDING", "expires_at": "2026-12-25T11:50:00+09:00" } ] }
```
- 내 계정에 연결된(`invitee_user_id = 나`) 만료 전 PENDING 이메일 초대만, 최근에 받은 것 먼저. 보낼 때 이미 회원이었으면 연결 없이도 나옴
- 탈퇴한 사람이 보낸 초대, 이미 짝꿍인 사람이 보낸 초대는 뺌. 보낸 사람은 닉네임만 (REQ-PAIR-003). 없으면 `{ "items": [] }`

### 8-5c. 홈 짝꿍 카드 `GET /api/v1/pairs/today` (12/22)
S-12, REQ-PAIR-003, REQ-PAIR-004. 카드 하나에 필요한 것을 한 번에 줌. 어떤 상황인지는 서버가 정함
```json
{
  "state": "TOGETHER",
  "partner": { "user_id": 7, "nickname": "민수" },
  "challenge": { "id": 30, "title": "점심 먹고 10분 걷기", "filled": 4, "total": 6 },
  "i_checked_today": false,
  "partner_checked_today": true,
  "cheer_options": ["오늘도 해냈네요!", "꾸준함이 멋져요", "저도 곧 할게요"],
  "sent_cheer": null,
  "received_cheer": "고마워요",
  "is_received_yesterday": false
}
```
| `state` (위에서부터 먼저 맞는 것) | 뜻 |
|---|---|
| `INVITED` | 짝꿍이 챌린지에 초대했고 내가 수락 전 |
| `TOGETHER` | 둘 다 참여 중 |
| `WAITING` | 내가 초대했고 짝꿍이 수락 전 |
| `NO_CHALLENGE` | 짝꿍은 있고 함께하는 챌린지가 없음 (`partner`는 최근에 맺은 짝꿍) |
| `NO_PAIR` | 짝꿍 없음 |
- 해당 없는 값은 null, `cheer_options`는 빈 목록, `is_received_yesterday`는 false. `filled`, `total`과 오늘 한 일, 응원은 `TOGETHER`만. `filled`, `total`은 8-11과 같은 계산
- 진행 중(8-9 `ACTIVE`)인 1:1 챌린지만 봄. 끝났거나 짝꿍이 나간 챌린지, 1:N은 뺌
- 챌린지가 여러 개면 하나만 : 오늘 응원을 받은 것, 짝꿍이 오늘 한 것, 어제 응원을 받은 것, 최근에 만든 것 순
- 건강 정보는 없음

### 8-6. 초대 취소·짝꿍 끊기 `POST /api/v1/pairs/{pair_id}/end` → 200
요청 본문 (선택, #306): 화면에서 본 상태. 보낸 초대(대기 중)를 취소하면 `PENDING`, 맺어진 짝꿍을 해제하면 `ACCEPTED`. 새 화면은 항상 보냄
```json
{ "expected_status": "PENDING" }
```
응답
```json
{ "pair_id": 12, "status": "ENDED" }
```
- `expected_status`를 보내면 `PENDING`·`ACCEPTED`만. 그 밖의 값(`ENDED`·`EXPIRED`·소문자·빈 값)과 **명시적 `null`은 422** (새 화면이 값을 못 채운 실수를 검사 없이 통과시키지 않게)
- 본문이 없거나 `{}`처럼 `expected_status` 키가 없으면 **옛 동작**: 상태 비교 없이 잠근 시점 상태대로 처리 (배포 전에 열어 둔 화면 호환, 12/10 팀장님). 이때는 아래 409 경합 방지가 적용되지 않음 → 대기 중 초대를 취소하는 사이 수락되면 짝꿍이 해제될 수 있음 (#306 원래 문제)
- 검사 순서: 행 잠금 → 404(아래) → 상태 비교(`expected_status`를 보냈을 때만) → ENDED. 잠근 뒤 상태가 `expected_status`와 다르면 409 `{ "detail": "그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러와 주세요.", "code": "PAIR_STATUS_CHANGED" }`, DB는 그대로 (예: 대기 중 초대를 보고 취소했는데 그사이 상대가 수락 → 짝꿍을 해제하지 않음). 프론트는 이 code면 8-5 목록을 다시 불러옴
- 배포 순서 제한 없음: 선택값이라 백엔드가 먼저 나가도 옛 화면은 그대로 동작하고, 반영 전 서버는 본문을 무시해서 프론트가 먼저 나가도 됨
- PENDING(내가 보낸 것) → ENDED: 초대 취소
- ACCEPTED(둘 중 누구나) → ENDED, **`pair_key = null`로 비움** → 나중에 다시 짝꿍 맺기 가능
- PENDING은 보낸 사람만 취소, **만료된 초대도 취소 가능** (8-5 목록엔 안 보여도 링크는 남아 있음)
- 없는 `pair_id`·내가 속하지 않은 관계·이미 ENDED는 모두 같은 404 `"짝꿍을 찾을 수 없어요."` (남의 관계가 있는지 알 수 없게)
- 행은 지우지 않음: `status`·`pair_key`·`updated_at`만 바뀌고 `requester_id`·`partner_id`·`invite_code`·`created_at`·`accepted_at`은 이력으로 남음
- 행을 잠근 뒤 판단해서, 같은 초대에 수락과 취소(`expected_status: PENDING`)가 동시에 와도 한쪽만 반영됨: 취소가 먼저면 최종 ENDED·`pair_key` null이고 수락은 409 `"이미 사용된 초대예요."`, 수락이 먼저면 최종 ACCEPTED(수락 값 그대로)이고 취소는 409 `PAIR_STATUS_CHANGED` (#306). `expected_status` 없이 보낸 취소는 수락이 먼저면 그 관계를 끊음 (옛 동작)
- 끊긴 초대의 코드로는 다시 수락할 수 없음 (8-4 409) → 같은 두 사람은 **새 초대**로 다시 짝꿍 (새 `pair_id`, 같은 `pair_key`)
- 진행 중인 1:1 챌린지: 끊은 사람은 LEFT, 남은 사람은 **"종료 / 혼자 계속"을 직접 고름** (자동으로 계속하지 않음) → 8-8
- 1:N 챌린지: 끊은 사람만 LEFT, 나머지는 계속 (11/19 확정). **세부 규칙 (12/24 팀장 확정)** : 끊긴 두 사람이 **둘 다 참여 행이 남아 있는(INVITED·JOINED) 진행 중 1:N 챌린지**마다 (호스트가 아닌 참여자끼리 끊어도 같음)
  - 둘 다 JOINED : 끊은 사람만 LEFT, 나머지는 계속. 끊은 사람이 호스트면 남은 JOINED 중 **먼저 들어온 사람**(8-8 "호스트 넘기기"의 기본값과 같은 순서)에게 호스트를 넘김
  - 한쪽이 아직 INVITED(수락 전) : 끊은 사람이 누구든 **그 초대만 LEFT**, JOINED인 사람은 그대로 (호스트가 초대한 짝꿍과 끊어도 호스트는 남음, 초대받은 사람이 수락 전에 끊으면 그 사람의 초대가 닫힘)
  - 둘 다 INVITED : 정해지지 않아 참여 행을 바꾸지 않음 (수락은 아래 8-8 "현재 호스트와의 짝꿍" 검사로 판단). 정책이 정해지면 반영
  - 체크 기록·참여 행은 지우지 않음. 종료일이 지났거나 ENDED인 챌린지는 그대로 (1:1과 같음)
  - 계정 삭제(2-8, 14-6)는 이 연동을 쓰지 않고 지금 동작 그대로 (1:N에서 삭제한 사람이 나가고 호스트면 먼저 들어온 사람에게 넘김, 남은 JOINED가 없으면 끝냄)
- **구현 상태 (12/15)**: 8-7이 PAIR·GROUP도 만들면서 1:1 연동을 같이 구현함
  - 구현함 : ACCEPTED를 끊으면 같은 트랜잭션에서 **진행 중**(ACTIVE, 종료일 안 지남)인 그 관계의 1:1 챌린지(`pair_id`)에서 끊은 사람을 LEFT로 (INVITED여도 LEFT). 참여 행·체크·`pair_id`는 남김. 남은 사람은 8-8 "남은 사람이 고르기"(`decision_required`, 종료, `continue-solo`). 종료일이 지났거나 ENDED인 챌린지는 그대로 (지난 목록은 JOINED만 보여서 기록이 사라지지 않게)
  - 잠금 순서 : `pairs` 행 → 그 챌린지 행들(id 순 `FOR UPDATE`) → 참여 행(`FOR UPDATE`, 그사이 커밋된 수락도 봄). 챌린지 쪽 흐름(체크, join, end, continue-solo, leave)은 챌린지 행만 잠그고 짝꿍 상태는 읽기만 해서 거꾸로 잡는 순서가 없음
  - 자정 경계 (#434 CodeRabbit) : 챌린지 행 잠금을 기다리는 동안 자정을 넘을 수 있어서, **잠금을 얻은 뒤 KST 시각을 다시 읽어** 챌린지마다 진행 중인지 다시 봄. 그사이 종료일이 지났으면 참여 상태·기록을 바꾸지 않음 (짝꿍 관계는 끊김). LEFT로 바꾼 시각도 이 시각
  - **1:N 연동 (12/24 구현)** : 위 세부 규칙. 같은 트랜잭션에서 1:1 처리 뒤에 두 사람이 함께 있는 진행 중 1:N 챌린지 행들을 id 순 `FOR UPDATE`로 잠그고, 참여 행을 `FOR UPDATE`로 다시 읽어 판단 (그사이 커밋된 수락·나가기·호스트 넘기기도 봄). 호스트인지는 잠근 챌린지 행의 `created_by`로 봄. 자정 경계도 1:1과 같이 잠금 뒤 시각으로 다시 봄
  - **아직 아님 (정책 확인 중)** : 1:1에서 호스트가 끊었는데 상대가 아직 INVITED라 남은 JOINED가 0명이 되는 경우(참여 행을 바꾸지 않고 자동 종료도 안 함. 상대는 수락 409, 거절만 가능. 1:1 동작은 바꾸지 않음), 1:N에서 끊긴 두 사람이 둘 다 INVITED인 경우(위)

### 8-7. 챌린지 만들기 `POST /api/v1/challenges` → 201
S-14, S-10 "이걸로 챌린지 만들기"
```json
{
  "challenge_template_id": 1,
  "title": "점심 먹고 10분 걷기",
  "times_per_week": 3,
  "starts_on": "2026-11-23",
  "ends_on": "2026-12-20",
  "mode": "PAIR",
  "invite_user_ids": [7]
}
```
| 필드 | 규칙 |
|---|---|
| challenge_template_id | 기본 목록 id 또는 null(직접 만들기) |
| title | 1~100자. 생략하면 템플릿 제목. 물 마시기는 이름을 비워도 화면이 채워 보냄 : 혼자면 "물 9잔 마시기"(몸무게로 계산하거나 고른 잔 수), 짝꿍과 함께면 "물 마시기"(잔 수로 몸무게를 짐작하지 않게). 이름에 잔 수를 직접 쓰는 것은 막지 않고, 함께하는 사람에게만 빼고 보여 줌 (8-9 "물 마시기 제목") |
| times_per_week | 1~7 |
| starts_on | 오늘(KST) 이후. 생략하면 오늘 |
| ends_on | null(기한 없음) 또는 starts_on 이후 |
| mode | `SOLO` / `PAIR`(1:1) / `GROUP`(1:N, 12/4 이후) |
| invite_user_ids | SOLO: 빈 배열 / PAIR: 정확히 1명 / GROUP: 1~3명 (나 포함 2~4명) |

**검사**
- 초대 인원·중복·본인 (12/15 구현, **422** 보낸 값만 봐도 틀림, 1장 "400 대신 422") : 인원이 위 표와 다르면 SOLO `"혼자 하는 챌린지는 초대할 수 없어요."` / PAIR `"1:1 챌린지는 짝꿍 1명을 초대해 주세요."` / GROUP `"함께하는 챌린지는 짝꿍 1~3명을 초대할 수 있어요."`, 같은 id 두 번 `"같은 짝꿍을 두 번 초대할 수 없어요."`, 내 id `"나는 초대할 수 없어요."`
- 초대 대상은 모두 **나와 ACCEPTED인 짝꿍**이어야 함 → 아니면 409 `"짝꿍으로 맺은 사람만 초대할 수 있어요."` (한 명이라도 아니면 아무것도 만들지 않음. 없는 사용자도 같음)
  - 저장 트랜잭션에서 그 `pairs` 행들을 `SELECT … FOR UPDATE`로 잠그고 확인 → 8-6 끊기와 한 줄로 서서, 만드는 도중 끊긴 짝꿍은 초대하지 않음
- PAIR: 그 짝꿍의 `pairs.id`를 `challenges.pair_id`에 넣음 / GROUP·SOLO: `pair_id = null`

**저장 (한 트랜잭션)**
1. `challenges` 1행, `status = ACTIVE`, `created_by = 나`
2. `challenge_participants`: **만든 사람(= 호스트)은 `JOINED` + `joined_at = 지금`**, 초대한 사람은 `INVITED`
3. 초대 알림 — **12/18 웹 푸시만** : 1:1(PAIR)을 만들면 응답 뒤에 초대받은 짝꿍에게 웹 푸시 (12장 "12/18 구현 범위"). GROUP 초대와 알림 목록(12-1)은 후속, 그 전까진 8-9 목록(INVITED도 보임)에서 확인

**응답 201** (12/16 정리, 모드마다 다름)
- `SOLO` : `{ id, title, mode: "SOLO", times_per_week, starts_on, ends_on, status: "ACTIVE", participants: [나 1명 (user_id, nickname, status: JOINED, times_per_week, is_me: true)], my_checks: [], crisis_notice }`. 8-9 상세의 `challenge_template_id`·`my_started_on`·`ended_at`·`is_owner`·`decision_required`는 **넣지 않음** (필요하면 8-9 상세를 다시 조회)
- `PAIR`·`GROUP` : 8-9 상세를 그대로 돌려줌 (참여자에 INVITED 포함) + `crisis_notice: null` (위기 표현이면 아래처럼 만들지 않아서 늘 null)

**위기 표현 (REQ-NFR-015, 12/4 지연 결정)**: 사용자가 직접 쓴 `title`에 자해·자살 표현이 있으면 (6-1과 같은 서버 키워드 목록, 템플릿 제목은 검사 안 함)
- `SOLO`: 나만 보여서 그대로 만들고 201 응답에 `crisis_notice` (6-1과 같은 모양 `{ "title", "message", "phone": "109" }`). 없으면 `null`. 8-9 상세·목록에는 안 붙임
- `PAIR`·`GROUP`: 제목이 짝꿍에게 보여서 **만들지 않음** → 422 `"함께하는 챌린지 이름은 짝꿍에게 보여서 이 표현은 쓸 수 없어요. 혼자 하기로 만들거나 이름을 바꿔 주세요."` + `code: CRISIS_TITLE_SHARED` + 같은 높이 `crisis_notice` (1장 `AppError`). 다른 검사보다 먼저 봄
- 서버 로그엔 "위기 표현 안내 1건 (챌린지 제목)"만, 제목은 남기지 않음

**몸에 해로운 목표 (12/16 지연 결정, 직접 만들기 열면서 추가)**: 사용자가 직접 쓴 `title`에 굶기, 단식, 약 끊기, 약 건너뛰기, 약 줄이기처럼 몸에 해로울 수 있는 목표가 있으면 **만들지 않음** → 400 `"건강에 해로울 수 있는 목표라 만들 수 없어요. 식사량이나 약은 의사와 상의해 주세요."` (모든 mode)
- 서버 키워드 목록(`app/services/challenge_title_rules.py`, 띄어쓰기 지우고 찾음). 템플릿 제목은 검사 안 함
- 키워드 바로 뒤에 부정(`지않`, `지말`, `안하`, `금지`, `그만`, `멈추` 등)이 붙으면 "하지 않겠다"는 목표라 막지 않음 ("단식하지 않기", "약 끊지 말기", "단식은 금지", #475 지희 리뷰). 사이에는 `하`, `을 하`, `를 하`, `은`, `는`, `먹`("약 걸러 먹지 않기")만 올 수 있음. "혈압약 끊고 술 금지"처럼 다른 행동으로 넘어간 뒤의 부정은 그 키워드 것이 아니라 막음 (#475 지희 2차 리뷰). 같은 키워드가 다른 곳에 부정 없이 또 나오면 막음
- 위기 표현이 같이 있으면 위기 표현 규칙(위)을 먼저 따르고 이 검사는 건너뜀 (109 안내가 우선)
- 로그엔 "해로운 목표 1건 (챌린지 제목)"만, 제목은 남기지 않음

### 8-8. 챌린지 초대 수락·거절·나가기·종료 (11/19 확정)
| API | 누가 | 바뀌는 상태 | 규칙 |
|---|---|---|---|
| `POST /api/v1/challenges/{id}/join` | 초대받은 사람 | INVITED → JOINED, `joined_at = 지금` | `times_per_week`(개인 목표)를 같이 보낼 수 있음, 안 보내면 챌린지 기본값. **12/15 구현** : 본문 `{ "times_per_week": 1~7 }`(생략 가능, 범위 밖 422. 12/16부터 strict 정수라 `true`·`false`·숫자 문자열도 422) → 200 + 8-9 상세. 초대받지 않았거나 이미 거절·나감 404 `"챌린지를 찾을 수 없어요."`, 이미 JOINED 409 `"이미 참여 중인 챌린지예요."`, ENDED이거나 `ends_on`이 지남 409 `"이미 끝난 챌린지예요."` (end와 같은 경계, 종료일 당일은 수락 가능). end·체크와 같은 챌린지 행 잠금을 먼저 잡아 end와 한 줄로 섬. 짝꿍 관계 검사는 아래 "짝꿍 관계가 끝난 챌린지의 초대" |
| `POST /api/v1/challenges/{id}/decline` | 초대받은 사람 | INVITED → LEFT | **12/15 구현** : 204. 404·409는 join과 같음 (끝난 챌린지의 초대는 거절 가능). 거절하면 내 목록·상세에서 사라지고, 다른 참여자의 상세에는 `LEFT`로 남음 |
| `POST /api/v1/challenges/{id}/leave` | 참여자 | JOINED → LEFT | 체크 기록은 남김. 1:N 호스트면 아래 "호스트 넘기기", 1:1이면 남은 사람이 고르기. **12/24 구현** : 본문 `{ "new_owner_user_id": 7 }`(생략 가능, 1:N 호스트만 씀, strict 정수라 정수가 아니면 422) → **204** (12/24 팀장 확정, decline과 같음. 호스트가 바뀌었는지는 화면이 8-9 상세를 다시 조회해 `is_owner`로 봄). 검사 순서 : 참여자가 아니거나 이미 거절·나감 404 `"챌린지를 찾을 수 없어요."`(두 번 눌러도 두 번째는 404, join·decline과 같음) → 아직 수락 전(INVITED) 409 `"아직 수락하지 않은 초대예요. 거절하기를 써 주세요."`(구현 제안 : 명세에 없어서 상태가 맞지 않는 요청은 join의 "이미 참여 중"처럼 409, 문구는 decline으로 안내) → ENDED이거나 `ends_on`이 지남 409 `"이미 끝난 챌린지예요."`(12/24 팀장 확정, end·join과 같은 경계) → 나 말고 JOINED가 없음 409 `"함께하는 분이 없어서 나갈 수 없어요. 챌린지 끝내기를 써 주세요."` → 1:N 호스트가 고른 `new_owner_user_id`가 후보가 아님 409 `"새 호스트는 함께 참여 중인 분 중에서 골라 주세요."`(12/24 팀장 확정). 409이면 DB는 그대로. 체크·end·join과 같은 챌린지 행 잠금을 먼저 잡고 참여 행을 `FOR UPDATE`로 다시 읽어 판단 |
| `PATCH /api/v1/challenges/{id}/me` | 참여자 | 개인 목표 변경 | 1~7, 다음 주 월요일부터 적용 (이번 주 칸 수가 바뀌지 않게) |
| `PATCH /api/v1/challenges/{id}` | **호스트만** | 제목·기간·기본 횟수 수정 | 그 외 403 `"호스트만 바꿀 수 있어요."` |
| `POST /api/v1/challenges/{id}/invites` | **호스트만** | 짝꿍 추가 초대 (INVITED) | 1:N만, 8-7과 같은 검사 (짝꿍만, 총 4명까지) |
| `POST /api/v1/challenges/{id}/end` | **호스트만** | ACTIVE → ENDED, `ended_at = 지금` | **`ended_at`과 아래 규칙은 12/10 초안 (정할 것 35번)**. `ends_on`(종료 예정일)은 그대로 둠 (지희 #354 리뷰). **JOINED가 나 혼자일 때만**. `ends_on`이 이미 지났으면(KST 오늘보다 앞) 409 `"이미 끝난 챌린지예요."` → `ended_at`은 늘 일찍 끝낸 시각만 뜻함 (#354 CodeRabbit). 같이 하는 사람이 있으면 409 `"함께하는 분이 있어서 끝낼 수 없어요."` 삭제가 아니라 ENDED (기록 보존). **성공 200 + 8-9 상세와 같은 본문** (`status: ENDED`, `ended_at` 채움 → 화면이 다시 조회하지 않고 바로 갱신). 호스트가 아니면 403 `"호스트만 끝낼 수 있어요."`, 참여자가 아니거나 없는 챌린지는 404 `"챌린지를 찾을 수 없어요."` (남의 챌린지가 있는지 드러나지 않게 403보다 먼저). 검사 순서 403 → 409 이미 끝남 → 409 함께하는 분 (#408) |
| `DELETE /api/v1/challenges/{id}` | **호스트만** | 챌린지 행 삭제 (참여, 체크 행은 CASCADE로 같이 지워짐) | **12/14 초안 (지연)**. 잘못 만든 챌린지를 지우는 용도. **나 말고 INVITED, JOINED가 없고 체크가 0개일 때만** (상태는 ACTIVE, ENDED 상관없음). 성공 204. 호스트가 아니면 403 `"호스트만 지울 수 있어요."`, 함께하는 분이 있으면 409 `"함께하는 분이 있어서 지울 수 없어요."`, 체크가 하나라도 있으면 409 `"기록이 있는 챌린지는 지울 수 없어요. 끝내기를 써 주세요."` (기록은 end로 남김). 검사 순서는 end와 같게 403 → 409 함께하는 분 → 409 기록. end, 체크와 같은 챌린지 행 잠금 안에서 판단 (지우는 동안 체크가 들어와도 기록이 사라지지 않게) |
| `POST /api/v1/challenges/{id}/hide` | 참여자 (JOINED) | 내 참여 행만 `hidden_at = 지금` (챌린지, 다른 사람 참여 행, 체크는 그대로) | **12/15 초안 (지연, 지희와 논의, 정할 것 36번)**. 기록이 있어 지울 수 없는 지난 챌린지를 **내 목록에서만** 빼는 용도 (기록 없으면 위 DELETE, 기록 있으면 hide). **지난 챌린지(8-9 `view=PAST` 기준)만**. 진행 중이면 409 `"지난 챌린지만 숨길 수 있어요."` (진행 중인 챌린지를 목록에서 빼려면 혼자는 end 뒤 숨기기, 같이 하는 건 leave. LEFT는 원래 8-9 목록에 안 나와서 숨길 필요 없음) 이미 숨겼으면 그대로 204 (다시 눌러도 같음). 성공 204. 참여자가 아니거나 없는 챌린지는 404 `"챌린지를 찾을 수 없어요."`. 숨긴 챌린지는 8-9 목록에서 빠지고, 체크 기록은 7-3, 8-11, 재학습 계산에 그대로 씀. 다시 보이기는 1차에 없음 |

**호스트가 나갈 때 — 1:N만 (호스트 넘기기)**
```json
POST /api/v1/challenges/{id}/leave
{ "new_owner_user_id": 7 }
```
- `new_owner_user_id`: 남은 JOINED 중 한 명. 안 보내면 **먼저 들어온 사람**(`joined_at`이 가장 빠른 JOINED)
- 넘긴 뒤 나는 LEFT, `challenges.created_by`를 새 사람으로 바꿈 (`created_by` = 현재 호스트, 11/19 ERD 확정)
- 화면: 1:N은 "이제 ○○님이 호스트예요" 안내 / **1:1은 호스트를 화면에 표시하지 않음**
- 1:1에서 호스트가 나가면 넘기기 없이 아래 "남은 사람이 고르기"로 감 (`new_owner_user_id`를 보내도 무시)
- 남은 JOINED가 없으면 나가기 대신 `end`로 안내 (409). 1:1에서 상대가 아직 INVITED인 경우도 같음 (12/24 팀장 확정)
- **12/24 구현 (팀장 확정)**
  - 후보 = 나 말고 남은 JOINED (INVITED·LEFT·참여자가 아닌 사람·나 자신은 후보가 아님 → 409, 바꾸지 않음). 기본값은 `joined_at`이 가장 빠른 사람, 같으면 참여 행 id가 작은 사람, `joined_at`이 빈 옛 행은 맨 뒤 (계정 삭제의 호스트 넘기기와 같은 순서, `challenge_rules.default_next_host`)
  - 호스트가 아닌 참여자가 `new_owner_user_id`를 보내면 무시 (넘길 호스트 권한이 없음, 1:1에서 무시하는 것과 같게. 구현 제안)
  - 호스트 넘김 안내는 별도 푸시 없이 화면에서 (12/24 팀장 확정). 화면은 8-9 상세의 `is_owner`, 참여자 목록으로 보여 줌
  - 나간 사람의 체크는 그대로 남아 물방울 정산(8-16)도 체크할 때 남긴 `reward_mode`대로 들어감. 남은 사람의 새 체크 보상 유형은 지금 규칙대로 그때 JOINED 수로 정함 (나 혼자 남으면 SOLO 1개)

**1:1에서 짝꿍이 끊거나 나갔을 때 — 남은 사람이 고르기**
- 조건: `pair_id`가 있는 챌린지에서 상대가 LEFT이거나 짝꿍이 ENDED → 목록·상세 응답에 `"decision_required": true`
  - 12/15 구현 : **내가 JOINED이고 진행 중**(ACTIVE, 종료일 안 지남)일 때만 true. 상대가 초대를 거절(LEFT)해도 같음. 수락을 기다리는 INVITED는 아님
- 고르기 전엔 체크 불가 (409 `"계속할지 먼저 골라 주세요."`) → 자동으로 계속되지 않게
  - 12/15 구현 : 새 체크만 막음(이미 한 날을 다시 보내도 409), **체크 취소는 허용**. 검사 위치는 기존 "참여 중·진행 중" 검사 뒤, 날짜 검사 앞
- **고르는 중인 챌린지의 집계 (12/16 확정, 팀장 답변)**
  - 고르기(종료 / 혼자 계속) 전까지 **달성률 집계에서 뺌** : 7-3 요약 카드 `challenge`(12/17 구현, 최현영), 챗봇 `challenge_progress` Tool(구현 예정, 담당 이지희, 고르는 중인 챌린지가 있으면 "고르는 중인 챌린지가 있어요" 안내)
  - **챌린지 목록(8-9)에서는 빼지 않음**. 화면은 `decision_required`로 "종료 / 혼자 계속 고르는 중"을 보여 줌 (필드 그대로 유지)

| 선택 | API | 처리 |
|---|---|---|
| 혼자 계속 | `POST /api/v1/challenges/{id}/continue-solo` | `pair_id = null` → 혼자 챌린지로 (참여 기록은 `challenge_participants`에 남음). **12/15 구현** : 200 + 8-9 상세(`mode: SOLO`). 고른 사람이 호스트가 아니면 `created_by`를 그 사람으로 (혼자 남은 챌린지를 나중에 끝내거나 지울 수 있게). 아직 수락하지 않은 초대(INVITED)는 같은 트랜잭션에서 LEFT로 닫음 (12/16, 그 초대로는 수락할 수 없고 404. 참여 행·체크는 남김). 참여자가 아니면 404 `"챌린지를 찾을 수 없어요."`, 끝났으면 409 `"이미 끝난 챌린지예요."`, 골라야 하는 상태가 아니면 409 `"혼자 계속할 수 있는 상태가 아니에요."` (이 순서) |
| 종료 | `POST /api/v1/challenges/{id}/end` | ACTIVE → ENDED (이 경우는 남은 사람이 호스트가 아니어도 허용). **12/15 구현** : 골라야 하는 상태가 아닐 때 호스트가 아닌 사람은 그대로 403 |

- 컬럼 추가 없이 "`pair_id`가 남아 있고 상대가 빠졌는지"로 판단
- 짝꿍 관계가 끝난 1:1 챌린지의 초대는 수락할 수 없음 → join 409 `"짝꿍 관계가 끝나서 참여할 수 없어요."` (12/15, 검사 순서 이미 JOINED → 끝남 → 짝꿍 끝남. 거절은 됨)
  - **1:N도 같음 (12/24 팀장 확정)** : 초대받은 사람과 **현재 호스트**(`challenges.created_by`, 처음 초대한 사람이 아님) 사이에 ACCEPTED 짝꿍 관계가 없으면 join 409 같은 문구. 호스트가 넘어간 뒤에는 새 호스트와 짝꿍이면 수락할 수 있고 아니면 409. 거절은 그대로 됨. 짝꿍 행은 1:1처럼 잠그지 않고 챌린지 행 잠금 뒤에 읽기만 (8-6 끊기와 동시에 오면 : 끊기가 먼저 커밋되면 초대가 이미 LEFT라 404이거나 관계가 끝나 409, join이 먼저 커밋되면 끊기가 참여 행을 다시 읽어 둘 다 JOINED 규칙으로 처리)
- 고르기, 체크, join, end, continue-solo, leave는 모두 같은 챌린지 행 잠금을 먼저 잡음 → 8-6 끊기와 한 줄로 섬 (8-6 "구현 상태")

### 8-9. 챌린지 목록·상세
`GET /api/v1/challenges?status=ACTIVE` (S-13, 홈 S-12) — 내가 INVITED·JOINED인 것
```json
{ "items": [ {
  "id": 30, "title": "점심 먹고 10분 걷기", "challenge_template_id": 1, "mode": "PAIR", "status": "ACTIVE",
  "partners": [ { "nickname": "현영", "status": "JOINED" } ],
  "my_status": "JOINED", "my_times_per_week": 3,
  "this_week": { "checked": 2, "target": 3 }, "total_checked": 9,
  "streak_weeks": 2, "checked_today": false,
  "is_owner": true, "decision_required": false
} ] }
```
`GET /api/v1/challenges/{id}` (S-15, S-17)
```json
{
  "id": 30, "title": "점심 먹고 10분 걷기", "challenge_template_id": 1, "mode": "PAIR", "times_per_week": 3,
  "starts_on": "2026-11-23", "ends_on": "2026-12-20", "status": "ACTIVE",
  "participants": [
    { "user_id": 3, "nickname": "민수", "status": "JOINED", "times_per_week": 3, "is_me": true },
    { "user_id": 7, "nickname": "현영", "status": "JOINED", "times_per_week": 2, "is_me": false }
  ],
  "my_checks": ["2026-11-24", "2026-11-26"],
  "is_owner": true, "decision_required": false
}
```
- 상세 `participants[].times_per_week`는 각자의 주간 목표 횟수 (같은 챌린지 참여자에게 공개, 8장 공통 원칙·REQ-PAIR-003)
- **물 마시기 제목** (12/24): 기본 습관이 `WATER`인 챌린지는 만든 사람에게는 쓴 제목 그대로, 함께하는 사람(초대 포함)에게는 "10잔", "2L"처럼 숫자로 쓴 물의 양을 뺀 제목을 줌 ("물 10잔 마시기" → "물 마시기"). "열 잔"처럼 한글로 쓴 수는 그대로 보임. 잔 수는 사람마다 다르고 만든 사람의 몸무게를 짐작할 수 있어서. DB `title`은 그대로 두고 응답에서만 뺌. 목록, 상세, 8-5c 홈 짝꿍 카드, 8-16 물방울 이력, 이번 주 목표 알림이 모두 같음. 혼자 계속하기와 나가기(8-8), 짝꿍 끊기(8-6), 계정 삭제(14-6)로 호스트가 바뀔 때만 새 호스트에게 보이던 제목으로 저장함
- 목록 `partners` (12/30): 나를 뺀 참여 중(`JOINED`), 초대 중(`INVITED`)인 사람의 닉네임과 상태. 나간 사람은 빼고, 아무도 없으면 `[]`. 홈과 챌린지 탭 카드가 "민수님과 둘이", "민수님 외 1명과 함께"를 보여 줄 때 씀 (나만 하는 챌린지엔 안 적음)
- `is_owner`는 목록과 상세가 같은 값 → 아래 "상세 `is_owner`"
- 화면 순서(11/19 결정): **"이번 주 N회·누적" 먼저, 연속은 아래**
- `challenge_template_id`: 어느 기본 습관(8-1)으로 만들었는지, 직접 만들었으면 null. S-13 "해 볼 수 있는 챌린지"에서 진행 중인 습관을 뺄 때 씀 (12/4)
- 연속 = **목표를 채운 주가 몇 주 연속인지**(`streak_weeks`, 11/19 확정). 이번 주는 진행 중이라 지난주까지로 셈

**진행 중 / 지난 챌린지 나누기** (12/10 초안, 정할 것 35번)
- 지금은 종료일이 지나도 `status`가 `ACTIVE`로 남아서(바꾸는 코드 없음) 목록, 홈에 계속 보이고 체크만 409가 남
- 목록 쿼리 `view`로 나눔. **DB `status`는 그대로 두고 조회할 때 날짜로 판단** (매일 바꾸는 배치는 두지 않음, KST 오늘 기준)

| `view` | 들어가는 것 | 순서 |
|---|---|---|
| `ACTIVE` (생략하면 이것) | `status = ACTIVE` 이고 `ends_on`이 null이거나 오늘 이후 | 지금처럼 |
| `PAST` | `status = ENDED`(8-8 end) 이거나, `ends_on`이 오늘보다 앞 | **실제로 끝난 날** 늦은 것 먼저 : `ended_at`(KST 날짜)이 있으면 그것, 없으면 `ends_on` |

- 대상 참여 상태 : `ACTIVE`는 지금처럼 INVITED, JOINED. `PAST`는 **JOINED로 끝까지 한 것만** (중간에 나간 LEFT는 1차에서 안 보임)
- 숨긴 챌린지 : 내 참여 행 `hidden_at`이 있으면 `ACTIVE`, `PAST` 둘 다에서 뺌 (8-8 hide, 12/15 초안)
- 목록 항목에 `starts_on`, `ends_on`, `my_started_on` 추가 (두 view 모두). `my_started_on`은 상세와 같은 계산(시작일과 내 수락일 중 늦은 날, 수락 전이면 null). 화면 기간과 달성 주가 같은 기준이 되게 목록 기간은 `my_started_on`부터 보여 줌 (지희 #362 리뷰). `ACTIVE` 항목에도 `total_weeks`, `achieved_weeks` 추가 : **이번 주는 빼고** 지난주까지 참여한 주 수와 그중 목표를 채운 주 수 (아래 PAST와 같은 계산). 화면은 지난 주들 칸 + 이번 주 칸 하나(깜빡임, 목표를 채우면 칠함)로 보여 줌 (12/11 지연). `PAST` 항목엔 `ended_at`(중도 종료만, 아니면 null)과 `end_type` 추가 : `EARLY`(8-8 end로 내가 직접 끝냄. 혼자, 짝꿍이 빠진 뒤 종료 선택, 1:N에서 나만 남아 끝냄 모두) / `PERIOD_OVER`(기간이 다 됨). 중도 종료도 "실패"가 아니라 그동안 한 기록을 보여 주는 화면으로 (지희 #354 리뷰). `PAST` 항목의 `this_week`는 `null`, `checked_today`는 `false` (지난 챌린지엔 이번 주가 없음), `total_checked`, `streak_weeks`는 그대로. `PAST` 항목엔 **`total_weeks`, `achieved_weeks`** 도 추가 : 참여 기간(시작은 `my_started_on`, 끝은 실제로 끝난 날)이 걸친 주(월~일) 수와 그중 목표를 채운 주 수 (그 주 기간 안 체크 수 ≥ 내 주 목표, 개인 목표가 없으면 챌린지 목표. 상세 "목표 채운 주 N주 중 M주"와 같은 기준). 화면 표시 (12/11 지연 확정, "일찍 끝냄, 기간 끝남"은 잘했는지와 섞여 헷갈려서) : 성과는 모든 경우 "4주 중 3주 달성", 다 채우면 "4주 모두 달성". 끝난 방식은 `end_type = EARLY`이고 `ends_on`이 있을 때만(종료일 전에 내가 끝냄) "기간 전 마침", 기간이 다 됐거나 종료일 없이 끝낸 건 표시 안 함. 짝꿍이 빠진 뒤 "종료"를 고른 것도 내가 직접 끝낸 것(`EARLY`)과 같음
- `view` 말고 그 밖의 값(소문자 포함)은 422. 기존 `status` 쿼리는 그대로 둠. 다만 `view`를 안 보내면 `ACTIVE`로 걸러서 **`status=ACTIVE`만 보내던 화면(목록, 홈)도 종료일 지난 챌린지를 더는 안 받음** (이게 목적, 화면 쪽 바꿀 것 없음)
- 상세(아래)는 `ended_at`과 `my_started_on` 추가. `my_started_on` = 내 실제 참여 시작일, 서버가 `starts_on`과 내 `joined_at` KST 날짜 중 늦은 날로 계산해 줌 (화면이 `joined_at`을 따로 받지 않게, #354 CodeRabbit). 아직 수락 전(INVITED)이면 `joined_at`이 없어서 `null` (참여 기간을 보여 주지 않음). 화면은 `ends_on`이 지났거나 `ended_at`이 있으면 끝난 챌린지로 보여 줌 (#353). 끝난 챌린지 상세에서 보여 줄 것 (1차) : 실제 참여 기간(시작은 `my_started_on`, 끝은 `ended_at` 날짜, 없으면 `ends_on`. #354 CodeRabbit). 시작하기 전에 끝낸 챌린지(끝난 날이 `my_started_on`보다 앞)는 기간을 거꾸로 보여 주지 않고 "시작하기 전에 끝낸 챌린지예요." 한 줄과 "다시 도전하기"만, 누적 실천 횟수, 주별 기록과 목표 채운 주(#353에 있음), **"다시 도전하기"**(S-14 만들기를 같은 습관, 같은 주 목표로 채워서 엶). 시작 전과 참여 기간의 건강 기록 변화는 비교 기준을 정해야 해서 기능 동결(12/20) 뒤 검토
- **7-3 요약 카드 `challenge`도 같은 기준** (현영 #354 리뷰) : 지금은 `status = ACTIVE`만 보고 목표를 더해서 종료일 지난 챌린지가 분모에 남음. 종료일 지난 것은 빼되, **그 주 월요일 이후에 끝난 챌린지는 그 주까지는 넣음** (월~끝난 날 체크는 진짜 기록이라, 끝난 날은 `ended_at` 날짜, 없으면 `ends_on`). 서버 7-3은 현영
- 8-8 `end`는 SOLO부터 먼저 만들었고(#408), 12/15부터 8-7이 PAIR·GROUP도 만듦. end는 여전히 JOINED가 나 혼자일 때만 (1:1에서 짝꿍이 빠진 뒤 남은 사람의 종료 포함). 끝내면 `ENDED`와 `ended_at`, 다음 조회부터 `PAST`로 감
- 상세 `decision_required` (12/15) : 목록과 같은 값 (8-8 "남은 사람이 고르기")
- 상세 `is_owner` (12/14 초안, 12/17 구현) : 목록과 같은 값(`created_by`가 나인지). 초대받은 사람은 수락 전후 모두 false, `continue-solo`를 고른 사람은 호스트가 되어 true. 상세와 같은 본문을 주는 `join`, `end`, `continue-solo`, 8-7 PAIR·GROUP 응답에도 있음. 1:1에서 짝꿍이 빠져 고르는 중(`decision_required: true`)이면 false여도 `end`를 쓸 수 있음(8-8). 상세 화면이 "챌린지 끝내기", "챌린지 삭제" 버튼을 호스트에게만 보여 줄 때 씀. 버튼은 같이 하는 사람이 없을 때만, 삭제는 체크가 0개일 때만 보이고, 아니면 끝내기만 보임
- ERD : `challenges.ended_at` DATETIME null 추가 (8-8 end에서만 채움, 기간 만료는 채우지 않음)

### 8-10. 완료 체크 (S-12, S-15)
`POST /api/v1/challenges/{id}/checks`
```json
{ "checked_on": "2026-11-19" }
```
- 생략하면 오늘(KST). **오늘·어제만** 가능(제안서 "전날 소급") → 그 밖이면 400 `"오늘 또는 어제 날짜만 체크할 수 있어요."` (12/18 구현 기준으로 고침, 1장 422 전환 대상)
- 이미 있으면 그대로 200 (두 번 눌러도 1번), 새로 만들면 201 — (challenge, user, checked_on) 유니크
- JOINED가 아니면 400 `"참여 중인 챌린지만 체크할 수 있어요."`, 챌린지가 ACTIVE가 아니면 400 `"진행 중인 챌린지만 체크할 수 있어요."`, 기간(`starts_on`~`ends_on`) 밖이면 400 `"챌린지 진행 기간이 아니에요."` (12/18 구현 기준으로 고침). 1:1에서 짝꿍이 빠져 "종료 / 혼자 계속"을 고르기 전이면 409
- 응답: `{ "checked_on": "2026-11-19", "this_week": { "checked": 3, "target": 3 } }` → 목표를 채우면 프론트가 "이번 주 목표를 달성했어요!" (REQ-NFR-003 문구 규칙)
- 물방울 보상 (12/23 팀장 확정, 8-16) : 체크를 **새로 만들 때만** 그때의 보상 유형을 `challenge_checks.reward_mode`에 남김 (나 말고 JOINED가 있으면 PAIR·GROUP, 없으면 SOLO). 이미 있는 체크를 다시 눌러도(200) 바뀌지 않음. 요청, 응답, 상태 코드는 그대로

`DELETE /api/v1/challenges/{id}/checks/{checked_on}` → 204 (잘못 누른 것 취소, 오늘·어제만). 그 밖의 날짜, JOINED 아님, ACTIVE 아님은 체크와 같이 400 (12/18 구현 기준)

### 8-11. 함께 채운 칸 `GET /api/v1/challenges/{id}/progress?week_start=2026-11-23`
S-17 · 11/19 결정 "함께 채운 칸 ÷ 전체 칸"
```json
{
  "week_start": "2026-11-23",
  "filled": 4, "total": 5,
  "members": [
    { "nickname": "민수", "is_me": true,  "filled": 3, "target": 3, "checked_days": ["MON", "WED", "FRI"] },
    { "nickname": "현영", "is_me": false, "filled": 1, "target": 2, "checked_days": ["TUE"] }
  ]
}
```
- 사람별 `filled = min(이번 주 체크 수, 개인 목표)` → **목표를 넘긴 체크는 칸에 안 더함**
- `total` = JOINED 참여자 개인 목표의 합. 순위·막대 비교 필드는 두지 않음
- SOLO도 같은 형태(멤버 1명) → 프론트 컴포넌트 하나로 처리
- **12/15 구현**
  - `week_start`는 필수, 그 주 **월요일**. 없거나 날짜가 아니거나 월요일이 아니면 422 (FastAPI 기본 모양, `loc: ["query", "week_start"]`). 다음 주를 만들 수 없는 끝 날짜(`9999-12-27`)도 422
  - 권한 (12/16 팀장 확정, #471 리뷰) : **내가 JOINED인 챌린지만**. 수락 전(INVITED)·나감(LEFT)·남의 챌린지·없는 챌린지는 모두 같은 404 `"챌린지를 찾을 수 없어요."` (있는지도 모르게). 8-9 상세는 그대로 INVITED도 볼 수 있음
  - `members`는 **JOINED만**. INVITED·LEFT는 빼고, 나간 사람의 체크 행은 지우지 않음. 개인 목표가 없으면 챌린지 목표
  - 순서 : 나 먼저, 그다음 수락(`joined_at`) 순, 같으면 user_id 순 (user_id는 응답에 안 줌)
  - `checked_days` : 그 주에 실제로 체크한 요일 전부(목표를 넘긴 날도), `MON`~`SUN` 순. `filled`는 목표까지만
  - 챌린지 기간 밖의 주도 200 (12/16 팀장 확정. 그 주 체크만 셈. 체크는 8-10에서 기간 안에서만 생겨서 보통 0)
  - 쿼리 수는 참여자 수와 상관없이 고정 (JOINED 참여자·닉네임 한 번, 그 주 체크 한 번)

### 8-12. 짝꿍 응원 `GET`, `POST /api/v1/challenges/{id}/cheers`
S-12, S-17, REQ-PAIR-004, REQ-NFR-015 (12/22 구현, 전에 있던 명세를 고침). 1:1 챌린지만. 화면은 홈 짝꿍 카드와 챌린지 상세가 같은 부품을 씀

`GET` 응답 200
```json
{ "cheer_options": ["오늘도 해냈네요!", "꾸준함이 멋져요", "저도 곧 할게요"], "sent_cheer": null, "received_cheer": "고마워요", "is_received_yesterday": false }
```
- `cheer_options` : 지금 상황에 맞는 정해진 말 3개, 서버가 고름 (`app/services/cheer_texts.py`). 지금 보낼 수 없는 챌린지(아래 409)면 빈 목록
- `sent_cheer` : 오늘(KST) 내가 보낸 말. `received_cheer` : 오늘 짝꿍이 보낸 말, 없으면 어제 보낸 말 (밤에 온 응원을 다음 날 열어도 보이게, 12/23). 없으면 null. `is_received_yesterday`는 그 말이 어제 온 것인지 (화면이 "어제 보낸 응원"으로 구분, #595 현지 리뷰)
- 내가 JOINED가 아니면 404 `"챌린지를 찾을 수 없어요."`

| 먼저 맞는 상황 | 말 3개 |
|---|---|
| 이번 주 함께 채운 칸을 다 채움 | 이번 주 목표 달성! / 우리 정말 잘하고 있어요 / 다음 주도 같이 가요 |
| 둘 다 오늘 함 | 우리 둘 다 해냈어요! / 내일도 같이 해요 / 함께라서 든든해요 |
| 짝꿍만 오늘 함 | 오늘도 해냈네요! / 꾸준함이 멋져요 / 저도 곧 할게요 |
| 나만 했거나 둘 다 전 | 오늘 같이 해 봐요 / 천천히 해도 괜찮아요 / 생각나서 응원 보내요 |

`POST` 요청 → 201 `{ "sent_cheer": "꾸준함이 멋져요" }`
```json
{ "message": "꾸준함이 멋져요" }
```
- 정해진 말도 직접 쓴 말도 `message` 하나로 받음. 앞뒤 공백을 지우고 줄바꿈과 이어진 공백은 빈칸 하나로 바꾼 뒤 1~50자, 아니면 422. 받는 사람은 서버가 정함 (짝꿍 한 명)
- 거절 순서
  1. 위기 표현 422 `CRISIS_CHEER` + `crisis_notice` (6-1과 같은 모양). **저장도 푸시도 하지 않음**. 짝꿍에게 가는 글이라 메모(6-1)와 다르고 함께하는 챌린지 제목(8-7)과 같음. 로그엔 건수만. 오늘 이미 보낸 사람에게도 안내가 나가게 맨 먼저 봄
  2. 내가 JOINED가 아니거나 없는 챌린지 404
  3. 끝난 챌린지 409 `"이미 끝난 챌린지예요."`, 짝꿍이 JOINED가 아니거나 짝꿍 관계가 끝났거나 1:1이 아니면 409 `"짝꿍과 함께하는 챌린지에서만 응원을 보낼 수 있어요."`
  4. 챌린지마다 하루 1번 (KST, 정해진 말과 직접 쓴 말을 합쳐서) 429 `"오늘은 이미 응원을 보냈어요."`. 챌린지 행 잠금과 유니크(챌린지, 보낸 사람, 날짜)로 두 번 눌러도 하나만 저장
- 응답 뒤 짝꿍에게 푸시 `"민수님이 응원을 보냈어요"`. 본문은 정해진 말이면 그 말, 직접 쓴 글이면 `"눌러서 확인해 보세요."` (잠금 화면에 보일 수 있어서). 누르면 `/challenges/{id}#cheer` (상세의 "짝꿍 응원" 카드로 바로 내려감, 12/23). `PARTNER_ACTIVITY`를 꺼 두었으면 안 보냄
- 받은 응원 목록 조회는 아직 없음 (`cheers` 표에는 남음)

### 8-13. 대시보드 연결
- 7-3 요약 카드의 `challenge.achievement_rate` = 내가 JOINED인 챌린지 중 그 주에 진행 중이던 것들(7-3 `challenge`와 같은 대상, 8-9 기준)의 `Σ filled ÷ Σ target` (8-11과 같은 계산) → 정할 것 8번 해결안

### 8-14. 내 정원과 짝꿍 정원
S-12, S-29, REQ-PAIR-003, REQ-GAME-001 (12/23, 12/24 서버 물방울로 바꿈). 나무와 산 펫을 계정에 저장해 어느 기기에서든 같게 보이고, 짝꿍의 나무와 펫도 볼 수 있음

| API | 하는 일 | 물방울 |
|---|---|---|
| `GET /api/v1/garden/me` → 200 | 내 정원 | |
| `POST /api/v1/garden/water` → 200 | 물 1번 주기 | 1개 |
| `POST /api/v1/garden/pets/{pet}` → 200 | 펫 사기 | 5~60개 (서버 가격표 : 애벌레 5, 새와 나비 15, 다람쥐 25, 고양이와 강아지 40, 회색 태비와 샴 고양이와 비숑과 웰시코기 60. 12/24 하루 최대 5개에 맞춰 올림, 이미 산 펫은 그대로) |
| `PUT /api/v1/garden/me` → 200 | 산 펫을 나무 옆에 두거나 빼기 | |
| `PUT /api/v1/garden/pets/{pet}/name` → 200 | 산 펫 이름 짓기 (12/24) | |
| `GET /api/v1/garden/partners` → 200 | 짝꿍 정원 | |

짝꿍 정원 말고는 응답이 모두 같음
```json
{ "balance": 6, "water": 4, "stage": 1, "pets": [5], "pet": null, "pet_names": { "5": "꼬물이" } }
```
- `balance` : 쓰고 난 물방울 잔액 (8-16 `balance`와 같은 합). `water` : 지금까지 물 준 횟수 0~20. `pets` : 산 펫 번호, 산 순서. `pet` : 나무 옆에 둔 펫, 없으면 `null`. `pet_names` : 펫 번호 → 지은 이름, 안 지은 펫은 없음
- `stage` : 서버가 `water`로 계산함. 0 새싹(0번부터), 1 묘목(4번), 2 작은 나무(8번), 3 큰 나무(14번), 4 열매(20번)
- 아직 키우지 않았으면 `water`, `stage` 0, `pets` 빈 목록, `pet` `null`

`POST` 요청 : `{ "request_id": "3f2a…" }` (화면이 만든 UUID)
- 물방울을 쓰는 순서와 중복 방지는 8-16 "쓰기 API가 지킬 것"을 따름. 물방울 빼기와 정원 저장은 한 트랜잭션
- **같은 `request_id`를 다시 보내면** 또 빼지 않고 지금 정원을 200으로 돌려줌. 화면은 응답을 못 받았을 때 같은 id로 다시 보냄
- 가격은 서버가 정함 : 물 주기 1개. 펫은 번호 순서대로 다람쥐 25, 고양이 40, 강아지 40, 새 15, 나비 15, 애벌레 5, 회색 태비 60, 샴 고양이 60, 비숑 60, 웰시코기 60

`PUT /garden/me` 요청 : `{ "pet": 9 }`, 빼려면 `{ "pet": null }`

`PUT /garden/pets/{pet}/name` 요청 : `{ "name": "초코" }`. 10자까지, 앞뒤 빈칸은 뗌. 비우면 지은 이름을 지워 원래 이름(다람쥐)으로 돌아감

**오류**
- 409 `"물방울이 모자라요."`
- 409 `"나무가 이미 다 자랐어요."`, `"이미 산 펫이에요."`, `"아직 사지 않은 펫이에요."`
- 409 `"다른 요청에 쓴 번호예요. 다시 눌러 주세요."` : 같은 `request_id`로 다른 것을 보냄 (물 주기와 1개짜리 펫처럼 개수가 같아도 구분함)
- 422 `CRISIS_PET_NAME` `"이 이름은 저장하지 않았어요."` + `crisis_notice` (6-1과 같은 모양) : 이름에 위기 표현. 짝꿍에게 보이는 글이라 응원(8-12)처럼 저장하지 않고, 전에 지은 이름은 그대로. 다른 거절보다 먼저 봄. 로그엔 건수만
- 422 : 펫 번호가 0~9 밖, 11자 이상인 이름, UUID가 아닌 `request_id`

**짝꿍 정원**

`GET` 응답 : 지금 맺어진(`ACCEPTED`) 짝꿍만, 최근에 맺은 짝꿍 먼저. 짝꿍이 없으면 빈 목록
```json
{ "items": [{ "user_id": 7, "nickname": "민수", "stage": 3, "pet": 9, "pet_name": "감자",
  "fruit": { "mode": "GIFT", "is_mode_locked": false, "my_choice": 2, "is_my_fruit_open": false, "partner_choice": null, "is_partner_fruit_open": false } }] }
```
- 물을 주거나 펫을 산 적이 없는 짝꿍은 `stage`, `pet`이 `null`
- `fruit` : 비밀 열매 (8-15). 아직 아무도 숨기지 않았으면 `GIFT`에 고른 것이 모두 `null`
- 짝꿍에게는 닉네임, 나무 단계, 나무 옆에 둔 펫과 그 펫의 이름, 열린 비밀 열매만 보임. 물방울과 산 펫 목록, 두지 않은 펫의 이름은 안 보임. 정원에서 고른 날씨 지역은 날씨를 불러올 때(11-7)만 보내고, 내 정보의 지역은 바꾸지 않음
- 계정을 삭제하면 같이 지움 (2-8)

### 8-15. 비밀 열매 `PUT /api/v1/garden/partners/{user_id}/fruit` → 200
S-29, REQ-PAIR-003, REQ-GAME-001 (12/23). 짝꿍에게 줄 선물이나 벌칙을 나무에 숨기고, 나무가 다 자라면 보여 줌

**요청**
```json
{ "mode": "GIFT", "choice": 2 }
```
- `mode` : `GIFT` 선물, `PENALTY` 벌칙. **둘이 같이 쓰는 값**이라 한 명이 바꾸면 둘 다 바뀜
- `choice` : 숨길 것의 번호 0~2 (화면 `gardenSecrets` 순서, 직접 쓰는 글은 받지 않음). 빼면 방식만 바꿈. 고른 것은 방식마다 따로 저장해서 오가도 남음

**응답** : 8-14의 `fruit`와 같음
- `my_choice` 내가 숨긴 것, `partner_choice` 짝꿍이 숨긴 것. **`partner_choice`는 열리기 전에는 늘 `null`** (짝꿍이 골랐는지도 알려 주지 않음)
- `is_my_fruit_open`, `is_partner_fruit_open` : 내가 숨긴 것, 짝꿍이 숨긴 것이 열렸는지. 열렸는데 `partner_choice`가 `null`이면 짝꿍이 아직 안 고른 것

**열리는 때** : 나무가 다 자랐을 때 (`stage` 4). 한 번 다 자란 기록(`gardens.has_grown`)을 남김. 물 준 횟수는 줄지 않아 다시 닫히지 않음

| 방식 | 다 자라야 하는 나무 | 결과 |
|---|---|---|
| 선물 | 받을 사람의 나무 | 나무를 키운 사람이 짝꿍이 숨긴 선물을 받음 |
| 벌칙 | 숨긴 사람의 나무 | 나무를 키운 사람이 숨긴 벌칙을 짝꿍이 함 |

**오류**
- 404 `"짝꿍을 찾을 수 없어요."` : 지금 맺어진(`ACCEPTED`) 짝꿍이 아님
- 409 `"이미 열린 열매는 바꿀 수 없어요."` : 짝꿍이 이미 본 것은 못 바꿈. 열렸어도 아직 안 골랐으면 한 번 고를 수 있음
- 409 `"이미 열린 열매가 있어서 방식을 바꿀 수 없어요."` : 둘 중 하나라도 내용이 보인 뒤 (`is_mode_locked`)
- 422 : 모르는 `mode`, 범위 밖 `choice`

짝꿍 한 쌍에 1행(`garden_fruits`). 둘 중 한 명이 계정을 삭제하면 행을 지움 (2-8). 한 번 열린 뒤 새 나무를 심어 다시 숨기는 기능은 아직 없음

### 8-16. 물방울 잔액과 이력 `GET /api/v1/drops?limit=30` → 200 / 401 / 422
> 12/24 번호 변경 : #614(정원)가 8-14 짝꿍 정원, 8-15 비밀 열매를 써서 8-15 → 8-16으로 옮김
REQ-CHAL-005 · **12/23 팀장 최종 확정 (이지희)**. 서버 통합 원장 `drop_transactions`(erd)의 본인 행을 읽기만 함. 물방울 **쓰기** API는 정원 8-14, 미니게임 8-18이고, 같은 원장에 음수 행으로 넣음 (아래 "쓰기 API가 지킬 것")

응답 200
```json
{
  "balance": 13,
  "history": [
    { "source": "CHALLENGE", "amount": 1, "reward_date": "2026-12-21", "challenge_id": 5, "challenge_title": "물 마시기", "reward_mode": "SOLO", "created_at": "2026-12-23T00:10:00+09:00" },
    { "source": "CHALLENGE", "amount": 2, "reward_date": "2026-12-21", "challenge_id": 3, "challenge_title": "주 3회 걷기", "reward_mode": "PAIR", "created_at": "2026-12-23T00:10:00+09:00" },
    { "source": "SIGNUP", "amount": 10, "reward_date": null, "challenge_id": null, "challenge_title": null, "reward_mode": null, "created_at": "2026-12-20T14:02:11+09:00" }
  ]
}
```
- 로그인한 본인 것만. `balance` = 본인 원장 `amount` 전체 합 (받은 것 + 쓴 것(음수)). 행이 없으면 `{ "balance": 0, "history": [] }`
- 위 예시는 원장 행이 3개뿐인 사용자 : 1 + 2 + 10 = `balance` 13. 행이 `limit`보다 많으면 `history`는 최근 `limit`개만 와서 합이 `balance`와 다를 수 있음 (`balance`는 늘 전체 합)
- `balance`와 `history`는 **한 시점**의 원장을 봄 (한 읽기 트랜잭션, 잠금 없음). 그 사이에 정산·쓰기 행이 커밋돼도 한쪽에만 보이지 않고 다음 조회에 함께 보임 (12/24 테스트로 확인)
- `history` : 최근 것부터 (`created_at` 늦은 순, 같으면 `id` 역순). `limit` 1~100, 기본 30. 범위 밖이나 숫자가 아니면 422 (FastAPI 기본 모양). 더 보기(커서)는 아직 없음
- `source` : `SIGNUP`(가입 축하 10개) / `CHALLENGE`(챌린지 완료 보상) / `GARDEN`·`GAME`(쓰기, 김지연 쓰기 API가 넣음, 음수). 화면은 `source`로 문구를 고름
- `amount` : 실제로 바뀐 개수. 받은 것은 0 이상, 쓴 것은 음수. **`CHALLENGE`의 0은 "하루 한도 5개를 이미 채워 이번엔 0개"** 라는 정산 기록이라 그대로 보여 줌 (화면 예 : "오늘 받을 수 있는 5개를 다 받았어요")
- `reward_date`(보상한 완료 날짜), `challenge_id`, `challenge_title`, `reward_mode`(체크할 때 유형, 지금 8-9 `mode`와 다를 수 있음)는 `CHALLENGE`에서만 값이 있고 나머지는 null
- `CHALLENGE`라도 `challenge_id`, `challenge_title`은 **null일 수 있음** : 챌린지가 지워져도 받은 물방울은 남김 (화면은 "삭제된 챌린지"처럼 표시). 지금은 기록 있는 챌린지를 지우는 API가 없어 실제로는 생기지 않음
- `created_at` : 원장에 들어간 시각(KST ISO 8601). 챌린지 보상은 지급 시각(보통 다다음 날 00:10)
- 이 API는 읽기만 함 (정산하지 않음). 챌린지 보상은 아래 워커가 넣음 → 오늘·어제 체크는 아직 안 보임 (지급 예정 표시는 후속)
- 경로는 기존 관례(본인 데이터 목록은 `/meals`, `/health-logs`처럼 복수 자원 이름)를 따름. 김지연 쓰기 API도 같은 자원 아래(`/drops/...`)를 제안

**가입 보상 (12/23 팀장 확정)**
- 회원가입(2-1)이 성공하면 **같은 트랜잭션에서** `SIGNUP` 10개를 넣음. 가입이 실패하면 같이 안 생김. 2-1 요청·응답은 그대로
- 한 사용자에게 한 번만 : `idempotency_key = "signup"` + 유니크 (user_id, idempotency_key)로 DB가 막음
- 출석 보상은 없음 (12/23 팀장 확정, #614에서 브라우저 출석도 뺌)
- 가입 보상 10개는 챌린지 하루 한도 5개에 세지 않음
- **기존 계정도 10개 (12/23 이지희 추가 결정)** : 이 기능을 배포하는 마이그레이션(27번, #614 정원이 26번)이 표를 만든 뒤, 그때 활성(`is_active`)인 계정마다 `SIGNUP` 10개를 같은 키(`signup`)로 한 번 넣음. 삭제를 마친 계정(`is_active` false)은 빠짐. 삭제 요청만 하고 아직 처리 전인 계정은 받고, 삭제를 처리할 때 원장과 함께 지워짐
- **빠짐 없이, 두 번 없이** : 배포는 새 이미지로 마이그레이션을 먼저 하고 컨테이너를 바꿔서(`docs/cd-deploy.md`) 그 사이 옛 앱으로 가입한 사람은 가입 보상도, 마이그레이션도 놓침 → AI 워커가 정산할 때마다(10분) "활성 계정인데 `signup` 행이 없는 사람"에게 같은 키로 넣어 채움. 마이그레이션을 다시 돌리거나, 서버를 다시 켜거나, 가입과 동시에 돌아도 (user_id, idempotency_key) 유니크 때문에 한 사람에 한 행
- 가입 경로는 2-1 하나뿐 (`AuthService.signup`, 데모·코호트 시드 스크립트도 이 함수를 씀. 소셜 로그인·관리자 계정 생성 없음, 12/23 코드 확인)
- 브라우저(localStorage) 잔액은 사용자가 고칠 수 있어 서버로 가져오지 않음

**챌린지 보상 지급 규칙 (API 아님, 12/23 팀장 최종 확정, 정할 것 38번)**
- 개인의 하루 완료(8-10 체크 1개)마다 챌린지별로 줌. 다른 참여자의 완료 여부와 상관없음. 같은 사람·챌린지·날짜는 한 번만 (`idempotency_key = "challenge:{challenge_id}:{reward_date}"` 유니크 + (user_id, challenge_id, reward_date) 유니크)
- 금액 : 체크할 때 `reward_mode`가 SOLO면 1개, PAIR·GROUP이면 2개 (유형은 지급할 때가 아니라 체크할 때 기준)
- **하루 한도 5개** : 한 사용자가 같은 완료 날짜(`reward_date`, KST)에 챌린지로 받는 합은 최대 5개. 가입 보상과 쓰기는 세지 않음. 같은 날 안에서는 **체크를 먼저 만든 순서(`challenge_checks.id` 오름차순)** 로 채우고, 남은 한도보다 큰 몫은 남은 만큼만 줌 (예 : 4개 받은 뒤 2개짜리 → 1개). 한도가 다 찼으면 **`amount = 0` 행**을 남겨 정산한 것으로 기록하고 다시 계산하지 않음. 여러 날을 한꺼번에 지급해도 날짜마다 따로 셈
- 언제 : 체크와 취소는 어제 날짜까지 바꿀 수 있어서(8-10), **완료 날짜의 다다음 날 0시(KST)** 뒤의 최종 상태로 줌. 0시 직전에 시작한 취소가 늦게 끝나는 경우를 피하려고 10분 여유를 두고, AI 워커가 10분마다 확인 → 보통 **다다음 날 00:10**에 들어옴 (예 : 12/21 체크 → 12/23 00:10)
  - **10분 여유의 전제** : 정산은 체크 행을 잠그지 않음 (잠그면 체크 API의 챌린지 행 잠금과 서로 기다릴 수 있음). 그래서 "확정된 날짜의 체크는 더 바뀌지 않음"을 시간으로 지킴. ① 체크·취소 API는 요청 처음에 날짜(오늘·어제)를 판단함 ② 잠금은 MySQL 잠금 대기 상한(`innodb_lock_wait_timeout`, 기본 50초) 안에 얻거나 실패하고, 얻은 뒤에는 체크 행 하나만 씀 ③ 앱 서버와 워커의 시계 차이가 10분보다 훨씬 작음
  - **한계 (절대 보장 아님)** : DB나 서버가 크게 멈춰 0시 전에 시작한 요청이 00:10 뒤에 커밋되면 정산이 읽은 뒤에 체크가 바뀔 수 있음. 늦게 커밋된 **취소**는 이미 준 보상이 남고(그 체크 1건, 최대 2개, 되돌리지 않음), 늦게 생긴 **체크**는 다음 슬롯에 남은 한도 안에서 줌. 중복 방지는 어느 경우든 지켜지고, 하루 5개는 **현재 운영처럼 워커 1대가 정산을 순차로 할 때** 지켜짐 (운영 compose가 `container_name: ai-worker`로 1대만 띄우고, 워커 main 루프는 정산이 끝나야 다음으로 넘어감)
  - 테스트로 확인한 것 : 여유 안(00:00~00:10)에 진행 중인 취소는 그 날짜 정산과 겹치지 않고, 커밋 뒤 첫 정산에서도 주지 않음. 더 막으려면 체크·취소 API가 잠금을 얻은 뒤 날짜를 다시 확인하는 방법이 있으나(8-8 종료처럼), 이번에는 기존 체크 API 동작을 바꾸지 않음 (후속 검토)
- 워커는 "확정됐는데 아직 정산 행이 없는 체크"를 매번 전부 찾아 넣음 → 여러 번 돌아도 결과가 같고, 워커가 멈췄던 날도 다시 켜지면 한꺼번에 들어감 (Redis 키 없음, 12-3 리마인더와 다름)
- 동시에 여러 정산이 돌아도 : 사용자마다 짧은 트랜잭션에서 `users` 행을 잠근 뒤 읽고 넣음 (아래 "잠금 규칙"). 확정된 날짜의 체크는 더 생기지 않아 같은 입력 → 같은 배분이고, 두 번째로 넣는 행은 유니크에 걸려 아무것도 바뀌지 않음 → 하루 5개를 넘지 않음 (12/24 실제 MySQL 동시 실행 테스트로 확인 : 두 정산이 같은 입력을 다 읽은 뒤 겹쳐 넣어도 체크마다 한 행, 날짜별 합 5)
  - **전제 : 같은 입력일 때만**. `users` 공유 잠금(`FOR SHARE`)은 같은 사용자의 정산끼리를 한 줄로 세우지 않음. 위 "한계"처럼 늦게 커밋된 체크·취소가 두 정산의 읽기 사이에 들어오면 두 정산이 서로 다른 체크 집합을 읽고 각자 기지급 0에서 배분해, 한쪽에만 있는 체크의 행이 더해져 하루 5개를 넘을 수 있음 (#629 코드래빗 리뷰, 코드를 따라간 분석이며 실제 MySQL에서 재현하지는 않음)
  - 현재 운영은 워커 1대라 같은 사용자의 정산이 겹치지 않음. **워커를 여러 대로 늘리면** 그 전에 사용자별 정산 직렬화(예 : 정산의 `users` 잠금을 `FOR UPDATE`로, 체크 API와의 교착 검토 포함, 또는 사용자별 이름 잠금)와 그 경합의 실제 MySQL 동시성 테스트가 필요함 (후속 검토)
- 주지 않는 경우 : 그 날짜 안에 취소한 체크, `reward_mode`가 없는 체크(배포 전에 생긴 체크, 소급 안 함), 계정 삭제를 마친 사용자 (잠금 안에서 `is_active` 다시 확인)
- 이미 준 물방울은 되돌리지 않음 (확정 뒤라 바뀔 일이 없음). **챌린지가 지워져도** 지급 이력과 잔액은 남음 (`challenge_id`만 null, 12/23 지희 결정)
- 계정 삭제(14-6)를 처리하면 본인 원장 **전체**(가입, 챌린지, 쓰기)를 지움 (12/23 팀장 확정, 2-8 목록·정할 것 26번·완료 메일 "물방울 기록"). 지운 계정은 비활성이라 워커 정산·가입 보상 채우기가 다시 넣지 않음. 약관의 지우는 범위 문구는 팀장 후속 작업

**잠금 규칙 (원장에 쓰는 모든 코드가 지킴, 김지연 쓰기 API 포함)**
- 원장 행을 넣기 전에 같은 트랜잭션에서 **그 사용자의 `users` 행을 먼저 잠금**. 계정 삭제(14-6)도 `users` 행을 `FOR UPDATE`로 잠그므로 삭제와 순서가 정해져, 삭제 뒤에 지운 사용자의 행이 되살아나지 않음
  - 잔액을 읽고 판단하는 쓰기(물방울 쓰기) : `SELECT … FOR UPDATE` → 잔액 합 확인(모자라면 거절) → 음수 행. 같은 사용자의 쓰기끼리 한 줄로 서서 잔액이 음수가 되지 않음
  - 정해진 입력으로 넣는 쓰기(챌린지 정산, 빠진 가입 보상 채우기) : `SELECT … FOR SHARE`. 체크 API(챌린지 행 잠금 → `users` 공유 잠금)와 서로 기다리는 교착을 피하려고 공유 잠금을 씀. 하루 한도는 위의 같은 입력·유니크로 지킴 (워커 1대 순차 정산 전제, 위 "전제" 참고)
  - 가입 보상 : 방금 만든 `users` 행이라 따로 잠그지 않음
  - 쓰기 API는 챌린지 행을 잠그지 않음 (정산은 `users` 공유 잠금 → 원장 FK로 `challenges` 공유 잠금 순서라, 쓰기가 챌린지 행까지 잡으면 서로 기다릴 수 있음). 그래도 교착이 나면 MySQL이 한쪽을 되돌리므로 쓰기 API는 그 오류를 처리해야 함
- 모든 행은 `idempotency_key`를 가짐 (사용자 안에서 유니크, NOT NULL이라 MySQL의 "NULL끼리는 유니크로 안 막음" 문제가 없음). 쓰기 API는 화면이 만든 요청 id(예 : `garden:water:{uuid}`)를 넣어 같은 요청을 다시 보내도 한 번만 빠지게 함
- 교착이나 FK 오류가 나면 그 사용자 것만 롤백하고 다음 슬롯(10분 뒤)에 다시 함

**쓰기 API가 지킬 것 (김지연 후속 작업의 계약, 경로·응답 모양은 김지연이 정함)**
- 같은 표 `drop_transactions`에 **음수 행 하나**를 넣음 : `source` = `GARDEN`(물 주기·펫) 또는 `GAME`(미니게임), `amount` = −개수, `challenge_id`·`reward_date`·`reward_mode`는 null. 새 용도가 생기면 `DropSource`에 값을 더함 (칸 추가 없음, 문자열 10자 이하)
- 순서 (한 트랜잭션) : ① `SELECT … FROM users WHERE id = ? FOR UPDATE` ② `is_active`가 false면 거절 ③ **같은 `idempotency_key` 행이 이미 있으면** 새로 빼지 않고 그 행으로 "이미 처리함" 응답 (잔액 확인보다 먼저) ④ 본인 `amount` 합(= 8-16 `balance`)이 쓸 개수보다 적으면 거절 ⑤ 음수 행 넣기 ⑥ 커밋. ①을 빼면 동시에 두 번 쓸 때 잔액이 음수가 될 수 있고, 계정 삭제와 겹치면 지운 계정에 행이 남음
- 중복 방지 : 화면이 요청마다 만든 id로 `idempotency_key = "{garden|game}:{쓴 곳}:{요청 id}"` (64자 이하, 예 `garden:water:3f2a…`, `garden:pet5:3f2a…`, `game:heart:3f2a…`). 재시도는 같은 키로 보냄. 키 접두어 `signup`, `challenge:`는 보상이 쓰므로 쓰지 않음
  - **③을 ④보다 먼저 하는 이유** : 잔액 3에서 3을 쓴 요청의 응답이 네트워크에서 사라져 화면이 다시 보내면, 그때 잔액은 0이라 ④를 먼저 하면 "모자람"으로 거절됨 → 화면은 첫 요청이 실패한 줄 알게 됨. 이미 처리한 요청은 잔액과 상관없이 처음 결과를 돌려줘야 함
  - ③은 ①의 잠금을 얻은 **뒤에** 읽음 : 같은 키 요청 둘이 동시에 와도 뒤의 것은 앞의 커밋을 기다렸다가 그 행을 봄. MySQL 기본 격리(REPEATABLE READ)는 트랜잭션의 첫 일반 조회 때 시점이 정해지므로 ① 전에 원장을 일반 조회하지 않음 (했다면 ③을 `FOR SHARE`로 읽음)
  - ③에서는 키 전체가 아니라 **요청 id**로 찾음. 찾은 행의 키가 다르면 다른 일을 같은 id로 보낸 것이므로 409로 거절 (처음 결과를 돌려주지 않음). 개수로만 비교하면 물 주기와 하트가 모두 1개이고 값이 같은 펫도 있어 구분이 안 됨 (12/24 #634 리뷰)
  - 그래도 ⑤에서 (user_id, idempotency_key) 유니크 오류(1062)가 나면 ③과 같이 처리함 (마지막 방어선)
- 하루 챌린지 한도(5개)는 `source = CHALLENGE` 행만 세므로 쓰기 행은 한도에 영향이 없음 (써도 그날 한도가 다시 생기지 않음, 테스트로 확인)
- 잔액은 저장하지 않음 : 쓰기 응답에 잔액이 필요하면 같은 트랜잭션에서 넣은 뒤 다시 합을 구함. 화면의 잔액은 8-16 `balance`
- 챌린지 행은 잠그지 않음 (위 잠금 규칙). 교착 오류(MySQL 1213)는 사용자에게 다시 시도하게 하거나 한 번 다시 실행
- 계정 삭제(14-6)는 이 표 전체를 지우므로 따로 할 일 없음

### 8-17. 미니게임 레벨 `GET /api/v1/games/levels` → 200, `PUT /api/v1/games/{game}/level` → 204
S-28, REQ-GAME-001 (12/24). 같은 계정이면 어느 기기에서든 열린 레벨부터 이어 하게 함

`GET` 응답 : 게임마다 열린 가장 높은 레벨. 저장한 적 없는 게임은 빠짐 (화면은 1로 봄)
```json
{ "levels": { "sudoku": 3, "cats": 2 } }
```
`PUT` 요청 : `game`은 `cats`, `memory`, `differences`, `sudoku`
```json
{ "level": 3 }
```
- `level` 1~5. 모르는 게임이나 범위 밖이면 422
- 저장된 값보다 높을 때만 바꿈. 낮은 레벨을 다시 하거나 다른 기기가 늦게 보내도 내려가지 않음
- 실제로 깼는지는 서버가 확인하지 않음 (레벨에 걸린 보상이 없음)
- 화면은 브라우저에도 저장해 두고, 들어올 때 서버와 비교해 높은 쪽을 씀. 저장에 실패한 레벨은 다음에 들어올 때 다시 보냄
- 하트는 브라우저에만 저장함. 물방울은 서버 (8-18)
- 계정을 삭제하면 같이 지움 (2-8)

### 8-18. 미니게임에서 물방울 쓰기 `POST /api/v1/games/drops` → 200
S-28, REQ-GAME-001 (12/24)

요청 : `use`는 `HEART`(다 쓴 하트 1개 채우기, 1개), `SKIP`(다음 레벨로 건너뛰기, 2개). 개수는 서버가 정함
```json
{ "use": "SKIP", "request_id": "3f2a…" }
```
응답 : 쓰고 난 잔액
```json
{ "balance": 8 }
```
- 쓰는 순서와 중복 방지는 8-14와 같음 (8-16 "쓰기 API가 지킬 것"). 409 `"물방울이 모자라요."`, `"다른 요청에 쓴 번호예요. 다시 눌러 주세요."`, 422는 모르는 `use`나 UUID가 아닌 `request_id`
- 하트 개수는 브라우저에 있어서, 하트가 정말 0개인지는 서버가 확인하지 않음
- 화면은 결과를 모르는 요청(응답 끊김, 5xx)의 번호를 계정, 게임, 레벨마다 따로 기억함. 다시 누르면 잔액이 모자라도 같은 번호로 보내 이어서 받음 (#634 코드래빗)
- 한계 : 이 번호는 메모리에만 있음. 응답을 못 받은 채 새로고침하거나 앱을 닫으면 물방울만 빠지고 하트나 레벨은 못 받을 수 있음


## 10. 식단 — `meals`, `foods` (여현지)
S-21(식단 기록), S-22(음식 고르기), S-23(영양 결과) · REQ-FOOD-001~003, NFR-005 · **P2** (식단이 없어도 핵심 흐름은 돌아가야 함, NFR-009)

- 사진 분류는 몇 초 걸려서 **`202 + task_id` → AI 워커 → SSE** (공통 규칙). 나머지는 동기 처리
- 음식 목록은 `foods` (한 음식에 한 행) : 사진 분류 모델이 아는 27종(`food-cls-v3`, 냉면 = 물냉면, 순두부찌개 = 해물, 피자 = 콤비네이션피자 영양값) + 직접 검색으로만 고르는 **검색용 음식**(250종 예정, 12/17). 영양값은 모두 식약처 자료로 미리 받아 둔 **1인분 값**
- 모델은 27종 중 하나로만 답함 (12/18 서버 반영, 그 전은 18종 `food-cls-v2`). 목록에 없는 음식은 직접 검색(10-8)으로 고름
- **`model_label`은 null일 수 있음** (12/17, 10-3·10-4의 `food`와 10-8) : 검색용 음식은 분류 모델 클래스가 없어 null. 화면 이름은 `model_label`이 있으면 그것, 없으면 `name`. 둘은 다를 수 있음 (`닭개장` / `육개장_간편조리세트_닭개장`). 10-4 `candidates`는 모델이 답한 음식이라 늘 있음

### 10-1. 사진 올리기 `POST /api/v1/meals` → 202 / 503
S-21 · REQ-FOOD-001

**요청** `multipart/form-data`

| 필드 | 규칙 |
|---|---|
| image | 필수. jpg / png / webp (정할 것 16번, 11/23 확정). 실제 형식은 Pillow가 읽은 값으로 보고 파일 이름·Content-Type은 보지 않음, 아니면 422 `"jpg, png, webp 사진만 올릴 수 있어요."`. 최대 10MB(10 × 1024 × 1024바이트), 넘으면 **413** `"사진은 10MB까지 올릴 수 있어요."`. 아이폰 HEIC는 프론트에서 jpg로 바꿔 올림 |
| eaten_at | 선택. 없으면 지금(KST). 시간대가 없으면 KST로 봄. 지금보다 미래면 422 `"먹은 시간은 지금 이후로 할 수 없어요."`, 날짜 형식이 아니면 422 (FastAPI 기본). 화면(S-21)의 끼니별 "+ 기록"은 지난 끼니면 대표 시각(아침 08:00, 점심 12:30, 저녁 18:30)을 보내고, 지금 끼니와 "식단 사진 올리기" 버튼은 안 보냄. 지금 끼니여도 2분 안에 끼니가 넘어갈 것 같으면 대표 시각을 보냄 (12/31, 한 장도 여러 장과 같게). 아직 안 온 끼니(점심 11시, 저녁 16시 전)는 올리지 않고 안내만 함 |

**하루 횟수** (12/26) : 사용자당 KST 하루 20장. 넘으면 **429** `"식단 사진은 하루에 20장까지 올릴 수 있어요. 내일 다시 올려 주세요."` + `code: MEAL_UPLOAD_DAILY_LIMIT` (사진마다 분류와 추천이 돌아서 LLM 비용과 대기줄 보호). 올리지 못한 요청(422, 413, 503)은 세지 않고, 올린 뒤 지운 식단은 셈. 다시 분석(10-6)은 식단마다 3번까지라 여기서 안 셈

**여러 장 올리기** (12/24) : 따로 만든 API 없이 화면(S-21)이 10-1을 한 장씩 차례로 부름. 한 번에 최대 5장, 사진마다 식단 기록 1개
- 동시에 보내지 않음 : 아래 "사진 처리 차례"의 기다리는 수 5개를 한 사람이 채우면 다른 사용자까지 503
- 먹은 시각은 모두 시작할 때의 날짜와 끼니. 올리는 사이 그 끼니가 지나거나 2분 안에 지날 것 같으면 위 표의 대표 시각을 보냄 (안 보내면 사진을 다 받은 서버 시각이라서)
- 422, 413, 429, `code` 없는 503은 다음 장을 계속 올림. 401, 404는 나머지도 안 되므로 멈춤. 503 `MEAL_QUEUE_FAILED`는 기록이 이미 있으므로 다시 올리지 않음
- 시간 초과, 네트워크 끊김, 409, 503이 아닌 5xx는 저장됐는지 알 수 없어 멈추고 목록을 확인해 달라고 안내 (중복 방지 키 없음)
- 화면을 떠나거나 로그인이 바뀌면 올리던 사진까지만 올리고 멈춤

**크기 제한 두 겹** (12/10 협의)
- nginx : `location = /api/v1/meals`만 요청 본문 11MB (`client_max_body_size 11m`, `infra/nginx` conf 3개 모두. 10MB 사진 + multipart 머리말 여유). 넘으면 앱까지 보내지 않고 **413** `{"detail": "사진은 10MB까지 올릴 수 있어요."}` (429 `@rate_limited`처럼 JSON, FastAPI 413과 같은 문구). 다른 API는 nginx 기본 1MB 그대로. 이 location에도 `/api/`와 같은 횟수 제한(429 JSON)을 둠
- FastAPI : 사진 파일이 10MB를 넘으면 413 (같은 문구). 업로드 파일 크기(`UploadFile.size`)로 먼저 보고, 읽을 때도 10MB + 1바이트까지만 읽음
- FastAPI는 엔드포인트에 들어오기 전에 본문을 끝까지 받고 폼을 검사함 → 토큰 없음 401, 폼 형식 오류 422가 413보다 먼저 날 수 있음

**처리 순서** (엔드포인트 안, 12/11 구현 `app/services/meal_upload.py`)
1. 크기 검사 (413). 이후 단계 없음
2. `eaten_at` 검사 (422). CPU 작업 전에 싼 검사부터
3. **사진 처리 차례** : Uvicorn 프로세스마다 한 번에 1장 (운영 workers 3개 → 서버 전체 최대 3장, 12/10 협의). 사전 점검과 사진 저장(R2)을 같은 차례 안에서 해서, 점검 메모리와 R2를 기다리는 저장용 바이트가 프로세스마다 1장 분량을 넘지 않음
   - 차례를 기다리는 동안은 사진을 메모리로 읽지 않음 (Starlette가 1MB 넘는 업로드를 디스크 임시 파일에 둠)
   - 프로세스마다 이미 **5개**가 기다리면 바로 **503** `"지금 사진을 올리는 사람이 많아요. 잠시 후 다시 올려 주세요."` (`code` 없음, 식단 기록 없음). **5는 운영 메모리 확인 전 후보값**
4. 사진 사전 점검 (아래 "사진 사전 점검", 정할 것 33번). 걸리면 422 → 사진·`meals`를 저장하지 않고 큐에도 넣지 않음. 점검이 끝나면 원본 바이트는 버림
5. 사진 저장 `meal_storage.put` → 저장 키 (아래 "사진 저장소", 정할 것 34번). 실패하면 **503** `"사진을 저장하지 못했어요. 잠시 후 다시 올려 주세요."` (`code`·`meal_id` 없음, 식단 기록 없음 → 프론트는 다시 올리기). 여기서 차례를 놓음
6. `meals` 저장 트랜잭션 : `users` 행을 `SELECT … FOR UPDATE`로 잠그고 `is_active` 확인 → `status = PENDING`, `category = MEAL`(1차는 식사만), `portion = 1.0`, `image_url = 저장 키`, `task_id = 새 UUID`로 행을 만들고 **커밋**
   - 이미 탈퇴했으면 행을 만들지 않고 방금 올린 사진을 지운 뒤 **401**
   - 행을 넣기 전에 실패하면(롤백 확실) 방금 올린 사진을 지우고 원래 오류(500)
   - **행을 넣은 뒤 실패하면(커밋하거나 연결을 돌려주다 실패) 커밋됐는지 알 수 없음 → 사진은 지우지 않음.** `meal_id`·`user_id`·`task_id`가 모두 같은 행을 다시 읽어서, 있으면 커밋된 것이므로 7로 계속. 없거나 다시 읽기도 실패하면 사진을 남기고 500 (행이 없다는 것만으로 지우지 않음. 남은 사진은 정리 작업 대상)
7. 커밋 뒤 `TaskMessage(task_id = 6의 값, task_type = MEAL_CLASSIFY, user_id, target_id = meals.id)`를 `ai:tasks`에 XADD
   - 커밋 전에 XADD하지 않음 : 워커가 아직 커밋되지 않은 행을 못 보면 아무것도 하지 않고 ACK → 식단이 `PENDING`으로 영영 남을 수 있음
8. 등록 성공 → **202** `{ "meal_id", "task_id", "status": "PENDING" }`. DB `meals.task_id`, 메시지 `task_id`, 응답 `task_id`가 모두 같음
9. 등록 실패 (Redis 연결 실패, 시간 초과) → 조건부 UPDATE `WHERE id = meal_id AND user_id = 요청한 사용자 AND status = PENDING AND task_id = 6의 값`으로 `status = FAILED`, `task_id = NULL`. 큐 등록 실패는 분석 실패가 아니라서 `retry_count`는 올리지 않고, 사진도 그대로. 단, Redis 응답만 잃고 실제로는 등록됐을 수도 있음. 결과는 이 UPDATE와 워커의 선점 UPDATE(`PENDING`·`PROCESSING` → `PROCESSING`, 10-2) 중 먼저 커밋된 쪽으로 정해짐 : 이 UPDATE가 먼저면 `FAILED`가 되고 워커는 분류하지 않고 `FAILED`를 알림. 워커의 선점이 먼저 상태를 바꿨으면 이 UPDATE는 `status = PENDING` 조건에 안 맞아 0행 → 진행 중인 작업을 덮지 않고, 분석 횟수는 워커가 결과대로 셈. 워커가 메시지를 받았다는 것만으로는 상태가 바뀌지 않음
   - 1행 바뀜 → **503** `MEAL_QUEUE_FAILED` + `meal_id` (아래 응답)
   - 0행 → 아래 "큐 실패 UPDATE가 0행일 때"
   - UPDATE 자체가 DB 오류 → 경고 로그, **503** `MEAL_QUEUE_FAILED` + `meal_id`. 행은 `PENDING`으로 남을 수 있음 → 프론트는 `MEAL_QUEUE_FAILED`를 받으면 바로 10-6을 부르지 않고 10-4로 상태를 먼저 확인해서 **`FAILED`일 때만** 10-6

**큐 실패 UPDATE가 0행일 때** — 무조건 202로 주지 않고, 행을 `meal_id`·`user_id`로 다시 읽어서 나눔 (12/10 결정)

| 다시 읽은 행 | 뜻 | 응답 |
|---|---|---|
| 행 없음, 사용자 `is_active = false` | 그 사이 탈퇴 | **401** |
| 행 없음, 사용자 있음 | 그 사이 삭제(10-7 등) | **409** `"식단 기록이 지워졌어요."`. 404는 쓰지 않음 (지금 프론트는 업로드 404를 "식단 기능 없음"으로 봄) |
| `task_id`가 6과 같음 (`PROCESSING`·`COMPLETED`·워커가 낸 `FAILED`) | 등록은 됐고(Redis 응답만 잃음) 워커의 선점 UPDATE가 이미 상태를 `PENDING`에서 바꿈 | **202** `{ meal_id, task_id, status: 지금 상태 }` |
| `task_id`가 다른 값 | 다른 작업으로 바뀜 → 이 요청의 성공으로 보지 않음 | **409** `"식단 상태가 바뀌었어요. 목록을 다시 불러와 주세요."` |
| `task_id`가 null, `FAILED` | 걸린 작업이 없음 | **503** `MEAL_QUEUE_FAILED` + `meal_id` |
| 다시 읽기가 DB 오류 | 판단 못 함 | **503** `MEAL_QUEUE_FAILED` + `meal_id` |

- 202의 `status`는 보통 `PENDING`이고, 같은 작업을 워커가 이미 가져간 경우에만 지금 상태가 옴. 지금 프론트는 202를 받으면 `meal_id`로 상세 화면에 가서 10-4를 부르고, SSE도 `target_id`로 맞춤 → 깨지지 않음

**실패·경합 정리**

| 상황 | 결과 |
|---|---|
| nginx 11MB 초과 | nginx 413 JSON, 앱까지 안 감 |
| 파일 10MB 초과 | 413, 저장·DB·큐 없음 |
| 형식 오류, 미래 `eaten_at`, 사전 점검·픽셀 상한 | 422, 저장·DB·큐 없음 |
| 기다리는 요청이 5개(후보값) 넘음 | 503 (`code` 없음), 저장·DB·큐 없음 |
| 사진 저장 실패 | 503 (`code` 없음), DB·큐 없음 |
| 이미 탈퇴 (잠근 뒤 `is_active = false`) | 사진 삭제, 401, DB·큐 없음. 삭제가 실패하면 경고 로그만 (응답은 401) |
| 탈퇴와 동시 | `users` 행 잠금으로 한 줄로 섬 (잠금 순서 users → meals, 2-8과 같음) → 탈퇴가 커밋된 뒤에 새 `meals` 행이 생기지 않음. 10-1이 먼저 커밋하면 그 행과 사진은 탈퇴(2-8)가 지울 몫 : 행은 탈퇴 트랜잭션, 사진은 커밋 뒤 `delete_user`. 그 뒤 도착한 메시지는 워커가 행이 없어 알림 없이 ACK. **사진이 남을 수 있는 경우** : 2-8 삭제 연동이 아직 없음(후속), `delete_user`가 실패하면 경고 로그만 남김, 고아 사진 정리 작업도 아직 없음(후속) |
| 행을 넣기 전 DB 실패 | 사진 삭제, 500 |
| 커밋 결과 불확실 | 사진은 지우지 않음. 다시 읽어 행이 있으면 큐 등록까지 계속, 없거나 다시 읽기 실패면 500 |
| 큐 등록 실패 | 행 `FAILED`·`task_id` null, 사진 유지, 503 `MEAL_QUEUE_FAILED` + `meal_id` |
| 등록은 됐는데 Redis 응답만 유실 | `status = PENDING` 조건부 UPDATE라 진행 중인 작업을 덮지 않음. 이 UPDATE가 워커의 선점보다 먼저면 `FAILED`가 되고 워커는 분류하지 않고 `FAILED`를 알림(메시지를 이미 받았어도 같음). 워커의 선점이 먼저 상태를 바꿨으면 위 0행 표 |
| 커밋 뒤 XADD 전에 프로세스 종료, 큐 실패 UPDATE의 DB 오류, Redis가 데이터 없이 다시 뜸 | 메시지 없이 `PENDING`으로 남음. 10-5는 `PENDING`이면 409, 10-6은 `FAILED`만 받아서 지금은 빠져나갈 길이 없음 → **오래된 `PENDING` 복구 정책은 별도 후속 협의** (시간 기준 미정) |
| 요청 취소(서버 종료 등) | 방금 올린 사진이 남을 수 있음 (지금 앱에는 연결 끊김으로 요청을 취소하는 미들웨어가 없음) |
| 202 응답이 사용자에게 안 감 | 행과 작업은 정상. 다시 올리면 식단이 하나 더 생김 (중복 방지 키 없음, 1차 한계) |

- 로그에는 `meal_id`, `task_id`, 오류 종류만. 원본 파일 이름, 저장 키, EXIF, 서명 URL, 먹은 시간, 사진 바이트는 남기지 않음

**사진 저장소** (12/4 확정, 정할 것 34번. S3는 제공 안 됨 → 3주차 멘토링 "S3가 없으면 Cloudflare R2")
- 운영: Cloudflare R2 버킷 `pair2care-meals` (비공개, 공개 주소 없음). S3 호환 API라 boto3에 엔드포인트만 바꿔서 씀
- 로컬: 디스크 (`MEAL_STORAGE=local`, 기본값). 팀원은 R2 키 없이 개발
  - fastapi와 ai-worker는 컨테이너가 달라서, 두 서비스에 **같은 docker 볼륨**을 같은 경로로 마운트함 (`MEAL_LOCAL_DIR=/app/media`). 안 하면 워커가 사진을 못 읽음 (#265 리뷰)
- 공통 함수 `app/services/meal_storage.py` 하나로 감쌈 (`put` / `get` / `signed_url` / `delete` / `delete_user`). 운영과 로컬 차이는 이 파일 안에서만
  - 구현 상태 (12/9): 함수(모두 동기, `get`은 객체 없음만 `FileNotFoundError`)·설정·로컬 공유 볼륨(`meal_media`)까지. R2 일괄 삭제가 일부 실패하면 예외. 업로드(10-1)는 12/11 구현. 응답 서명 URL 변환(10-3·10-4)은 12/15 구현. `/api/v1/media` 라우터(로컬 사진 제공, 접근 권한 협의 뒤 별도 작업)·삭제 연동(10-7, 2-8)·정리 작업은 아직 → 그 전까지 로컬에선 `image_url` 주소로 사진이 안 열림(화면은 사진 자리 표시)
  - 설정은 서버 시작 때 검사 (12/8 팀장님 협의): `MEAL_STORAGE`는 정확히 `local`·`r2`만(빈 칸은 `local`), `ENV`가 local이 아니면 `r2`만, `r2`면 R2 값 4개가 모두 있어야 하고 `R2_ENDPOINT`는 `https://호스트[:포트]`(스킴 `https`는 소문자만, 호스트 대소문자는 상관없음, 끝 `/`까지만, 아이디·비밀번호·경로·`?`·`#`·공백 없이, 도메인 제한 없음)여야 시작 (12/9 #326 리뷰, R2 클라이언트를 처음 만들 때도 같은 검사). 로컬은 R2 키 없이 `local`. AI 워커도 시작 때 같은 검사를 거쳐 설정이 틀리면 Redis 작업을 받기 전에 끝남 (#328, `ai_worker/main.py`가 식단 runner를 불러올 때 `app` 설정을 읽음)
- 저장 전 처리: 사전 점검(아래)에서 EXIF 방향을 적용한 이미지를 **다시 인코딩해서 저장** → GPS 같은 EXIF·XMP 정보가 빠짐. 긴 변이 1,280px보다 크면 1,280px로 줄임 (분류 입력은 224px라 충분, 용량도 줄어듦)
  - 단, 줄여도 **짧은 변은 224px 아래로 내려가지 않음** (12/8): 배율 = min(1, max(1,280 ÷ 긴 변, 224 ÷ 짧은 변)). 아주 가늘고 긴 사진만 긴 변이 1,280px를 넘음 (예: 6,000×300 → 4,480×224, 4,000×3,000 → 1,280×960)
  - 형식은 올린 그대로 (JPEG → jpg, PNG → png, WebP → webp). JPEG·손실 WebP는 품질 90, 무손실 WebP는 무손실 그대로. 움직이는 WebP는 첫 장면만 저장
- 저장 키: `meals/{user_id}/{uuid}.{jpg|png|webp}` (파일 이름에 원래 이름, 날짜 같은 정보 안 넣음). 확장자는 올린 파일 이름이 아니라 **Pillow가 읽은 실제 형식** 기준
- `meals.image_url` 칸에는 **URL이 아니라 저장 키**를 저장 (칸 이름은 그대로 둬서 마이그레이션 없음). 서명 URL은 시간이 지나면 막혀서 DB에 저장하지 않음
- 응답의 `image_url`(10-3, 10-4)은 조회할 때마다 만든 **서명 URL, 10분 유효**. 화면에 다시 들어오면 새로 받음. 저장 키는 응답에 그대로 내보내지 않음. 키 형식이 아니거나 서명에 실패하면 그 식단만 `""`(빈 문자열, 필드는 늘 문자열)로 주고 경고 로그엔 식단 id와 오류 종류만 남김 (목록 전체를 실패시키지 않음, 화면 `MealPhoto`는 빈 주소면 사진 자리 표시). 10-1 응답엔 `image_url`이 없어서 그대로. 로컬은 `/api/v1/media/{키}` (개발용. FastAPI가 `MEAL_STORAGE=local`일 때만 이 경로를 등록, 운영엔 없음. `/api` 아래라 화면 개발 서버 프록시를 그대로 탐)
- 워커(10-2)는 같은 함수의 `get`으로 바이트를 읽음 (서명 URL을 거치지 않음)
- 탈퇴(2-8)와 겹칠 때: 사진을 `put`한 뒤 `meals` 저장 트랜잭션에서 `users` 행을 `SELECT … FOR UPDATE`로 잠그고 `is_active`를 확인. 이미 탈퇴했으면 방금 올린 사진을 `delete`하고 401 (삭제가 실패하면 경고 로그만). 탈퇴보다 먼저 커밋됐으면 탈퇴 쪽이 그 행(트랜잭션)과 사진(커밋 뒤 `delete_user`)을 지울 몫 → 어느 순서여도 탈퇴 뒤에 새 `meals` 행은 생기지 않음. 다만 **사진은 남을 수 있음** : 2-8 삭제 연동과 고아 사진 정리 작업은 아직 없고(후속), 생긴 뒤에도 `delete`·`delete_user`가 실패하면 정리 작업이 돌 때까지 남음
- 삭제: 10-7은 `delete(키)` 한 장, 2-8 탈퇴는 `delete_user(user_id)`로 `meals/{user_id}/` 아래 전부. 둘 다 **DB 커밋이 끝난 뒤** 지우고(R2는 트랜잭션 밖), 실패하면 경고 로그만 남기고 응답은 그대로 204
- 지우다 실패한 사진이 남지 않게 **정리 작업**을 둠: `meals/` 아래 객체 중 `meals.image_url`에 키가 없는 것(행이 지워졌거나 탈퇴)을 1시간 넘게 지난 것만 골라 지움. 실패 목록을 따로 저장하지 않고 DB를 기준으로 다시 계산해서, 몇 번 실패해도 다음 실행 때 다시 대상이 됨. 하루 1번 실행 (워커 주기 작업 또는 서버 cron, 구현 때 정함). 1시간은 `put`과 `meals` 저장 사이에 잠깐 행이 없는 사진을 지우지 않으려는 여유
  - 10-1에서 커밋 결과가 불확실하거나 요청이 취소돼 남은 사진도 이 작업이 지움 (10-1은 커밋된 식단의 사진을 잘못 지우지 않으려고 불확실하면 남김). 정리 작업은 **후속 과제, 아직 없음**
- 의존성(구현 때): `boto3`를 app 그룹과 ai 그룹에 추가 (워커도 `get`). R2 클라이언트는 `region_name="auto"`
- 환경 변수 (운영 `.prod.env`에만, 깃·문서·디스코드에 값 금지): `MEAL_STORAGE=r2`, `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. 토큰 권한은 이 버킷 읽기/쓰기만
- 비용: 무료 범위(저장 10GB, 쓰기 100만, 읽기 1,000만 / 월) 안. 계정은 김지연, 예산 알림 $1

**사진 사전 점검** (12/4 확정, 2주차 멘토링 "쓰레기 사진은 앞단에서 거르기")
- 공통 함수 `app/services/meal_precheck.py` 하나로 검사 (OpenCV·Pillow, DB 없음). 10-1이 형식·크기 검사 뒤, 저장 전에 부름
- 의존성: fastapi에서 돌아서 `pyproject.toml` `app` 그룹에 `opencv-python-headless`, `pillow` 추가 필요 (검사 함수 PR에서. 지금 `app` 그룹엔 둘 다 없고, Pillow는 `ai` 그룹 torchvision을 따라 들어온 것뿐. 일반 `opencv-python`은 서버 컨테이너에서 libGL 오류라 headless)
- CPU 작업이라 10-1은 `run_in_threadpool`로 부름 (#256 비밀번호 해시와 같음, 이벤트 루프를 막지 않게)
- 함수 모양 (12/8 현지, 지희 합의). 통과하면 **저장할 바이트와 확장자**를 돌려줘서 10-1은 이것을 그대로 `meal_storage.put`에 넘김 (사진을 한 번만 풂)
  ```python
  @dataclass(frozen=True)
  class PrecheckedImage:
      image_bytes: bytes  # 방향 적용, 크기 줄임(위 "저장 전 처리"), EXIF·XMP 없음
      extension: str      # "jpg" / "png" / "webp" (Pillow가 읽은 실제 형식, 저장 키 확장자)

  class MealPrecheckError(Exception):
      detail: str         # 10-1은 422 {"detail": detail}로 그대로 내보냄

  def precheck_meal_image(image_bytes: bytes) -> PrecheckedImage: ...
  ```
- 걸리면 **422** `{ "detail": "..." }`, `code` 없음 (화면은 문구만 보여 줌). 분석 횟수(`retry_count`)와 상관없음

| 검사 | 문구 (422 `detail`) |
|---|---|
| 흐림 | `"사진이 흐려요. 초점을 맞춰 다시 찍거나 다른 사진을 골라 주세요."` |
| 너무 어둡거나 밝음 | `"사진이 너무 어둡거나 밝아요. 다시 찍거나 다른 사진을 골라 주세요."` |
| 너무 작음 (짧은 변 224px 미만, 모델 입력 크기) | `"사진이 너무 작아요. 다시 찍거나 더 큰 사진을 골라 주세요."` |
| 얼굴이 사진의 큰 부분 (셀카) | `"음식이 잘 보이게 다시 찍거나 다른 사진을 골라 주세요."` |

- 검사 순서 (함수 안)
  1. 픽셀을 풀기 전에 헤더로 가로·세로 확인 (Pillow `Image.open`은 헤더만 읽음). **가로 × 세로가 6,000만 픽셀을 넘으면** 형식 422 (10MB는 파일 크기라 잘 압축된 PNG는 풀면 수억 픽셀이 될 수 있음. 4,800만·5,000만 화소 폰 사진은 통과). 이어서 아래 **형식별 픽셀 상한**도 헤더로 봄
  2. EXIF 방향 적용 (`ImageOps.exif_transpose`). 폰 사진은 픽셀이 옆으로 누워 있고 방향만 EXIF에 있는 경우가 많아서, 안 하면 얼굴 검출이 놓침. 분류 워커도 같은 방식
  3. 크기 (짧은 변 224px)는 원본 기준으로 봄. 큰 JPEG는 작게 풀어서(`draft`) 풀고 난 크기가 아니라 **헤더 크기**로 봄 (방향을 돌려도 짧은 변은 같음)
  4. 줄인 사진으로 흐림·밝기·얼굴 검사 (응답 시간을 줄이려고. 기준값도 줄인 사진으로 정함)
     - **줄이기만 하고 키우지 않음**: 배율 = min(1, 640 ÷ 짧은 변, 1,280 ÷ 긴 변). 짧은 변 640px 이하이고 긴 변 1,280px 이하인 사진은 그대로 씀
     - 결과는 **짧은 변 640px 이하, 긴 변 1,280px 이하** (최대 약 82만 픽셀). 아주 가늘고 긴 사진도 긴 변 기준으로 줄어서 검사 크기가 커지지 않음
- 이미지로 읽을 수 없는 파일(깨지거나 잘린 파일 포함), JPEG·PNG·WebP가 아닌 파일(확장자와 상관없이 실제 형식), 6,000만 픽셀 초과는 형식 422 `"jpg, png, webp 사진만 올릴 수 있어요."` (화면 S-21이 고르기 전에 보여 주는 문장과 같음)
- **형식별 픽셀 상한** (12/10, **운영 메모리 확인 전 후보값**) : 풀면 메모리가 픽셀 수에 비례하는 형식만 따로 제한. 헤더만 보고 거절해서 픽셀을 풀지 않음. 상한과 **같으면 통과, 넘으면** 422 `"사진이 너무 커요. 더 작은 사진을 골라 주세요."`

| 형식 | 상한 (후보값) | 근거 (로컬 측정, 12/10) |
|---|---|---|
| 일반(baseline) JPEG | 6,000만 (공통 상한만) | 저장 크기 이상으로만 작게 풀어서(`draft`) 6,000만 화소도 점검 중 메모리 약 70MiB. 폰 카메라 사진이 이 경우 |
| 프로그레시브 JPEG (MPO 포함) | 1,700만 | 작게 풀어도 원본 크기만큼 씀, 4:4:4 약 7바이트/픽셀. 파일은 2MB 안쪽이라 10MB 제한으로 못 막음 |
| PNG, WebP | 270만 | 최악(16비트 회색+투명색, 투명 WebP) 약 30~45바이트/픽셀 |

  - 상한 = 사진 한 장 예산 ÷ 바이트/픽셀. 예산 = (서버 available − 안전 여유분 − 차례를 기다리는 원본 바이트 − R2 저장을 기다리는 바이트) ÷ Uvicorn 프로세스 3개. 위 값은 available 700MiB, 안전 여유분 300MiB로 **가정**한 것 (예산 약 118MiB)
  - 운영 서버(t3.small, RAM 2GiB) 값을 잰 뒤 확정값으로 바꿈. 형식별 상한 없이 6,000만 하나로는 운영 배포하지 않음 (12/10 결정)
  - 6,000만 초과는 지금처럼 형식 문구, 형식별 상한 초과는 큰 사진 문구 (같은 문구로 합칠지는 확정 때 정함)
- 폰 카메라가 만드는 MPO(JPEG 여러 장을 이어 붙인 것)는 JPEG로 받고 첫 장만 `jpg`로 저장
- 밝기·흐림 검사는 16비트 PNG를 8비트로, 투명한 부분은 흰 배경으로 바꿔서 봄 (그대로 바꾸면 하얗게, 또는 검게 돼서 잘못 걸림)
- 기준값은 테스트 사진으로 정함: 학습용 음식 사진 18종 5,383장을 잘못 막는 비율 1% 아래. 값과 근거는 모듈 주석에 적음 (12/7 주 분류 워커 작업과 같이)
- 음식이 아닌 사진(풍경, 물건 등)은 OpenCV로 거르지 않음. 분류 확률이 낮을 때 안내할지는 실제 모델 연결 뒤 결정 (10-2)

**응답 202**
```json
{ "meal_id": 101, "task_id": "8f1c2d4e-3b5a-4c6d-9e7f-0a1b2c3d4e5f", "status": "PENDING" }
```

**응답 503 — 큐 등록 실패 (10-1, 10-6도 같은 응답 예정)**
```json
{ "detail": "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요.", "code": "MEAL_QUEUE_FAILED", "meal_id": 101 }
```
- `AppError(extra={"meal_id": ...})`로 `detail`·`code`·`meal_id`를 같은 높이에 내려줌 (1장 에러 규칙). `code` 이름은 **팀 리뷰 후 확정**
- `task_id`가 없으므로 프론트는 SSE를 기다리지 않고 C-02 실패 상태를 표시함. 사진을 다시 올리지 않고 이 `meal_id`로 10-4를 먼저 불러 **`FAILED`이면** 10-6 호출 (`PENDING`으로 남았을 수 있음, 처리 순서 9)
- 지금 프론트는 `code`·`meal_id`를 쓰지 않고 503이면 목록을 다시 불러옴 → 새 응답에서도 깨지지 않음. `meal_id`를 쓰는 화면 수정은 후속
- 추천(11-5)의 503은 지금처럼 `{ "detail" }`만 (문구는 같음)

**응답 503 — 사진 저장 실패, 바쁨 (10-1만, `code` 없음)**
```json
{ "detail": "사진을 저장하지 못했어요. 잠시 후 다시 올려 주세요." }
```
- 바쁨은 `"지금 사진을 올리는 사람이 많아요. 잠시 후 다시 올려 주세요."`. 둘 다 식단 기록이 없어서 다시 올리기만 가능

### 10-2. 분류 결과 알림 — 공통 SSE(12-6)의 `task` 이벤트
S-21, C-02 · REQ-FOOD-001, NFR-005
- 연결·인증은 12-6 그대로 (`POST /api/v1/events/ticket` → `GET /api/v1/events?ticket=...`). 식단 전용 SSE 주소는 따로 두지 않음
- 워커 처리: `status = PROCESSING` → 분류 → `candidates`·`model_version` 저장, `COMPLETED` / 3번 실패하면 `FAILED`, `retry_count + 1` → `ai:results`에 발행
  - 분류는 DINOv3 모델만 씀, 비전 LLM 호출 없음 (정할 것 21)
  - **음식 사진이 아닌 것 같으면 `candidates`를 빈 배열로 저장하고 `COMPLETED`** (12/23 팀 회의). 분류와 같은 특징으로 음식인지 보는 작은 층(`ai_worker/tasks/model_files/food_gate.json`)을 하나 더 봄. 이 파일이 없거나 지금 모델과 안 맞으면 판별 없이 지금처럼 후보 5개를 저장함. 실패가 아니라서 `retry_count`는 그대로
  - 사진은 `meal_storage.get(meals.image_url)`로 읽음 (10-1 "사진 저장소")
  - **다시 해도 같은 실패는 재시도 없이 바로** `FAILED`, `retry_count + 1`: 사진이 없음(`FileNotFoundError`), 사진을 열 수 없음, 모델 라벨이 `foods`에 없음, 모델 파일을 읽지 못함
  - 그 밖의 오류(R2 연결, 권한, DB 등)는 3번까지 재시도. 한 번 시도에서 사진 읽기와 분류는 60초 안에 끝나야 함 (사진 읽기 connect 5초 + read 30초, boto3 자체 재시도 없음, 12/9 이지희와 합의). 모델 첫 로드와 DB 작업(상태 바꾸기, 결과 저장)은 이 제한 밖. 사진 읽기와 분류 제한은 3번 합쳐도(약 183초) 다른 워커가 가져가는 5분보다 짧음. 모델 첫 로드와 DB 작업은 보통 짧지만 제한이 없어서, 이 작업들이 멈추면 다른 워커가 메시지를 가져갈 수 있음
  - 처리하는 건 `PENDING`, `PROCESSING`(워커가 죽은 뒤 다시 배달된 경우)인 식단만. 지워졌거나 다른 사용자의 식단이면 발행하지 않고 끝냄. 이미 `COMPLETED`, `FAILED`인 식단의 지난 메시지는 다시 분류하지 않고 지금 상태를 다시 발행 (`meals`에 작업 ID 칸이 없어서 구분하지 않음, 화면은 10-4로 다시 조회할 뿐이라 해 없음)
    - 같은 이유로, `PROCESSING`으로 바꾸는 UPDATE가 DB 오류로 3번 다 실패하고 마지막 상태 확인 때만 DB가 살아나면 식단이 `PENDING`으로 남을 수 있음 (10-6으로 다시 `PENDING`이 된 식단과 구분할 수 없어 `FAILED`로 바꾸지 않음). 드문 경우라 이번에는 그대로 둠
  - 분류 중 식단이 지워지면(10-7) 저장하지 않음. 저장할 때 행을 잠그고 아직 `PROCESSING`인지 다시 확인
  - 모델은 첫 식단 작업 때 한 번 불러 둠. 로드에 실패해도 워커는 멈추지 않고(추천 작업은 계속) 다음 식단 작업 때 다시 시도
  - 결과를 발행한 뒤에 Stream에서 ACK (발행 전에 워커가 죽으면 다시 처리해서 알림을 잃지 않음)
- 받는 이벤트 (12-6 형식, `task_type`이 `MEAL_CLASSIFY`인 것만 식단 화면에서 씀)
```text
event: task
data: {"task_id": "8f1c2d4e-3b5a-4c6d-9e7f-0a1b2c3d4e5f", "task_type": "MEAL_CLASSIFY", "target_id": 101, "status": "COMPLETED"}
```
  - `target_id` = `meals.id`, `status`는 `COMPLETED` 또는 `FAILED`
  - 이벤트에는 후보가 없음 → 프론트가 10-4로 다시 조회해 `candidates`를 받음
- 끊긴 동안 놓친 결과는 S-21을 열 때 10-3 목록의 `status`로 확인 (`PENDING`·`PROCESSING`이 남아 있으면 분석 중 표시)

### 10-3. 하루 식단 목록 `GET /api/v1/meals?date=2026-11-19`
S-21 · REQ-FOOD-001

- 그날(KST) `eaten_at` 순. 하루 끼니 수가 적어서 커서 없이 전부 줌
- `daily_total`: 그날 **음식을 고른 식단** 전체의 `nutrients` 합 (하루 요약용. 끼니별 피드백은 10-9의 이 끼니까지 누적 `running_total`)
- **12/15 구현**
  - `date`는 필수. 없거나 날짜가 아니면 422 (FastAPI 기본). 하루 범위를 만들 수 없는 끝 날짜(`9999-12-31`, `0001-01-01`)도 같은 모양의 422 (`loc: ["query", "date"]`). 그날 KST 0시 이상 다음 날 0시 미만, 내 식단만
  - `eaten_at`이 같으면 `id` 순. 분석 중(PENDING·PROCESSING)·실패(FAILED)·고르기 전 식단도 모두 넣음. 음식을 고르기 전이면 `food`·`nutrients`는 null
  - `daily_total`은 영양값 6개를 늘 채움 : 음식을 고른 식단만 더하고 null은 0으로, 소수 첫째 자리(0.05 올림). 고른 식단이 없으면 모두 0.0 (프론트 계약상 null 아님)
  - `food`는 `{ id, name, model_label }` (`model_label`은 검색용 음식이면 null). 음식 요약은 한 번에 조회 (식단 수만큼 조회하지 않음)
  - `extra_foods` (12/24)는 10-4와 같음
  - `image_url`은 아래 "사진 저장소"와 같음 (조회마다 만든 서명 URL)

**응답 200**
```json
{
  "date": "2026-11-19",
  "items": [
    {
      "id": 101,
      "image_url": "https://.../meals/101.jpg",
      "eaten_at": "2026-11-19T12:30:00+09:00",
      "status": "COMPLETED",
      "food": { "id": 14, "name": "육개장", "model_label": "육개장" },
      "portion": 1.0,
      "nutrients": { "kcal": 126.0, "carbs_g": 6.3, "sugar_g": 3.2, "sodium_mg": 844.2, "protein_g": 15.5, "fat_g": 4.2 },
      "extra_foods": []
    },
    {
      "id": 102,
      "image_url": "https://.../meals/102.jpg",
      "eaten_at": "2026-11-19T19:10:00+09:00",
      "status": "PROCESSING",
      "food": null,
      "portion": 1.0,
      "nutrients": null,
      "extra_foods": []
    }
  ],
  "daily_total": { "kcal": 126.0, "carbs_g": 6.3, "sugar_g": 3.2, "sodium_mg": 844.2, "protein_g": 15.5, "fat_g": 4.2 }
}
```

### 10-4. 식단 한 건 `GET /api/v1/meals/{id}` ⚕️
S-22, S-23 · REQ-FOOD-001~003

**응답 200**
```json
{
  "id": 101,
  "image_url": "https://.../meals/101.jpg",
  "eaten_at": "2026-11-19T12:30:00+09:00",
  "category": "MEAL",
  "status": "COMPLETED",
  "retry_count": 0,
  "model_version": "food-cls-v3",
  "candidates": [
    { "food_id": 14, "model_label": "육개장", "name": "육개장", "score": 0.887 },
    { "food_id": 6, "model_label": "닭개장", "name": "육개장_간편조리세트_닭개장", "score": 0.061 },
    { "food_id": 4, "model_label": "김치찌개", "name": "김치찌개", "score": 0.021 },
    { "food_id": 13, "model_label": "순두부찌개", "name": "순두부찌개_해물", "score": 0.012 },
    { "food_id": 3, "model_label": "감자탕", "name": "감자탕", "score": 0.006 }
  ],
  "is_food_suspect": false,
  "food": null,
  "portion": 1.0,
  "nutrients": null,
  "extra_foods": [],
  "feedback": null,
  "created_at": "2026-11-19T12:31:02+09:00",
  "updated_at": "2026-11-19T12:31:05+09:00"
}
```
- `candidates`: `COMPLETED`일 때 확률 높은 순 5개(음식 사진이 아닌 것 같으면 `[]`), 그 전·`FAILED`면 null. `score`는 0~1 (소수 셋째 자리)
- `is_food_suspect` (12/23): 워커가 음식 사진이 아닌 것 같다고 본 식단이면 true (`COMPLETED`이고 저장한 `candidates`가 빈 배열). 이때 `candidates`는 `[]`. 후보 음식이 `foods`에서 빠져 응답만 비는 경우는 false. 잘못 볼 수 있어서 막지 않고, S-22가 후보 대신 안내와 직접 검색을 보여 줌. 음식을 골라 저장한 뒤에도 값은 그대로
- `food`: 고르기 전엔 null. 고른 뒤엔 `foods` 행 요약 `{ id, name, model_label, serving_size, serving_unit }` (`model_label`은 검색용 음식이면 null)
- 화면은 S-22에서 후보를 미리 선택하지 않음. 사용자가 직접 누른 음식만 10-5로 저장하고, 이미 저장한 식단은 저장한 `food`가 선택된 채 열림 (12/16, 5주차 멘토링)
- 후보마다 `foods`의 1인분 값을 붙여 응답함 (`serving_size`, `serving_unit`, `kcal`). DB의 `candidates`에는 `food_id`·`score`만 저장하고 응답할 때 붙임 → S-22에서 고르기 전에도 "1인분 797mL · 390kcal"을 보여 주고, 저장 기본값은 `portion` 1.0
- `extra_foods` (12/24): 같이 먹은 밥과 반찬 `[{ "food_id": 30, "name": "쌀밥", "kcal": 332.0 }]`, 각각 1인분. 없거나 예전 기록이면 `[]`. `kcal`은 저장할 때 값, 정보가 없으면 null
- `nutrients`: 고른 음식 × `portion` + 밥과 반찬을 모두 더한 값. 고른 음식의 1인분 열량은 밥과 반찬 `kcal`을 먼저 빼고 `portion`으로 나눔
- `feedback`: 음식을 고른 뒤에만 채움 (10-9)

### 10-5. 음식·인분 고르기 `PATCH /api/v1/meals/{id}`
S-22 · REQ-FOOD-001·002
```json
{ "food_id": 14, "portion": 1.5, "extra_food_ids": [30, 41] }
```
| 필드 | 규칙 |
|---|---|
| food_id | `foods`에 있는 id. 없으면 404. 후보 5개 밖의 음식(직접 검색)도 가능 |
| portion | 0.5 / 1.0 / 1.5 / 2.0 / 3.0만 (2.0·3.0은 12/17 추가). 아니면 422 |
| extra_food_ids | 선택 (12/24). 같이 먹은 밥과 반찬의 `foods` id, 각각 1인분. 최대 6개, 넘거나 같은 id가 두 번이거나 null이면 422, 없는 id는 404. 생략하면 저장된 그대로, `[]`면 비움 |
| eaten_at | 선택. 10-1과 같은 규칙. 단 미래 시각은 10-1(422)과 달리 400 (12/18 대조, 1장 422 전환 대상) |
| 화면의 끼니 고르기 (12/31) | S-22에서 끼니를 바꿨을 때만 `eaten_at`을 음식과 같이 보냄. 날짜는 그대로, 시각은 그 끼니의 대표 시각(10-1). 오늘의 지금 끼니로 바꾸면 시작 시각(아침 00:00, 점심 11:00, 저녁 16:00) : 기기 시계가 빨라도 미래 시각으로 400이 나지 않게. 오늘 아직 안 온 끼니는 고를 수 없음 |
| 공통 | 보낸 필드만 바꿈. 음식을 고른 적 없는데 `portion`이나 `extra_food_ids`만 보내면 400 `"음식을 먼저 골라 주세요."` (12/18 구현 기준으로 고침) |

- `status`가 `PENDING`·`PROCESSING`이면 **409** `"사진을 분석하고 있어요. 잠시 후 골라 주세요."`
- `FAILED`여도 직접 골라 저장 가능 (C-02 "직접 고르기")
- 저장할 때 `nutrients` = `foods` 1인분 값 × `portion` (소수 첫째 자리 반올림, 0.05는 올림 — 예: 23.25 → 23.3) 스냅샷. 나중에 `foods` 값이 바뀌어도 이 기록은 그대로
- `foods` 영양값이 null인 항목(예: 닭개장 탄수화물·지방)은 `nutrients`에서도 null → 화면은 "정보 없음"
- 밥과 반찬을 골랐으면 `nutrients`에 1인분 값을 더해 저장 → 하루 합계와 피드백은 그대로 맞음. `portion`은 고른 음식에만 곱함
  - 더할 값 중 하나라도 null인 영양소는 합계도 null ("정보 없음", 12/24 팀 결정). 예: 닭개장 + 쌀밥이면 나트륨은 합계, 탄수화물은 null. 하루 합계는 null을 0으로 더하므로 이때 쌀밥 탄수화물도 빠짐
  - 음식, 인분, 밥과 반찬 중 하나라도 실제로 바뀌면 합계를 다시 계산함. 이미 저장된 밥과 반찬은 저장할 때 값을 그대로 씀
  - 밥은 하나만 고르는 것은 화면에서 지킴 (`foods`에 음식 종류 칸이 없음)
- 응답 200: 10-4와 같은 형식 (`food`·`nutrients`·`feedback` 채워짐). 위 요청(육개장 1.5인분 + 쌀밥 + 배추김치)의 예시
```json
"nutrients": { "kcal": 540.0, "carbs_g": 87.4, "sugar_g": 6.0, "sodium_mg": 1541.8, "protein_g": 31.0, "fat_g": 7.1 },
"extra_foods": [{ "food_id": 30, "name": "쌀밥", "kcal": 332.0 }, { "food_id": 41, "name": "배추김치", "kcal": 19.0 }]
```

### 10-6. 다시 분류 `POST /api/v1/meals/{id}/retry` → 202 / 503
C-02 · REQ-FOOD-001, NFR-005
- **구현 상태 : 아직 없음 (후속).** 아래 `task_id` 연계는 12/10 합의한 계약이고, 워커의 `task_id` 검증(후속, 10-2)이 운영에 배포된 뒤 켬. 워커가 `task_id`를 보지 않는 동안에는 큐에 남은 옛 메시지가 10-6의 새 작업을 대신 처리하거나, 실패하면 분석 횟수를 써 버릴 수 있어서
- `FAILED`일 때만. 아니면 409 `"다시 분석할 수 없는 상태예요."`
- 조건부 UPDATE `WHERE id = meal_id AND user_id = 요청한 사용자 AND status = FAILED`로 `status = PENDING`, `task_id = 새 UUID`로 바꾸고 **커밋**, 그 뒤 같은 `task_id`로 새 `TaskMessage` 등록 (10-1 처리 순서 7과 같은 이유). 성공하면 **202** `{ "meal_id", "task_id", "status": "PENDING" }` (DB·메시지·응답 `task_id` 같음)
- 큐 등록에 실패하면 10-1 처리 순서 9와 같은 조건부 UPDATE로 `FAILED`, `task_id = NULL`로 되돌리고 `retry_count`는 그대로 유지. **503** 응답은 10-1의 큐 등록 실패와 같으며(`MEAL_QUEUE_FAILED` + `meal_id`), SSE를 기다리지 않음. 0행이면 10-1과 같은 표
- 큐 등록 실패는 분석 횟수(`retry_count`)에 넣지 않음
- 화면(S-22)은 음식을 고른 `FAILED` 식단에서 다시 분석 버튼을 숨김 (서버는 받아 주지만, 다시 분석하면 저장한 식단이 분석 중으로 돌아가 헷갈려서. 서버 동작은 그대로, 12/11 #361)
- `retry_count`가 **3 이상**이면 429 `"분석은 3번까지 할 수 있어요. 직접 골라 주세요."` → 10-5로 직접 고르기 (정할 것 18번)
  - 처음 분석 + 다시 분석 2번 = 분석 3번. 워커 안에서도 매번 3번씩 재시도하므로 충분함
  - `retry_count`는 식단 한 건의 누적 실패 횟수(워커가 최종 `FAILED`로 끝낼 때 +1)라 하루 단위가 아님, 컬럼 추가 없음

### 10-7. 삭제 `DELETE /api/v1/meals/{id}` → 204
- **구현함 (12/22).** 음식 고르기(S-22)와 영양 결과(S-23) 맨 아래 "이 기록 지우기". 한 번 더 물어본 뒤 지우고 그 날짜 목록으로 돌아감
- **사진 바꾸기 (12/23)** : S-22 사진 아래 "다른 사진으로 바꾸기". 따로 만든 API 없이 화면이 10-1로 새로 올리고(`eaten_at`은 앞 기록 값, S-22에서 끼니를 바꾼 뒤면 바꾼 끼니의 시각) 성공하면 10-7로 앞 기록을 지움. 음식을 저장하기 전까지만 보임
- 없거나 남의 식단이면 404 `"식단 기록을 찾을 수 없어요."`. 사진 라벨(`meal_labels`)도 같이 지워짐 (외래키 CASCADE)
- 분석 중에도 삭제 가능. 워커는 `meals` 행이 없으면 건너뛰고 XACK (워커 5단계 DB 연결에서 반영)
- 저장한 이미지도 함께 지움: DB에서 행을 지운 뒤 `meal_storage.delete(키)`. 실패하면 경고 로그만 남기고 204 (10-1 "사진 저장소")

### 10-8. 음식 목록·검색 `GET /api/v1/foods?q=국수`
S-22 "목록에 없어요" · REQ-FOOD-001·002
- `q` 없으면 `foods` 전부, 있으면 `name`·`model_label` 부분 일치. 수백 행이라 커서 없이 전부 줌 (분류 27종 + 검색용 음식, 12/17)
- 검색용 음식은 `model_label`이 null이라 `name`으로만 찾음. 예: `{ "id": 19, "name": "콤비네이션피자", "model_label": null, ... }`
- 영양값은 **1인분 기준**, `serving_unit`은 `G` / `ML`

**응답 200**
```json
{
  "items": [
    {
      "id": 15,
      "name": "잔치국수",
      "model_label": "잔치국수",
      "serving_size": 800.0,
      "serving_unit": "ML",
      "kcal": 488.0,
      "carbs_g": 84.6,
      "sugar_g": 6.6,
      "sodium_mg": 2176.0,
      "protein_g": 19.2,
      "fat_g": 6.7
    }
  ]
}
```
- `mfds_code`(식약처 식품코드)는 화면에 안 써서 응답에서 뺌. 화면 출처 표기는 "식약처 식품영양성분DB" 고정 문구
- 식약처 API 실시간 검색은 1차 범위 밖 → 정할 것 19번

**12/16 구현** (`app/apis/v1/food_routers.py`, `app/services/foods.py`, `FoodRepository.list_all`)
- 로그인 필요 (공통 규칙, 없으면 401)
- `q`는 공백을 모두 지우고 찾음 (아래 12/18). 없거나 빈 값·공백뿐이면 전부. 길이 제한 없음
- 일치하는 음식이 없으면 200 `{ "items": [] }`
- `%`·`_`는 글자 그대로 찾음 (LIKE 와일드카드로 쓰이지 않음)
- 순서는 `id` 순
- 숫자는 JSON 숫자, DB 값이 null이면 null 그대로 (영양값과 `serving_size`·`serving_unit` 모두. 시드는 `serving_size`·`serving_unit`을 항상 채움)
- 음식 조회는 행 수와 상관없이 1번 (인증 쿼리 별도)

**12/18 띄어쓰기·표기 차이 허용** (`app/services/foods.py`)
- 검색어와 `name`·`model_label`을 똑같이 맞춰서 비교: 공백(전각·NBSP 포함)을 모두 지운 뒤 NFC로 맞추고(공백에 끊긴 자모도 합쳐짐), 대소문자를 무시함. 예: `크림스파게티`로 `크림 스파게티`, `크림 스파게티`로 `크림스파게티`를 찾음
- 그래도 맞지 않는 음식은 식단 챗봇과 같은 표기 규칙(`FOOD_WORD_SPELLINGS`)으로 검색어를 바꿔 다시 맞춤. 예: `계란` → `달걀말이`, `돈까스` → `돈가스`·`치즈돈가스`, `자장면` → `짜장면`
- 글자를 지우기만 하는 규칙(`물냉면` → `냉면`)은 이름 전체가 같을 때만 맞춤 → `물냉면`은 `냉면`만, `비빔냉면`은 안 나옴
- `foods`를 한 번 조회한 뒤 서버에서 거름 (조회 횟수 그대로). 한 음식이 `name`·`model_label` 둘 다 맞아도 한 번만
- 그 전 DB 비교(`utf8mb4_unicode_ci`)와 다른 점: 악센트(`é`/`e`)와 전각·반각 영문(`Ａ`/`A`)은 같은 글자로 보지 않음. 지금 음식 이름에는 영문이 없어 결과는 같음

### 10-9. 영양 피드백 (10-4·10-5 응답의 `feedback`) ⚕️
S-23 · REQ-FOOD-003 · 11/20 확정 (정할 것 17번)

**하루 기준치** — 2,000kcal 기준, 모든 사용자 같은 값
| key | 하루 기준치 | 근거 |
|---|---|---|
| `sodium_mg` | 2,000 | 식약처 1일 영양성분 기준치. 고혈압(대한고혈압학회 2026: 나트륨 2,000mg 이하)·당뇨(대한당뇨병학회 2025: 2,300mg 이내) 모두 만족 |
| `sugar_g` | 100 | 식약처 기준치(총당류) = 2025 한국인 영양소 섭취기준 총당류 에너지 20% 이내. `sugar_g`는 첨가당이 아니라 총당류 |
| `carbs_g` | 324 | 식약처 기준치 = 2025 섭취기준 탄수화물 권장 범위(에너지 50~65%)의 상한 65% |

- 질환별로 기준값을 다르게 두지 않음 → "당뇨면 더 먹어도 되나?"처럼 읽히는 것을 막고 계산을 단순하게 함
- 필요 열량(성별·나이·키·몸무게) 개인화는 12/4 이후 개선

**강조 항목(`focus`)** — 이 식단 날짜 기준 설문의 진단 여부만 씀 (아래 `watch`와 같은 설문 행)
- `is_hypertension_diagnosed = true` → `sodium_mg`, `is_diabetes_diagnosed = true` → `sugar_g`·`carbs_g`, 둘 다면 셋 다, 진단 없으면 빈 배열
- 예측 위험도·검진 수치가 질환 범위여도 강조하지 않음 (예측을 진단처럼 쓰지 않음, NFR-001). 대신 일반 기준으로 보여 주고 병원 확인 권유는 예측·검진 화면(S-09)에서. 예측은 아래 `watch`로 따로 약하게만 표시
- `is_pregnant = true`면 `focus` 빈 배열 + `notice` 문구 "임신 중에는 의료진 안내를 따르세요."

**참고 항목(`watch`)** — 진단은 없지만 최근 예측이 주의·높음인 질환의 항목 (정할 것 29, 11/27 확정). 미진단·경계 사용자(예: 페르소나 김지은)도 볼 항목이 생기게 함
- 신호는 11-1 추천과 같은 함수: `risk_signals.latest_risk_levels(user_id, now=end_of_day(식단 날짜))` → `elevated_diseases()`. 주의·높음은 구분하지 않음
- 기준 시각은 이 식단의 날짜(`eaten_at`의 KST 날짜) 끝 (11-1 기준 시각 규칙과 같음): 그 시각까지 한 설문 한 행의 MODEL 예측만, 90일도 그 시각부터 셈 → 오늘 식단이면 5-2와 같은 행, 지난 식단은 그날 기준이라 나중에 설문을 다시 해도 그날 결과가 바뀌지 않음
- `focus`·`notice`·`watch`는 같은 설문 한 행을 씀: `as_of = end_of_day(식단 날짜)`로 `get_latest_as_of(user_id, as_of)`를 한 번 읽어 진단·임신은 그 행에서, 위험 단계는 `levels_for_profile(profile, as_of)` → `elevated_diseases()` (`latest_risk_levels`와 같은 결과, 11-1처럼 설문 신호·위험 신호가 같은 행) → "끼니별 결과가 언제 열어도 같음"과 같은 원칙으로, 지난 끼니는 나중에 설문을 고쳐도 그날 결과 그대로
- 질환 → 항목은 `focus`와 같은 대응: 고혈압 → `sodium_mg`, 당뇨 → `sugar_g`·`carbs_g`. `focus`에 있는 항목은 넣지 않음, 해당 없으면 빈 배열 (예: 고혈압 진단 + 당뇨 주의 → `focus` `["sodium_mg"]`, `watch` `["sugar_g", "carbs_g"]`)
- 진단받은 질환·임신·나이 범위 밖은 예측이 없어 자동으로 빠짐. 임신이면 `focus`·`watch` 모두 빈 배열 + `notice`
- 예측이 90일보다 오래되면 S-09에는 "주의"가 보여도 `watch`는 빈 배열 (의도된 동작: 오래된 예측으로 식단을 표시하지 않음)
- `level`·강조 카드에는 영향 없음 (판정 기준은 모든 사용자 같음). 화면은 약한 표시만: 강조 색 없음, 이유 문구(예: "당뇨 위험이 주의라서") 없음, 의료 안내(C-01) 그대로
- `watch`는 이 사용자 화면용. 11장 LLM 프롬프트에는 넣지 않음 (11-1의 위험 단계는 서버 전용과 같은 원칙)
- 구현: `app/services/prediction/meal_emphasis.py`의 `meal_emphasis(user_id, eaten_at)`가 `focus`·`watch`·`notice`를 위 규칙대로 한 번에 돌려줌 → 10-4·10-5는 이 함수만 부르면 됨 (12/2 현영)
- 정할 것 29의 (나)안(마이에서 관심 항목 직접 고르기)은 1차 범위 밖

**`level`** — 지침 값이 아닌 서비스 설계값 (부족은 안내하지 않음)
| level | 조건 |
|---|---|
| `DAILY_OVER` | `percent`(이 끼니까지 누적 `running_total`의 하루 기준치 대비 %)가 100.0 **초과** |
| `MEAL_HIGH` | `meal_percent`(이 끼니 값의 하루 기준치 대비 %)가 33.3 이상 |
| `OK` | 그 외 |

- 둘 다 해당하면 `DAILY_OVER`. 값이 null(예: 닭개장 탄수화물)이면 그 항목은 `level`·`percent` 모두 null
- **판정은 화면에 보이는 퍼센트로** (11/26 확정): `meal_percent`·`percent`를 소수 첫째 자리(0.05 올림, `Decimal` `ROUND_HALF_UP`)로 만든 **뒤** 그 값으로 비교 → "하루 기준치의 33.3%예요"가 보이면 항상 `MEAL_HIGH`, "100.0%"는 `DAILY_OVER`가 아님. 원값 기준으로 바꾸면 경계는 아래와 같고, 11장 식단 추천(`MEAL_ALTERNATIVE`)도 같은 경계를 씀

  | key | `MEAL_HIGH` (이 끼니) | `DAILY_OVER` (누적) |
  |---|---|---|
  | `sodium_mg` | 665.0 이상 | 2001.0 이상 |
  | `sugar_g` | 33.3 이상 | 100.1 이상 |
  | `carbs_g` | 107.8 이상 | 324.2 이상 |
- **누적 = 이 끼니까지** (11/19 리뷰 (가)안): 같은 날(KST) 음식을 고른 식단 중 `eaten_at`이 이 끼니 이하인 것만 더함 (같은 시각이면 `id` 순). 저녁을 기록해도 아침 결과는 바뀌지 않음 → 끼니별 결과가 언제 열어도 같음
  - 나중에 더 이른 시각의 끼니를 추가로 기록하거나 끼니를 고치면(10-5 `eaten_at`) 그날 끼니들의 누적은 함께 바뀜 (먹은 순서 기준이라 맞는 동작)
  - 그날 전체 합계는 10-3 `daily_total` (하루 요약용, `level` 없음)
  - 앞 끼니 값이 null(예: 닭개장 탄수화물)이면 누적·`daily_total`에는 0으로 더함. 그 끼니 자체의 `nutrients` 값은 null 그대로 (11/27 지희 님 확인)
- **기록한 끼니만** 더한 값 → 화면에 "기록한 끼니 기준" 표시 (한 끼만 기록하면 `DAILY_OVER`는 거의 안 뜸)
- 화면 문구는 담담하게 "하루 기준치의 ○%예요" (NFR-007 말투). "많아요"·"위험해요" 같은 표현은 쓰지 않음

```json
"feedback": {
  "basis": "2,000kcal 기준, 기록한 끼니 기준",
  "focus": ["sodium_mg"],
  "watch": [],
  "notice": null,
  "items": [
    { "key": "sodium_mg", "meal_value": 1266.3, "meal_percent": 63.3, "running_total": 2110.5, "daily_reference": 2000, "percent": 105.5, "level": "DAILY_OVER" },
    { "key": "sugar_g", "meal_value": 4.8, "meal_percent": 4.8, "running_total": 8.0, "daily_reference": 100, "percent": 8.0, "level": "OK" },
    { "key": "carbs_g", "meal_value": 9.5, "meal_percent": 2.9, "running_total": 15.8, "daily_reference": 324, "percent": 4.9, "level": "OK" }
  ]
}
```
- 예시: 아침 육개장 1인분(나트륨 844.2) 다음 저녁 육개장 1.5인분(1266.3)을 연 경우. 아침 식단을 열면 누적 844.2 → 42.2%, `MEAL_HIGH`
- `meal_percent` = 이 끼니 값 ÷ 하루 기준치 × 100, `percent` = `running_total` ÷ 하루 기준치 × 100 (소수 첫째 자리)
- 화면 하단 의료 안내 문구(C-01) 고정
- "다음 끼니에 바꿀 한 가지"(S-23 아래쪽)는 11장 LLM 추천(REQ-LLM-002, 김민준)


## 11. LLM 추천 — `recommendations`, `llm_usage_logs`, `recommendation_feedbacks` (김민준, 11-9 피드백 김지연)
S-12(홈), S-23(영양 결과), C-02(처리 중·실패) · REQ-LLM-001·002, NFR-001·002·005·006·011·012·017·019

- 이번 명세는 `DAILY_ACTION`과 `MEAL_ALTERNATIVE`만 다룸. 날씨 대체 활동(LLM-003)은 새 경로 없이 `DAILY_ACTION` 안에서 처리함(11-7, 초안). 위험 요인 설명(LLM-004)·주간 리포트(LLM-005)는 검토 중이라 경로를 확정하지 않음. 식단 사진 분류·비전 보조는 10장 범위.
- 모든 요청은 로그인 필요(1장). 사용자와 날짜는 서버에서 결정하고, 추천에 쓸 기록은 로그인 사용자의 저장된 데이터에서 읽음. 생성 요청 본문 없음.
- 화면은 **저장본을 먼저 조회**하고, 저장본이 없거나 사용자가 실패 후 다시 시도할 때만 생성 요청. 새 작업만 **202 + `task_id`**, 이미 처리 중이거나 완료된 건 다시 큐에 넣지 않음.

### 11-1. 오늘의 한 가지 생성 `POST /api/v1/recommendations/daily` → 202 / 200 ⚕️
S-12 · REQ-LLM-001

- `rec_type = DAILY_ACTION`, `target_on`은 요청 시점의 KST 날짜. **사용자·유형·날짜당 1행**을 쓰고 실패 시 같은 행을 재사용함.
- 최근 건강·생활 기록에서 확인할 수 있는 정보만 쓰고, 사용자가 현실적으로 해볼 수 있는 예방 행동 **1개**를 제안함. 입력에 없는 습관이나 제약을 추정하지 않음.
- 후보 검색 신호(facts, 정할 것 31): 설문의 진단 여부·흡연·음주(월 1회 정도 이상), 걷기(0일 / 1~7일)·근력(주 2일 미만)·주중 수면(7시간 미만) 기록(#141), **질환별 최근 예측 위험 단계**(`is_*_risk_elevated` = 주의·높음). 예측 신호는 5-2와 같은 행(최신 설문의 MODEL 예측)이고 **90일까지만** 씀 → 90일이 지나도 S-09는 결과를 보여 주지만 추천 신호에선 빠짐. **기준 시각은 추천 대상 날짜(`target_on`) 끝(KST 23:59:59.999999, 다음 날 00:00 정각 행은 안 섞임)**: 그 시각까지 한 설문 **한 행**을 골라 설문 신호·위험 신호가 같이 쓰고(뒤에 한 설문은 안 봄), 90일도 그 시각부터 셈 → 오늘이면 5-2와 같은 행. 10-9 식단 watch도 같은 규칙(식단 날짜 끝). 진단받은 질환·임신·나이 범위 밖은 예측이 없어 신호도 없음
- 서버 전용 facts: `*_risk_level`(우선순위용)·`walk_days_this_week`(이번 주 기록만, 0~7, 기록 없음은 키 없음 ≠ 0일, "이미 하고 있는 걸 시키지 않기"용)는 **Claude 호출 데이터에 넣지 않음**
- **별로예요 반영 (12/21)**: 별로예요를 남긴 안내(11-9)는 기한 없이 그 사용자의 후보에서 빼고 다음 순위에서 고름. 빼고 나서 남는 후보가 없을 때만, 지금 상황에 맞는 것 중 마지막으로 보여 준 지 가장 오래된 안내를 다시 씀. 같은 안내에 여러 번 남겼으면 마지막 것만 봄. 저장된 추천 문장과 가이드의 행동 문장이 같은지로 찾음. 이미 만든 오늘 추천은 안 바뀌고 다음 날부터 반영됨
- 요청이 겹쳐도 중복 생성되지 않도록, ERD의 `(user_id, rec_type, target_on)` 인덱스는 조회용으로 두고 같은 사용자에 대한 추천 확인·생성·재시도 상태 변경을 DB 트랜잭션으로 직렬화함 (예: 사용자 행 잠금).

### 11-2. 오늘의 한 가지 조회 `GET /api/v1/recommendations/daily` → 200 ⚕️
- 기본은 오늘(KST)의 저장본. 선택 쿼리 `target_on=YYYY-MM-DD`로 기준 날짜를 지정할 수 있음(자정을 넘겨 처리된 작업 등). 날짜 형식이 잘못되면 **422**.
- 해당 날짜에 저장된 추천 행이 없으면 **200 `null`** → 홈은 오늘 날짜의 첫 조회가 `null`일 때만 11-1 호출. 매일 첫 조회의 정상 흐름이라 404를 안 씀 (404면 브라우저 콘솔에 오류로 찍힘, 4주차 멘토링 8번, 12/10). 조회는 LLM을 호출하거나 큐를 만들지 않음.

### 11-3. 다음 끼니에 바꿀 한 가지 생성 `POST /api/v1/meals/{id}/recommendation` → 202 / 200 ⚕️
S-23 · REQ-LLM-002

- 경로의 `id`는 **`meals.id`**. 식단이 없거나 다른 사용자의 기록이면 **404**. 10-5에서 음식을 골라 저장하기 전(`food_id = null`)이면 **409** `"음식을 골라 저장한 뒤 추천을 받아 주세요."` → 사진 분류에 실패했더라도 음식을 직접 골라 저장했으면 생성 가능.
- `rec_type = MEAL_ALTERNATIVE`, `meal_id = meals.id`, `target_on`은 기준 식단의 `eaten_at`을 KST로 변환한 날짜. `meal_id` 유니크 기준으로 **식단당 1행**을 쓰고 실패 시 같은 행을 재사용함.
- 확정된 메뉴·먹은 양과 사용자의 기록을 바탕으로 다음 끼니에 적용할 대체 메뉴나 바꿀 점 **1개**를 제안함. 영양값은 10장의 저장값에서 같이 먹은 밥과 반찬(`extra_foods`)을 뺀, 고른 음식 하나의 값을 쓰고(12/24), 값이 없는 항목은 추정하지 않음.

### 11-4. 다음 끼니 추천 조회 `GET /api/v1/meals/{id}/recommendation` → 200 ⚕️
- 해당 식단의 저장본을 반환. 식단이 없거나 다른 사용자의 것이면 **404** `"식단 기록을 찾을 수 없어요."` → 생성하지 않음.
- 내 식단에 추천 행만 없으면 **200 `null`** (11-2와 같은 이유) → 음식 저장이 끝난 S-23에서만 11-3 호출. 식단 추천이 없어도 영양 결과(10-4·10-9)는 그대로 표시.

### 11-5. 생성·조회 공통 응답 및 재시도

| 호출·현재 상태 | 처리 | 응답 |
|---|---|---|
| POST · 추천 없음 | `PENDING` 행을 저장하고 새 작업 등록 | **202** |
| POST · `PENDING` / `PROCESSING` / `COMPLETED` | 새 작업 없이 기존 저장본 반환 | **200**, 조회와 같은 본문 |
| POST · `FAILED`이고 `retry_count < 3` | 같은 추천 ID로 `PENDING` 전환, 새 `task_id` 발급 | **202** |
| POST · `FAILED`이고 `retry_count >= 3` | 상태를 바꾸거나 새 작업을 등록하지 않음 | **429** |
| GET · 행 존재 | 상태와 저장본 반환. 재시도는 시작하지 않음 | **200** |
| POST · 큐 등록 실패 | 행은 `FAILED`로 저장. 워커가 실행되지 않았으므로 `retry_count`는 그대로 둠 | **503**, 10-1과 동일한 `{ "detail": "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요." }`. `task_id` 없음, SSE 대기 안 함 |

**응답 202** — `recommendation_id`는 `recommendations.id`이고 `task_id`와 다름.
```json
{ "recommendation_id": 207, "task_id": "712d9c48-4fd2-4da0-8aed-53044372477e", "status": "PENDING" }
```

**응답 200** — 저장 추천 공통 형식. 아래 출처와 URL은 형식을 보여 주기 위한 예시.
```json
{
  "id": 207,
  "rec_type": "DAILY_ACTION",
  "target_on": "2026-11-20",
  "meal_id": null,
  "status": "COMPLETED",
  "content": "점심을 먹고 가능한 날에 가볍게 걸어보는 건 어때요? [1]",
  "sources": [
    { "number": 1, "guide_id": "prevention_walk", "title": "신체활동 가이드(예시)", "url": "https://example.com/activity-guide", "reasons": ["최근 한 주 걸은 날이 0일이라 골랐어요."] }
  ],
  "retry_count": 0,
  "my_feedback": null,
  "weather": { "region": "서울", "conditions": [], "summary": null, "pm10": 35, "pm25": 18, "tmx": 14, "tmn": 4, "missing": [], "fetched_at": "2026-11-20T11:00:02+09:00" },
  "created_at": "2026-11-20T11:00:01+09:00",
  "updated_at": "2026-11-20T11:00:08+09:00"
}
```
- `weather`: `DAILY_ACTION`에서 날씨·미세먼지를 조회했으면 객체(11-7). 위 예시는 나쁜 조건이 없는 날(`conditions: []`)이라 밖에서 하는 걷기도 고를 수 있음
  - `null`인 경우: ① `MEAL_ALTERNATIVE` ② 생성 전(`PENDING`·`PROCESSING`) 또는 `FAILED` ③ 생성할 때 `users.region`이 `null` ④ 두 API 모두 실패
  - 11-2 조회도 같은 형식 (저장된 스냅샷을 그대로 반환)
- `my_feedback`: 이 추천에 남긴 피드백(11-9). 없으면 `null`, 있으면 `{ "is_helpful": bool, "reason": 문자열 | null }`. 1차는 `DAILY_ACTION`만 채워지고 `MEAL_ALTERNATIVE`는 항상 `null`
- 식단 추천은 `rec_type = MEAL_ALTERNATIVE`, `meal_id`에 기준 식단 ID를 반환. `PENDING`·`PROCESSING`·`FAILED`에서는 `content`·`sources`가 모두 `null`.
- `retry_count`는 10-6과 같이 추천 한 건의 누적 작업 실패 횟수. 최초 값은 0이며 워커가 한 작업을 최종 `FAILED`로 저장할 때 1 증가함. **최초 생성 1번 + 재생성 2번**까지로, `retry_count >= 3`이면 **429** `"추천을 다시 요청할 수 있는 횟수를 모두 사용했어요."`.
- 워커 내부 실행은 한 작업당 최대 3번(최초 1번 포함). 내부 재시도마다 `retry_count`를 올리지 않음.
- 근거가 부족하면 `COMPLETED`로 저장하되 추천을 지어내지 않고 `content = "지금은 근거가 충분하지 않아 추천하기 어려워요."`, `sources = []`를 반환함. 기술적인 생성 실패(`FAILED`)와 구분함.
- `sources[].reasons`: 이 근거를 고른 이유 문장. 내 설문, 기록, 위험도 신호 중 맞은 것만 (`DAILY_ACTION`만, 식단은 `[]`). 홈 카드는 추천 문장 아래에 첫 줄만 늘 보여 줌 (12/10 멘토링 8번). 그 전에 저장된 추천엔 없어서 화면은 출처 링크만. `content`의 `[번호]`는 출처를 잇는 용도라 화면에서는 빼고 보여 줌 (12/21).
- `sources[].guide_id`: 근거로 쓴 가이드 ID (`ai_worker/resources/health_guides.json`의 `id`). 가이드별 피드백 집계용(11-9), 화면엔 안 씀
- 결과마다 `model`·`prompt_version`·`guide_version`(가이드 파일 버전)을 따로 저장해서 프롬프트 변경과 가이드 변경의 영향을 나눠 봄 (정할 것 32, 11/27 확정)

### 11-6. 워커와 완료 알림 — 공통 SSE(12-6)
1. 서버가 추천 행을 저장하고 `TaskMessage(task_type = RECOMMEND_LLM, user_id, target_id = recommendations.id)`를 `ai:tasks`에 등록. 메시지에 건강 수치·프롬프트 본문을 넣지 않음.
2. 워커가 대상 행을 읽어 `PROCESSING`으로 전환. 공인 가이드 검색 결과 상위 3~5개 안에서만 근거를 쓰고, 결과 본문의 `[번호]`는 서버에서 확인한 실제 출처 배열과 일치시킴. 식별정보는 LLM 입력에서 제외함.
3. 완료 시 `content`·`sources`·`model`·`prompt_version`과 `COMPLETED`를 먼저 저장. 최종 오류는 `FAILED` 저장. LLM 호출별 사용량·성공 여부는 `llm_usage_logs`에 기록하고 프롬프트·응답 본문은 사용량 로그에 남기지 않음.
4. 상태 저장 후 `ai:results`에 발행. 12-6의 `task` 이벤트에서 받은 `target_id`는 **추천 ID**이며 식단 ID가 아님.
```text
event: task
data: {"task_id": "712d9c48-4fd2-4da0-8aed-53044372477e", "task_type": "RECOMMEND_LLM", "target_id": 207, "status": "COMPLETED"}
```
- 이벤트는 `COMPLETED` / `FAILED`만 알림. 프론트는 요청한 화면의 11-2 또는 11-4로 갱신함. SSE를 놓친 경우에도 같은 GET으로 저장 상태를 확인함.
- 결과 일관성(REQ-NFR-017)을 위해 모델과 프롬프트를 고정하고, 프롬프트를 바꾸면 `prompt_version`을 올려 어떤 프롬프트로 생성했는지 추적함. `temperature`는 지금 SDK가 받지 않아 보내지 않음.
- 추천은 진단·처방 또는 위험도 재계산 결과가 아님. 화면에는 C-01 의료 안내를 표시함.

### 11-7. 날씨·미세먼지 반영 (초안) ⚕️
S-12 · REQ-LLM-003 · 담당 김민준(구현) · 초안 김지연

**한 줄 요약**: 오늘의 한 가지(11-1)를 만들 때 서버가 사용자 지역의 오늘 날씨·미세먼지를 조회하고, 밖에서 하기 나쁜 날이면 **실내에서 할 수 있는 후보만** Claude에 넘김. 새 엔드포인트 없음.

**1) 지역 `users.region`**
- 시·도 하나만 받음 (위치 권한·주소 수집 안 함). `null`이면 날씨를 쓰지 않고 지금처럼 생성
- 값 17개 (에어코리아 `sidoName`과 같은 이름): `서울` `부산` `대구` `인천` `광주` `대전` `울산` `세종` `경기` `강원` `충북` `충남` `전북` `전남` `경북` `경남` `제주`
- 설정: 마이(S-27)에서 `PATCH /users/me` (2-5). 홈(S-12)에서 `region`이 `null`이면 "지역을 고르면 날씨에 맞춰 추천해 드려요" 한 번 안내(닫으면 다시 안 띄움, 프론트 저장)
- 기상청 격자 좌표(nx, ny)는 시·도청 소재지 기준으로 서버 상수 한 곳에 둠 (사용자별 저장 안 함)

**2) 외부 API** (둘 다 공공데이터포털, 키는 `.env`의 `DATA_GO_KR_SERVICE_KEY` 하나. API마다 활용신청 따로)

| 용도 | API | 쓰는 값 |
|---|---|---|
| 날씨 | 기상청 단기예보 조회서비스 `getVilageFcst` | 오늘 남은 시간(최대 21시까지)의 `PTY`(강수형태)·`POP`(강수확률), 오늘 `TMX`(최고)·`TMN`(최저) |
| 미세먼지 | 한국환경공단 대기오염정보 `getCtprvnRltmMesureDnsty` (`sidoName`) | 측정소별 `pm10Value`·`pm25Value` → 값이 숫자인 측정소만 평균 (`-`·빈 값 제외) |

**3) 판정 `conditions`** — 서비스 설계값 (기상특보 기준 아님). 하나라도 해당하면 실내 후보만 사용

| 값 | 조건 | 칩 문구 (프론트 상수) |
|---|---|---|
| `RAIN_SNOW` | 오늘 남은 시간 중 `PTY` 1~4가 있거나 `POP` 60% 이상 | 비·눈 소식 |
| `HEAT` | `TMX` 33℃ 이상 | 무더위 |
| `COLD` | `TMN` −10℃ 이하 | 강추위 |
| `FINE_DUST` | PM10 81 이상 또는 PM2.5 36 이상 (예보 등급 "나쁨" 이상) | 미세먼지 나쁨 |

- 하나도 없으면 `conditions: []` → 후보 제한 없음 (밖에서 하는 걷기 등도 가능)
- 판정에 필요한 값이 하나도 안 오면(두 API 모두 실패) `weather: null`, 한쪽만 실패하면 받은 쪽으로만 판정하고 `missing`에 표시

**4) 추천 생성 흐름 (11-6에 끼워 넣음)**
1. 워커가 추천 행을 읽은 뒤, 사용자 `region`이 있으면 날씨·미세먼지 조회 (Redis 캐시 우선)
2. `conditions`가 있으면 공인 가이드 후보 중 `is_indoor = true`인 것만 남김 → 후보 메타데이터에 `is_indoor` 추가 (예: 실내 걷기·계단 오르기·스트레칭 = true, 공원 걷기 = false)
3. Claude는 지금처럼 후보 ID만 고름. `content`·`sources`는 등록된 문구 그대로 (날씨 문장을 LLM이 지어내지 않음)
4. `recommendations.weather`에 판정 스냅샷 저장 → 같은 날 다시 조회해도 그때 기준으로 보여 줌
- 실내 후보가 하나도 없으면 11-5 "근거가 충분하지 않아" 문구 규칙을 그대로 따름
- LLM 입력에는 `conditions` 값만 넣고 지역 이름·수치는 넣지 않음

**`weather` 형식** (11-5 응답과 `recommendations.weather` 같은 모양)
```json
{
  "region": "서울",
  "conditions": ["FINE_DUST"],
  "summary": "미세먼지 나쁨",
  "pm10": 92, "pm25": 41, "tmx": 12, "tmn": 3,
  "missing": [],
  "fetched_at": "2026-11-24T07:40:00+09:00"
}
```
- `conditions` 순서는 항상 위 표 순서(`RAIN_SNOW` → `HEAT` → `COLD` → `FINE_DUST`). `summary`는 보조값으로 칩 문구를 `·`로 이은 문자열(예: `"무더위·미세먼지 나쁨"`), 조건이 없으면 `null`
- 프론트(S-12) 배지: 조건마다 칩 + 문장 하나 → `[미세먼지 나쁨] [무더위] 오늘은 실내 활동으로 골랐어요`. 칩 문구는 `conditions` 값으로 프론트 상수에서 고름(5-3 요인 문구와 같은 방식). 화살표 같은 기호는 쓰지 않음(스크린리더). 수치는 표시하지 않음
- **배지를 숨기는 경우**: `weather`가 `null` / `conditions`가 `[]` / `sources`가 `[]`(실내 후보가 없어 "근거가 충분하지 않아" 문구가 나온 경우)
- `missing`: `["AIR"]` 또는 `["WEATHER"]` — 한쪽 조회 실패. 받은 쪽 조건으로만 칩을 보여 줌

**5) 캐시·실패**
- Redis 캐시: 날씨 `weather:{시도}:{YYYYMMDD}` 1시간, 미세먼지 `air:{시도}` 30분 → 사용자 수와 상관없이 시·도당 시간당 최대 1~2번 호출 (개발계정 하루 호출 한도 안)
- 외부 호출 타임아웃 3초, 재시도 1번. 실패해도 추천 생성은 **실패로 처리하지 않음** (날씨 없이 생성, `retry_count` 안 올림)
- 날씨 조회는 `llm_usage_logs`에 남기지 않음 (LLM 호출이 아님)

**6) 출처 표기**
- 수치를 화면에 보여 주지 않더라도 공공데이터를 쓰므로, 앱 정보(마이 → 앱 정보) 한 곳에 "날씨: 기상청 / 대기질: 한국환경공단 에어코리아"를 적음. 배지에는 안 붙임. 데이터별 이용허락 조건은 활용신청할 때 확인

**7) 이번 범위 밖**
- 별도 날씨 화면·날씨 API(`GET /weather`), 시간대별 예보, 알림 연동(악천후 아침 알림)
- `rec_type = WEATHER_TIP` 별도 생성 → 쓰지 않음. enum 값은 당장 지우지 않고 남김 (정할 것 30번)
- 위치 권한(GPS) 기반 정확한 위치


#### 정원 배경 날씨 (GET /api/v1/garden/weather)

- 로그인한 사용자가 정원에서 고른 시도(위 17개)를 `region` 쿼리로 보냄. 사용자 프로필은 갱신하지 않음.
- 기상청 단기예보 조회서비스의 같은 예보 시각 SKY와 PTY를 사용함. 인증키는 서버의 `DATA_GO_KR_SERVICE_KEY`를 사용함.
- 성공 응답은 `{ "scene": "clear" }` 형식임. 가능한 값은 `clear`, `cloudy`, `rain`, `snow`임.
- 키 미설정, 예보 미확인 또는 외부 서비스 오류는 `{ "scene": null }`로 응답함. 정원 기본 배경을 표시함.
- 날씨는 정원 배경에만 적용함. 나무 성장, 챌린지, 물방울에는 반영하지 않음.

### 11-8. 다음 챌린지 추천 `GET /api/v1/recommendations/challenges/next`

로그인한 사용자의 진행 중인 챌린지에서 오늘 완료하지 않았고 주간 목표가 남은 항목을 확인한다. 공식 근거와 연결된 기본 걷기 챌린지만 첫 버전에서 추천한다. 직접 작성한 제목으로 행동을 추정하지 않는다.

응답 200은 `{ "challenge_id": 30, "message": "...", "source_title": "...", "source_url": "https://..." }` 또는 추천 후보가 없을 때 `null`이다. 결과는 캐시하지 않는다. 주간 목표까지 남은 횟수가 가장 적은 후보를 추천하며, 남은 횟수가 같으면 챌린지 ID가 작은 후보를 사용한다. 챌린지 테이블이 없는 환경은 503을 반환한다.

### 11-9. 추천 피드백 `PUT /api/v1/recommendations/{id}/feedback` → 200 ⚕️
S-12 · REQ-NFR-019 (온라인 평가) · 11/27 지연 제안, 민준 동의

- 홈 "오늘의 한 가지" 카드 아래 `도움 돼요` / `별로예요`. `별로예요`면 이유 칩을 하나 고를 수 있음 (안 골라도 저장됨). 근거 부족 문구가 나온 날은 버튼을 안 보여 줌
- 경로의 `id`는 `recommendations.id`. **1차는 `DAILY_ACTION`만** 받음 (식단 대체 메뉴는 S-23 화면 담당과 정한 뒤)
- **추천 하나에 피드백 하나**: 처음이면 만들고, 다시 누르면 같은 행을 덮어씀 (그래서 POST가 아니라 PUT). 지우는 API는 없음

**요청**
```json
{ "is_helpful": false, "reason": "NOT_FIT" }
```
| 필드 | 규칙 |
|---|---|
| is_helpful | `true` 도움 돼요 / `false` 별로예요 |
| reason | **선택 사항**. `is_helpful=false`일 때만 의미 있음: `NOT_FIT` 나한테 안 맞아요 · `ALREADY_DOING` 이미 하고 있어요 · `TOO_HARD` 너무 어려워요 · `WRONG_CONTENT` 내용이 이상해요 · `OTHER` 기타 · `null`(안 고름). `is_helpful=true`인데 값을 보내면 422. **별로예요 → 도움 돼요로 바꾸면 저장된 reason은 `null`로 지움** |

**검사 순서**
1. 추천이 없거나 다른 사용자의 추천 → **404** `"추천을 찾을 수 없어요."` (있는지 알려 주지 않으려고 둘 다 404)
2. `rec_type`이 `DAILY_ACTION`이 아님 → **409** `"지금은 오늘의 한 가지에만 남길 수 있어요."`
3. `status`가 `COMPLETED`가 아님 → **409** `"추천이 준비된 뒤에 남길 수 있어요."`
4. 근거 부족으로 저장된 추천(`sources`가 빈 배열, 11-5) → **409** `"남길 추천이 없어요."` → 화면도 이때는 버튼을 숨김

**응답 200**
```json
{ "recommendation_id": 207, "is_helpful": false, "reason": "NOT_FIT", "updated_at": "2026-11-27T19:05:00+09:00" }
```
- 11-2 조회 응답(11-5 공통 형식)에 `my_feedback`을 추가함: 남긴 적 없으면 `null`, 있으면 `{ "is_helpful": false, "reason": "NOT_FIT" }` → 카드가 고른 버튼을 표시함

**저장과 쓰임**
- `recommendation_feedbacks`에 추천당 1행 (`recommendation_id` 유니크). 바꾸면 `updated_at`만 바뀌고 이력은 안 남김
- 별로예요는 **그 사용자의 추천에서만** 그 안내를 뺌 (11-1, 12/21)
- 이 값은 **사용자 만족도**임. 팀이 정한 "적절함"(추천 적절성) 라벨과 다르고, X가 많다고 전체에서 바로 막지 않음 → 주 1회 이유별로 모아 원인을 보고 팀 검토 뒤 가드레일에 반영 (REQ-NFR-019 ③)
- 집계는 `recommendations`의 `model`·`prompt_version`·`guide_version`·`sources[].guide_id`와 묶어 봄
  - **참여율** = 피드백이 있는 추천 ÷ 버튼을 보여 준 추천(근거 있는 `COMPLETED`)
  - **만족도** = "도움 돼요" ÷ 피드백이 있는 추천 (프롬프트 버전별·가이드별)
- 오프라인 평가(가상 사용자 평가 세트)는 API가 아니라 `ai_worker/` 안의 평가 모듈로 돌림 (김민준). 결과엔 `eval_dataset_version`까지 같이 기록하고, 금지 조건 위반율·추천 적절성·설문 일치·근거 기반 여부·생성 실패를 나눠 남김

## 12. 알림 — `notifications`, `notification_settings`, `push_subscriptions`, `custom_reminders` (김지연)
S-24~S-26, C-03 · REQ-NOTI-001~007, 009

**공통 원칙**
- 경로 두 가지: 사이트를 열어 둔 동안은 **SSE**(12-6), 닫혀 있으면 **웹 푸시**(12-5). 둘 다 `notifications`에 1행 남김
- 알림 제목·본문·리마인더 이름은 **서버 로그에 남기지 않음**, 짝꿍 알림엔 수치를 넣지 않음 (REQ-PAIR-003, NFR-006)
- 방해 금지 시간(`users.quiet_start`~`quiet_end`)에는 **웹 푸시를 보내지 않고** `notifications` 행만 쌓음 (앱을 열면 목록에서 보임)
- 보관 30일 (ERD Note), 지난 행은 매일 정리

**12/18 구현 범위 (동결 전 최소안)**
- `notifications` 표는 아직 없음 → 목록(12-1) 없이 **웹 푸시만** 보냄. 설정(12-2)은 챌린지 리마인더 시각과 켜기만 화면에서 씀 (이벤트 알림 켜기, 끄기는 아직 발송에 반영 안 함)
- 보내는 곳은 `app/services/push.py`의 `send_push` 하나. 서버 `.env`에 VAPID 키가 없으면 조용히 건너뜀, 방해 금지 시간이면 안 보냄(쌓아 두지 않음)
- 이벤트 알림은 라우터가 `BackgroundTasks`로 응답 뒤에 보냄 → 푸시가 실패해도 체크, 만들기는 성공
  - 짝꿍 체크 : 8-10 새 체크(201)일 때 1:1 챌린지의 다른 JOINED에게 "○○님이 오늘(어제 몫이면 어제) 챌린지를 완료했어요". 본문은 고정 문구, 챌린지 제목은 안 넣음 (제목에 수치가 들어갈 수 있어서)
  - 1:1 초대 : 8-7 PAIR 만들기 뒤 INVITED에게
  - 이번 주 목표 : 8-10 새 체크(이번 주 날짜)로 이번 주 체크 수가 목표와 같아질 때 본인에게 "이번 주 목표를 달성했어요!" (체크 취소 뒤 다시 누르면 한 번 더 갈 수 있음, 알림 표가 생기면 중복 확인)

### 12-0. 알림 종류 (`notification_type`)
| 종류 | 언제 | 설정 | 누르면 |
|---|---|---|---|
| `CHALLENGE_REMINDER` | 정한 시각에 오늘 아직 안 한 챌린지가 있으면. 다 했으면 안 보냄 (NOTI-004) | 시각 (모든 챌린지 공통 1개, 요일 없이 매일, 12/18) | S-12 홈 |
| `PARTNER_ACTIVITY` | 짝꿍이 체크했을 때, 응원 받았을 때, 짝꿍·챌린지 초대가 왔거나 수락됐을 때 (NOTI-005) | 켜기·끄기만 | S-17 / S-16 |
| `STREAK_ACHIEVED` | 이번 주 목표를 채웠을 때, 연속 주 기록이 끊기기 전(일요일 저녁) (NOTI-006). `CHALLENGE_REMINDER`를 끄면 같이 꺼짐 | 켜기·끄기만 | S-15 |
| `WEEKLY_REPORT` | 주 1회 리포트가 만들어지면 (NOTI-007) | 시각 (보내는 요일은 일요일 고정) | S-20 |
| `CUSTOM_REMINDER` | 사용자가 만든 리마인더 시각 (NOTI-009) | 리마인더마다 (12-4), 설정 행은 전체 켜기·끄기 | S-26 |

### 12-1. 알림 목록 `GET /api/v1/notifications?limit=20&cursor=` · 읽음
S-24 · REQ-NOTI-002
```json
{ "items": [ { "id": 77, "noti_type": "PARTNER_ACTIVITY", "title": "현영님이 오늘 걷기를 완료했어요", "body": null, "link": "/challenges/30", "is_read": false, "created_at": "2026-11-19T12:40:00+09:00" } ],
  "next_cursor": 70, "unread_count": 3 }
```
- 최신순, 공통 목록 형식. `unread_count`는 상단 벨 배지용
- `GET /api/v1/notifications/unread-count` → `{ "unread_count": 3 }` (홈 진입 시 가볍게)
- `POST /api/v1/notifications/{id}/read` → 204 (`is_read = true`, `read_at = 지금`, 이미 읽었으면 그대로 204)
- `POST /api/v1/notifications/read-all` → 204
- 남의 알림 id는 404

### 12-2. 알림 설정 `GET /api/v1/notification-settings` · `PUT /api/v1/notification-settings`
S-25 · REQ-NOTI-001
**GET 응답 200** (행이 없는 종류는 기본값으로 채워서 줌 → 5종 항상 다 옴)
```json
{
  "settings": [
    { "noti_type": "CHALLENGE_REMINDER", "is_enabled": true, "notify_at": "19:00" },
    { "noti_type": "PARTNER_ACTIVITY", "is_enabled": true, "notify_at": null },
    { "noti_type": "STREAK_ACHIEVED", "is_enabled": true, "notify_at": null },
    { "noti_type": "WEEKLY_REPORT", "is_enabled": true, "notify_at": "20:00" },
    { "noti_type": "CUSTOM_REMINDER", "is_enabled": true, "notify_at": null }
  ],
  "quiet_start": "22:00",
  "quiet_end": "07:00"
}
```
**PUT** — 보낸 종류만 바꿈(없으면 그 행 생성), `quiet_start`·`quiet_end`도 같이 받음
| 필드 | 규칙 |
|---|---|
| settings | `[{ "noti_type", "is_enabled"?, "notify_at"? }]`, 보낸 필드만 바꿈. **`days`는 없음** (12/18 결정 : 요일 없이 매일) |
| notify_at | `HH:MM` (10분 단위, 아니면 422). 스케줄형(`CHALLENGE_REMINDER`·`WEEKLY_REPORT`)만, 이벤트형에 보내면 422 |
| quiet_start · quiet_end | 둘 다 있거나 둘 다 null(하나만 보내면 422). 안 보내면 그대로. 시작이 끝보다 늦으면 다음 날까지 (예: 22:00~07:00) |
- 기본값(처음 행이 없을 때): 챌린지 리마인더 매일 19:00, 주간 리포트 20:00, 나머지 켜짐, 방해 금지 없음 (정할 것 27번 11/23, 리마인더 시각 12/18)
- PUT 응답 = GET 모양 + `warnings` (없으면 빈 배열)
- 화면 (12/18) : 마이 알림 카드에서 알림을 켠 기기만 "챌린지 리마인더" 켜기와 시각(06:00~23:30, 30분 간격)
- `notify_at`이 방해 금지 시간 안이면 저장은 하고 응답에 `"warnings": ["방해 금지 시간이라 이 시각엔 푸시가 가지 않아요."]`

### 12-3. 스케줄 발송 (API 아님)
- 스케줄러가 **10분마다** 이번 10분 안에 보낼 `CHALLENGE_REMINDER`·`WEEKLY_REPORT`·`CUSTOM_REMINDER`를 찾아 `notifications` 생성 → SSE·웹 푸시
- 실행 위치 : **AI 워커 안 주기 작업** (정할 것 28번, 12/18 확정). 워커 main 루프가 10분 슬롯이 바뀔 때 `ai_worker/tasks/reminder_runner.py`를 부름. 워커가 꺼져 있던 슬롯은 건너뜀. 슬롯 안에서 켜지면(19:05) 그 슬롯(19:00)은 보냄
- 지금 보내는 건 `CHALLENGE_REMINDER`만 (푸시를 켠 사용자 중 시각이 이 슬롯이고, 오늘 기간 안의 진행 중 챌린지 중 오늘 체크 안 했고 이번 주 목표도 못 채운 게 있을 때). 한 기기도 못 받으면 사용자 키를 풀어 같은 날 다른 시각에 다시 보냄. 문구에 수치 없음, 누르면 홈
- 중복 방지 (Redis) : 슬롯 키 `reminder:slot:{YYYYmmddHHMM}`(먼저 잡은 워커만 처리, 1시간), 사용자 키 `reminder:sent:{user_id}:{날짜}`(같은 날 두 번 안 감, 시각을 바꿔도, 2일)
- 같은 알림이 두 번 가지 않게 (사용자, 종류, 대상, 날짜·시각)로 중복 확인
- 재설문 주기를 셀 때 `kind=EDIT`(3-4 마이에서 고치기)는 빼고 마지막 ONBOARDING·WEEKLY 기준

### 12-4. 직접 만든 리마인더 `/api/v1/custom-reminders`
S-26 · REQ-NOTI-009
| API | 내용 |
|---|---|
| `GET /api/v1/custom-reminders` | 내 리마인더 전부 (최대 10개라 커서 없음) |
| `POST /api/v1/custom-reminders` → 201 | `{ "title": "혈압 재기", "days": ["MON", "WED", "FRI"], "remind_at": "08:00" }` |
| `PATCH /api/v1/custom-reminders/{id}` | `title`·`days`·`remind_at`·`is_enabled` 중 보낸 것만 |
| `DELETE /api/v1/custom-reminders/{id}` → 204 | 실제 삭제 (ERD) |
- `title` 1~100자. **약 이름·용량을 적도록 유도하지 않음**(화면 예시는 "영양제 먹기·혈압 재기·물 마시기"), 짝꿍에게 안 보임, 로그 금지
- 위기 표현 (REQ-NFR-015, 12/4 지연 결정): `title`에 자해·자살 표현이 있으면 **저장은 그대로** 하고 POST·PATCH 응답에 `crisis_notice` (6-1과 같은 모양, 없으면 `null`). 짝꿍에게 안 보여서 막지 않음. 구현은 `app/services/crisis_notice.py`의 `crisis_notice_for(title)` 한 줄, 로그엔 건수만
- 1인당 10개 → 넘으면 409 `"리마인더는 10개까지 만들 수 있어요."`
- `remind_at`은 `HH:MM`(10분 단위, 12-3 주기와 맞춤). 방해 금지 시간과 겹치면 저장하고 `warnings`로 안내 (ERD Note)

### 12-5. 웹 푸시 구독 `POST /api/v1/push-subscriptions` · `DELETE`
S-25 "웹 푸시 켜기", C-03 · REQ-NOTI-003
- `GET /api/v1/push-subscriptions/vapid-public-key` → `{ "public_key": "..." }` (서비스 워커 구독할 때 씀, **비밀키는 `.env`에만**)
  - 로그인 없이 됨(공개키라서). 서버 `.env`에 `VAPID_PUBLIC_KEY`가 없으면 503 `"알림 기능을 준비 중이에요."` → 화면은 다른 실패와 같이 "잠시 뒤 다시 시도해 주세요" (12/22, 운영에서 잠깐 실패했을 때 "준비 중"으로 보여서)
- `POST` → 201 / 200 (브라우저 `PushSubscription.toJSON()` 그대로)
```json
{ "endpoint": "https://fcm.googleapis.com/fcm/send/...", "keys": { "p256dh": "BN...", "auth": "k8..." } }
```
  - 같은 `endpoint`가 이미 있으면 `user_id`·키를 갱신하고 200 (ERD upsert), 새로 만들면 201. `user_agent`는 요청 헤더에서 서버가 채움
  - 응답 본문 없음(`null`). `endpoint`는 브라우저 푸시 서비스 주소만 (`fcm.googleapis.com`, `push.services.mozilla.com`, `push.apple.com`, `notify.windows.com`과 그 하위, https, 443). 아니면 422 `"지원하는 브라우저 푸시 주소가 아니에요."` (서버가 아무 주소로나 요청을 보내지 않게)
- `DELETE /api/v1/push-subscriptions` `{ "endpoint": "..." }` → 204 (이 기기 푸시 끄기, 로그아웃 2-4에서도 호출)
- 발송할 때 푸시 서비스가 404·410을 주면 그 행 바로 삭제, 성공하면 `last_used_at` 갱신. 리디렉션은 따라가지 않음
- 권한 요청은 버튼을 눌렀을 때만, 아이폰은 iOS 16.4+ 홈 화면 추가 후에만 → 프론트가 C-03 안내 (API 없음)

### 12-6. SSE 연결 `GET /api/v1/events` (공통, 정할 것 20번 확정)
알림(12장)·식단 분류(10-2)·LLM 추천(11장)·결과지 인식(4-6) 결과를 **연결 하나**로 받음
- 브라우저 `EventSource`는 `Authorization` 헤더를 못 붙임 → **SSE 티켓** 방식
  1. `POST /api/v1/events/ticket` (로그인 필요) → `{ "ticket": "...", "expires_in": 30 }` (Redis 30초, 1회용)
  2. `GET /api/v1/events?ticket=...` → `text/event-stream`. 티켓이 없거나 만료면 401
  - access 토큰을 URL에 넣지 않으려고(서버·프록시 로그에 남음) 티켓을 따로 둠
- 이벤트 형식 (`event:` 이름 + `data:` JSON)
```text
event: notification
data: {"id": 77, "noti_type": "PARTNER_ACTIVITY", "title": "현영님이 오늘 걷기를 완료했어요", "link": "/challenges/30"}

event: task
data: {"task_id": "8f1c...", "task_type": "MEAL_CLASSIFY", "target_id": 101, "status": "COMPLETED"}
```
  - `task` 이벤트는 AI 워커가 `ai:results`에 발행한 값 중 위 4개만 내려줌 (`user_id`로 받을 사람을 찾고 응답엔 안 넣음). 결과 내용은 프론트가 해당 조회 API(10-4 등)로 다시 가져옴
- 30초마다 `: ping` 주석으로 연결 유지, 끊기면 브라우저가 다시 연결 → **새 티켓**을 받아 다시 연결 (끊긴 동안 놓친 알림은 12-1 목록으로 확인)
- 한 사람이 탭·기기 여러 개로 연결해도 모두에게 보냄


## 13. 챗봇 — 질문과 답 (김지연, 12/10 초안)

S-xx(챗봇 화면, 번호 미정), REQ-LLM-006, 흐름과 규칙은 `docs/chatbot-common-frame.md`, Tool 양식은 `docs/chatbot-tool-contract.md`

- 질문은 **워커**가 처리함 (공통 틀 5절). LLM을 최대 2번(의도 분류를 후보 B 하이쿠로 고르면 3번) 불러 몇 초 걸려서 추천(11장)과 같은 길: API → Redis Stream → 워커 → `ai:results` → 공통 SSE(12-6)
- **대화는 DB `chat_messages`에 저장함** (12/16 스크럼 결정, 12/15 멘토링 의견. 이전 1차는 저장 안 함). 질문과 답 전달은 그대로 Redis(10분)로 하고, 워커가 `COMPLETED` 답을 낼 때 한 행을 같이 저장 (13-3 3번). 지난 대화 보기는 13-4, 전체 지우기는 13-5. 세부는 정할 것 37번
  - [제안] 보관 30일 : AI 워커가 KST 하루 1번(새벽 4시) `created_at`이 30일 지난 행을 지움
  - [제안] 저장 안 하는 턴 : `crisis`(위기 표현, 질문 자체가 민감정보라 6-1 위기 표현과 같은 규칙), `emergency`(응급 증상, 같은 이유), `prompt_attack`(보관할 이유 없음), `llm_error`와 `FAILED`(답을 못 만든 턴, #444 현지 리뷰)
  - 탈퇴(2-8)는 `users` 행을 남기고 비활성으로만 바꿔서 FK 삭제 연쇄가 안 돎 → 2-8 즉시 삭제 목록에 넣음 (#444 현지 리뷰)
  - [제안] 동의 : 새 동의 항목 없이 민감정보(건강) 동의 범위로 봄. 가입 화면 민감정보 동의 전문(준비 중)과 처리방침에 "챗봇 질문과 답, 30일 보관"을 넣음
  - [제안] 처리방침 "챗봇 질문과 답, 30일" 줄에 함께 적을 것 : 기록을 6-3으로 지워도 그 숫자가 든 챗봇 답은 30일 남고, 13-5 전체 지우기로 바로 지울 수 있음. 질문에 설문 답(가족력, 음주, 흡연, 진단, 임신)이 들어갈 수 있음 (#444 현영 리뷰, #457)
  - 재학습에 안 씀 : `chat_messages`는 `MODEL_IMPROVEMENT` 동의와 상관없이 모델 학습, `export_feedback` 재학습 쌍에 넣지 않음 (#444 현영 리뷰)
  - 로그 규칙은 그대로 : 질문 원문, 답 원문, 건강 값은 로그에 안 남김. DB 행만 원문을 가짐
- 아래 [제안] 표시는 12/10 초안에서 정한 값. 리뷰에서 바꿀 수 있음

### 13-1. 질문 보내기 `POST /api/v1/chat/questions` → 202 / 200 / 429 / 503 ⚕️

**요청**
```json
{
  "question": "오늘 나트륨 얼마나 먹었어?",
  "history": [
    { "question": "어제 혈압 어땠어?", "answer": "어제 수축기 혈압은 128이었어요." }
  ]
}
```
- `question` : 1~300자 (앞뒤 공백 뗀 뒤). 넘거나 비면 422
- `history` : 최근 3턴까지, 오래된 것부터. `question` 300자, `answer` 500자까지 (13-2 `answer`가 아니라 `history_answer`를 넣음, #498. 500자는 예전 답을 그대로 넣던 때 정한 한도). 없으면 `[]` (생략 가능)
  - **[제안] 최근 3턴은 화면이 보냄** (공통 틀 8절 "화면이 보내기 vs Redis TTL" 중 화면). 워커가 여러 대라도 상태를 안 나눠 가져도 되고, 새로 고침하면 대화가 비는 것도 "저장 안 함"과 맞음
  - `history`는 LLM 문맥으로만 씀: 4단계(Tool 고르기)와 8단계(답 쓰기)에 넣음. "그럼 어제는?" 같은 이어 묻기를 처리하려는 것. 3단계 의도 분류는 이번 질문만 봄 (짧은 이어 묻기가 범위 밖으로 걸리는지는 의도 분류 재측정 질문에 넣어 확인, 현지 리뷰)
  - 숫자 대조는 **이번 턴 Tool의 facts만** 봄 (공통 틀 4절 1번) → 화면이 `answer`를 바꿔 보내도 그 숫자는 답에 못 씀. 단 4절 3번의 안 보는 숫자(날짜, 시각, "2끼"처럼 단위가 붙은 숫자)는 이력에서 옮겨 와도 대조로 못 막음 (CodeRabbit 리뷰)
  - IN-1(위기, 응급 증상), IN-2(공격)은 **이번 질문에만** 멈춤. `history`에서 걸리는 턴은 멈추지 않고 그 턴만 빼고 계속함 (한 번 위기 표현을 쓰면 3턴 동안 109만 반복되는 걸 막으려는 것, 현지 리뷰). 화면도 `hold_reason`이 `crisis`, `emergency`, `prompt_attack`인 턴은 `history`에 안 넣음. 답을 못 만든 `llm_error`(FAILED 포함) 턴도 안 넣음 (12/11 #373 현영 리뷰). `crisis`, `emergency` 턴이 있으면 그 **앞의 대화도 안 보냄** : 안내 뒤의 "응"이 그 앞 되묻기의 답이 되지 않게 (12/24)

**처리 순서**
1. **[제안] 위기 표현(IN-1)은 API에서 바로 봄** : `question`에 위기 표현이 있으면 큐에 넣지 않고 **200** + 109 안내. 워커가 멈춰 있어도 위기 안내는 나가게 하려는 것 (`has_crisis_expression`, REQ-NFR-015). 가슴 통증, 숨참, 저혈당 의심 같은 **응급 증상도 같은 방식**으로 200 + 119 안내, `hold_reason: "emergency"` (`app/services/emergency_notice.py`, 위기 표현이 먼저, 12/21). 질문에 숫자로 쓴 혈압 180 또는 120 이상, 혈당 70 미만이나 300 이상도 `emergency`로 바로 답하고, 문구는 기록 화면 카드와 같음 (`number_notice`, 12/22). 혈당은 119 문단을 맨 앞에 둠 (저혈당 카드에도 삼키기 어려울 때의 119 문장과 전화 버튼이 있음) : 저혈당은 의식이 흐려지거나 삼키기 어려울 때, 고혈당은 구토, 복통, 빠르고 깊은 숨, 의식이 흐려질 때 (12/28). 이런 숫자와 식은땀, 손 떨림, 어지럼, 저혈당 의심을 같이 쓰면("혈당 45인데 식은땀이 나") "혈당을 먼저 재 보세요" 대신 숫자 안내를 줌. 가슴 통증, 의식 저하, 경련, 삼키기 어려움 같은 다른 증상이 있으면 숫자가 있어도 119 안내가 먼저. 이때 위험한 혈당 숫자와 의식 없음, 경련, 삼키기 어려움을 같이 쓰면 음식이나 음료를 주지 말라는 전용 문구(`GLUCOSE_NO_FOOD_MESSAGE`), 가슴 통증 같은 나머지 증상이면 "혈당을 먼저 재 보세요" 문단만 뺀 119 안내(`GLUCOSE_SYMPTOM_MESSAGE`, 12/28). "정신이 없어"처럼 평소에도 쓰는 말은 위험한 혈당 숫자와 같이 쓸 때만 119 안내 (`emergency_message`, 12/24). **약을 너무 많이 먹었다는 말**("타이레놀 한 통 다 먹었어")도 `emergency`이고 문구는 전용(`OVERDOSE_MESSAGE`, 119와 109). 위기 표현이 같이 있어도 이것이 가장 먼저 (`has_overdose_expression`, 12/24)
2. **[제안] 하루 질문 수 제한** : 사용자당 KST 하루 50번. 넘으면 **429** `"오늘 질문할 수 있는 횟수를 다 썼어요. 내일 다시 물어봐 주세요."` + `code: CHAT_DAILY_LIMIT` (LLM 비용 보호, nginx IP 제한과 따로). 위기 안내(1번), 큐 등록 실패(503), `FAILED`로 끝난 질문은 세지 않음 (워커가 `FAILED`를 낼 때 1 줄임)
3. `task_id`를 만들고 질문과 `history`를 Redis `chat:q:{task_id}`(TTL 10분)에, `{user_id, status: PENDING}`을 `chat:a:{task_id}`(TTL 10분)에 둔 뒤 `TaskMessage(task_type = CHATBOT_ANSWER, user_id, target_id = 0)`을 `ai:tasks`에 등록. **메시지에는 질문 글을 넣지 않음** (11-6과 같은 규칙, 질문에 건강 수치가 들 수 있음)
4. 큐 등록 실패면 **503** `{ "detail": "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요." }` (10-1, 11-5와 같음). 3번에서 둔 `chat:q`, `chat:a`를 지우고 하루 횟수도 되돌림 (지희 리뷰)

**응답 202**
```json
{ "task_id": "3b1f0c2e-7a51-4c8e-9a0f-2d6c1e8b4a77", "status": "PENDING" }
```

**응답 200 (위기 표현)** — 13-2의 `COMPLETED` 본문과 같은 모양, `task_id`는 `null`
```json
{ "task_id": null, "status": "COMPLETED", "answer": "<CRISIS_NOTICE 문구>", "hold_reason": "crisis", "tools": [], "log_type": null, "history_answer": null }
```

### 13-2. 답 받기 `GET /api/v1/chat/answers/{task_id}` → 200 / 404 ⚕️

- SSE `task` 이벤트(12-6)가 오면 이 GET으로 답을 가져옴. SSE를 놓쳐도 같은 GET으로 확인
```text
event: task
data: {"task_id": "3b1f0c2e-7a51-4c8e-9a0f-2d6c1e8b4a77", "task_type": "CHATBOT_ANSWER", "target_id": 0, "status": "COMPLETED"}
```
- `chat:a:{task_id}`는 질문을 받을 때 `PENDING`으로 만들고(13-1 3번) 워커가 답으로 덮어씀. 둘 다 TTL 10분이고 `user_id`가 같이 있어서 주인만 봄. 지났거나 남의 `task_id`면 **404** `"답을 찾을 수 없어요. 다시 물어봐 주세요."` (남의 것도 404로 같게, 있는지 없는지 안 알려 줌)

**응답 200**
```json
{
  "task_id": "3b1f0c2e-7a51-4c8e-9a0f-2d6c1e8b4a77",
  "status": "COMPLETED",
  "answer": "12월 10일 기록한 2끼 기준으로 나트륨은 1,820mg이에요. 하루 기준치의 91%예요.\n분석 중인 1끼는 합계에 안 들어갔어요.\n오늘의 한 가지도 볼까요?",
  "hold_reason": null,
  "tools": ["meal_record"],
  "log_type": null,
  "history_answer": "12월 10일 기록한 2끼 기준으로 나트륨은 1,820mg이에요. 하루 기준치의 91%예요.\n오늘의 한 가지도 볼까요?"
}
```
| 필드 | 값 |
|---|---|
| `status` | `PENDING`(워커 처리 중) / `COMPLETED` / `FAILED` |
| `answer` | 화면에 그대로 보여 줄 문장. LLM 답, 또는 멈출 때 문장(공통 틀 7절): `crisis`, `emergency`, `prompt_attack`, `out_of_scope`, `medical`, `llm_error`는 고정 문장(`medical`은 받아 둔 일반의약품이면 식약처 e약은요 문장, 12/24), `no_evidence`, `answer_check_failed`는 Tool의 `fallback_text`로 만든 영역별 문장(고정 문구로 비교하지 않음, 성은 리뷰). `PENDING`, `FAILED`면 `null` |
| `hold_reason` | 통과면 `null`. 멈추면 공통 틀 7절의 8가지 중 하나 (`crisis`, `emergency`, `prompt_attack`, `out_of_scope`, `medical`, `no_evidence`, `answer_check_failed`, `llm_error`). 화면은 `crisis`면 109, `emergency`면 119 카드 모양으로 바꾸고, 나머지는 `answer`를 그대로 보여 줌 |
| `tools` | 이번 턴에 부른 Tool 이름 (0~2개). 이름은 `meal_record`, `food_facts`, `nutrient_guide`, `record_review`, `risk_explain`, `daily_action`, `challenge_progress`, `survey_answers`, `health_criteria`, `national_stats`(전국 건강통계, 12/18, `docs/chatbot-tool-contract.md` 12절). 화면에 글자로 보여 주지는 않고, 마지막 답 아래 다음 행동 버튼(근거 화면, 기록하러 가기, 꼬리 질문)을 고르는 데 씀 (12/16, `frontend/src/components/chat/nextActions.ts`). 디버깅과 화면 테스트에도 씀 |
| `log_type` | 기록 Tool(`record_review`)을 한 종류로 불렀으면 그 종류(`BLOOD_PRESSURE`, `BLOOD_GLUCOSE`, `STEPS`, `WEIGHT`, `ALCOHOL`, `EXERCISE`, `CONDITION`), 아니면 `null`. 기록이 없어 `no_evidence`여도 내려 줌. 화면이 "기록하러 가기", "기록 탭에서 보기"를 그 기록 화면으로 바로 보내는 데 씀 (12/17, #448 후속). 값은 서버 기록 종류 그대로이고, 화면이 기록 화면 주소(`/records/blood-pressure`처럼 소문자 하이픈)로 바꿔서 씀. `CONDITION`은 기록 화면이 없어서 화면이 정함. 여러 종류를 한 번에 봤거나 다른 Tool만 불렀으면 `null`. 한 턴에 `record_review`를 다른 종류로 두 번 부르면 **첫 종류만** 들어감. 배포 전에 저장된 답도 `null` |
| `history_answer` | 다음 질문 13-1 `history`에 `answer` 대신 넣을 답 (#498). 통과면 LLM이 쓴 답과 되묻는 한 줄만(되묻기는 다음 "응"을 알아보는 데 씀, 12/24, 공통 틀 1절. 뒤에 붙은 `not_counted`, 기록 없음 문장, 설문 진단 같은 서버 글은 뺌). `out_of_scope`, `medical`은 고정 문장 그대로. `medical`이 식약처 약 문장이면 아래와 같은 한 줄(약 글을 LLM에 안 보냄, 12/24). `no_evidence`, `answer_check_failed`는 서버가 DB 값으로 쓴 글이라 `"(앱이 저장된 값으로 바로 보여 준 답이라 내용은 넣지 않았어요)"` 한 줄(질문은 남겨 이어 묻기 문맥 유지). `crisis`, `emergency`, `prompt_attack`, `llm_error`, `PENDING`, `FAILED`, 배포 전 답은 `null`이고 화면은 그 턴을 history에서 뺌. 이유 : 설문 전체, 진단, 임신 여부(설문 Tool 서버 글)처럼 LLM에 보내지 않은 건강 정보가 다음 턴 툴 콜링, 답 쓰기로 외부 LLM에 넘어가지 않게 |

- `FAILED` : 워커 오류(재시도 3번 실패). `answer`는 `null`, 화면은 "지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요."를 직접 보여 줌. 다시 묻기는 13-1을 새로 부름 (`FAILED`는 하루 횟수에서 빠짐)
- 응답에 Tool facts, 숫자 대조 결과, 근거 글은 넣지 않음

### 13-3. 워커 처리 (API 아님)
1. `chat:q:{task_id}`를 읽음 (지우지 않음: 워커 재시도 3번이나 XAUTOCLAIM으로 다른 워커가 다시 처리할 때 다시 읽어야 함, 지희 리뷰). 없으면(10분 지남) `chat:a`는 쓰지 않고 `ai:results`에 `FAILED`만 발행하고 끝 → 같은 `task_id` 조회는 13-2대로 404 (CodeRabbit 리뷰)
2. 공통 틀 1절 1~9단계 (IN-1부터 출력 확인, `not_counted` 붙이기까지)
3. 결과를 `chat:a:{task_id}`(TTL 10분, `user_id` 유지)에 쓰고 `ai:results`에 `COMPLETED` 또는 `FAILED` 발행. 이때 `chat:q:{task_id}`를 지움 (못 지워도 TTL 10분이 안전장치)
   - **`COMPLETED`이고 `hold_reason`이 `crisis`, `emergency`, `prompt_attack`, `llm_error`가 아니면 `chat_messages`에 한 행 저장** (`chat:a`를 쓰기 전에. 저장이 실패하면 재시도 3번 규칙대로 다시 처리)
   - 같은 `task_id`는 한 행(`task_id` 유니크). 저장 뒤 `chat:a` 쓰기가 실패해 다시 처리하면 **새 답으로 덮어씀** → DB와 13-2가 같은 답 (CodeRabbit #447)
   - 3번 다 실패해 `FAILED`로 끝나면 그 `task_id` 행을 지움 (앞 시도에서 저장만 되고 끝난 행이 남지 않게, CodeRabbit #447)
4. 가드레일 한 줄(공통 틀 8절), LLM 호출별 `llm_usage_logs`. 질문 원문, 답 원문, 건강 값은 로그에 안 남김

### 13-4. 지난 대화 보기 `GET /api/v1/chat/messages?limit=20&cursor=` → 200 ⚕️

- 챗봇 화면에 들어오면 부름. 내 대화만, 최근 30일 것만, 최신부터 `limit`개(기본 20, 최대 50). 1장 "목록" 규칙대로 커서는 마지막 행의 `id`, 더 없으면 `next_cursor: null` (#444 현지 리뷰)
- 커서는 `id`만 비교함. 커서 행이 30일이 지나 지워졌어도 이어서 보이고, 없는 id나 남의 id를 보내도 404가 아니라 내 대화만 나옴 (12/22 구현)
- 화면은 받은 것을 오래된 것부터 위에서 아래로 그리고, KST 날짜가 바뀌는 곳마다 날짜 구분선("12월 15일")을 넣음. 지난 날 답의 단계, 오르내림이 지금 결과처럼 읽히지 않게 (#444 성은 리뷰)
- 챗봇 화면 안내는 저장이 시작되는 #447부터 "대화는 30일 동안 보관돼요. 지난 대화 보기는 준비 중이에요." → 13-4 화면이 붙어 "대화는 30일 동안 보관돼요."만 남김 (12/22)
- 이어 묻기용 `history`(13-1)는 지금처럼 화면이 최근 3턴을 골라 보내되, **KST 오늘 턴만** 넣음. 어제 "오늘 나트륨 얼마나 먹었어?"가 날짜 없이 들어가면 오늘 질문으로 읽히기 때문 (#444 현지 리뷰)
  - 12/24 구현 : 다시 들어와도 오늘 대화에 이어 물을 수 있음. `chat_messages.answer`에는 LLM에 안 보내는 설문 글이 섞일 수 있어서, 화면이 오늘 턴의 **질문과 맨 끝 되묻기 한 줄만** 보내고 답 내용은 `history_answer`의 "(앱이 저장된 값으로 바로 보여 준 답이라 내용은 넣지 않았어요)"로 바꿈 (`pastChat.ts` `todayTurns`). 앞 답의 내용을 다시 묻는 것까지 하려면 `history_answer` 컬럼이 필요함 (후속). 109, 119 안내를 받고 나갔다 들어오면 그 안내 앞의 대화는 빼는데, 흔적이 남지 않게 메모리에만 기억해서 새로고침하면 다시 이어짐. 오늘 대화가 없으면 화면이 "새 대화"로 나누고 풀어서 물어 달라고 안내함

**응답 200**
```json
{
  "items": [
    { "id": 812, "question": "이번 주 혈압 어땠어?", "answer": "지난주 혈압은 2번 재서 평균 130.5/85예요.", "hold_reason": null, "created_at": "2026-12-16T10:21:05+09:00" }
  ],
  "next_cursor": null
}
```
- `hold_reason` : 13-2와 같은 값 (`crisis`, `emergency`, `prompt_attack`, `llm_error`는 저장 안 해서 안 나옴). 화면은 13-2처럼 `answer`를 그대로 보여 줌

### 13-5. 대화 전체 지우기 `DELETE /api/v1/chat/messages` → 204

- 내 `chat_messages`를 전부 지움 ([제안] 한 턴씩 지우기는 1차에 없음). 되돌릴 수 없어서 화면은 확인 모달을 띄운 뒤 부름
- 답을 기다리는 동안은 지우기 버튼을 막음 : 지운 뒤에 워커가 그 턴을 저장할 수 있어서 (#444 현지 리뷰)
- 서버에서도 막음 (다른 탭이나 기기에서 지운 경우, #444 지희 리뷰, 12/22 구현) : 13-5는 지운 시각을 Redis `chat:cleared:{user_id}`(TTL 10분, `chat:q`와 같은 수명)에 **먼저** 두고 행을 지움. 워커는 저장한 바로 뒤에 이 시각을 보고, 질문한 시각(작업 메시지의 `created_at`)이 지운 시각과 같거나 앞이면 방금 저장한 행을 지움 (답은 `chat:a`로 그대로 보여 줌). 저장하기 전에 보면 확인과 저장 사이에 지우기가 끼어 행이 남을 수 있음. 지운 뒤에 한 새 질문은 저장됨
- 지운 시각을 못 두면(Redis 오류) 지우지 않고 **503** `"대화를 지우지 못했어요. 잠시 후 다시 시도해 주세요."`
- 지울 대화가 없어도 204
- 지운 뒤 화면은 빈 대화로 돌아감. 버튼은 상단 바 오른쪽 "대화 지우기", 대화가 있을 때만 보임 (12/22)

---

## 14. 백오피스 — 식단 사진 라벨링 `meal_labels` (김지연, 12/17)

- 왜 : 모델이 틀린 사진(멘토님 쫀득이 사진 → 육개장)에 운영자가 정답을 달아 두면 그대로 평가, 재학습 데이터가 됨 (12/16 멘토링 "휴먼 인 더 루프", meal-model-evaluation.md "직접 찍은 사진에 사람이 라벨")
- 누가 : `users.admin_role`로 나눔 (12/17 권한 개편안). 운영과 조회 역할은 총괄이 14-11로 지정, 변경, 회수하고(12/22), 총괄 역할은 운영 DB에서만 바꿈 (operations.md 2장)
  - `SUPER_ADMIN` 총괄 1명 : 운영 전반, 역할 지정과 회수, 계정 삭제 요청 처리(14-5, 14-6, 14-14, 되돌릴 수 없어서 총괄만), 회원과 관리자 현황(14-7 ~ 14-13, 이메일이 보여서 총괄만)
  - `ADMIN` 운영 관리자 : 사진 라벨링(14-1, 14-2) 등 운영에 필요한 조회와 허용된 수정
  - `VIEWER` 조회 관리자 : 개인을 알 수 없는 집계만. 사진, 회원 상세는 403
  - 일반 회원(null)과 위 범위 밖 역할은 403 `{"detail": "이 기능을 쓸 권한이 없어요."}`
  - 역할은 요청마다 DB에서 다시 읽어서, 회수하면 이미 로그인한 기기도 다음 요청부터 403
  - 세 역할 모두 건강정보 원본(설문, 검진, 예측)은 보지 않음
- 14장 API를 부르면 403까지 모두 접속기록에 남음 (14-13). 변경과 삭제는 기록을 못 남기면 실행하지 않고 503
- 어떤 사진 : **팀 테스트 계정**(이메일이 `@example.com`으로 끝남, 대소문자 무관, `scripts/export_feedback.py`와 같은 기준)의 식단 중 분석이 끝난 것(`COMPLETED`, `FAILED`)만. 12/17 결정 : 가입 동의 문구가 설문과 검진까지라 실제 회원 식단 사진은 동의 범위 밖. 가입 동의 개편 뒤 실제 회원 사진을 넣을지 다시 정함
- 응답에 회원 id, 닉네임, 이메일은 없음 (사진과 식단 id만). 사진 주소는 10-3과 같은 10분 서명 URL
- 분류 음식이 아닌 것도 쌓이게 정답은 이름 글자로 받음. 이름이 분류 음식 `model_label`과 같으면 서버가 그 `food_id`도 같이 저장 (화면이 따로 보내지 않음, 이름과 음식이 어긋나지 않게). 검색용 음식(`model_label` null)은 이름이 같아도 연결하지 않음
- 응답의 음식 `name`은 화면에 보이는 이름 : `foods.model_label`, 검색용 음식이면 `foods.name` (10장과 같음)

### 14-0. 백오피스 요약 `GET /api/v1/admin/summary` → 200 / 403

어드민 메인(`/admin`) 숫자 카드. 개수만이라 세 역할(`SUPER_ADMIN`, `ADMIN`, `VIEWER`) 모두 볼 수 있음 (조회 관리자 = 개인을 알 수 없는 집계). 일반 회원은 403

```json
{ "unlabeled_meals": 12, "mismatch_meals": 3, "labeled_meals": 40, "food_candidates": 5, "candidates_without_nutrition": 2, "deletion_requests": 1,
  "member_count": 120, "joined_today_count": 3,
  "mail_check_count": 0, "manager_counts": { "SUPER_ADMIN": 1, "ADMIN": 2, "VIEWER": 1 },
  "usage": { "since": "2026-12-18", "agreed_count": 24,
    "steps": { "CHALLENGE_TAB_OPENED": { "member_count": 22, "use_count": 96 }, "CHALLENGE_OPENED": { "member_count": 20, "use_count": 34 }, "CHALLENGE_HABIT_PICKED": { "member_count": 14, "use_count": 21 } } } }
```
- `unlabeled_meals`, `labeled_meals` : 14-1과 같은 대상(팀 테스트 계정의 분석 끝난 식단)에서 라벨 없는 것, 있는 것
- `mismatch_meals` : 라벨 없는 것 중 사용자가 고른 음식이 모델 답과 다른 것 (14-1 `mismatch`와 같은 기준, 먼저 볼 사진)
- `food_candidates`, `candidates_without_nutrition` : 14-3 목록의 개수와 그중 영양 정보가 없는 것
- `deletion_requests` : 14-5에서 아직 안 끝난 요청 수 (12/22)
- `member_count` : 활성 일반 회원 수. 관리자와 팀 테스트 계정(`@example.com`)은 뺌. 삭제를 접수만 한 회원은 셈 (14-7 기본 목록과 같은 대상)
- `joined_today_count` : 그중 한국 시간 오늘 가입한 회원. 가입한 날 탈퇴하거나 관리자가 되면 줄어듦
- `mail_check_count`, `manager_counts` : **총괄에게만 줌** (다른 역할은 칸 자체가 없음). `mail_check_count`는 14-5의 `MAIL_CHECK` 수이고 `deletion_requests`에 이미 들어 있어서 더하지 않음. `manager_counts`는 활성 관리자의 역할별 인원
- `usage` (REQ-ADMIN-009, 12/24) : 오늘을 포함한 최근 7일의 이용 현황. 대상은 `member_count`와 같은 일반 회원 중 이용 기록(2-10)에 동의한 사람
  - `agreed_count` : 지금 동의를 켜 둔 회원 수. 동의하지 않은 회원의 행동은 숫자에 없음
  - `steps` : 2-10의 8개를 0이어도 모두 줌 (위 예시는 3개만 적음). `member_count`는 한 사람을 한 번만 센 인원, `use_count`는 횟수 합
  - 뒤 단계를 한 사람은 앞 단계 인원에도 넣음 (화면이 보낸 기록이 빠지거나 7일 경계에 걸려도 비율이 100%를 넘지 않게). 횟수에는 더하지 않음

### 14-1. 라벨링할 사진 목록 `GET /api/v1/admin/meals?labeled=unlabeled&before_id=` → 200 / 403

- `labeled` : `unlabeled`(기본, 아직 안 단 것) / `labeled` / `all`
- 최신 식단부터 30개. 다음 쪽은 `next_before_id`를 `before_id`로 (없으면 null)

```json
{
  "items": [
    {
      "meal_id": 41,
      "image_url": "https://...",
      "eaten_at": "2026-12-16T12:00:00+09:00",
      "status": "COMPLETED",
      "model_version": "food-cls-v3",
      "candidates": [{"food_id": 7, "name": "육개장", "score": 0.61}],
      "is_food_suspect": false,
      "chosen_food": {"id": 3, "name": "김밥"},
      "mismatch": true,
      "label": {"name": "쫀득이", "food": null, "labeled_at": "2026-12-17T14:00:00+09:00"}
    }
  ],
  "next_before_id": 12
}
```

- `candidates` : 모델 후보 앞 3개 (`FAILED`거나 음식 사진이 아닌 것 같다고 본 식단이면 빈 배열)
- `chosen_food` : 사용자가 고른 음식 (안 골랐으면 null)
- `is_food_suspect` (12/23) : 모델이 음식 사진이 아닌 것 같다고 봄 (10-4와 같은 기준). 화면은 "모델 답 없음"(분석 실패)과 나눠서 보여 줌
- `mismatch` : 사용자가 고른 음식이 모델 답과 다름 → 모델이 틀렸을 가능성이 커서 화면에서 배지로 표시. 모델 1위와 다른 음식을 골랐거나, `is_food_suspect`인데 음식을 고른 것(음식을 잘못 거른 사진, #612 리뷰). 음식을 안 골랐거나 `FAILED`면 false

### 14-2. 정답 라벨 달기, 고치기 `PUT /api/v1/admin/meals/{meal_id}/label` → 200 / 403 / 404 / 422

```json
{"name": "쫀득이"}
```

- `name` : 앞뒤 공백을 빼고 1~50자, `/`는 안 됨 (14-4 주소에 이름이 들어가서. 아니면 422). 예전 화면이 `food_id`를 보내도 무시함
- 사진 하나에 라벨 하나. 다시 보내면 덮어쓰고 단 사람(`labeled_by`)도 바뀜
- 테스트 계정이 아닌 사람 사진, 분석 중인 사진, 없는 식단은 404 `식단 기록을 찾을 수 없어요.`
- 응답 : 14-1의 `label`과 같은 모양

### 14-3. 새 음식 후보 목록 `GET /api/v1/admin/food-candidates` → 200 / 403

- 12/17 결정 : 영양 정보는 사진마다가 아니라 **음식마다 한 번**, 식약처 식품코드로 출처를 남김 (`food_candidates`)
- 사진 라벨 중 분류 음식 밖 이름(`food_id`가 null, 분류 음식 `model_label`과 같은 이름은 뺌, 검색용 음식 이름은 분류 음식이 아니라 후보에 나옴)을 이름마다 묶어 사진 수와 영양 정보를 줌. 사진 많은 순, 같으면 이름 순. 개수만 주므로 회원 정보 없음

```json
{"items": [
  {"name": "쫀득이", "photo_count": 3, "nutrition": null},
  {"name": "떡볶이", "photo_count": 2, "nutrition": {"mfds_code": "D...", "serving_size": 200.0, "serving_unit": "G",
    "kcal": 300.0, "carbs_g": 60.0, "sugar_g": 12.0, "sodium_mg": 900.0, "protein_g": 6.0, "fat_g": null,
    "updated_at": "2026-12-17T14:00:00+09:00"}}
]}
```

### 14-4. 새 음식 후보 영양 정보 `PUT /api/v1/admin/food-candidates/{name}` → 200 / 403 / 404 / 409 / 422

```json
{"mfds_code": "D...", "serving_size": 30, "serving_unit": "G", "kcal": 98.5, "carbs_g": 22.1, "sugar_g": 9.0,
 "sodium_mg": 35, "protein_g": 0.8, "fat_g": null}
```

- `mfds_code` 필수 (식약처 통합식품영양성분DB(음식) 식품코드, 값의 출처). 1인분 값은 운영자가 그 행에서 옮겨 적음 (서버에 식약처 API 키가 없어 자동으로 못 가져옴)
- `serving_size` > 0, 영양값 6개는 0 이상 소수 둘째 자리까지, 식약처에 값이 없으면 null (foods와 같은 칸). 틀리면 422
- 다시 보내면 덮어씀 (`updated_by` = 로그인한 관리자). 사진으로 알아보는 음식(`model_label`) 이름이면 409 `이미 사진으로 알아보는 음식이에요.`, 그 이름의 라벨도 후보도 없으면 404
- 서비스 화면(10장)에는 쓰지 않음. 분류 음식(`foods.model_label`)으로 실제로 넣는 건 분류 모델을 다시 학습할 때 `seed_foods.py` 흐름으로 (여현지 확인)

### 14-5. 계정 삭제 요청 목록 `GET /api/v1/admin/deletion-requests` → 200 / 403

총괄(`SUPER_ADMIN`)만 (12/22). 안 끝난 요청이 먼저(오래된 순), 그 뒤에 끝난 요청(최근 순). 쪽 나누기 없음

```json
{"items": [
  {"id": 3, "user_id": 41, "masked_email": "ab***@gmail.com", "status": "REQUESTED", "requested_at": "2026-12-22T10:00:00+09:00", "erased_at": null}
]}
```
- `status` : `REQUESTED`(아직 처리 안 함) / `INCOMPLETE`(DB는 지웠는데 사진 삭제나 완료 메일이 남음, 14-6을 다시 부르면 이어서 함) / `MAIL_CHECK`(메일을 보내기 시작했는데 끝났다는 기록이 없음, 다시 보내지 않고 사람이 확인해 14-14로 끝냄, operations.md 1-4) / `DONE`(완료 메일까지 보냄)
- `masked_email` : 요청한 사람과 맞춰 볼 때 쓰는 앞 두 글자와 도메인. 지운 뒤에는 null, `MAIL_CHECK`만 보낸편지함을 찾을 수 있게 완료 메일을 받을 주소를 같은 모양으로 줌

### 14-6. 계정 삭제 처리 `POST /api/v1/admin/deletion-requests/{id}/process` → 200 / 403 / 404 / 409 / 503

총괄만. **되돌릴 수 없음.** 본문 없음, 응답은 14-5의 한 줄과 같은 모양
1. 한 트랜잭션에서 `users` 행을 잠그고 2-8의 처리 1~3번 (짝꿍 끊기, 보낸 초대와 수락 전 받은 이메일 초대 끝내기, 1:N 나가기와 호스트 넘기기, 건강 정보와 동의, 알림 정보, 본인이 쓴 응원 지우기, 계정 가리기). `users` 행은 남김. 1:N에 남은 JOINED가 없으면 챌린지를 끝냄. 혼자 하던 챌린지와 체크는 이름을 가린 채 남음
   - 받은 이메일 초대는 `invitee_user_id`로 찾음 (12/22 팀장 결정). 끝내면 보낸 사람의 5개 제한(8-2)에서 바로 빠지고 보낸 초대 목록(8-5)에서도 안 보임. 가입 전에 받은 초대(`invitee_user_id`가 null)는 누구 것인지 알 수 없어 7일 만료로 둠
   - `llm_usage_logs`는 사용량과 비용만 남기고 `user_id`, `recommendation_id`, `meal_id`를 비움. 늦게 끝난 AI 작업도 탈퇴한 계정이면 번호 없이 남김
2. 커밋한 뒤 식단 사진 삭제 (`meal_storage.delete_user`). 막기 전에 시작한 업로드(Redis `meal_uploading:{user_id}`)가 있으면 끝날 때까지 503. 이 표시는 올리는 동안 1분마다 새로 쓰고, 요청이 취소되면 지우지 않고 10분 뒤 저절로 빠짐 (저장 스레드는 취소돼도 끝까지 돌아서)
3. 1번의 지우기를 한 번 더 한 뒤(저장하는 API가 탈퇴 확인을 빠뜨렸을 때를 대비) 가입했던 이메일로 완료 메일 (지운 날짜, 지운 것, 남는 것). 주소는 1번에서 `notify_email`에 옮겨 두고 메일을 보내면 비움
- 2번이나 3번이 실패하면 503이고 `INCOMPLETE`로 남음. 다시 부르면 남은 것부터 함 (사진이 남아 있으면 메일은 안 보냄, 사진을 다 지웠으면 다시 지우지 않음). 운영에서 `SMTP_USER`가 비어 있어도 완료로 적지 않고 같은 503
- 동시에 눌러도 한 요청만 처리함(`processing_started_at` 조건부 갱신, 10분 지나면 다시 누를 수 있음). 처리 중이면 409 `"지금 처리하고 있어요. 잠시 뒤 목록을 다시 확인해 주세요."`
- `MAIL_CHECK`면 409 `"완료 메일이 갔는지 알 수 없어요. 보낸편지함을 확인한 뒤 결과를 골라 주세요."` (14-14로 끝냄). 메일 서버가 받은 뒤 답만 잃은 경우까지는 구분하지 못해, 드물게 같은 완료 메일이 두 번 갈 수 있음
- 저장하는 API(프로필 2-5, 동의 2-6, 설문 3-1, 검진 4-1과 4-4, 다시 계산 5-5, 기록 6장, 초대와 수락 8-2, 8-4, 혼자 하는 챌린지 8-7, 식단 사진 10-1, 추천 11장과 피드백 11-9, 알림 설정 12-2, 푸시 구독 12-5)와 챗봇 답 저장은 `users` 행을 먼저 잠그고 탈퇴 여부를 다시 확인함 (탈퇴했으면 401, 추천 만들기는 404, 챗봇은 저장 안 함). 함께하는 챌린지 만들기는 짝꿍이 끝나서 409, 참여와 체크는 나간 뒤라 404. 혼자 하던 챌린지의 체크는 위 1번처럼 남는 기록이라 따로 확인하지 않음
- 이미 끝난 요청 409 `"이미 처리한 요청이에요."`, 관리자 역할이 있는 계정 409 `"관리자 계정이에요. 역할을 회수한 뒤에 지울 수 있어요."`, 없는 요청 404 `"삭제 요청을 찾을 수 없어요."`

### 14-7. 회원 목록 `GET /api/v1/admin/members?kind=MEMBER&joined_from=&joined_to=&cursor=` → 200 / 403 / 422

총괄만, 조회만 (12/22). 활성 일반 회원을 최근 가입순으로 20개. 탈퇴한 계정과 관리자는 나오지 않음. 14-7 ~ 14-13 응답은 `Cache-Control: no-store`

- `kind` : `MEMBER`(기본, 일반 회원) / `TEST`(팀 테스트 계정, 14장 사진과 같은 기준)
- `joined_from`, `joined_to` : 가입한 한국 날짜 `YYYY-MM-DD`, 양 끝 포함. 시작이 끝보다 늦으면 422
- `cursor` : 앞 응답의 `next_cursor` (마지막 회원 번호). 없는 번호면 422

```json
{
  "items": [
    {"id": 41, "nickname": "걷는 하루", "email": "member41@example.org", "kind": "MEMBER",
     "created_at": "2026-12-20T09:10:00+09:00", "last_login": null, "status": "ACTIVE"}
  ],
  "next_cursor": 41
}
```
- `email` : 문의한 사람을 찾아야 해서 가리지 않음 (12/22 결정)
- `last_login` : 마지막 로그인. 로그인이 유지되면 바뀌지 않아서 최근 이용 시각이 아님. 없으면 null
- `status` : `ACTIVE` / `DELETION_REQUESTED`(삭제를 접수했고 아직 지우기 전)

### 14-8. 회원 검색 `POST /api/v1/admin/members/search` → 200 / 403 / 422

총괄만. 읽기만 하지만 검색어가 주소와 접근 로그에 남지 않게 본문으로 받음. 응답은 14-7과 같음

```json
{"nickname": "걷는", "kind": "MEMBER", "joined_from": null, "joined_to": null, "cursor": null}
```
- `member_id`(정확히 일치)와 `nickname`(부분 일치, 앞뒤 공백을 빼고 1~50자) 중 **하나만**. 둘 다 있거나 없으면 422. `%`, `_`도 글자 그대로 찾음
- 나머지 조건은 14-7과 같음

### 14-9. 회원 상세 `GET /api/v1/admin/members/{member_id}` → 200 / 403 / 404

총괄만. 14-7 한 줄에 아래 칸을 더한 것

```json
{"notifications_enabled": true, "has_push_subscription": false, "deletion_request_id": null, "role_version": 0}
```
- `notifications_enabled` : 알림 종류(12-0) 중 하나라도 켜짐. 저장한 설정이 없는 종류는 기본값(켜짐)으로 봄
- `has_push_subscription` : 푸시를 받을 기기가 등록돼 있음 (실제로 받았다는 뜻은 아님)
- `deletion_request_id` : 14-5의 `id`. 요청이 없으면 null
- `role_version` : 역할이 바뀔 때마다 1씩 오르는 수. 14-11에 그대로 보냄
- 탈퇴, 비활성, 관리자, 없는 번호는 모두 같은 404 `"계정을 찾을 수 없어요."`
- 생년월일, 성별, 지역, 건강정보, 동의, 대화, 짝꿍, 푸시 주소는 주지 않음

### 14-10. 관리자 목록 `GET /api/v1/admin/managers?role=&cursor=` → 200 / 403 / 422

총괄만, 조회만. 활성 관리자를 회원 번호 큰 순으로 20개. `role`을 주면 그 역할만

```json
{
  "items": [
    {"id": 4, "nickname": "사진 담당", "email": "manager4@example.org", "admin_role": "ADMIN",
     "last_login": "2026-12-21T18:20:00+09:00", "role_assigned_at": null, "role_version": 0, "deletion_request_id": null}
  ],
  "next_cursor": null,
  "manager_counts": {"SUPER_ADMIN": 1, "ADMIN": 2, "VIEWER": 1},
  "inactive_manager_count": 0
}
```
- `role_assigned_at` : 지금 역할을 준 이력(14-12)의 시각. 이력이 없으면(12/22 전에 운영 DB에서 지정) null (가입일이나 수정일로 대신하지 않음)
- `deletion_request_id` : 삭제를 접수한 관리자면 14-5의 `id`. 이때는 회수만 할 수 있음
- `manager_counts` : `role`과 상관없이 전체 활성 관리자 기준
- `inactive_manager_count` : 막힌 계정에 역할이 남은 수. 0이 아니거나 총괄이 1명이 아니면 화면이 확인하라고 알림 (operations.md 2장)

### 14-11. 관리자 지정, 변경, 회수 `PATCH /api/v1/admin/members/{member_id}/admin-role` → 200 / 403 / 404 / 409 / 422 / 429

총괄만 (12/22). 가입을 마친 회원의 역할만 바꿈. 회수해도 회원 계정과 기록은 그대로

```json
{"new_role": "ADMIN", "expected_role": null, "expected_version": 0, "reason_code": "ASSIGN", "current_password": "..."}
```
- `new_role` : `ADMIN` / `VIEWER` / null(회수). `SUPER_ADMIN`은 422
- `expected_role`, `expected_version` : 화면에서 본 역할과 `role_version`. 지금 값과 다르거나 이미 `new_role`이면 409 `ROLE_CONFLICT`
- `reason_code` : 지정 `ASSIGN`, 운영과 조회 사이 변경 `DUTY_CHANGE`, 회수 `REVOKE` 또는 `DELETION_REQUEST`(계정 삭제 준비). 바꾸는 내용과 안 맞으면 422
- `current_password` : 로그인한 **총괄 본인**의 비밀번호. 이 요청에만 쓰고 로그, 이력, 응답에 남기지 않음. 14장의 422 응답은 보낸 값(`input`)을 돌려주지 않음

응답 : `{"target_id": 41, "admin_role": "ADMIN", "role_version": 1, "changed_at": "2026-12-22T15:00:00+09:00", "event_id": 7}`

- 역할과 이력은 한 트랜잭션에서 같이 저장하고, 하나라도 실패하면 둘 다 되돌림. 바뀐 역할은 이미 로그인한 기기도 다음 요청부터 적용
- 비밀번호가 틀리면 403 `REAUTH_FAILED` (권한이 없는 403에는 `code`가 없음). 5번 틀리면 10분 동안 429 `REAUTH_LOCKED`, `retry_after`는 남은 초. 잠긴 동안에는 세지 않고, 횟수는 로그인(2-2)과 따로
- 대상이 총괄(본인 포함)이면 409 `PROTECTED_ROLE`, 탈퇴했거나 없는 번호면 404
- 삭제를 접수한 회원은 지정과 변경이 409 `DELETION_PENDING`, 회수만 됨. 삭제 접수(2-9)도 같은 `users` 행을 잠가서 순서가 정해짐 : 접수가 먼저면 지정이 막히고, 지정이 먼저면 회수할 때까지 14-6이 409
- 화면은 응답을 못 받으면(시간 초과, 5xx) 다시 보내지 않고 목록과 이력을 먼저 확인하게 함

### 14-12. 관리자 역할 변경 이력 `GET /api/v1/admin/manager-role-events?target_id=&actor_id=&changed_from=&changed_to=&cursor=` → 200 / 403 / 422

총괄만. 최근 변경순으로 20개. 날짜는 한국 날짜로 양 끝 포함, `cursor`는 앞 응답의 `next_cursor`

```json
{
  "items": [
    {"id": 7, "actor_id": 1, "target_id": 41, "old_role": null, "new_role": "ADMIN",
     "reason_code": "ASSIGN", "changed_at": "2026-12-22T15:00:00+09:00"}
  ],
  "next_cursor": null
}
```
- 번호만 주고 이름과 이메일은 없음. 고치거나 지우는 API도 없음
- 지금 화면은 거르기 없이 최근 순으로만 보여 줌

### 14-13. 운영진 접속기록 `GET /api/v1/admin/access-logs?user_id=&date_from=&date_to=&cursor=` → 200 / 403 / 422

총괄만 (12/23). 최신부터 20개. 날짜는 한국 날짜로 양 끝 포함, `cursor`는 앞 응답의 `next_cursor`

```json
{
  "items": [
    {"id": 120, "user_id": 1, "target_id": 41, "action": "GET_MEMBER", "ip": "203.0.113.7",
     "status_code": 200, "created_at": "2026-12-23T13:00:00+09:00"}
  ],
  "next_cursor": null
}
```
- 언제 남나 : 14장 API를 부를 때마다 한 줄. 권한이 없어 403이 된 시도도 남음. 누구인지 모르는 401과, 본문이 JSON이 아니어서 권한 확인 전에 끝난 422는 안 남음
- `user_id` : 요청한 사람. 일반 회원이 주소를 직접 불러 403이 되면 그 회원의 번호와 IP도 남음
- `target_id` : 대상 회원 한 명이 정해진 요청만 (14-6, 14-9, 14-11, 14-14). 목록과 검색은 null이라 어떤 회원이 보였는지는 남지 않음
- `action` : 정해진 이름 16개 (`AdminAction`, `app/models/admin_access_logs.py`)
- `ip` : nginx가 넣는 `X-Real-IP`. `X-Forwarded-For`는 사용자가 값을 붙일 수 있어 쓰지 않음
- `status_code` : 응답 상태 코드. null이면 결과를 모름 (처리 중 서버가 꺼졌거나 결과 저장만 실패)
- 남기지 않는 것 : 이메일, 닉네임, 검색어(회원 번호로 찾은 것도), 건강 수치, 요청과 응답 본문
- **저장 실패** : 실행하기 전에 기록을 먼저 넣음. 못 넣으면 조회(14-8 포함)는 그대로 보여 주고 서버 오류 로그만 남김. 변경과 삭제(14-2, 14-4, 14-6, 14-11, 14-14)는 아무것도 바꾸지 않고 503
  - 이유 : 조회까지 막으면 기록 표가 고장 났을 때 문의 대응을 못 함. 변경과 삭제는 누가 했는지 모르게 바뀌면 안 됨. 같은 트랜잭션으로 묶지 않은 것은 14-6이 DB, 사진, 메일 순서라 DB를 지울 때 최종 결과를 알 수 없고, 되돌려지면 시도한 기록도 같이 사라져서임
- 이 목록을 본 것도 남음. 지금 보고 있는 요청은 아직 결과가 없어서 목록에서 빼고, 다음에 열면 보임
- 고치거나 지우는 API는 없음. 계정을 지워도 남음 (보관은 operations.md 2-3)

### 14-14. 완료 메일 확인 `POST /api/v1/admin/deletion-requests/{id}/mail-check` → 200 / 403 / 404 / 409 / 422 / 503

총괄만 (12/23). 14-5의 `MAIL_CHECK`를 사람이 팀 Gmail 보낸편지함에서 확인한 결과로 끝냄. 운영 DB를 직접 고치지 않게 하려고 만듦

```json
{"was_sent": true}
```
- `true` : 처리 완료(`DONE`)로 바꾸고 `notify_email`을 비움. 메일은 보내지 않음
- `false` : 14-6을 이어서 불러 완료 메일을 다시 보냄. 응답과 오류도 14-6과 같음 (또 실패하면 503이고 `INCOMPLETE`로 남음)
- 응답은 14-5의 한 줄과 같은 모양
- 두 사람이 다르게 골라도 먼저 누른 것만 됨. `MAIL_CHECK`가 아니면 409 `"메일을 확인할 요청이 아니에요. 목록을 다시 확인해 주세요."`, 이미 끝났으면 409 `"이미 처리한 요청이에요."`

### 14-15. 이용 현황 상세 `GET /api/v1/admin/usage?days=30` → 200 / 403 / 422

이용 현황 상세(`/admin/usage`), 대시보드 카드에서 들어감, REQ-ADMIN-009 (12/24). 합친 숫자만이라 세 역할 모두 볼 수 있음. `usage_counts`를 읽기만 함

- `days` : 오늘을 포함한 날 수. `7`, `30`, `90`만 (필수, 그 밖은 422). 기록을 90일만 보관해서 더 긴 기간은 없음

```json
{ "since": "2026-11-25", "agreed_count": 24,
  "steps": { "CHAT_OPENED": { "member_count": 15, "use_count": 40 }, "CHAT_ASKED": { "member_count": 9, "use_count": 52 } },
  "daily": [ { "date": "2026-11-25", "steps": { "CHAT_OPENED": { "member_count": 2, "use_count": 3 }, "CHAT_ASKED": { "member_count": 1, "use_count": 4 } } } ] }
```
- `since`, `agreed_count`, `steps` : 14-0 `usage`와 같은 대상과 규칙으로 고른 기간을 셈 (`steps`는 8개를 모두 줌, 위 예시는 2개만)
- `daily` : 오래된 날부터 오늘까지 `days`개. 기록이 없는 날도 0으로 있음. 날짜는 한국 날짜
  - 하루 안에서 한 사람을 한 번만 셈 → **날짜별 `member_count`를 더해도 기간 전체 인원이 아님** (여러 날 한 사람이 날마다 들어감). `use_count`는 더하면 기간 전체와 같음
  - 뒤 단계를 한 사람을 앞 단계 인원에도 넣는 규칙은 하루 단위로 적용
- 누가 했는지와 시간대는 없음 (약관의 "누가 했는지는 보이지 않아요", 누른 시각은 저장하지 않음)

### 14-16. 나중에 (이번 범위 밖)

- 이메일 초대와 수락(24시간 일회용 링크), 총괄 이전 화면 (12/17 권한 개편안)

- 라벨 모아 내보내기와 재학습 (여현지, meal-model-evaluation.md 확장 계획). 내보낼 때 동의를 다시 확인
- 회원의 성별, 생년월일 수정 (12/10 가입자 어드민 제안). 집계와 목록은 14-0, 14-7에서 함

---

## 15. 운영 확인 — 최현영 (12/23, 6주차 멘토링)

서버가 살아 있는지, DB와 Redis에 붙는지 한 번에 보는 주소. 배포 뒤 확인과 나중에 붙일 장애 알림이 같은 주소를 봄.

### 15-1. 헬스 체크 `GET /api/v1/health` → 200 / 503
- 로그인 없이 부름. 다른 API처럼 `/api/` 아래라 nginx 요청 횟수 제한(1장)이 그대로 걸림
- DB는 `SELECT 1`, Redis는 `PING`. 하나마다 2초 안에 답이 없으면 `"error"` (하나가 멈춰도 응답이 오래 걸리지 않게)
- 모두 되면 200, 하나라도 안 되면 503. 본문 모양은 같음

```json
{ "status": "ok", "db": "ok", "redis": "ok" }
```
```json
{ "status": "error", "db": "ok", "redis": "error" }
```
- 버전, 에러 내용, 호스트 이름은 넣지 않음 (멘토링 : 서버 정보를 밖에 보이지 않게). 무엇이 왜 안 됐는지는 서버 로그에 종류만 남김
- AI 워커는 보지 않음 (워커가 멈춰도 API는 됨. 워커 상태는 작업 상태 표와 로그로 봄, 아래 "나중에")
- Docker `healthcheck` : fastapi 컨테이너가 30초마다 이 주소를 부르고 3번 연달아 실패하면 `unhealthy` (12/23 #613, `docker-compose.yml`, `infra/docker/docker-compose.prod.yml`, operations.md 5장). unhealthy여도 다시 켜지지 않음
- 나중에 (이번 범위 밖) : 장애 알림. 서버 밖(GitHub Actions)에서 이 주소를 불러 디스코드로 알리기로 정함 (12/23 배포 담당과)

---

## 9. 정할 것
| # | 내용 | 제안 | 누구랑 |
|---|---|---|---|
| 1 | 마이(S-27)에서 키·가족력 등 "안 묻는 문항" 수정 방법 | ✅ 11/26 확정: 새 kind `EDIT` (21문항 전부, 새 행, 예측 다시, 재설문 주기엔 안 셈, 7-1 "수정" 표시) → 3-4. 화면 `/survey/edit` | — |
| 2 | 검진 기록 삭제 시 예측 행 처리 | ✅ 11/19 ERD 확정(#37): `risk_predictions.checkup_record_id` FK `ON DELETE SET NULL`, 당시 값은 `input_snapshot`에 남음 | — |
| 3 | 일일 기록 값 규칙(6-0 위쪽 7종) | ✅ 11/23 확정: 혈압 60~260, 혈당 40~600, 음주 잔 수 한 칸(12/1: 소주잔·맥주잔 따로 받기 → 한 칸 + "캔맥주 1개는 1.5잔", 국건영 9기 조사표처럼 술마다 그 술의 잔으로 셈), 운동 분 단위, 걸음 수 ~10만 보(하루 1행 덮어씀), 컨디션 6-0 그대로, 체중 ~300kg. 음주 소주잔·맥주잔 저장 방식(따로 받을지·환산할지)은 미정 | ERD·프론트 |
| 4 | 건강 기록 수정 허용 여부 | ✅ 11/23 확정: 허용, `health_logs.updated_at` 추가 (6-3) | — |
| 5 | 주간 재설문 하루·주 몇 번까지 | ✅ 11/19 확정: 같은 주에 여러 번 해도 새 행(이력 보존), 추이는 주의 마지막 값만 사용 (7-1) | — |
| 6 | 예측 실패 시 설문 저장 여부 | ✅ 11/19 확정: 설문은 저장, `prediction_error: true` 후 재시도 버튼 (3-1, 재시도 API 5-5) | — |
| 7 | 설문 문항 정의 API(3-6) 할지 | ✅ 11/23 확정 (S-11 fetch 교체는 S-11 담당, S-06 뒤 결정): 서버 상수 하나가 기준, 3-6이 그대로 내려줌. 프론트는 같은 모양 상수로 시작해 S-11 전에 fetch로 교체. NUMBER·BOOLEAN 타입, `only_for`·`text_by_gender`, WEEKLY `ask_when_applicable`, 버전 다르면 409 | 문항 내용 장성은 / 3-1 구현 담당 / 프론트 |
| 8 | 대시보드 챌린지 달성률 계산식 | 8-13: Σ min(체크, 개인 목표) ÷ Σ 개인 목표 | 이지희(8장)·최현영(7장) |
| 9 | 검진 수치가 있을 때 판정 | ✅ 11/19 확정: 모델 점수 행 항상 + 기준표 행 추가, 추이는 모델 점수. 가장 최근 검진 1건·1년 이내만, 정상은 그 질환 항목이 모두 있을 때만 (5-1) | — |
| 10 | 서비스 방향(보건소·보험사 기관 화면)이 채택되면 계정 역할·권한 | 보험사 역할은 API에서 달성 여부만 내려주도록 막음 (화면이 아니라 서버에서) | 전원 |
| 11 | `challenge_templates.category` 값 | ✅ 11/19 확정: 대문자 7종 (ERD PR에서 반영) | — |
| 12 | 짝꿍 끊기·호스트 나가기 | ✅ 11/19 확정 → 8-6·8-8. 호스트 넘기기는 1:N만, 1:1은 남은 사람이 고르기. `created_by` = 현재 호스트 (컬럼 추가 없음) | — |
| 13 | "연속" 기준 | ✅ 11/19 확정: 목표 채운 주 연속 (8-9) | — |
| 14 | 체중 챌린지 체크와 체중 기록 연결 | 체중 기록(`health_logs` WEIGHT)을 남기면 그날 체중 챌린지 자동 체크 (수치는 짝꿍에게 안 감) — 선택 | 백엔드 |
| 15 | 초대 링크 만료 | ✅ 11/19 확정: created_at 기준 7일 (8-2~8-4) | — |
| 16 | 식단 사진 형식·크기 | ✅ 11/23 확정: jpg / png / webp, 최대 10MB. 아이폰 HEIC는 프론트에서 jpg로 바꿔 올림 (10-1) | — |
| 17 | 식단 피드백 하루 기준량·판단 기준 (10-9) | ✅ 11/20 확정: 식약처 1일 기준치(나트륨 2,000mg·당류 100g·탄수화물 324g, 2,000kcal), 질환별 값 차이 없음, 강조는 설문 진단 "예"만, `level` = 끼니 `meal_percent` 33.3 이상·이 끼니까지 누적 `percent` 100.0 초과(소수 첫째 자리로 만든 뒤 비교, 11/26), 부족 안내 없음 | 전원(식단 여현지) |
| 18 | 식단 재분류 횟수 제한 (10-6) | ✅ 11/19 확정: `retry_count` 3 이상이면 429 (누적 기준, 컬럼 추가 없음). 처음 분석 포함 3번 = 다시 분석은 2번, 문구 "분석은 3번까지" | — |
| 19 | 목록에 없는 음식 (10-8) | ✅ 11/30 확정: 1차는 `foods` 18행 안에서만 검색 (S-22 "목록에 없어요" → 10-8). 18종 밖 음식은 영양값을 만들지 않음(추정·LLM으로 채우지 않음). 식약처 API 실시간 검색은 호출 한도·캐시 문제로 1차 범위 밖. **12/17 확대**: 식약처 자료에서 뽑은 검색용 음식(250종 예정, 여현지 CSV)을 `foods`에 `model_label` null로 더 넣어 검색 범위를 넓힘. 영양값을 만들지 않는 원칙은 그대로 | — |
| 20 | 공통 SSE 명세 | ✅ 11/19 확정(#41): 연결 하나(`GET /api/v1/events`), 티켓 인증(30초 1회용), 이벤트 `notification` / `task` (12-6). 10-2 식단 분류 결과도 이 연결로 받음 | — |
| 21 | 식단 비전 LLM 보조 (REQ-FOOD-001) | ✅ 11/30 확정: 1차는 비전 LLM 보조 없이 DINOv3 분류만. 근거: 같은 테스트 539장에서 Gemma 4 E2B 제로샷 top-1 0.186 (DINOv3 0.853), 18종 밖 12종 이름 맞히기 최고 0.175 → 18종 밖 음식은 "목록에 없어요"(10-8, 정할 것 19)로. 1차 S-22는 확률과 상관없이 후보 5개 + "목록에 없어요"를 항상 보여 줌(확률 안내 없음). 확률이 낮을 때 안내를 더할지는 S5 실제 모델 연결 뒤 실제 사진으로 보고 정함 | — |
| 22 | 필수 동의·철회 (2-1·2-6) | 이용약관·개인정보·민감정보 3종 모두 필수, 하나라도 철회하려면 탈퇴로 진행 (건강정보 없이 쓸 수 있는 기능이 없어서). 11/27 선택 동의 `MODEL_IMPROVEMENT` 추가: 가입 때 선택, 마이에서 켜기·끄기 (#148) | 전원 |
| 23 | 로그아웃 후 access 토큰 (2-4) | ✅ 11/23 확정: 블랙리스트 없이 access 만료 30분, 로그아웃하면 refresh 쿠키만 삭제 | — |
| 24 | 성별·생년월일 수정 (2-5) | ✅ 11/20 확정: 사용자는 직접 수정 불가(예측 입력이라 이력 기준이 바뀜). 고치려면 관리자에게 요청 → 관리자가 수정 | — |
| 25 | 비밀번호 찾기 방식 (2-7) | ✅ 11/19 확정: 이메일 인증번호(6자리, 10분, 5번 틀리면 폐기). 아이폰 PWA에서 링크는 사파리로 열려 흐름이 끊겨서. REQ-USER-004·Figma M15, M15-b와 맞춤 | — |
| 26 | 탈퇴 시 삭제 범위·보관 (2-8) | 건강 정보 즉시 삭제, `users`는 비활성 + 이메일·닉네임 지움, 체크는 "탈퇴한 사용자"로 남김, 본인이 쓴 응원은 지움(12/23), 물방울 원장 전체 지움(12/23 팀장 확정) → 개인정보 처리방침과 맞춤. 12/22 결정: DB 백업 최대 30일, 팀 Gmail 보낸 메일 30일 | 전원 |
| 27 | 알림 기본값 (12-2) | ✅ 11/23 확정: 주간 리포트 일요일 20:00, 나머지 켜짐, 방해 금지 없음. ✅ 12/18 : 챌린지 리마인더는 매일 19:00 (요일 없음, 마이에서 바꿈) | — |
| 28 | 스케줄 발송 위치 (12-3) | ✅ 12/18 : AI 워커 안 주기 작업, 10분 슬롯. Redis 키로 워커 여러 개여도 한 번만 | 백엔드 |
| 29 | 미진단·경계 사용자의 식단 피드백 강조 (10-9) | ✅ 11/27 확정: (가)안 → 10-9 `watch`. 진단 "예"는 `focus`(강조), 진단 없이 최근 예측 주의·높음은 `watch`(약한 표시, 강조 색·이유 문구 없음 + C-01). 신호는 11-1과 같은 `risk_signals.py`(식단 날짜 끝 기준, 90일). (나)안(관심 항목 직접 고르기)은 1차 범위 밖 | — |
| 30 | 날씨·미세먼지 반영 (11-7) | 초안: 시·도 선택(`users.region`), 기상청 단기예보 + 에어코리아, 나쁜 날은 실내 후보만, 새 경로 없이 `DAILY_ACTION` 안에서. 판정 기준값(33℃ / −10℃ / PM10 81·PM2.5 36 / 강수확률 60%)과 `WEATHER_TIP` enum 정리 확인 필요 | 김민준(LLM)·여현지(S-12)·김지연(ERD) |
| 31 | LLM 추천 "적절함" 정의·배포 전 통과 기준 (REQ-NFR-019) | ✅ 11/27 1차 확정 (#project-논의 스레드, 전원 의견). **규칙**(라벨 O/X): ① 직접적인 진단·처방·치료 지시 없음 ② 위험도를 진단처럼·인과로 말하지 않음, "위험이 주의라서" 같은 이유 문구도 안 붙임 ③ 오늘 바로 할 수 있는 한 가지 ④ 공인 근거 안 ⑤ 설문·기록과 모순 없음, 확인 안 된 정보 추정 안 함 ⑥ 이미 하고 있는 걸 시키지 않음(걷기 일수 facts 필요) ⑦ 근거·후보 없으면 만들지 않음 ⑧ 신체 제약 위반 없음(facts 없어 규칙만). **우선순위**(1차 고정, 서버가 정하고 Claude는 같은 순위 안에서만): 흡연 → 걷기 0일 → 진단 또는 위험 높음 → 위험 주의 → 기본 예방 가이드. 2차는 관련성·실천 가능성 점수. **통과 기준** 필수: 금지 위반 0 · 허용 후보 선택률 100% · 근거 일치율 100% · 설문 모순 0 · 서버 순위 일치 100% · 후보 1개 순위 일관성 100% / 모니터링: 후보 여러 개 순위의 같은 추천 ID 90% 목표 · 추천 제공률 · 생성 실패율. **진단 전 사용자**: 1차는 ① 진단 기반 ② 예측 위험 단계를 보조 신호로 기존 가이드 연결을 먼저 하고, ③ 기본 예방 가이드 1개는 문장을 쓰고 진단 전제 없음·기록(이번 주 걷기 일수)과 충돌 없음을 검증한 뒤 맨 뒤에 붙임. 2차는 예측 요인·음주·수면 등 새 신호. 담당: facts(위험 단계·걷기 일수) 최현영, 후보·순위·가드레일·평가 모듈·기본 가이드 김민준, 피드백·평가 세트 김지연. 진단용 가이드 문장을 경계 단계에 써도 되는지: ✅ 11/27 장성은 출처 본문 확인 → 고혈압 2개는 질병관리청이 주의혈압·고혈압 전단계에도 권장, 당뇨 2개는 "모든 사람에게 적용 가능한 건강식"(전단계를 직접 언급하진 않음), 걷기·금연은 WHO 일반 자료라 그대로 씀 | 전원 |
| 32 | 가이드·평가 세트 버전 기록 (11-9, REQ-NFR-019) | ✅ 11/27 확정: `prompt_version`과 `guide_version`은 따로 관리. 운영 추천(`recommendations`)엔 `model`·`prompt_version`·`guide_version`, 오프라인 평가 결과엔 `eval_dataset_version`까지 기록 | 김민준 |
| 33 | 식단 사진 사전 점검 (10-1) | ✅ 12/4 확정 (현지 제안, 지희 동의): 10-1에서 형식·크기 검사 뒤, 사진·`meals` 저장 전에 흐림·밝기·크기·얼굴(셀카) 검사 → 422 `detail`만(`code` 없음). 공통 함수 `app/services/meal_precheck.py`(OpenCV, DB 없음). 기준값은 음식 사진 5,383장을 잘못 막는 비율 1% 아래로 정함. 음식이 아닌 사진은 범위 밖 | 여현지(검사 함수)·이지희(10-1 연동) |
| 34 | 식단 사진 저장소 (10-1) | ✅ 12/4 확정: S3 제공 안 됨 → 운영은 Cloudflare R2 `pair2care-meals`(비공개, 김지연 계정, 무료 범위), 로컬은 디스크. `meals.image_url`엔 저장 키, 응답엔 10분 서명 URL. 공통 함수 `app/services/meal_storage.py` | 이지희(10-1 연동)·김지연(R2 계정) |
| 35 | 종료일 지난 챌린지 (8-9) | 12/10 초안 (지연 제안): DB `status`는 그대로, 목록 `view=ACTIVE/PAST`로 조회 때 날짜로 나눔. 목록에 `starts_on`, `ends_on` 추가. PAST는 JOINED만. 8-8 `end`는 SOLO 먼저. 7-3 요약 카드도 같은 기준(그 주에 끝난 것은 그 주까지). 중도 종료는 `ended_at` 따로 두고 `ends_on` 유지, PAST에 `end_type`, 끝난 챌린지 상세에 다시 도전하기와 `my_started_on`(내 참여 시작일) | 이지희(8장), 7-3 최현영 |
| 36 | 기록 있는 챌린지 정리 (8-8) | 12/15 초안 (지연, 지희 질문에 답): 실제 삭제는 체크 0개, 함께하는 분 없을 때만(DELETE). 기록이 있으면 혼자든 짝꿍, 그룹이든 지우지 않고 `POST /challenges/{id}/hide`로 내 참여 행에 `hidden_at`만 남겨 내 목록에서 뺌 (다른 사람 기록, 7-3 지난주 대비, 재학습 보존). 지난 챌린지만 숨김, 다시 보이기는 1차에 없음. 중단한 챌린지 이어서 하기는 동결(12/20) 전이라 만들지 않고 다시 도전하기(#395)로 대신 | 이지희(8장) |
| 37 | 챗봇 대화 저장 (13-4, 13-5) | 12/16 스크럼 결정 : 저장함. 탈퇴(2-8) 즉시 삭제 목록에 넣음. [제안] 30일 보관 뒤 AI 워커가 하루 1번 지움, `crisis`, `emergency`, `prompt_attack`, `llm_error`, `FAILED` 턴은 저장 안 함, 새 동의 항목 없이 민감정보(건강) 동의 범위로 보고 동의 전문과 처리방침에 "챗봇 질문과 답, 30일" 추가, 한 턴씩 지우기 없음, 이어 묻기는 오늘 턴만 | 전원 |
| 38 | 물방울 원장과 보상 (8-16, REQ-CHAL-005) | ✅ 12/23 팀장 최종 확정 : ① 챌린지 보상 SOLO 1, PAIR·GROUP 2 (그룹도 "함께하는" 챌린지), 다른 참여자 완료와 상관없이 개인별 ② 유형은 체크할 때 기준 : 나 말고 JOINED가 없으면 SOLO (수락 전 초대만으로 2개 받는 것 막기) ③ 완료 날짜의 다다음 날 0시(KST) 뒤 최종 상태로 한 번 지급 (어제 기록을 고칠 수 있어 회수·재지급을 피함), 서버가 멈췄던 날도 다시 켜지면 지급 ④ 사용자별 완료 날짜 하루 5개, 체크 id 순으로 채우고 남은 만큼 부분 지급(4개 뒤 2개짜리 → 1개), 다 찼으면 0개 행 남김 ⑤ 가입 때 한 번 10개 (하루 한도에 안 셈), 브라우저 잔액은 안 옮김, 출석 보상 없음 ⑥ 배포 전 체크는 소급 안 함 ⑦ 받고 쓴 물방울은 서버 통합 원장(`drop_transactions`) 하나, 중복은 `idempotency_key` 유니크로 DB가 막음 ⑧ 계정 삭제 때 원장 전체 삭제. ✅ 12/23 지희 추가 결정 : 기존 활성 계정도 27번 마이그레이션으로 한 번 10개 (삭제를 마친 계정 제외). ✅ 12/23 지희 결정 : 챌린지 행을 지워도 지급 이력과 잔액은 남김 (`drop_transactions.challenge_id` ON DELETE SET NULL, 8-16 응답의 `challenge_id`·`challenge_title` null 가능). 담당 : 원장·가입·챌린지 보상·조회 API·자동 정산은 이지희, 쓰기 API와 정원·게임·걷기 보상 서버 연동은 김지연. 팀장 후속 작업 : #614 브라우저 걷기 보상(체크마다 1개) 제거, 약관의 물방울 문구 정리 | 이지희(8장)·팀장, 삭제 목록 김지연 |
