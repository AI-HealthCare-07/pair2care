# 평가 기준별 근거

> 참여기업(Talos) 평가 항목 20개마다 우리 근거와 볼 곳을 모음. 항목 원문은 [topic_talos.md](topic_talos.md).  
> 2026-12-29 기준. 숫자를 다시 재면 원래 문서와 이 표를 같이 고침.  
> 아직 재지 않았거나 가상 데이터로만 확인한 것은 그대로 적음.

| 번호 | 항목 | 근거 | 볼 곳 |
|---|---|---|---|
| 1-1 | 문제 정의 | 당뇨 진단을 받지 않은 30 ~ 69세 9,256명을 분석해 보니 41.7%가 이미 혈당이 경계 이상 (국민건강영양조사 2022 ~ 2024) | [README](../README.md), [model-comparison.md](model-comparison.md) |
| 1-2 | 요구사항 분석 | 기능과 비기능 구분, 우선순위, 상태, 담당자 | [requirements.md](requirements.md) |
| 1-3 | 기획 문서 | 화면 흐름도, 기능 정의, 데이터 흐름, ERD, API 명세 | [wireframe.md](wireframe.md), [00_프로젝트_정리.md](00_프로젝트_정리.md) 6장, [erd.md](erd.md), [api.md](api.md) |
| 2-1 | 기술 스택 | 영역마다 고른 이유와 비교한 대안 | [00_프로젝트_정리.md](00_프로젝트_정리.md) 5장 |
| 2-2 | 확장성 | AI 작업 4종이 같은 작업 줄을 쓰고, 새 작업은 종류와 처리 함수를 더하는 구조 | [shared/tasks.py](../shared/tasks.py), [ai_worker/main.py](../ai_worker/main.py) |
| 2-3 | 아키텍처 | 라우터, 서비스, 규칙, 저장소 계층 분리. 서버와 AI 워커 분리 | [system-design.md](system-design.md), [infra-architecture.md](infra-architecture.md) |
| 3-1 | 모델 성능 검증 | 학습 80, 평가 20 분리. AUROC 당뇨 0.743, 고혈압 0.722. 단순 기준 2개, XGBoost와 신뢰구간까지 비교 | [model-comparison.md](model-comparison.md), [meal-model-evaluation.md](meal-model-evaluation.md) |
| 3-2 | 비동기 추론 | 식단 사진 접수 P95 130ms, 분류 완료까지 중앙값 3.1초 (로컬, 5~20명). 요청 안에서 바로 분류하는 방식과 같은 조건으로 비교하면 사진 올리기 응답 중앙값 114ms → 61ms (47% 줄어듦, 로컬 5회, 12/28). 이 비교에서 분류가 끝날 때까지의 시간은 재지 않음 | [load-test.md](load-test.md) |
| 3-3 | 결과 일관성 | 예측은 같은 입력 100번 모두 같은 결과. LLM 추천은 10번 반복 일관성 0.99, 후보가 여럿이면 0.93 | [test_consistency.py](../app/tests/prediction/test_consistency.py), [추천 반복 결과](../ai_worker/evaluation/bench/results/bench_table_1207_105726.md) |
| 3-4 | 피드백 반영 | "별로예요"를 남긴 추천은 다음 오늘의 한 가지를 고를 때 반영함. 예측 모델은 동의한 사람의 설문과 검진을 학습용으로 뽑고, 후보 5개를 비교한 뒤, 안전 검사 8개를 모두 통과할 때만 교체함. 정답을 일부러 바꾼 가상 사용자로 돌려 보니 1,000명은 "판단 불가로 유지", 3,000명은 "교체" (12/21). 실제 사용자 피드백으로 모델을 바꾼 적은 없음 | [recommendation_runner.py](../ai_worker/tasks/recommendation_runner.py), [feedback-loop.md](feedback-loop.md), [ml/retrain.py](../ml/retrain.py) |
| 4-1 | 화면 흐름 | 설문, 관리 지수, 오늘의 한 가지, 챌린지, 추이로 이어지는 흐름 | [wireframe.md](wireframe.md) |
| 4-2 | 일관된 경험 | 하단 메뉴와 공통 컴포넌트를 모든 탭에서 같이 씀. 와이어프레임 화면 221개 | [공통 컴포넌트](../frontend/src/components/common), [Figma](https://www.figma.com/design/MFg6KUvPm3vyVEW3Xkd88M) |
| 4-3 | 메뉴 접근 | 홈에서 누르는 횟수를 앱에서 직접 셈 (12/29, 체험용 데이터). 한 번 : 관리 지수, 챌린지, 짝꿍, 건강 대시보드, 식단, 챗봇, 정원. 두 번 : 이번 주 설문, 혈압 기록, 검진 수치 입력, 챌린지 만들기 | [BottomNav.tsx](../frontend/src/components/common/BottomNav.tsx), [HomePage.tsx](../frontend/src/pages/HomePage.tsx) |
| 5-1 | API P95 3초 이내 | 운영 서버 API 12개 217ms 이하 (12/1, v1.4.1). 로컬은 동시 400명까지 53ms 이하, 실패 0건 (챗봇과 식단 제외) | [prediction-story.md](prediction-story.md) 4장, [load-test.md](load-test.md) |
| 5-2 | HTTP Method 분리 | GET 52개, POST 42개, PUT 9개, PATCH 6개, DELETE 6개 | [api.md](api.md), [라우터](../app/apis/v1) |
| 5-3 | 배포, 운영 안정성 | 12/28 v1.9.1 자동 배포 성공. 배포 직후 컨테이너 재시작 0, 오류 로그 0. 서버 밖에서 부르는 상태 확인은 12/24부터 12/29 아침까지 돌아간 20번 모두 정상 (서버, DB, Redis) | [배포 기록](https://github.com/AI-HealthCare-07/pair2care/actions/workflows/deploy.yml), [상태 확인 기록](https://github.com/AI-HealthCare-07/pair2care/actions/workflows/uptime.yml), [서비스](https://pairncare.kro.kr) |
| 5-4 | 인증, 인가 | JWT, 관리자 역할 3단계. 위조한 토큰은 401, 남의 기록은 404인지 테스트로 확인 | [security.py](../app/dependencies/security.py), [test_token_api.py](../app/tests/auth_apis/test_token_api.py), [test_health_logs_api.py](../app/tests/health_log_apis/test_health_logs_api.py) |
| 5-5 | 비동기 I/O | 비동기 API와 DB 접근, Redis 작업 줄, SSE 완료 알림. 로컬 동시 400명에서 초당 약 290건, 실패 0건. 식단 사진이 몰릴 때 다른 화면 P95는 바로 분류하는 방식 25.8ms → 지금 구조 10.3ms (60% 줄어듦, 로컬 5회, 12/28). 스레드만 써도 다른 화면은 10.0ms라, 워커로 나눈 이득은 사진 올리기 응답이 47% 줄어든 것 | [infra-architecture.md](infra-architecture.md), [load-test.md](load-test.md) |
| 6-1 | 역할 분담 | 기능마다 책임자와 함께한 사람을 문서로 정함 | [team.md](team.md) |
| 6-2 | 협업 도구 | 머지한 PR 663개 중 631개 승인, 커밋 전 검사와 CI, 스프린트 보드로 일정 관리. 이슈부터 머지까지 한 사례 : 초대를 취소할 때 그사이 수락됐으면 짝꿍이 해제되던 문제를 이슈로 남김 → 서버를 고친 PR 335는 2명 승인 뒤 머지 → 화면을 고친 PR 338은 리뷰를 받아 3번 고치고 승인 뒤 머지 | [이슈 306](https://github.com/AI-HealthCare-07/pair2care/issues/306), [PR 335](https://github.com/AI-HealthCare-07/pair2care/pull/335), [PR 338](https://github.com/AI-HealthCare-07/pair2care/pull/338), [머지한 PR](https://github.com/AI-HealthCare-07/pair2care/pulls?q=is%3Apr+is%3Amerged), [checks.yml](../.github/workflows/checks.yml), [스프린트 보드](https://claude.ai/artifact/EToXiUFZwfQ38Lc1KVqVNZ) |
