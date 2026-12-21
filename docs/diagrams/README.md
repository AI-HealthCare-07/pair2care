# 플로우차트, 구조 그림 그리기 (Diagram Design)

> 작성 김지연, 12/16. 5주차 멘토링 할 일 16번 "플로우차트 Diagram Design으로" (팀 전체, 각자 자기 기능).  
> 스킬 소개 : [diagramdesign.dev](https://diagramdesign.dev/)

모두 같은 색, 같은 글꼴로 그리려고 스킬 스타일을 `pair2care` 프로필 하나로 맞춤. 색은 앱 화면(`frontend/src` CSS 변수)과 같음.

## 색
| 역할 | 색 | 쓰는 곳 |
|---|---|---|
| 바탕 `paper` | `#ffffff` | 그림 바탕, 기본 칸 |
| 보조 바탕 `paper-2` | `#f4f5fc` | 묶음 칸 (앱 배경색) |
| 글자, 선 `ink` | `#141a40` | 칸 이름, 기본 테두리 |
| 보조 `muted` | `#575d7c` | 설명 글, 기본 화살표 |
| 강조 `accent` | `#5b5be8` | 그림마다 핵심 1~2칸만 (앱 보라) |
| 강조 채움 `accent-tint` | `#eef0ff` | 강조 칸 안쪽 |
| 바깥 호출 `link` | `#1e3bd6` | API, 바깥 서비스 화살표 (앱 파랑) |
| 멈춤, 오류 `danger` | `#b3261e` | 멈추거나 실패한 칸의 테두리만 (안쪽 채움은 그대로, 앱 오류색) |

- 대비 확인함 : 강조 보라 글자가 흰 바탕 5.1:1, 강조 칸 안 4.5:1. 멈춤 빨강은 흰 바탕 6.5:1. 나머지는 5.7:1 이상
- 제목과 설명 글은 세리프 대신 Geist와 Noto Sans KR

## 처음 한 번 설치 (각자)
1. 스킬 설치 (Claude Code, Codex 등에 같이 깔림)
   ```bash
   npx skills add cathrynlavery/diagram-design
   ```
   설치 범위는 Global, 방식은 Symlink 추천. 보안 검사에서 Snyk "Medium"이 뜨는데, 버그 신고 기능(`report_issue.py`)이 깃허브 이슈 글을 읽는다는 경고라 그림 그리기와는 상관없음. 그 기능은 안 씀
2. Claude Code에서 안 보이면 연결 하나 추가
   ```bash
   ln -s ~/.agents/skills/diagram-design ~/.claude/skills/diagram-design
   ```
3. 우리 프로필을 프로필 폴더에 복사 (레포 루트에서)
   ```bash
   mkdir -p ~/.diagram-design/profiles && cp docs/diagrams/pair2care-profile.md ~/.diagram-design/profiles/pair2care.md
   ```

레포 루트의 `.diagram-design` 파일(`profile: pair2care`)이 이 프로필을 가리켜서, 이 레포에서 그리면 자동으로 우리 색이 적용됨. 복사를 안 하면 스킬이 "pair2care 프로필이 없다"고 물어봄.

## 그릴 때
- 에이전트에게 "`/diagram-design` 로 챗봇 질문 흐름 플로우차트 그려 줘"처럼 한 문장으로 요청
- 결과는 HTML 한 파일. `docs/diagrams/<기능>-flow.html`로 저장
- 그림 하나에 칸 9개, 화살표 12개 넘으면 두 장으로 나눔 (스킬 규칙)
- 판단은 마름모, 갈래 선에 조건 적기, 예외 흐름도 넣기
- 챗봇 의도 분류 칸은 하이쿠로 (12/15 #427 운영 기준)

## 그린 그림
- [service-flow.html](service-flow.html) : 서비스 전체 흐름 (가입부터 기록이 다음 추천으로 돌아가는 고리까지, 예시)
- [chatbot-flow.html](chatbot-flow.html) : 챗봇 답이 나오는 흐름 (검사 네 곳과 멈출 때 정해진 답, `ai_worker/chatbot/pipeline.py` 기준)
- [meal-flow.html](meal-flow.html) : 식단 사진 기록 흐름 (사진 점검, 저장과 작업 넣기, 분류, 후보 고르기, 직접 고르기(예정), api.md 10장 기준)
- [ocr-flow.html](ocr-flow.html) : 건강검진 결과지 인식 흐름 (10분만 맡기기, PDF와 CLOVA 갈래, 개인정보 가리기, 숫자 대조, api.md 4-6 기준)
- [prediction-flow.html](prediction-flow.html) : 관리 지수 예측 흐름 (임신, 모델 대상 판단, 로지스틱 계산, 검진 기준표 판정, 한 번에 저장과 다시 계산, api.md 5-0·5-1·5-5 기준)
- [model-lifecycle-flow.html](model-lifecycle-flow.html) : 관리 지수 모델이 만들어지고 바뀌는 흐름 (국건영 학습과 계수 방향 확인, 모델 파일과 허깅페이스 보관, 서버 계산, 사용자 데이터로 비교해 바꿀지 판정, ml/README.md, feedback-loop.md 기준)

## 프로필을 바꿀 때
`docs/diagrams/pair2care-profile.md`를 고치는 PR을 올리고, 머지되면 각자 3번 복사를 다시 함.
