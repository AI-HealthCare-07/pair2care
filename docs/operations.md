# 운영 메모

> 운영 서버에서 사람이 직접 하는 일을 모아 두는 곳임. 배포 방법은 `cd-deploy.md`, 서버 구성은 `infra-architecture.md` 참고.  
> 절마다 담당을 적고, 바뀌면 그 절만 고침.

## 1. 삭제 요청 처리

사용자가 바로 탈퇴하는 기능은 구현하지 않고(12/15 멘토링), 마이 화면에서 요청을 받아 **총괄 관리자가 백오피스 > 삭제 요청에서 처리함** (12/22, api.md 14-6). 버튼을 누르면 1-2의 DB, 1-3의 사진, 1-4의 완료 메일까지 순서대로 됨. 지우는 범위는 api.md 2-8 "탈퇴"와 약관을 그대로 따름.

- 화면에 "덜 끝남"이 뜨면 사진 삭제나 메일이 실패한 것. 다시 누르면 남은 것부터 이어서 함
- 관리자 계정은 2절대로 역할을 회수한 뒤에 처리함
- 사용자가 마음을 바꾸면 처리하기 **전에** 요청만 지움 (취소 버튼은 아직 없음) : `DELETE FROM account_deletion_requests WHERE user_id = {user_id} AND erased_at IS NULL;`
- 메일로 직접 요청이 오면 본인에게 마이 화면의 "계정 삭제 요청"을 눌러 달라고 안내함. 로그인할 수 없는 사람이면 아래 순서대로 직접 지움
- 아래 1-2와 1-3은 화면이 하는 일의 기준이자, 화면을 쓸 수 없을 때 직접 하는 순서임

### 1-1. 받기 (담당 : 김지연)

- 삭제 요청은 메일 발송에 쓰는 팀 Gmail(`pairncare@gmail.com`)로 받음. 약관과 처리방침의 안내 문구도 이 주소 (`frontend/src/auth/termsText.ts`의 `DELETION_CONTACT`. 처리방침 `privacyPolicy.ts`도 이 값을 가져다 써서 한 곳만 바꾸면 됨)
- 마이 화면의 "계정 삭제 요청"을 누르면 백오피스 목록에 쌓이고, 같은 Gmail로 `user_id`가 적힌 메일이 옴 (api.md 2-9). 로그인한 사람만 보낼 수 있음
- 끝난 뒤 알릴 이메일은 1-2의 4번(계정 가리기) **전에** 확인해 둠. 가린 뒤에는 `users`에서 찾을 수 없음
- 요청한 사람이 가입한 이메일로 `users.id`를 찾음. 이메일, 이름 같은 개인정보는 이 문서와 로그, 디스코드에 남기지 않고 `user_id`로만 부름
- 짝꿍(`pairs`)과 같이 하는 챌린지(`challenges`, `challenge_participants`)가 있는지 먼저 봄. 있으면 2-8의 1번처럼 짝꿍과 수락 전 초대(보낸 것, `invitee_user_id`가 이 사람인 받은 것)는 `ENDED`, 챌린지는 상대가 계속할 수 있게 정리한 뒤 2번으로 넘어감

### 1-2. DB (담당 : 김지연)

**주의 : `users` 행은 지우지 않음.** `challenges`(만든 사람)와 `pairs`(요청한 사람)가 `users`에 `CASCADE`로 걸려 있어서, 행을 지우면 상대방의 챌린지와 기록까지 같이 사라짐.

