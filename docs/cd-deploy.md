# CD : 버튼으로 배포하기 (GitHub Actions + EC2 러너)

4주차 멘토링 11번 "배포를 터미널에서 직접 하지 말고 CD까지". 맥에서 `scripts/deployment.sh`를 돌리던 걸 Actions 탭 버튼으로 바꿈

## 어떻게 도나

1. Actions → **deploy** → Run workflow에서 브랜치(develop 또는 main), fastapi 버전, ai-worker 버전, 화면 여부를 고름. 버전을 비우면 그 서비스는 안 올림
2. **build** (깃허브 컴퓨터) : 이미지를 만들어 Docker Hub에 올리고, 화면을 빌드함. Docker Hub에 **이미 있는 버전이면 빌드하지 않고 그 이미지를 그대로 씀** (롤백이 옛 이미지를 덮어쓰지 않게)
3. **deploy** (EC2 안 러너) : 먼저 지금 서버 `.env`를 검사하고(걸리면 서버 파일을 하나도 안 바꾸고 멈춤), 통과하면 compose 파일과 nginx 설정을 바꾸고, 서버 `~/project/.env`의 `APP_VERSION`, `AI_WORKER_VERSION` 줄만 고친 뒤 `scripts/remote_deploy.sh` 실행
   - `remote_deploy.sh`는 맥 수동 배포와 같은 파일 (fastapi를 바꿀 땐 새 이미지로 `aerich upgrade`를 먼저, 컨테이너 올리기, nginx 다시 만들기, `aerich upgrade` 한 번 더(첫 배포용, 이미 했으면 그냥 지나감), 이미지 정리)
   - `.env` 검사 : 운영인데 `MEAL_STORAGE`가 r2가 아니거나 R2 값 4개 중 빈 게 있거나, `R2_ENDPOINT`가 소문자 `https://호스트[:포트][/]` 모양이 아니면 멈춤 (#326, #330과 같은 규칙, 값은 출력 안 함). 줄 끝 `# 주석`과 따옴표는 앱(python-dotenv)과 같은 규칙으로 읽음
4. **notify** (깃허브 컴퓨터) : 성공, 실패, 취소를 장애 알림과 같은 디스코드 채널로 알림 (`scripts/deploy_notify.py`). 서버가 죽어도 오고, 알림을 못 보내도 배포 결과는 그대로. develop, main에서 누른 배포만 알림
   - **안 오는 경우** : 앞 배포를 기다리다가 시작도 못 하고 취소된 배포. 이때는 Actions 탭에서 확인함

러너가 EC2 안에서 깃허브에 "할 일 있어?" 하고 물어 가는 방식이라 **EC2 22번 포트를 열 필요가 없음**. API 키가 든 `.env`는 서버에만 있고 깃허브 시크릿에 올리지 않음

## 처음 한 번 설정

### 1. 저장소 시크릿과 변수 (Settings → Secrets and variables → Actions)

| 종류 | 이름 | 값 |
| --- | --- | --- |
| Secret | `DOCKERHUB_USERNAME` | Docker Hub 아이디 |
| Secret | `DOCKERHUB_TOKEN` | Docker Hub PAT (Read & Write) |
| Secret | `DISCORD_ALERT_WEBHOOK` | 디스코드 웹훅 주소. 장애 알림(`uptime.yml`)과 같이 씀. **저장소 시크릿**에 둠 (notify는 production 환경을 안 씀) |
| Variable | `DOCKER_USER` | 서버 `.env`의 `DOCKER_USER`와 같은 값 |
| Variable | `DOCKER_REPOSITORY` | 서버 `.env`의 `DOCKER_REPOSITORY`와 같은 값 |
| Variable | `SERVER_NAME` | nginx `server_name`이자 인증서 도메인 (`pair-n-care.com`) |
| Variable | `OLD_SERVER_NAME` | 새 주소로 보낼 옛 도메인. 도메인을 바꿨을 때만 넣음 (아래 "도메인 바꾸기") |

### 2. production 환경 (Settings → Environments → New environment)

- 이름 `production`, **Deployment branches**를 `Selected branches`로 하고 `develop`, `main`만 넣음
- deploy 단계가 이 환경을 씀 → 다른 브랜치에서 돌린 워크플로는 이 단계를 못 씀
- 위 1번의 Docker Hub 시크릿은 저장소 시크릿에 둠. 이 환경을 안 쓰는 build가 씀. `DISCORD_ALERT_WEBHOOK`도 notify와 `uptime.yml`이 이 환경을 안 써서 저장소 시크릿에 둠

### 3. 공개 저장소 보호 (꼭)

공개 저장소라 남이 포크해서 올린 PR의 워크플로가 우리 러너에서 돌 수 있음 → Settings → Actions → General → **Fork pull request workflows from outside collaborators**를 `Require approval for all outside collaborators`로 둠. 러너는 `deploy.yml`의 deploy 단계에서만 쓰고(라벨 `pair2care-ec2`), deploy 단계는 수동 버튼과 develop, main 브랜치에서만 돎

### 4. EC2에 러너 설치 (EC2에 SSH로 들어가서)

1. 저장소 Settings → Actions → Runners → **New self-hosted runner** → Linux, x64를 고르면 나오는 Download, Configure 명령을 `~/actions-runner`에서 차례로 실행
2. Configure의 `./config.sh` 질문에서
   - runner group : 그대로 Enter
   - name : `pair2care-ec2`
   - **labels : `pair2care-ec2`** (워크플로가 이 라벨로 찾음)
   - work folder : 그대로 Enter
3. 서비스로 등록해서 재부팅 뒤에도 돌게
   ```bash
   cd ~/actions-runner && sudo ./svc.sh install ubuntu && sudo ./svc.sh start
   ```
4. `ubuntu` 사용자가 sudo 없이 `docker`를 쓸 수 있는지 확인 (`docker ps`가 되면 됨. 지금 수동 배포도 이렇게 돌고 있음)
5. 저장소 Runners 목록에 `pair2care-ec2`가 **Idle**로 보이면 끝

## 도메인 바꾸기

순서를 지키면 옛 주소가 끊기지 않음. 옛 주소로 들어온 사람은 새 주소의 같은 화면으로 감 (`infra/nginx/old_domain.conf`)

1. 새 도메인의 A 레코드를 서버 IP로 넣음. Cloudflare면 프록시를 끔(DNS only). 켜면 모든 요청이 Cloudflare IP로 보여서 nginx의 IP별 횟수 제한에 다 같이 걸림
2. 서버에서 새 도메인 인증서만 받음. `scripts/certbot.sh`는 먼저 http 설정으로 덮어써서 https가 끊기니 운영 중에는 쓰지 않음
   ```bash
   docker run --rm -v certbot-conf:/etc/letsencrypt -v certbot-www:/var/www/certbot certbot/certbot certonly --webroot -w /var/www/certbot -d 새도메인 --agree-tos --email 운영메일 --non-interactive
   ```
3. 저장소 변수 : `SERVER_NAME`은 새 도메인, `OLD_SERVER_NAME`은 옛 도메인, `HEALTH_URL`은 새 주소
4. 서버 `~/project/.env` : `FRONTEND_BASE_URL`(초대 링크)과 `COOKIE_DOMAIN`(로그인 쿠키, 비어 있으면 그대로)을 새 도메인으로. fastapi를 다시 만들어야 반영됨
5. 배포한 뒤 로그인, 초대 링크, 옛 주소로 들어가기를 확인함. 옛 주소는 **써 본 폰**(홈 화면에 추가한 앱도)으로 확인함. 처음 여는 브라우저는 저장된 화면이 없어서 문제가 안 보임

로그인과 알림 허용, 홈 화면에 추가한 앱은 주소마다 따로라서 쓰던 사람은 새 주소에서 한 번 다시 해야 함

## 쓸 때 주의

- **맥 `deployment.sh`는 비상용으로 남김**. 맥 스크립트는 맥의 `envs/.prod.env`를 서버 `.env`에 통째로 덮어씀 → CD로 버전을 올린 뒤 맥으로 배포하면 버전 줄이 옛 값으로 돌아감. 맥으로 배포하기 전에 맥 `.prod.env`의 두 버전 줄을 서버 값과 맞춤
- `.env` 값을 바꿀 때(새 키 등)는 서버 `~/project/.env`를 직접 고침
- 실패하면 Actions 로그의 ❌ 줄을 봄
- **롤백** : 옛 버전(예 v1.5.4)을 넣고 다시 실행. 그 태그가 Docker Hub에 있으면 빌드를 건너뛰고 그 이미지로 배포함
  - 식단 모델을 바꾼 버전을 되돌릴 때는 서버 `ml_models/meal/linear_head.pt`도 그 버전의 파일로 같이 되돌림. 새 워커는 체크포인트 라벨 수가 코드의 `MODEL_CLASS_COUNT`와 다르면 모델을 쓰지 않아서 파일만 되돌리면 식단 분류가 모두 실패하고, 이미지만 되돌리면 옛 워커가 새 파일을 옛 버전 이름(`meals.model_version`)으로 기록함 (#538). 음식 판별 `food_gate.json`은 이미지에 들어 있고 분류 모델과 짝이라, 한쪽만 바뀌면 판별이 꺼짐
    - 모델 파일을 바꿀 때는 옛 파일을 `linear_head.pt.bak-<옛 버전>-<날짜>`로 백업해 둠 (예: `linear_head.pt.bak-v2-20261218`). 되돌릴 때 이 파일을 `linear_head.pt`로 되돌림
    - 모델을 되돌려도 foods에 새로 붙인 분류 라벨(v3의 9종)은 그대로 둬도 됨. 옛 모델은 옛 라벨만 내놓아서 남은 라벨이 문제 되지 않음
  - 이메일 짝꿍 초대(마이그레이션 20번) 이전 버전으로 되돌릴 때는 `operations.md` 3절을 먼저 봄. 이미지만 되돌리고 DB는 그대로 두는 것이 기본
  - 정원(`gardens`, `garden_fruits` 표) 이전 버전으로 되돌린 동안에는 백오피스에서 계정 삭제를 처리하지 않음. 옛 앱은 두 표를 지우지 않고 완료로 끝내서 정원 기록이 남음. 새 버전으로 돌아온 뒤 처리함 (#614). 미니게임 레벨(`game_levels` 표), 이용 기록(`usage_counts` 표) 이전 버전도 같음. 이용 기록 이전으로 되돌릴 때는 동의 행도 지워야 함 (`operations.md` 3-5)
- **같은 버전 번호로 고친 코드를 다시 올릴 수 없음** (이미 있으면 건너뛰므로). 새 코드는 항상 새 버전 번호로
- nginx 설정은 매번 다시 씀. `SERVER_NAME` 인증서와 TLS 설정 파일 두 개(options-ssl-nginx.conf, ssl-dhparams.pem)가 모두 비어 있지 않으면 https, 하나라도 없으면 http. 인증서는 `scripts/certbot.sh`로 받음 (kro.kr는 Let's Encrypt 주 50장 한도에 걸려서 ZeroSSL, #463)
- 화면은 빌드 결과를 그대로 복사, `aerich upgrade`는 매번 돌아도 안전함
- 서버 컨테이너를 전부 내려 둔 상태에서 배포하면 첫 배포처럼 전부 다시 뜸 (예전 `deployment.sh`와 같은 동작)
