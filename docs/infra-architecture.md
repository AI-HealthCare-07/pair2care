# 인프라 아키텍처 (12/16)

> 작성 김지연, 12/16. 5주차 멘토링 할 일 "인프라 아키텍처 그림" (모델 서빙, 메모리, 부하 질문에 바로 답하려고).  
> 실제 배포 설정 기준 : `infra/docker/docker-compose.prod.yml`, `infra/nginx/default.conf`, `.github/workflows/deploy.yml`, `scripts/remote_deploy.sh`. 배포 방법은 [cd-deploy.md](cd-deploy.md).  
> 같은 그림을 웹 페이지로 보기 : [인프라 아키텍처](https://claude.ai/artifact/GjruPKUkigJYZVF19nr7ng)

## 한눈에
- 서버 한 대(EC2 t3.small)에 컨테이너 6개 : nginx, FastAPI, Redis, AI 워커, MySQL, certbot
- 몇 초 걸리는 작업(챗봇, 오늘의 한 가지, 결과지 OCR, 식단 분류)만 Redis Stream으로 AI 워커에 넘김. 예측은 FastAPI에서 바로 계산
- 지금은 IP로 HTTP. 도메인을 붙이면 certbot으로 HTTPS

![인프라 아키텍처](images/infra-architecture.svg)

파란 길이 몇 초 걸리는 작업, 회색은 바로 끝나는 요청과 바깥 호출, 점선은 아직 안 쓰거나 가끔만 쓰는 것.

## 서버
| 항목 | 값 |
|---|---|
| 인스턴스 | AWS EC2 t3.small (vCPU 2, 메모리 1.9GiB, 스왑 4GB) |
| 실행 | Docker Compose, 컨테이너 6개 |
| 화면 | nginx가 빌드한 화면 파일을 바로 줌 |
| 레이트 리밋 | nginx, 모두 IP당 (api.md 1장 "요청 횟수 제한") : 모든 `/api/` 초당 50번(순간 150번까지), 로그인 분당 30번(순간 10번), 짝꿍 초대 수락 분당 10번(순간 3번). 순간 허용량까지는 바로 받고, 그걸 넘으면 429 |
| DB 데이터 | 볼륨 `mysql_data` (컨테이너가 지워져도 남음) |
| Redis 임시 값 | 작업 큐와 신호 말고도 결과지 사진(최대 10분), 챗봇 질문과 답(10분), 하루 횟수 키를 잠깐 둠 |
| 식단 모델 파일 | 서버 볼륨 `ml_models` |

## 무거운 작업이 도는 길
1. FastAPI가 작업을 Redis Stream `ai:tasks`에 넣고(XADD) 바로 202와 작업 ID를 돌려줌
2. AI 워커가 컨슈머 그룹으로 가져감. 5분 넘게 멈춘 작업은 다른 워커가 이어받음(XAUTOCLAIM)
3. 결과를 DB나 Redis에 쓰고 Pub/Sub `ai:results`로 "끝남"만 알림
4. FastAPI가 신호를 받음
5. SSE(12-6)로 화면에 신호만 보냄
6. 화면이 조회 API로 결과를 가져옴. 신호를 놓쳐도 다시 봄 (챗봇과 결과지는 3초, 식단과 오늘의 한 가지는 10초마다)

- 워커는 작업을 한 번에 하나씩 처리함(`ai_worker/main.py`, `count=1`). 여러 작업이 한꺼번에 오면 뒤 작업이 기다림
- 워커는 MySQL에 결과를 저장만 하는 게 아니라 읽기도 함. 챗봇 Tool(기록 돌아보기 등)이 워커에서 DB를 직접 읽음
- 3번 실패하면 실패 작업 목록 `ai:tasks:dead`로 옮김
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
- compose의 ai-worker `mem_limit: 4G`가 서버 메모리(1.9GiB)보다 커서 사실상 한도가 없음. 컨테이너 한도가 전부 1.86GiB로 보임
- 한가할 때도 스왑을 700MB 넘게 써서, 부하가 걸리면 메모리가 먼저 막힐 수 있음
- 부하 테스트 2차(최현영, #450 LLM 모킹, #451 쓰기와 챗봇 부하)는 레이트 리밋을 끈 것(FastAPI 8000 포트로 바로)만 잼. 결과는 [load-test.md](load-test.md) (#465) : API는 20명에서도 P95 30ms 안쪽, 병목은 워커 줄(`count=1`), 식단 모델을 올린 워커 508MiB

## 남은 일
- [ ] 무료 도메인 연결 + certbot으로 HTTPS (PWA 설치에도 필요)
- [ ] ai-worker `mem_limit` 4G → 1G (#464, 서버 memory.peak 745MiB 확인함)
- [ ] 운영 compose의 redis, nginx, certbot에 `restart: always` 넣기 (지금은 mysql, fastapi, ai-worker만 있음. EC2가 재부팅되면 안 켜짐, 시연 전)
