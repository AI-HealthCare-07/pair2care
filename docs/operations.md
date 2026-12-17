# 운영 메모

> 운영 서버에서 사람이 직접 하는 일을 모아 두는 곳임. 배포 방법은 `cd-deploy.md`, 서버 구성은 `infra-architecture.md` 참고.  
> 절마다 담당을 적고, 바뀌면 그 절만 고침.

## 1. 삭제 요청 처리

탈퇴 기능은 구현하지 않고, 사용자가 삭제를 요청하면 운영 DB에서 직접 지움 (12/15 멘토링). 지우는 범위는 api.md 2-8 "탈퇴"의 처리 순서를 그대로 따름.

### 1-1. 받기 (담당 : 김지연)

- 요청한 사람이 가입한 이메일로 `users.id`를 찾음. 이메일, 이름 같은 개인정보는 이 문서와 로그, 디스코드에 남기지 않고 `user_id`로만 부름
- 짝꿍(`pairs`)과 같이 하는 챌린지(`challenges`, `challenge_participants`)가 있는지 먼저 봄. 있으면 2-8의 1번처럼 짝꿍은 `ENDED`, 챌린지는 상대가 계속할 수 있게 정리한 뒤 2번으로 넘어감

### 1-2. DB (담당 : 김지연)

**주의 : `users` 행은 지우지 않음.** `challenges`(만든 사람)와 `pairs`(요청한 사람)가 `users`에 `CASCADE`로 걸려 있어서, 행을 지우면 상대방의 챌린지와 기록까지 같이 사라짐.

| 순서 | 할 일 | 표 |
|---|---|---|
| 0 | `users` 행 잠그기 | `SELECT ... FROM users WHERE id = {user_id} FOR UPDATE` (api.md 2-8과 같음, 지우는 사이에 올라온 식단 기록이 남지 않게) |
| 1 | 건강 정보 지우기 | `health_profiles`, `checkup_records`, `risk_predictions`, `health_logs`, `meals`, `recommendations`, `recommendation_feedbacks`, `chat_messages`(#447 머지 뒤) |
| 2 | 동의 기록 지우기 | `user_consents` |
| 3 | 계정 가리기 | `users` : `is_active = false`, 이메일을 `deleted_{user_id}@invalid`, 닉네임을 "탈퇴한 사용자"로, 비밀번호 해시를 어떤 비밀번호로도 맞지 않는 값(`!`)으로, 생일을 `1900-01-01`로, 지역과 방해 금지 시간 비우기. 성별은 그대로 둠 |
| 4 | 그대로 둠 | `llm_usage_logs`(비용 집계용, 질문 내용 없음), 상대에게 남는 `challenge_checks` |

- 0번부터 3번은 한 트랜잭션으로 함. 1-3은 `user_id`만으로 사진을 찾으니 `user_id`만 적어 둠
- 계정을 가리면(`is_active = false`) 이미 로그인한 기기도 다음 요청부터 401 (토큰 갱신도 401)
- `birthday`, `gender`는 NOT NULL이라 비우면 오류가 나고 트랜잭션 전체가 되돌아감. 생일은 정해진 값으로 바꾸고, 성별은 그것만으로 사람을 알아볼 수 없어 그대로 둠
- [제안] 손으로 SQL을 치는 대신 `scripts/`에 `user_id`를 받는 삭제 스크립트를 두는 쪽이 실수가 적음 (후속)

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

- 요청한 사람에게 지운 날짜와 범위를 알림
- 처리한 날짜와 `user_id`만 팀 노션에 남김 (개인정보는 남기지 않음)
- 백업에 남은 데이터의 보관 기간은 개인정보 처리방침과 같이 정함 → 정할 것 26번
