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

- 삭제 요청은 메일 발송에 쓰는 팀 Gmail(`pairncare@gmail.com`)로 받음. 약관과 처리방침의 안내 문구도 이 주소 (`frontend/src/auth/termsText.ts`의 `DELETION_CONTACT`, 바꾸면 두 곳 같이)
- 마이 화면의 "계정 삭제 요청"을 누르면 백오피스 목록에 쌓이고, 같은 Gmail로 `user_id`가 적힌 메일이 옴 (api.md 2-9). 로그인한 사람만 보낼 수 있음
- 끝난 뒤 알릴 이메일은 1-2의 3번(계정 가리기) **전에** 확인해 둠. 가린 뒤에는 `users`에서 찾을 수 없음
- 요청한 사람이 가입한 이메일로 `users.id`를 찾음. 이메일, 이름 같은 개인정보는 이 문서와 로그, 디스코드에 남기지 않고 `user_id`로만 부름
- 짝꿍(`pairs`)과 같이 하는 챌린지(`challenges`, `challenge_participants`)가 있는지 먼저 봄. 있으면 2-8의 1번처럼 짝꿍은 `ENDED`, 챌린지는 상대가 계속할 수 있게 정리한 뒤 2번으로 넘어감

### 1-2. DB (담당 : 김지연)

**주의 : `users` 행은 지우지 않음.** `challenges`(만든 사람)와 `pairs`(요청한 사람)가 `users`에 `CASCADE`로 걸려 있어서, 행을 지우면 상대방의 챌린지와 기록까지 같이 사라짐.

