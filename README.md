![Pair n Care — 만성질환 생활습관 챌린지 AI](docs/images/banner_pair-n-care.png)

<p align="center">
  <b>[오즈코딩스쿨 AI 헬스케어 7기]</b> 2026.11.16 ~ 12.30 
    <br>
   <b> 2조 -</b> 김지연, 여현지, 이지희, 장성은, 김민준, 최현영
</p>

<h2 align="center">서비스 주소 <a href="https://pair-n-care.com">pair-n-care.com</a></h2>

| 먼저 보기 | [발표 자료](https://claude.ai/artifact/E6YcBsPcrcRitkfwtfPThn) | [프로젝트 정리 (한 장)](https://claude.ai/artifact/MQVmtsgGCK2k7osnDgQtEe) | [평가 기준별 근거](docs/evaluation.md) | |
|:---|:---|:---|:---|:---|
| **기획과 설계** | [요구사항 정의서](docs/requirements.md) | [API 명세서](docs/api.md) | [ERD](docs/erd.md) | [와이어프레임](docs/wireframe.md) |
| **개발** | [인프라 구조](docs/infra-architecture.md) | [로컬 세팅](docs/setup_로컬세팅.md) | [전체 문서 목록](docs/README.md) | [링크 모음](https://claude.ai/artifact/YQzTCo6Zb9XvCHTcxLn5cX) |

# Pair n Care

**혼자 하면 작심삼일, 짝꿍과 함께하면 나의 습관.**  
혈압, 혈당이 경계에 걸렸지만 아직 병원 관리 대상은 아닌 사람을 위한 만성질환(고혈압, 당뇨) 예방 습관 챌린지 웹 서비스입니다.  
출제 기업 Talos 주제, 팀 Pair 2 Care가 기획부터 모델 학습, 풀스택 웹, AWS 배포까지 직접 만들었습니다.

> ⚠️ 관리 지수는 의료 진단이 아닌 참고값이며, 정확한 판단은 전문가와 상담해야 합니다.

---

## 💡 왜 만들었나

- 당뇨 진단을 받지 않은 30 ~ 69세 9,256명을 분석해 보니 41.7%가 이미 혈당이 경계 이상 (국민건강영양조사 2022 ~ 2024 직접 분석. 공복혈당 100 이상 또는 당화혈색소 5.7 이상, 임신부 제외)
- 경계 단계는 병원 관리 대상이 아니라서, 매일 먹고 움직이는 순간에 피드백을 줄 곳이 없음
- 혼자 세운 계획은 야근, 회식, 교대 근무에 가장 먼저 밀림

**예측 뒤에 하는 것** : 관리 지수 참고값 → 오늘의 한 가지 → 짝꿍 챌린지 → 주 1회 재설문으로 변화 확인

---

## ✨ 주요 기능

| 기능 | 내용 |
|---|---|
| 관리 지수 예측 | 검사 없이 가입 정보(성별, 나이)와 설문만으로 혈압 관리 지수, 혈당 관리 지수 참고값(고혈압, 당뇨)과 건강 나이, 위험을 올린 요인과 낮춘 요인 (국민건강영양조사로 학습한 로지스틱 회귀, XGBoost는 비교용) |
| 오늘의 한 가지 | 질병관리청 등 공인 가이드 근거 안에서만 Claude가 고르는 하루 한 가지 추천, 가드레일 규칙 8개 |
| 짝꿍 챌린지 | 동료나 가족과 "주 N회" 목표를 같이. 짝꿍에게는 닉네임, 정원, 챌린지 이름, 주간 목표 횟수, 완료 여부만 보이고 건강 수치는 안 보임 |
| 기록과 대시보드 | 집에서 잰 혈압, 혈당, 체중, 걸음 기록, 관리 지수 주차별 추이, 챌린지 달성률 |
| 식단 사진 분류 | 사진 한 장으로 한식 58종 분류(DINOv3, 테스트 1,727장에서 첫 후보 정답 90.2%, 후보 5개 안에 정답 98.9%). 사용자가 후보를 고르면 하루 기준치 대비 나트륨, 당류, 탄수화물을 보여 줌 |
| 챗봇 토닥 | 내 건강 기록, 식단, 챌린지, 관리 지수를 물어보면 기록과 정해 둔 자료 안에서만 답함. 응급 증상은 AI를 거치지 않고 119 안내 |
| 우리 정원 | 챌린지를 완료하면 받는 물방울로 나무를 키우고 펫을 모음. 짝꿍 정원도 볼 수 있음 |
| 안전 장치 | 위기 표현이면 109 안내, 혈압 180/120 이상이면 119와 재측정 안내 (규칙 기반, LLM 안 씀) |

## 📱 화면

<p align="center">
  <img src="docs/images/readme/1_home.jpg" width="160" alt="홈 : 오늘의 한 가지, 건강 나이">
  <img src="docs/images/readme/2_prediction.jpg" width="160" alt="관리 지수 결과">
  <img src="docs/images/readme/3_challenges.jpg" width="160" alt="챌린지 목록">
  <img src="docs/images/readme/4_pairs.jpg" width="160" alt="짝꿍">
  <img src="docs/images/readme/5_records.jpg" width="160" alt="기록">
</p>
<p align="center"><sub>홈 &nbsp;|&nbsp; 관리 지수 결과 &nbsp;|&nbsp; 챌린지 &nbsp;|&nbsp; 짝꿍 &nbsp;|&nbsp; 기록 (가짜 데이터 모드 화면)</sub></p>

## 🏗 기술 구조

```text
브라우저 (React + Vite PWA) → Nginx → FastAPI → MySQL
                                        └→ Redis Stream → AI 워커 (Claude 추천, 식단 분류) → 결과 저장 → SSE로 완료 알림 → 화면이 결과 조회
```

- 백엔드 : Python 3.13, FastAPI, Tortoise ORM + aerich, MySQL 8.0, Redis
- 프론트 : React, Vite, TypeScript (모바일 PWA)
- AI : scikit-learn 로지스틱 회귀 (위험 예측, XGBoost는 비교용) / Claude API + 근거 문서 (추천) / DINOv3 (식단 분류)
- 배포 : AWS EC2 + Docker Compose (팀 배포 절차는 레포 밖 팀 문서로 관리)
- 협업 : Git Flow (develop 기본, PR 리뷰 1명 승인), 커밋 전 자동 검사(하네스), CodeRabbit 리뷰
- 기술을 고른 이유와 대안 비교 : [docs/00_프로젝트_정리.md](docs/00_프로젝트_정리.md) 5장

## 📊 데이터 출처

- 관리 지수 예측 모델은 질병관리청 국민건강영양조사 제9기(2022 ~ 2024) 원시자료를 분석해 만들었습니다. 레포에는 원시자료 없이 분석 결과(회귀 계수)만 있습니다.
- 국민건강영양조사 자료는 공공누리 제4유형(출처표시, 상업적 이용금지, 변경금지)이라, 이 프로젝트는 비상업 교육 목적으로만 씁니다 (질병관리청 회신, 2026-12-14).
- 식단 사진 분류와 음식 판별 모델은 AI 허브(aihub.or.kr) ["한국 이미지(음식)"](https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=79) 데이터를 활용해 학습했습니다. 이 데이터는 한국지능정보사회진흥원의 사업결과입니다. 이 밖에 Kaggle "Korean Food Categories"와 위키미디어 공용 사진도 썼습니다. 레포에는 사진이 없습니다.

---

> 아래는 개발 환경 안내입니다. 공식 템플릿([OZ-Coding-School/AI_HealthCare_Final_Project_Template](https://github.com/OZ-Coding-School/AI_HealthCare_Final_Project_Template))을 바탕으로 합니다.

## 📂 프로젝트 구조

```text
.
├── ai_worker/          # AI 모델 추론 및 학습 관련 코드 (Worker)
│   ├── core/           # 워커 설정 및 로거
│   ├── models/         # AI 모델 파일 보관 (PyTorch 등)
│   ├── tasks/          # 실제 처리할 작업 정의
│   └── main.py         # 워커 진입점
├── app/                # FastAPI 서버 코드
│   ├── apis/           # API 라우터 (v1 버전 관리)
│   ├── core/           # 서버 설정 (pydantic-settings), DB 설정, JWT, Validator 등 핵심 기능
│   ├── dtos/           # 데이터 전송 객체 (Pydantic models)
│   ├── models/         # DB 테이블 정의
│   ├── services/       # 비즈니스 로직
│   └── main.py         # FastAPI 애플리케이션 진입점
├── docs/               # 기획, 설계, 예측, LLM 문서 (docs/README.md)
├── envs/               # 환경 변수 설정 파일 (.env)
├── frontend/           # React + Vite 화면 (PWA)
├── infra/              # 인프라 설정 관련 디렉터리
│   ├── docker/         # Docker Compose 설정 (운영용)
│   └── nginx/          # Nginx 설정 파일 (리버스 프록시)
├── ml/                 # 위험 예측 모델 학습 (국민건강영양조사)
├── scripts/            # 배포 및 CI용 쉘 스크립트
├── docker-compose.yml  # 로컬 개발용 서비스 실행 설정
└── pyproject.toml      # uv 기반 의존성 관리 설정
```

---

## ⚙️ 사전 준비 사항

- **Python**: 3.13 이상 (로컬 개발 환경용)
- **UV**: Python 패키지 매니저 ([설치 가이드](https://github.com/astral-sh/uv))
- **Docker & Docker-Compose**: 전체 서비스 실행용

---

## 🛠️ 설치 및 설정

### 1. 가상환경 구축 및 의존성 설치

`uv`를 사용하여 프로젝트에 필요한 패키지를 설치합니다.

```bash
# 의존성 설치 (가상환경 자동 생성)
uv sync

# 특정 그룹의 의존성만 설치하려는 경우
uv sync --group app  # API 서버용
uv sync --group ai   # AI 워커용
```

### 2. 환경 변수 설정

`envs/` 디렉토리에 있는 예시 파일을 복사하여 `.env` 파일을 생성합니다.
- 로컬용 
    ```bash
    cp envs/example.local.env envs/.local.env
    ```
- 배포용 
    ```bash
    cp envs/example.prod.env envs/.prod.env
    ```

생성된 `env` 파일 내의 환경변수들은 프로젝트 상황에 맞게 수정하세요.

---

## 🏃 실행 방법

### 1. 로컬 및 개발 환경

#### Docker Compose로 전체 스택 실행

모든 서비스(API, Worker, DB, Redis, Nginx)를 한 번에 실행합니다.

```bash
docker-compose up -d --build
```

실행 후 다음 주소로 접속 가능합니다:
- **API 서버**: [http://localhost/api/docs](http://localhost/api/docs) (Swagger UI)
- **Nginx**: 80 포트를 통해 API 서버로 요청을 전달합니다.

#### 로컬에서 개별 실행 (개발용)

**FastAPI 서버 실행:**
```bash
uv run uvicorn app.main:app --reload
# or
docker compose up -d --build app
```

**AI Worker 실행:**
```bash
uv run python -m ai_worker.main
# or
docker compose up -d --build ai_worker
```

### 2. EC2 배포 환경 (Production)

제공된 쉘 스크립트를 사용하여 AWS EC2 환경에 이미지를 빌드, 푸시 및 배포할 수 있습니다.

#### 사전 준비
- EC2 인스턴스 (Ubuntu 권장)
- SSH 키 페어 (`~/.ssh/` 경로에 위치)
- 도커 허브(Docker Hub) 계정 및 Personal Access Token
- 배포용 환경 변수 설정 (`envs/.prod.env`)
- 도메인 구매 (Gabia, GoDaddy, AWS Route53 등)

#### 버튼으로 배포 (CD)
Actions 탭의 **deploy** 워크플로로 배포합니다. 처음 설정과 쓰는 법은 [`docs/cd-deploy.md`](docs/cd-deploy.md)를 봐 주세요. 아래 스크립트는 비상용입니다.

#### 자동 배포 스크립트 실행
`scripts/deployment.sh`는 도커 이미지 빌드, 레포지토리 푸시, EC2 접속 및 컨테이너 실행 과정을 자동화합니다.

```bash
./scripts/deployment.sh
```
스크립트 실행 시 다음 정보를 입력해야 합니다:
1. 도커 허브 계정 정보 (Username, PAT)
2. 이미지를 업로드할 레포지토리 이름
3. 배포할 서비스 선택 (FastAPI, AI-Worker, 화면) 및 버전(Tag). 화면은 버전을 묻지 않고 빌드 결과를 EC2로 복사함 (배포하는 PC에 Node.js와 npm이 있어야 함, 스크립트가 `npm ci`, `npm run build`를 돌림)
4. SSH 키 파일명 및 EC2 IP 주소
5. https 사용여부
   - 5-1. https인 경우 도메인 추가 입력  

#### SSL(HTTPS) 설정 (Certbot)
도메인을 연결하고 HTTPS를 적용하려면 `scripts/certbot.sh`를 사용합니다.

```bash
chmod +x scripts/certbot.sh
./scripts/certbot.sh
```
1. 도메인 주소 및 이메일 입력
2. SSH 키 파일명 및 EC2 IP 주소 입력
3. Let's Encrypt를 통한 인증서 발급 및 Nginx 설정 자동 갱신 적용

---

## 🧪 테스트 및 품질 관리

제공된 스크립트를 사용하여 코드의 품질을 검증할 수 있습니다.

```bash
# 테스트 실행
./scripts/ci/run_test.sh

# 코드 포맷팅 확인 (Ruff)
./scripts/ci/code_fommatting.sh

# 정적 타입 검사 (Mypy)
./scripts/ci/check_mypy.sh
```

---

## 📝 개발 가이드

- **API 추가**: `app/apis/v1/` 아래에 새로운 라우터 파일을 생성하고 `app/apis/v1/__init__.py`에 등록하세요.
- **DB 모델 추가**: `app/models/`에 Tortoise 모델을 정의하고 `app/db/databases.py`의 `MODELS` 리스트에 추가하세요.
- **AI 로직 추가**: `ai_worker/tasks/`에 새로운 처리 로직을 작성하고 `ai_worker/main.py`에서 호출하도록 구성하세요.
