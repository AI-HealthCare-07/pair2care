# 문서 목록 (`docs/`)

> 처음이면 [00_프로젝트_정리.md](00_프로젝트_정리.md)부터 읽음. 결정이 바뀌면 그 문서부터 고침.  
> 새 문서를 추가하면 이 목록에도 한 줄 추가함.  
> 아티팩트(스프린트 보드, 기획문서, 멘토링, 특강 정리)와 Figma 링크는 [🔗 링크 모음](https://claude.ai/artifact/YQzTCo6Zb9XvCHTcxLn5cX)에 한곳으로 모음.  
> **용어 (12/14)**: 예측 점수의 화면 이름은 "위험도"에서 **"혈당 관리 지수", "혈압 관리 지수"**(두 질환을 같이 말할 땐 "관리 지수")로 바뀜. 복지부 비의료 건강관리서비스 가이드라인(2차) 20쪽 "발병위험도 등 … 다른 용어로 대체 필요"에 따름. 화면, 챗봇, API 문구와 그 문구를 적은 문서는 새 이름으로 고쳤고, 기획 문서(requirements, personas 등)와 코드 이름(`risk_predictions`, `risk_explain` 등)의 "위험도", risk는 같은 점수를 가리킴

## 📌 시작하기
| 문서 | 내용 |
|---|---|
| [00_프로젝트_정리.md](00_프로젝트_정리.md) | 프로젝트 한눈에 보기 (개요, 일정, 결정 사항) |
| [team.md](team.md) | 팀 구성, 담당 파트 |
| [setup_로컬세팅.md](setup_로컬세팅.md) | 팀원용 로컬 개발 환경 세팅 |
| [system-design.md](system-design.md) | 코드 스타일, 타입 힌트, 설계 규칙 (사람과 에이전트가 같은 모양으로 짜게, 영어) |
| [infra-architecture.md](infra-architecture.md) | 인프라 아키텍처 그림 : 서버 한 대 컨테이너 6개, 무거운 작업 길, 바깥 서비스, 배포, 메모리 (12/16) |

## 📝 기획
| 문서 | 내용 |
|---|---|
| [topic_talos.md](topic_talos.md) | 참여기업(Talos) 주제 안내 원문 |
| [evaluation.md](evaluation.md) | 참여기업 평가 항목 20개마다 우리 근거와 볼 곳 (12/28) |
| [regulation.md](regulation.md) | 의료 분야 법적 근거와 규제 (의료법 27조, 비의료 건강관리서비스 가이드라인, 웰니스 판단기준, 디지털의료제품법)와 지키는 곳 (12/30) |
| [requirements.md](requirements.md) | 요구사항 정의서 (`REQ-USER-001` 형식) |
| [wireframe.md](wireframe.md) | 와이어프레임 화면 목록 (S-01~S-27) + [Figma](https://www.figma.com/design/MFg6KUvPm3vyVEW3Xkd88M) |
| [diagrams/README.md](diagrams/README.md) | 플로우차트, 구조 그림 그리는 법 (Diagram Design 스킬, 팀 공통 색 프로필) |
| [erd.md](erd.md), [erd.dbml](erd.dbml) | ERD, 테이블 명세서, 그림은 [images/erd.png](images/erd.png) |
| [api.md](api.md) | API 명세서 (장마다 담당자, 각 API에 관련 화면, `REQ` 표기) |
| [survey-mapping.md](survey-mapping.md) | 설문 ↔ 국건영 코드 대응표 (예측 입력값 저장 규칙) |
| [variables.md](variables.md) | 예측 변수 정리 (저장 위치별, 추가 후보 근거) |
| [짝꿍챌린지_구체화_제안.md](짝꿍챌린지_구체화_제안.md) | 짝꿍 챌린지 1:N 구조 제안서 (11/19 결정 반영) |
| [personas.md](personas.md) | 가상 사용자(페르소나) 요약 |
| [personas_원문/](personas_원문/) | 팀원별 페르소나 원본 (수정하지 않음) |

## 🤖 관리 지수(위험도) 예측
| 문서 | 내용 |
|---|---|
| [prediction-story.md](prediction-story.md) | 예측 파트 한눈에 보기 — 발표, 보고서용 요약 (문제 → 모델 → 증명 → 서빙 → 재학습) |
| [model-comparison.md](model-comparison.md) | 모델 가치 분석: 단순 기준, XGBoost 비교, 그림 3장 (REQ-NFR-014) |
| [prediction-pipeline.md](prediction-pipeline.md) | 서빙 흐름: 입력 → 전처리 → 모델 → 화면, 건강 나이 |
| [feedback-loop.md](feedback-loop.md) | 사용자 데이터 재학습 설계 (REQ-NFR-018) |

## 🍚 식단 분류
| 문서 | 내용 |
|---|---|
| [meal-model-evaluation.md](meal-model-evaluation.md) | 식단 사진 분류 모델 평가: 전체와 음식별 정확도, 18종 밖 음식, 한계 (REQ-FOOD-001) |

## 💬 LLM 추천
| 문서 | 내용 |
|---|---|
| [LLM_IMPLEMENTATION.md](LLM_IMPLEMENTATION.md) | 추천 구현 : 오늘의 한 가지, 다음 끼니 생성 요청과 조회, 처리 흐름 |
| [llm-pipeline.md](llm-pipeline.md) | 추천 흐름: 오늘의 한 가지, 다음 끼니, 식단 챗봇(초안), 평가, 개선 고리 (REQ-NFR-019) |
| [chatbot-tool-contract.md](chatbot-tool-contract.md) | 챗봇 Tool 함수 모양(초안) : 서버가 채우는 인자와 LLM이 고르는 인자, ToolResult, facts 규칙, 기록 돌아보기 예시 |
| [chatbot-common-frame.md](chatbot-common-frame.md) | 챗봇 공통 틀 명세(초안) : 질문이 지나가는 10단계, 의도 분류, LLM 답 모양, 숫자 대조 범위, 코드 위치, Tool 둘일 때, 고정 문장 |

## ⚙️ 운영, 성능
| 문서 | 내용 |
|---|---|
| [load-test.md](load-test.md) | 부하 테스트 결과 (쓰기·챗봇·식단, LLM 모킹, 워커 줄 병목, 컨테이너 메모리, 다시 재는 법) |
| [operations.md](operations.md) | 운영 메모 (삭제 요청이 오면 DB와 R2에서 지우는 순서) |

## 🗓 진행 기록
| 문서 | 내용 |
|---|---|
| [mentoring/week1_사전보고.md](mentoring/week1_사전보고.md) | 1주차 멘토링 사전 보고 |
| [링크 모음 : 멘토링](https://claude.ai/artifact/YQzTCo6Zb9XvCHTcxLn5cX) | 1~6주차 멘토링 사전 보고와 결과, Talos 특강 정리 (아티팩트) |

## 🖼 이미지
- `images/` README 배너, ERD 그림 등 문서용 이미지, `images/readme/`는 README 화면 캡처 (가짜 데이터 모드)