| 순서 | 할 일 | 표 |
|---|---|---|
| 0 | `users` 행 잠그기 | `SELECT ... FROM users WHERE id = {user_id} FOR UPDATE` (api.md 2-8과 같음, 지우는 사이에 올라온 식단 기록이 남지 않게) |
| 1 | 건강 정보 지우기 | `health_profiles`, `checkup_records`, `risk_predictions`, `health_logs`, `meals`, `recommendations`, `recommendation_feedbacks`, `chat_messages`(#447 머지 뒤) |
| 2 | 동의 기록과 알림 정보 지우기 | `user_consents`, `push_subscriptions`(알림 받을 브라우저, 약관 문구와 같게), `notification_settings` (#526 리뷰) |
| 3 | 계정 가리기 | `users` : `is_active = false`, 이메일을 `deleted_{user_id}@invalid`, 닉네임을 "탈퇴한 사용자"로, 비밀번호 해시를 어떤 비밀번호로도 맞지 않는 값(`!`)으로, 생일을 `1900-01-01`로, 지역과 방해 금지 시간 비우기. 성별은 그대로 둠 |
| 4 | 연결만 끊기 | `llm_usage_logs` : `user_id`, `recommendation_id`, `meal_id`를 비움 (사용량과 비용은 집계용으로 남김). `meals`를 지우기 전에 |
| 5 | 그대로 둠 | 상대에게 남는 `challenge_checks` |

- 0번부터 4번은 한 트랜잭션으로 함. 1-3은 `user_id`만으로 사진을 찾으니 `user_id`만 적어 둠
- 계정을 가리면(`is_active = false`) 이미 로그인한 기기도 다음 요청부터 401 (토큰 갱신도 401)
- `birthday`, `gender`는 NOT NULL이라 비우면 오류가 나고 트랜잭션 전체가 되돌아감. 생일은 정해진 값으로 바꾸고, 성별은 그것만으로 사람을 알아볼 수 없어 그대로 둠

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
3. 1번을 다시 실행해서 0인지 확인. 0이 아니거나 오류가 나면 2번부터 다시 함 (여러 번 실행해도 괜찮음)
4. 라벨용 사본이 있으면 그 사람 것을 모두 지움 (아래)

#### 동의만 철회했을 때

R2의 원본은 **지우지 않음**. 사용자가 자기 식단 기록에서 계속 보는 사진임. 라벨용 사본만 지우고, 다음 학습부터 뺌. 이미 학습한 모델에서는 뺄 수 없음.

#### 라벨용 사본

**지금은 사본이 없어서 할 일이 없음.** 식단 사진은 아직 모델 개선 동의 범위에 들어 있지 않음 ([meal-model-evaluation.md](meal-model-evaluation.md#확장-계획-제안) "사람이 라벨"). 사용자 사진으로 라벨을 시작하기 전에 아래를 먼저 정하고 이 칸에 적음.

- 사본을 두는 곳은 한 곳으로 정하고, `user_id`별 폴더로 나눔. 그래야 한 사람 것만 골라 지울 수 있음. 각자 PC에 따로 받아 두지 않음
- 지울 때는 그 사람 폴더와 라벨 표에서 그 사람 행을 같이 지움
- 철회는 사용자가 마이 화면에서 직접 해서 따로 연락이 오지 않음. 라벨을 붙이거나 학습하기 **전마다** `user_consents`의 최신 동의를 확인하고, 철회한 사람의 사본을 지움

### 1-4. 끝난 뒤

- 요청한 사람에게 지운 날짜와 범위를 알림 (화면으로 처리하면 완료 메일이 자동으로 감)
- 화면에 "메일 확인 필요"가 뜨면 메일을 보내는 도중 서버나 DB에 문제가 생긴 것. 팀 Gmail 보낸편지함에서 "계정 삭제를 마쳤어요" 메일을 화면의 이메일(앞 두 글자와 도메인)과 삭제 시각으로 찾아봄
  - 갔으면 : "메일이 갔어요"를 누름. 처리 완료로 바뀌고 받는 주소를 지워서 다시 보낼 수 없음
  - 안 갔으면 : "안 갔어요, 다시 보내기"를 누름 (api.md 14-14)
- 처리한 날짜와 `user_id`만 팀 노션에 남김 (개인정보는 남기지 않음)
- 백업에 남은 데이터의 보관 기간은 개인정보 처리방침과 같이 정함 → 정할 것 26번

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

### 2-2. 마이그레이션 22번 (역할 버전과 이력)

- 적용 : `users.role_version`(기본 0)과 `admin_role_events` 표를 더함. 기존 역할은 그대로고, 예전 지정일은 지어내지 않아서 "기록 없음"으로 보임
- 앱만 되돌릴 때 : DB는 22번 그대로 둠. 옛 앱은 새 칸과 표를 쓰지 않아서 그대로 돎
- DB까지 되돌릴 때 : `admin_role_events`가 지워져 이력을 되살릴 수 없음. 하지 않는 것이 기본이고, 꼭 해야 하면 팀장 승인을 받고 표를 먼저 따로 저장함

### 2-3. 운영진 접속기록 (마이그레이션 23번)

백오피스 > 권한 관리 > 접속기록에서 총괄이 봄 (api.md 14-13).

- **보관 : 2년 이상.** 개인정보의 안전성 확보조치 기준 제8조 1항(2026-07-01 시행본)은 접속기록을 1년 이상, 민감정보를 처리하는 시스템은 2년 이상 보관하게 함. 우리는 건강정보(개인정보 보호법 제23조의 민감정보)를 처리해서 2년 이상으로 봄
- 자동으로 지우는 기능은 없음. 2년이 지난 행을 지울지는 그때 정함. 지우기 전까지 계정을 삭제한 사람의 회원 번호와 접속 IP도 남음
- 점검 : 총괄이 월 1회, 모르는 IP와 거절(403), 결과 모름이 있는지 봄 (제안, 확정 전)
- 여기에 안 남는 것 : 목록과 검색에서 어떤 회원이 보였는지, 운영 DB에 직접 접속해서 한 일(2-1, 1-2)
- "결과 모름"은 처리 중 서버가 꺼졌거나 결과 저장만 실패한 것. 삭제나 권한 변경이면 삭제 요청과 변경 이력 화면에서 실제로 됐는지 확인함
- 변경과 삭제가 "접속기록을 남기지 못해서 처리하지 않았어요"로 막히면 DB에 문제가 있는 것. fastapi 로그의 `접속기록 저장 실패`를 봄
- 앱만 되돌릴 때 : DB는 23번 그대로 둠. 옛 앱은 이 표를 쓰지 않음 (그동안의 기록은 안 남음)
- DB까지 되돌릴 때 : 표가 지워져 기록을 되살릴 수 없음. 2-2와 같이 팀장 승인을 받고 먼저 따로 저장함

## 3. 이메일 짝꿍 초대 되돌리기 (마이그레이션 20번) (담당 : 이지희)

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