| 순서 | 할 일 | 표 |
|---|---|---|
| 0 | `users` 행 잠그기 | `SELECT ... FROM users WHERE id = {user_id} FOR UPDATE` (api.md 2-8과 같음, 지우는 사이에 올라온 식단 기록이 남지 않게) |
| 1 | 연결만 끊기 (`meals`를 지우기 전에) | `llm_usage_logs` : `user_id`가 이 사람이거나 `meal_id`가 이 사람 식단인 행의 `user_id`, `recommendation_id`, `meal_id`를 비움 (사용량과 비용은 집계용으로 남김) |
| 2 | 건강 정보 지우기 | `health_profiles`, `checkup_records`, `risk_predictions`, `health_logs`, `meals`, `recommendations`, `recommendation_feedbacks`, `chat_messages`(#447 머지 뒤) |
| 3 | 동의 기록, 알림 정보, 쓴 응원 지우기 | `user_consents`, `push_subscriptions`(알림 받을 브라우저, 약관 문구와 같게), `notification_settings` (#526 리뷰), 본인이 쓴 응원 `cheers`(이 표만 `user_id`가 아니라 `from_user_id`로 찾음, 12/23), 짝꿍에게 보이는 정원 `gardens`, 짝꿍과의 비밀 열매 `garden_fruits`(`pair_id`로 찾음), 미니게임 레벨 `game_levels`, 이용 기록 `usage_counts`, 물방울 원장 `drop_transactions` 전체(가입·챌린지 보상과 쓰기, 12/23 팀장 확정) |
| 4 | 삭제 요청에 적고 계정 가리기 | 먼저 아래 "삭제 요청 행"의 첫 문장을 실행한 뒤 `users` : `is_active = false`, 이메일을 `deleted_{user_id}@invalid`, 닉네임을 "탈퇴한 사용자"로, 비밀번호 해시를 어떤 비밀번호로도 맞지 않는 값(`!`)으로, 생일을 `1900-01-01`로, 성별, 지역, 방해 금지 시간 비우기 |
| 5 | 그대로 둠 | 상대에게 남는 `challenge_checks`, 상대가 써 준 `cheers` |

- 0번부터 4번은 한 트랜잭션으로 함. 1-3은 `user_id`만으로 사진을 찾으니 `user_id`만 적어 둠
- **삭제 요청 행** : `account_deletion_requests`에 이 사람의 요청이 있으면 끝낸 단계마다 적음. 안 적으면 백오피스에 "처리 전"으로 남고, 나중에 버튼을 누르면 가려진 주소로 메일을 보내려 함. 요청이 없으면 아래 문장은 0행이라 그대로 넘어가도 됨
  - 4번에서 계정을 가리기 **전에**, 같은 트랜잭션으로 (가입한 이메일을 옮겨 둠) : `UPDATE account_deletion_requests r JOIN users u ON u.id = r.user_id SET r.notify_email = u.email, r.erased_at = NOW(6) WHERE r.user_id = {user_id} AND r.erased_at IS NULL;`
  - 1-3에서 사진이 0장인 것을 본 뒤 : `UPDATE account_deletion_requests SET photos_erased_at = NOW(6) WHERE user_id = {user_id};`
  - 완료를 알린 뒤 : `UPDATE account_deletion_requests SET notified_at = NOW(6), notify_email = NULL WHERE user_id = {user_id};`
  - 첫 문장까지 했으면 남은 사진과 메일은 화면의 "남은 처리 마치기"로 이어서 해도 됨
- 계정을 가리면(`is_active = false`) 이미 로그인한 기기도 다음 요청부터 401 (토큰 갱신도 401)
- `birthday`는 NOT NULL이라 비우면 오류가 나고 트랜잭션 전체가 되돌아감. 그래서 정해진 값으로 바꿈. 성별은 22번 마이그레이션부터 비울 수 있음 (12/22, 약관 v1.2와 맞춤)
- 재학습 데이터 : 지운 뒤에 뽑는 파일(`scripts/export_feedback.py`)에는 들어가지 않음. 지우기 전에 뽑아 둔 파일은 `user_id`가 없어 그 사람 것만 골라 뺄 수 없으니, 원래 규칙대로 학습이 끝나면 파일째 바로 지움. 이미 학습한 모델에서는 뺄 수 없음 (동의 철회의 "다음 학습부터 쓰지 않아요"와 같은 원칙, #572 현영 리뷰)

### 1-3. 식단 사진 (R2) (담당 : 여현지)

사진은 R2의 `meals/{user_id}/` 아래에 모여 있음. **1-2의 트랜잭션을 커밋한 뒤에** 지움. 계정을 막기 전에 지우면 그사이 새 사진이 올라올 수 있음.

명령은 서버의 `~/project`에서 실행하고, `사용자번호`를 지울 사람의 `user_id`로 바꿈.

#### 삭제 요청이 왔을 때

1. 지울 사진 수 확인. DB의 사진 키 목록이 없어도 `user_id`만으로 찾음 (DB에 기록이 남지 않은 사진까지 같이 찾음)
   ```
   docker compose exec -T fastapi uv run --no-sync python -c 'from app.core import config; from app.services.meal_storage import r2_client, user_prefix; print(sum(len(p.get("Contents", [])) for p in r2_client().get_paginator("list_objects_v2").paginate(Bucket=config.R2_BUCKET, Prefix=user_prefix(사용자번호))))'
   ```
2. 사진 지우기. **되돌릴 수 없으므로** 실행 전에 번호를 한 번 더 확인
   ```
   docker compose exec -T fastapi uv run --no-sync python -c 'from app.services.meal_storage import delete_user; delete_user(사용자번호)'
   ```
3. 1번을 다시 실행해서 0인지 확인. 0이 아니거나 오류가 나면 2번부터 다시 함 (여러 번 실행해도 괜찮음). 0이면 1-2 "삭제 요청 행"의 사진 문장을 실행
4. 라벨용 사본이 있으면 그 사람 것을 모두 지움 (아래)

#### 동의만 철회했을 때

R2의 원본은 **지우지 않음**. 사용자가 자기 식단 기록에서 계속 보는 사진임. 라벨용 사본만 지우고, 다음 학습부터 뺌. 이미 학습한 모델에서는 뺄 수 없음.

#### 라벨용 사본

약관 v1.2부터 식단 사진도 모델 개선 선택 동의(`MODEL_IMPROVEMENT`) 범위에 들어감 ([meal-model-evaluation.md](meal-model-evaluation.md#확장-계획-제안) "사람이 라벨"). 다만 지금 백오피스 라벨링은 테스트 계정 사진만 대상이라 **사본이 없고 할 일도 없음**. 실제 사용자 사진으로 넓히기 전에 아래를 먼저 정하고 이 칸에 적음.

- 대상은 동의를 켠 사람이 동의한 뒤에 올린 사진만 (`user_consents`의 최신 동의와 동의 시각으로 거름)
- **v1.2 이후 동의만 인정** : v1.1에서 선택 동의를 켠 사람은 식단 사진에 동의한 것이 아니므로 `version`도 같이 봄
- **백오피스에서 실제 회원 사진을 열 때** : 지금 라벨링 화면(`app/services/admin_meals.py`)은 `@example.com` 테스트 계정 사진만 보여 줌. 실제 회원 사진으로 넓히려면 위 동의 확인을 코드에 먼저 넣음
- 사본을 두는 곳은 한 곳으로 정하고, `user_id`별 폴더로 나눔. 그래야 한 사람 것만 골라 지울 수 있음. 각자 PC에 따로 받아 두지 않음
- 지울 때는 그 사람 폴더와 라벨 표에서 그 사람 행을 같이 지움
- 철회는 사용자가 마이 화면에서 직접 해서 따로 연락이 오지 않음. 라벨을 붙이거나 학습하기 **전마다** `user_consents`의 최신 동의를 확인하고, 철회한 사람의 사본을 지움

### 1-4. 끝난 뒤

- 요청한 사람에게 지운 날짜와 범위를 알림 (화면으로 처리하면 완료 메일이 자동으로 감, 직접 알렸으면 1-2 "삭제 요청 행"의 마지막 문장을 실행)
- 화면에 "메일 확인 필요"가 뜨면 메일을 보내는 도중 서버나 DB에 문제가 생긴 것. 팀 Gmail 보낸편지함에서 "계정 삭제를 마쳤어요" 메일을 화면의 이메일(앞 두 글자와 도메인)과 삭제 시각으로 찾아봄
  - 갔으면 : "메일이 갔어요"를 누름. 처리 완료로 바뀌고 받는 주소를 지워서 다시 보낼 수 없음
  - 안 갔으면 : "안 갔어요, 다시 보내기"를 누름 (api.md 14-14)
- 처리한 날짜와 `user_id`만 팀 노션에 남김 (개인정보는 남기지 않음)
- **DB 백업 : 최대 30일** (12/22 결정). 배포 전에 손으로 받아 서버에 둔 백업도 받은 날부터 30일 안에 지움. 서버가 매일 새벽 4시에 백업하고 25일이 지난 `*.sql.gz`를 지움 (12/23에 켬, `infra-architecture.md` "DB 백업"). 이름이 `.sql`로 끝나는 파일은 자동으로 안 지워지니 손으로 지움
- 백업으로 DB를 되돌리면 그사이 삭제한 계정이 다시 살아남. 되돌린 뒤 팀 노션에 남긴 `user_id`를 보고 1-2를 다시 함
- **팀 Gmail의 발송 메일 : 30일** (12/22 결정). 짝꿍 초대, 비밀번호 찾기, 삭제 완료 메일에 받는 사람 이메일이 들어 있음. 보낸 날부터 30일 안에 아래 세 곳에서 모두 지움
  - 보낸편지함
  - 반송 메일 (없는 주소로 보내면 받은편지함에 옴. 여기에도 받는 사람 이메일이 있음)
  - 휴지통 (지운 메일이 더 남아 있어 따로 비움)

## 2. 백오피스 역할 지정 (담당 : 김지연)

백오피스(api.md 14장)는 `users.admin_role`로 들어감. **운영과 조회 역할은 총괄이 백오피스 > 권한 관리에서 지정, 변경, 회수함** (12/22, api.md 14-11). 바뀔 때마다 이력이 남음.  
총괄 역할은 화면에서 바꿀 수 없어서 아래 2-1대로 운영 DB에서 바꿈.

마이그레이션 16번이 예전 `is_admin = 1` 계정을 `ADMIN`으로 옮김. `is_admin` 칸은 배포 중 옛 서버와 되돌리기를 위해 남겨 두고(쓰지 않음) 다음 배포에서 지움. 배포 뒤 2-1의 "지금 역할 확인"으로 보고, 총괄만 `SUPER_ADMIN`으로 올림.

| 역할 | 누구 | 할 수 있는 것 |
|---|---|---|
| `SUPER_ADMIN` | 총괄 1명 (김지연) | 운영 전반, 역할 지정과 회수, 계정 삭제 처리, 회원과 관리자 현황 조회 |
| `ADMIN` | 운영에 필요한 사람 | 식단 사진 라벨링 등 |
| `VIEWER` | 현황만 보는 사람 | 개인을 알 수 없는 집계만 |

- 반드시 그 사람 **개인 계정**에 지정함. 공용 계정은 만들지 않음 (누가 했는지 남기려고)
- 총괄은 항상 1명만. 바꿀 때는 새 총괄을 지정하고 같은 트랜잭션에서 이전 총괄을 내림
- 지정하기 전에 그 사람에게 회원 번호를 따로 확인함. 닉네임이나 이메일이 비슷하다고 지정하지 않음
- 삭제를 접수한 관리자는 먼저 화면에서 회수하고, 삭제 요청 화면에서 따로 처리함
- 이력을 볼 수 있는 사람은 총괄뿐임. 이력은 최소 3년 보관함 (개인정보의 안전성 확보조치 기준 제5조 3항, 2026-07-01 시행본). 자동으로 지우는 기능은 없음
- 회수하면 그 사람이 이미 로그인해 있어도 다음 요청부터 막힘. 회원 계정은 그대로 둠

### 2-1. 운영 DB에서 바꾸기 (총괄 지정, 이전, 복구)

총괄이 0명이면 화면에서 되살릴 수 없으므로 DB에 접속할 수 있는 팀장(김지연)이 아래로 복구함. 화면이 총괄 인원이나 막힌 계정의 역할을 확인하라고 알릴 때도 같음.

- `admin_role`만 바꾸지 말고 버전과 이력까지 **한 트랜잭션으로** 바꿈. 버전을 안 올리면 화면에서 동시에 바꾼 것을 막지 못하고, 이력을 안 넣으면 지정일이 "기록 없음"으로 보임
- `@actor`는 이 작업을 한 사람의 `user_id`

```sql
-- 지금 역할 확인
SELECT id, nickname, admin_role, role_version, is_active FROM users WHERE admin_role IS NOT NULL;

-- 한 사람의 역할 바꾸기 (회수는 @role을 NULL로). 총괄 이전은 이전 총괄과 새 총괄을 같은 트랜잭션에서 한 번씩
START TRANSACTION;
SET @target = <user_id>, @actor = <작업한 사람 user_id>, @role = 'SUPER_ADMIN', @reason = 'ASSIGN';  -- 변경은 DUTY_CHANGE, 회수는 REVOKE
SELECT admin_role, role_version INTO @old_role, @version FROM users WHERE id = @target FOR UPDATE;
UPDATE users SET admin_role = @role, role_version = @version + 1 WHERE id = @target;
INSERT INTO admin_role_events (actor_id, target_id, old_role, new_role, reason_code, resulting_version, changed_at)
VALUES (@actor, @target, @old_role, @role, @reason, @version + 1, CONVERT_TZ(UTC_TIMESTAMP(6), '+00:00', '+09:00'));
SELECT id, admin_role, role_version FROM users WHERE id = @target;  -- 맞는지 보고
COMMIT;  -- 다르면 ROLLBACK;
```

### 2-2. 마이그레이션 24번 (역할 버전과 이력)

- 적용 : `users.role_version`(기본 0)과 `admin_role_events` 표를 더함. 기존 역할은 그대로고, 예전 지정일은 지어내지 않아서 "기록 없음"으로 보임
- 앱만 되돌릴 때 : DB는 24번 그대로 둠. 옛 앱은 새 칸과 표를 쓰지 않아서 그대로 돎
- DB까지 되돌릴 때 : `admin_role_events`가 지워져 이력을 되살릴 수 없음. 하지 않는 것이 기본이고, 꼭 해야 하면 팀장 승인을 받고 표를 먼저 따로 저장함

### 2-3. 운영진 접속기록 (마이그레이션 25번)

백오피스 > 권한 관리 > 접속기록에서 총괄이 봄 (api.md 14-13).

- **보관 : 2년 이상.** 개인정보의 안전성 확보조치 기준 제8조 1항(2026-07-01 시행본)은 접속기록을 1년 이상, 민감정보를 처리하는 시스템은 2년 이상 보관하게 함. 우리는 건강정보(개인정보 보호법 제23조의 민감정보)를 처리해서 2년 이상으로 봄
- 자동으로 지우는 기능은 없음. 2년이 지난 행을 지울지는 그때 정함. 지우기 전까지 계정을 삭제한 사람의 회원 번호와 접속 IP도 남음
- 점검 : 총괄이 월 1회, 모르는 IP와 거절(403), 결과 모름이 있는지 봄 (제안, 확정 전)
- 여기에 안 남는 것 : 목록과 검색에서 어떤 회원이 보였는지, 운영 DB에 직접 접속해서 한 일(2-1, 1-2)
- "결과 모름"은 처리 중 서버가 꺼졌거나 결과 저장만 실패한 것. 삭제나 권한 변경이면 삭제 요청과 변경 이력 화면에서 실제로 됐는지 확인함
- 변경과 삭제가 "접속기록을 남기지 못해서 처리하지 않았어요"로 막히면 DB에 문제가 있는 것. fastapi 로그의 `접속기록 저장 실패`를 봄
- 앱만 되돌릴 때 : DB는 25번 그대로 둠. 옛 앱은 이 표를 쓰지 않음 (그동안의 기록은 안 남음)
- DB까지 되돌릴 때 : 표가 지워져 기록을 되살릴 수 없음. 2-2와 같이 팀장 승인을 받고 먼저 따로 저장함

## 3. 마이그레이션 되돌리기 : 이메일 짝꿍 초대(20번), 물방울 원장(27번) (담당 : 이지희)

이메일 짝꿍 초대(api.md 8-2 이메일, 8-3b, 8-4b)는 `pairs`에 칸 3개(`invitee_user_id`, `token_hash`, `is_email_invite`, 모두 null 허용)를 더함. 되돌리기는 **앱 이미지만 되돌리기(기본)**와 **DB까지 되돌리기(예외)**가 다름. 운영 데이터를 고치거나 지우는 일(UPDATE, DELETE)은 어느 쪽이든 팀장 승인 없이 하지 않음.

### 3-1. 앱 이미지만 되돌릴 때 (기본, DB는 20번 그대로)

`cd-deploy.md`의 롤백대로 옛 버전으로 다시 배포함. 배포가 옛 이미지로 `aerich upgrade`를 돌려도 옛 이미지에 없는 20번은 건드리지 않음 ("No upgrade items found"). 새 칸은 null 허용이라 옛 앱도 그대로 돌고, 공유 링크 행(새 칸이 모두 비어 있음)은 바뀌지 않음.

옛 앱에서 생기는 일 (데이터가 깨지지는 않음)
- **메일로 보낸 링크** (`/invite#t=…`) : 옛 앱에는 8-3b, 8-4b가 없어서 열리지 않음. 새 버전을 다시 올리면 만료(7일) 전 링크는 다시 됨
- **대기 목록 다시 복사** (8-5) : 옛 앱은 이메일 초대를 `/invite/email/<랜덤>` 링크로 보여 주고 복사하게 함. 이 링크는 열리지 않음. 경로에 `/`가 있어서 옛 8-3, 8-4와 맞지 않으므로 다른 사람이 수락할 수도 없음
- **5개 상한** : 이메일 초대 PENDING도 보낸 사람의 5개에 셈. 보낸 사람은 8-6으로 취소할 수 있음
- **이메일 입력 화면** : 이메일을 보내는 화면이 옛 백엔드에 붙으면 옛 백엔드는 본문을 무시하고 공유 링크를 만듦. 화면과 백엔드를 같은 버전으로 되돌림

PENDING 이메일 초대는 **그대로 두는 것이 기본**임 (새 버전을 다시 올리면 그대로 쓸 수 있음). 남은 수는 아래로 봄. 정리(취소 처리 등)가 필요하면 방법과 범위를 팀장 승인을 받은 뒤에 함.

```sql
-- 남은 이메일 초대 (조회만)
SELECT status, COUNT(*) FROM pairs WHERE is_email_invite = 1 GROUP BY status;
```

### 3-2. DB까지 되돌릴 때 (20번 downgrade, 예외)

운영에서는 하지 않는 것이 기본임. 칸을 지우면 초대 대상과 토큰 해시가 사라져서 되살릴 수 없음. 꼭 해야 하면 팀장 승인을 받고 이 순서로 함. 아래 SQL은 모두 조회만 함.

**전제 : 1단계부터 6단계까지 `pairs`에 쓰는 앱이 하나도 돌지 않음.** 이메일 초대뿐 아니라 공유 링크 만들기, 수락, 취소도 `pairs`에 씀. 옛 이미지 fastapi도 공유 링크를 만들므로, 옛 이미지로 되돌려 둔 것만으로는 6단계의 전후 비교가 맞지 않음.

1. **`pairs`에 쓰는 앱을 멈춤** : 운영 fastapi 컨테이너(버전 상관없이)가 요청을 받지 않게 함. 멈추는 동안 서비스가 끊기므로 시간을 공지함
2. **진행 중인 트랜잭션이 끝났는지 확인** : 둘 다 봄. `SHOW PROCESSLIST`는 쿼리를 실행하지 않고 열어 둔 트랜잭션(Sleep)을 구분하지 못해서 InnoDB 트랜잭션 목록도 같이 봄
   - `SHOW FULL PROCESSLIST;` : 앱 계정의 실행 중 쿼리가 없음
   - `SELECT trx_id, trx_state, trx_started, trx_mysql_thread_id, trx_query FROM INFORMATION_SCHEMA.INNODB_TRX;` : 지금 이 조회를 하는 세션 말고 행이 없음. 있으면 끝날 때까지 기다리고 다시 봄 (오래 남으면 팀장과 상의, 임의로 KILL하지 않음)
3. **지금 적용된 마지막 마이그레이션이 20번인지 확인** : `aerich downgrade`(`-v` 없이)는 `aerich` 표의 **마지막 한 줄**을 되돌림. 마지막이 20번이 아니면(21번 이후가 있으면) 그 번호가 되돌려지므로 **여기서 멈춤**. `-v 20`은 20번과 그 뒤 번호를 모두 되돌리므로 쓰지 않음
4. **이메일 초대 행 수와 전체 행 수 기록** : 이메일 초대가 0이 아니면 **여기서 멈춤** (20번 downgrade도 같은 조건으로 스스로 멈춤, 남은 행 처리는 따로 승인). 0이면 `pairs` 전체 행 수를 적어 둠
5. **downgrade** : 옛 이미지에는 20번 파일이 없어서 20번이 들어 있는 새 버전 이미지로 일회성 컨테이너를 띄워 실행함. 아래 명령은 배포 스크립트가 쓰는 `aerich upgrade` 줄(`scripts/remote_deploy.sh`)과 compose 설정(`image: …:app-${APP_VERSION}`)을 보고 만든 **예시**이고 서버에서 실행해 본 적은 없음. 실행 전에 이미지가 새 버전으로 잡히는지 먼저 확인함
   - 확인 : `APP_VERSION=<20번이 있는 버전> docker compose config --images` 에서 fastapi 이미지 태그를 봄
   - 예시 : `APP_VERSION=<20번이 있는 버전> docker compose run --rm --no-deps fastapi uv run --no-sync aerich downgrade --yes`
   - `-d`(마이그레이션 파일 지우기)는 쓰지 않음. 개수 확인은 잠금이 없고 MySQL은 칸 삭제(DDL) 전에 트랜잭션을 자동 커밋해서, 확인과 삭제 사이의 새 쓰기는 1단계로만 막음
6. **끝난 뒤 확인** (칸이 없어졌으므로 4단계와 다른 조회를 씀) : 마지막 마이그레이션이 19번, 칸 3개가 없음, `pairs` 전체 행 수가 4단계와 같음. 확인한 뒤에 앱을 다시 띄움

```sql
-- 3단계, 6단계 : 마지막으로 적용된 마이그레이션 (3단계는 20_…, 6단계는 19_… 이어야 함)
SELECT id, version FROM aerich WHERE app = 'models' ORDER BY id DESC LIMIT 1;

-- 4단계 (downgrade 전, 칸이 있을 때) : 이메일 초대 행 수(20번 downgrade와 같은 조건, 0이어야 함)와 전체 행 수
SELECT COUNT(*) FROM pairs WHERE is_email_invite = 1 OR token_hash IS NOT NULL OR invitee_user_id IS NOT NULL;
SELECT COUNT(*) FROM pairs;

-- 6단계 (downgrade 뒤, 칸이 없을 때) : 칸 3개가 없어졌는지(0이어야 함)와 전체 행 수(4단계와 같아야 함)
SELECT COUNT(*) FROM information_schema.columns
WHERE table_schema = DATABASE() AND table_name = 'pairs'
  AND column_name IN ('invitee_user_id', 'token_hash', 'is_email_invite');
SELECT COUNT(*) FROM pairs;
```

downgrade 뒤 20번이 있는 버전을 다시 배포하면 배포가 `aerich upgrade`로 20번을 다시 적용함 (빈 칸으로 다시 생김, 지운 값은 돌아오지 않음).

### 3-3. 물방울 원장 (마이그레이션 27번)

> api.md 8-16. 27번(#614 정원이 26번을 써서 12/24 최신 develop 위에서 새로 생성)은 `drop_transactions` 표와 `challenge_checks.reward_mode` 칸을 만들고, 끝에서 그때 활성인 계정(`is_active = 1`)에 가입 보상 10개를 한 번 넣음. 아래는 테스트 전용 DB에서 확인한 내용이고 운영 서버에서 실행해 본 적은 없음 (12/24).

#### 배포
- 배포 스크립트의 `aerich upgrade`가 27번을 적용함. 따로 할 일 없음
- 마이그레이션과 컨테이너 교체 사이에 옛 앱으로 가입한 사람은 가입 보상이 빠지지만, 워커가 10분 안에 채움 (같은 키 `signup`이라 두 번 들어가지 않음)
- 배포 뒤 확인 : `SELECT COUNT(*) FROM drop_transactions WHERE source = 'SIGNUP'`이 `SELECT COUNT(*) FROM users WHERE is_active = 1`과 같은지

#### 27번이 중간에 실패했을 때
- MySQL은 DDL(`CREATE TABLE`, `ALTER TABLE`) 앞뒤로 자동 커밋함. 그래서 27번이 `RUN_IN_TRANSACTION = True`여도 한 덩어리로 되돌아가지 않음. 세 문장(표 만들기 → 칸 추가 → 가입 보상 INSERT) 중 뒤에서 실패하면 **앞에서 만든 표·칸은 남고 `aerich` 표에는 27번 기록이 없음**
- 이 상태에서 `aerich upgrade`를 다시 돌리면 `Duplicate column name 'reward_mode'`(1060)로 다시 실패함 (테스트 DB에서 재현함). 그대로 여러 번 돌려도 풀리지 않음
- 복구 (테스트 DB에서 확인함) : 앱을 옛 이미지로 둔 채 아래 조건을 **모두** 확인한 뒤에만 지우고 다시 `aerich upgrade`
  1. `SELECT version FROM aerich WHERE app = 'models' ORDER BY id DESC LIMIT 1`이 `26_20261224095501_gardens`(26번 정원) (27번 기록이 있으면 실패가 아니므로 멈춤)
  2. `SELECT COUNT(*) FROM drop_transactions`이 0 (가입 보상 INSERT는 한 문장이라 실패하면 0개. 0이 아니면 멈추고 팀과 상의)
  3. 있는 것만 지움 : `DROP TABLE drop_transactions;` (표가 있을 때), `ALTER TABLE challenge_checks DROP COLUMN reward_mode;` (칸이 있을 때)
- 가입 보상 INSERT만 실패한 경우에도 위와 같이 지우고 다시 적용함. 손으로 INSERT만 다시 넣고 `aerich` 표에 기록을 직접 넣는 방법은 쓰지 않음 (기록과 실제 상태가 어긋나기 쉬움)

#### 되돌리기
- 기본은 **앱 이미지만** 옛 버전으로 (`cd-deploy.md` 롤백). 옛 앱은 새 표·칸을 모르고, `reward_mode`는 null 허용이라 체크가 그대로 됨. 이 사이에 만든 체크는 `reward_mode`가 null이라 다시 새 버전을 올려도 보상하지 않음 (배포 전 체크와 같음)
- **27번 downgrade는 원장 표를 통째로 지움** → 가입 보상·챌린지 보상·쓴 기록이 모두 사라지고, 다시 올리면 그때 활성 계정에 가입 보상만 다시 10개 들어감 (챌린지 보상은 되살아나지 않음). `challenge_checks.reward_mode` 칸도 지워져, 배포 뒤 만든 체크는 다시 올려도 유형이 null이라 보상 대상에서 영구히 빠짐. 팀 승인 없이 하지 않음

### 3-4. 서버 정원 (마이그레이션 29번)
- `gardens`에 물 준 횟수(`water`)와 산 펫(`pets`)을 더하고, 이미 있던 정원은 나무 단계만큼 물 준 횟수를 채움. 브라우저에 있던 물방울 잔액과 나무 옆에 두지 않은 펫은 서버가 몰라서 옮기지 못함
- 되돌리기는 **앱 이미지만** 옛 버전으로. 29번 downgrade는 물 준 횟수와 산 펫을 지움. 옛 앱이 단계나 펫을 고치면 `water`, `pets`와 어긋날 수 있음 → 새 버전을 다시 올린 뒤 아래 "맞추기"를 한 번 실행
- 처음 배포할 때도 마이그레이션과 컨테이너 교체 사이에 옛 앱이 저장한 정원이 있을 수 있어, 배포 뒤 "맞추기"를 한 번 실행. 여러 번 실행해도 결과가 같음 (테스트 DB에서 확인함)

#### 맞추기 (단계와 물 준 횟수 중 높은 쪽으로, 둔 펫은 산 펫에 넣기)
`CAST`를 빼면 글자로 비교해서(`"8"`이 `"20"`보다 큼) 물 준 횟수가 줄어듦
```sql
UPDATE gardens SET water = GREATEST(water, CAST(ELT(stage + 1, 0, 4, 8, 14, 20) AS SIGNED));
UPDATE gardens SET stage = (water >= 4) + (water >= 8) + (water >= 14) + (water >= 20);
UPDATE gardens SET pets = JSON_ARRAY_APPEND(COALESCE(pets, JSON_ARRAY()), '$', pet)
WHERE pet IS NOT NULL AND NOT JSON_CONTAINS(COALESCE(pets, JSON_ARRAY()), CAST(pet AS JSON));
```

#### 29번이 중간에 실패했을 때
- 27번과 같은 이유로 앞에서 만든 칸이 남고, 다시 `aerich upgrade`를 돌리면 `Duplicate column name 'water'`로 실패함 (테스트 DB에서 재현함)
- 복구 (테스트 DB에서 확인함) : 앱을 옛 이미지로 둔 채 마지막 마이그레이션이 `28_20261224114909_game_levels.py`인지 확인하고(29번 기록이 있으면 실패가 아니므로 멈춤), **있는 칸만** 지운 뒤 다시 `aerich upgrade`. `ALTER TABLE gardens DROP COLUMN water;`, `ALTER TABLE gardens DROP COLUMN pets;` (새 앱이 뜨기 전이라 지워도 잃는 값이 없음)

### 3-5. 이용 기록 (마이그레이션 31번)
- 앱 이미지만 옛 버전으로 되돌리면, 옛 앱은 새 동의 종류 `USAGE_ANALYTICS`를 몰라서 그 동의에 답한 회원의 동의 조회(api.md 2-6)가 오류가 남. 되돌린 직후 운영 DB에서 `DELETE FROM user_consents WHERE agreement = 'USAGE_ANALYTICS';`를 실행 (선택 동의라 다시 올린 뒤 회원이 다시 켜면 됨)
- 되돌린 동안에는 백오피스에서 계정 삭제를 처리하지 않음. 옛 앱은 `usage_counts`를 지우지 않고 완료로 끝냄
- 31번 downgrade는 위 동의 행과 `usage_counts`를 모두 지움
- 이용 현황 상세(마이그레이션 32번) 이전 버전으로 되돌리면, 옛 앱은 접속기록 이름 `GET_USAGE`를 몰라서 접속기록 목록(api.md 14-13)이 오류가 남. 되돌린 직후 운영 DB에서 `UPDATE admin_access_logs SET action = 'GET_SUMMARY' WHERE action = 'GET_USAGE';`를 실행 (접속기록이라 지우지 않고 "대시보드 조회"로 바꿈. 32번 downgrade에도 들어 있음)

## 4. 서비스 종료와 기록 보관 (운영 계획, 담당 : 김지연)

> 약관 v1.2의 "서비스를 종료할 때" 문구를 지키려고 할 일임. 아직 실행하거나 서버에 설정한 것은 없음. 종료일은 팀이 정함.

### 4-1. 서비스 종료 순서

전기통신사업자 해당 여부는 확정하지 않았고, 해당한다고 보고 준비함 (안내와 신고 기한이 여기서 나옴).

| 언제 | 할 일 | 근거 |
|---|---|---|
| 종료 30일 전까지 | 회원에게 종료일과 지우는 범위를 알림. 알린 증거를 남김 | 전기통신사업법 제26조 제1항 |
| 종료 15일 전까지 | 신고 대상인지 확인하고, 대상이면 신고서와 안내 증거를 냄 | 같은 법 시행령 제33조 제1항 |
| 종료일 | 새 가입과 로그인, 쓰기를 막음. 따로 보관할 기록(4-2)을 먼저 떼어 둠 | |
| 종료일부터 5일 안 | 아래 순서로 회원 정보를 모두 지움 | 개인정보 보호법 제21조, 표준 개인정보 보호지침 제10조 |
| 지운 뒤 | 지운 날짜, 범위, 방법, 확인한 사람을 남김 (회원 개인정보는 적지 않음). 개인정보 보호책임자가 결과를 확인 | 표준 개인정보 보호지침 제10조 |

지우는 순서
1. `fastapi`, `ai-worker`를 멈춤 (지우는 동안 새 데이터가 쌓이지 않게)
2. R2의 식단 사진(`meals/` 전체)과 라벨용 사본
3. MySQL 전체. 탈퇴한 뒤 남겨 둔 기록(챌린지 제목, 체크 기록, `llm_usage_logs`)도 포함
4. Redis (작업 메시지, 인증번호 등 임시 값)
5. DB 백업, 스냅샷, 서버나 팀원 PC에 받아 둔 사본, 재학습용으로 뽑은 파일
6. 팀 Gmail의 회원 메일 (보낸편지함, 반송 메일을 포함한 받은편지함, 휴지통)
7. 저장소마다 남은 것이 0인지 다시 확인

### 4-2. 따로 보관할 기록

| 기록 | 기간 | 근거 | 지금 상태 |
|---|---|---|---|
| 접속 로그 (IP 주소, 접속 시각) | 3개월 | 통신비밀보호법 시행령 제41조 제2항 제2호 | 레포에 보관 기간 설정 없음. 3개월 보관하고 그 뒤 지우는 설정이 필요 |
| 운영진 접속기록 (누가, 언제, 어디서, 누구의 정보를, 무엇을 했는지) | 2년 이상 | 개인정보의 안전성 확보조치 기준 제8조 제1항 제2호 (민감정보를 다루는 시스템) | 기록 기능 있음 (2-3). 자동으로 지우는 기능은 없음 |

- 회원 정보와 다른 곳에 두고, 볼 수 있는 사람을 정하고, 기간이 지나면 지움
- 서비스를 종료한 뒤에도 운영진 접속기록을 2년 채워 남겨야 하는지는 확인 필요

## 5. 서버 상태 확인 (헬스 체크) (담당 : 최현영)

- `GET /api/v1/health` (api.md 15-1)가 DB와 Redis를 2초 안에 확인해서, 하나라도 안 되면 503을 줌
- fastapi 컨테이너는 이 주소를 30초마다 부르는 Docker healthcheck가 있음 (`docker-compose.yml`, `infra/docker/docker-compose.prod.yml`). 3번 연달아 실패하면 `unhealthy`
- 서버에서 확인 : `docker compose ps fastapi` (STATUS에 `healthy` / `unhealthy`), 자세한 결과는 `docker inspect --format '{{json .State.Health}}' fastapi`
- `unhealthy`여도 Docker가 컨테이너를 다시 띄우지는 않음 (restart는 꺼졌을 때만). 원인은 대개 DB나 Redis라 fastapi를 재시작하기 전에 `docker compose ps mysql redis`부터 봄
- nginx는 fastapi가 healthy가 될 때까지 기다리지 않음 : DB가 잠깐 안 될 때도 프론트 화면은 떠야 해서. 장애 알림 연결은 정해지면 여기에 적음

