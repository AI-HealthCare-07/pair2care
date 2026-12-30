# 인프라 아키텍처

**EC2 한 대, 컨테이너 6개, 무거운 일만 워커로**

> 작성 김지연, 12/16. 5주차 멘토링 할 일 "인프라 아키텍처 그림" (모델 서빙, 메모리, 부하 질문에 바로 답하려고).  
> 실제 배포 설정 기준 : `infra/docker/docker-compose.prod.yml`, `infra/nginx/default.conf`, `.github/workflows/deploy.yml`, `scripts/remote_deploy.sh`. 배포 방법은 [cd-deploy.md](cd-deploy.md).  
> 같은 그림을 웹 페이지로 보기 : [인프라 아키텍처](https://claude.ai/artifact/GjruPKUkigJYZVF19nr7ng)

## 한눈에
- 서버 한 대(EC2 t3.small)에 컨테이너 6개 : nginx, FastAPI, Redis, AI 워커, MySQL, certbot
- 몇 초 걸리는 작업(챗봇, 오늘의 한 가지, 결과지 OCR, 식단 분류)만 Redis Stream으로 AI 워커에 넘김. 예측은 FastAPI에서 바로 계산
- **HTTPS** : https://pair-n-care.com (Let's Encrypt, 2027-03-30까지). 옛 주소 `pairncare.kro.kr`(2027-03-16까지)로 오면 새 주소의 같은 화면으로 보냄. http로 오면 https로 넘김. 예전 IP 주소로 오면 인증서가 맞지 않아 브라우저 경고 (IP는 도메인으로 넘기기 예정)

![인프라 아키텍처](images/infra-architecture.svg)

파란 길이 몇 초 걸리는 작업, 회색은 바로 끝나는 요청과 바깥 호출, 회색 점선은 가끔만 쓰는 것. 파란 실선 ⑤는 SSE 신호(화면으로), 파란 점선 ⑥은 결과 조회(서버로). 회색 큰 점선은 도커 테두리. React 화면 파일은 도커 밖 서버 폴더에 있고 nginx가 읽어서 보냄 (6주차 멘토링 반영, 12/23).

## 서버
| 항목 | 값 |
|---|---|
| 인스턴스 | AWS EC2 t3.small (vCPU 2, 메모리 1.9GiB, 스왑 4GB) |
| 실행 | Docker Compose, 컨테이너 6개 |
| 화면 | nginx가 빌드한 화면 파일을 바로 줌 |
| 레이트 리밋 | nginx, 모두 IP당 (api.md 1장 "요청 횟수 제한") : 모든 `/api/` 초당 50번(순간 150번까지), 로그인과 비밀번호 찾기는 합쳐서 분당 30번(순간 10번), 회원가입 분당 10번(순간 20번), 짝꿍 초대 수락 분당 10번(순간 3번). 순간 허용량까지는 바로 받고, 그걸 넘으면 429 |
| DB 데이터 | 볼륨 `mysql_data` (컨테이너가 지워져도 남음) |
| Redis 임시 값 | 작업 큐와 신호 말고도 결과지 사진(최대 10분), 챗봇 질문과 답(10분), 하루 횟수 키를 잠깐 둠 |
| 식단 모델 파일 | 서버 볼륨 `ml_models` |

## 무거운 작업이 도는 길
1. FastAPI가 작업을 Redis Stream `ai:tasks`에 넣고(XADD) 바로 202와 작업 ID를 돌려줌
2. AI 워커가 컨슈머 그룹으로 가져감. 워커는 1개라 "다른 워커가 이어받음"이 아니라, 워커가 죽었다 다시 뜨면(`restart: always`) 자기 미완료 작업부터 처리하고, 그 뒤 30초마다 5분 넘게 멈춘 작업을 가져와(XAUTOCLAIM) **처음부터 다시** 처리함. 이어서 하는 게 아님
3. 결과를 DB나 Redis에 쓰고 Pub/Sub `ai:results`로 "끝남"만 알림
4. 화면이 SSE로 연결된 동안 FastAPI가 Pub/Sub를 듣고 있다가 "끝남"을 받음. 작업 줄(Stream)은 처리할 때까지 남지만 알림(Pub/Sub)은 듣고 있을 때만 받음
5. SSE(12-6)로 화면에 신호만 보냄
6. 화면이 조회 API로 결과를 가져옴. 신호를 놓쳐도 다시 봄 (챗봇과 결과지는 3초, 식단과 오늘의 한 가지는 10초마다)

- 워커는 작업을 한 번에 하나씩 처리함(`ai_worker/main.py`, `count=1`). 여러 작업이 한꺼번에 오면 뒤 작업이 기다림
- 워커는 MySQL에 결과를 저장만 하는 게 아니라 읽기도 함. 챗봇 Tool(기록 돌아보기 등)이 워커에서 DB를 직접 읽음
- 결과를 저장하고 "끝남"을 발행한 **뒤에** XACK함 → 그 전에 워커가 죽으면 다시 처리됨. 워커가 죽어서 3번 넘게 다시 배달된 작업은 실패 작업 목록 `ai:tasks:dead`로 옮김 (`ai_worker/main.py` `MAX_DELIVERIES`). LLM 호출 실패 재시도 3번(`run_with_retry`)과는 다른 숫자
- 작업 메시지 형식은 `shared/tasks.py` 한 곳
- 예측 모델(로지스틱 회귀)은 계수 JSON이라 워커로 보내지 않고 FastAPI 안에서 ms 단위로 계산

## 바깥 서비스
| 서비스 | 누가 부름 | 무엇 |
|---|---|---|
| Claude API (하이쿠) | AI 워커 | 챗봇 의도 분류와 답, 오늘의 한 가지, 결과지 OCR 보조. 의도 분류는 12/15 #427로 하이쿠(약 질문은 규칙 앞단, 2초 넘으면 규칙)로 바꿔 운영 중. REQ-LLM-006 전체는 아직 "검토 중" |
| CLOVA OCR | AI 워커 | 결과지 글자 읽기 |
| Cloudflare R2 | FastAPI 저장, AI 워커 읽기 | 식단 사진 (응답에는 10분 서명 URL) |
| Hugging Face | AI 워커 | 식단 분류 백본을 처음 받을 때만 |

## 배포
GitHub(develop, main) → Actions에서 이미지와 화면 빌드 → Docker Hub(`app-vX`, `ai-vX`) → 서버의 자체 러너가 받아서 마이그레이션 먼저 하고 컨테이너 교체. 배포는 사람이 직접 누름 ([cd-deploy.md](cd-deploy.md))

## 메모리 (12/16 오전, 요청이 거의 없을 때)
`free -m` : 메모리 1,905MB 중 1,270MB 사용, 바로 쓸 수 있는 건 635MB. 스왑 4,095MB 중 727MB 사용 중

`docker stats --no-stream`
| 컨테이너 | 메모리 | 서버 대비 |
|---|---|---|
| AI 워커 | 591MB | 31% |
| FastAPI | 307MB | 16% |
| MySQL | 77MB | 4% |
| Redis | 6MB | 0.3% |
| nginx | 5MB | 0.3% |
| certbot | 2MB | 0.1% |

- AI 워커가 가장 큼 : 식단 분류 모델(DINOv3 백본 + 선형 헤드)을 **첫 식단 작업 때** 한 번 올려 둠(`meal_runner.get_classifier`). 배포 직후엔 낮다가 첫 식단 사진에서 뜀
- Redis는 작아 보여도 결과지 사진이 최대 10분 올라가서, 결과지가 몰리면 같이 늘어남
- ai-worker `mem_limit`은 #464로 **1G** (12/16 v1.5.17 배포). 전에는 4G라 서버(1.9GiB)보다 커서 사실상 한도가 없었음. 서버 memory.peak 745MiB를 보고 정함
- 한가할 때도 스왑을 700MB 넘게 쓰지만, 스왑 사용량만으로 메모리 부족이라고 보지는 않음 (스왑 입출력과 부하 때 최대 메모리를 같이 봐야 함)
- 부하 테스트 2차(최현영, #450 LLM 모킹, #451 쓰기와 챗봇 부하)는 레이트 리밋을 끈 것(FastAPI 8000 포트로 바로)만 잼. 결과는 [load-test.md](load-test.md) (#465) : API는 20명에서도 P95 30ms 안쪽, 병목은 워커 줄(`count=1`), 식단 모델을 올린 워커 508MiB

## 남은 일
- [x] 무료 도메인 연결 + HTTPS (#463, #466, 12/16 배포)
- [x] ai-worker `mem_limit` 4G → 1G (#464)
- [x] 운영 compose 컨테이너 6개 모두 `restart: always` (#455)
- [ ] 예전 IP 주소로 오면 `https://pair-n-care.com`으로 넘기기 (지금은 인증서 경고)

## 알려진 한계, 확장 계획
- **서버 한 대** : EC2가 멈추면 서비스 전체가 멈춤
- **백업이 같은 서버에 있음** : DB 백업(아래)이 EC2 안에만 있어서, 실수로 지운 것은 되돌려도 서버가 고장 나면 같이 사라짐. [제안] 계속 운영하면 EBS 스냅샷이나 다른 저장소
- **Redis 영속성** : `appendonly` 설정과 이름 있는 볼륨이 없음. 컨테이너를 다시 만들 때 아직 처리 안 된 작업이 남는지는 확인 못 함
- **워커 늘리기** : 지금 병목은 워커 줄(`count=1`, [load-test.md](load-test.md)). 부하가 늘면 워커부터 여러 개로 (메모리 한도 1G 안에서)

## DB 백업

하루 한 번(새벽 4시) `scripts/backup_db_on_server.sh`가 서버 `~/backups`에 받고, 25일이 지난 것부터 지움. 약관은 최대 30일이라, 며칠 이어서 실패해도 고칠 시간이 있음. 배포 전에 손으로 받은 `pre-*.sql.gz`도 같은 폴더라 같이 지워짐. 보관 기간은 약관과 같게 맞춤 (12/22 결정).

> 12/23에 켬. 아래는 서버를 새로 만들 때 다시 켜는 법.

**켜기 (한 번만)**
1. 맥에서 서버로 복사
   ```
   scp -i ~/.ssh/<키 파일> scripts/backup_db_on_server.sh ubuntu@<EC2>:~/backup_db_on_server.sh
   ```
2. 서버에서 직접 한 번 돌려 "완료" 줄이 나오는지 확인
   ```
   ~/backup_db_on_server.sh
   ```
3. `timedatectl`로 서버 시간대를 보고 `crontab -e`에 한 줄 추가. UTC면 19시가 한국 새벽 4시
   ```
   0 19 * * * $HOME/backup_db_on_server.sh >> $HOME/backups/backup.log 2>&1
   ```
4. 다음 날 `tail ~/backups/backup.log`로 확인

**확인** : 실패해도 알림은 오지 않음. 배포할 때마다 `tail -3 ~/backups/backup.log`에서 어제 날짜의 "완료"를 봄. 실패가 이어지면 옛 백업도 안 지워지니 30일을 넘기기 전에 고침.

**되돌리기** : 지금 DB를 덮어쓰지 말고, 새 DB에 먼저 풀어 보고 필요한 행만 옮김.
```
docker exec mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "CREATE DATABASE restore_check CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"'
gzip -dc ~/backups/<파일>.sql.gz | docker exec -i mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot restore_check'
```
다 쓰면 `restore_check`를 지움. **백업을 되돌리면 그 뒤에 삭제를 요청한 사람의 정보도 살아나니**, 삭제 처리 기록([operations.md](operations.md) 1절)을 보고 다시 지움.
