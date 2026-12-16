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
| 1 | 건강 정보 지우기 | `health_profiles`, `checkup_records`, `risk_predictions`, `health_logs`, `meals`, `recommendations`, `recommendation_feedbacks`, `chat_messages`(#447 머지 뒤) |
| 2 | 동의 기록 지우기 | `user_consents` |
| 3 | 계정 가리기 | `users` : `is_active = false`, 이메일을 `deleted_{user_id}@invalid`, 닉네임을 "탈퇴한 사용자"로, 생일, 지역, 방해 금지 시간 비우기 |
| 4 | 그대로 둠 | `llm_usage_logs`(비용 집계용, 질문 내용 없음), 상대에게 남는 `challenge_checks` |

- 1번부터 3번은 한 트랜잭션으로 함. `meals`를 지우기 **전에** 아래 1-3에 쓸 `meals` 행의 사진 키를 먼저 뽑아 둠
- [제안] 손으로 SQL을 치는 대신 `scripts/`에 `user_id`를 받는 삭제 스크립트를 두는 쪽이 실수가 적음 (후속)

### 1-3. 식단 사진 (R2) (담당 : 여현지)

> 여현지 작성 예정 : `meals/{user_id}/` 사진과 라벨용 사본을 지우는 순서, 동의만 철회했을 때 라벨용 사본만 지우는 방법 (meal-model-evaluation.md "사람이 라벨" 참고)

### 1-4. 끝난 뒤

- 요청한 사람에게 지운 날짜와 범위를 알림
- 처리한 날짜와 `user_id`만 팀 노션에 남김 (개인정보는 남기지 않음)
- 백업에 남은 데이터의 보관 기간은 개인정보 처리방침과 같이 정함 → 정할 것 26번
