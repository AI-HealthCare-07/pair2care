# 예측 파이프라인 흐름도 (서빙)

> 작성 최현영 · 11/25 멘토링 후속 (성은·현영). 학습·평가 흐름은 [ml/README.md](../ml/README.md) 참고, 이 문서는 **사용자 입력이 화면까지 가는 길**만 다룸.
> 규칙의 기준은 [api.md](api.md) 5장. 둘이 다르면 api.md를 따르고 이 문서를 고침.

## 개괄도
개괄도와 서비스 전체 흐름(AI 추천·식단 포함)은 [팀 흐름도 (FigJam)](https://www.figma.com/board/ShztxAQ5rNEShOWjRoOuGr)에 있음. 그림과 이 문서가 다르면 이 문서와 api.md를 따름

## 서빙 상세
마름모는 예/아니오로 갈리는 곳 (4주차 멘토링 6번). 번호(①②…)는 아래 "단계별 규칙" 표와 이어짐

```mermaid
flowchart TD
    A["S-06 설문 21문항<br/>3-1 POST health-profiles"] --> V0
    U["회원 정보<br/>성별·생년월일"] --> V
    V0{"① 형식과 범위가 맞나<br/>예: 체중 25~300"}
    V0 -- "아니오" --> E0["422 FastAPI 기본<br/>detail 배열, field 없음"]
    V0 -- "예" --> V{"① 문항 규칙에 맞나<br/>건너뛰기·성별 조건"}
    V -- "아니오" --> E1["422 SURVEY_FIELD_INVALID<br/>field 문항으로 이동"]
    V -- "예" --> P1{"② 임신 중인가"}
    P1 -- "예" --> SKP["일반 안내 PREGNANT<br/>모델 · 기준표 둘 다 안 함"]
    P1 -- "아니오" --> P2{"③ 30~69세인가"}
    P2 -- "아니오" --> SKA["일반 안내 AGE_OUT_OF_RANGE<br/>모델 안 함"]
    P2 -- "예" --> P3{"④ 그 질환 진단 '예'인가<br/>당뇨 · 고혈압 따로"}
    P3 -- "예" --> MG["관리 중 카드<br/>그 질환 모델 안 함"]
    P3 -- "아니오" --> F["입력 12개로 변환, 질환별 9개 사용<br/>features.py (학습과 같은 함수)"]
    F --> M["로지스틱 JSON<br/>sigmoid(절편 + Σ 계수 × 입력)"]
    M --> S["score = 확률 × 100 반올림"]
    S --> L{"⑤ score 구간"}
    L -- "60 이상" --> LH["HIGH"]
    L -- "30~59" --> LC["CAUTION"]
    L -- "30 미만" --> LL["LOW"]
    LH --> DB
    LC --> DB
    LL --> DB
    DB[("risk_predictions MODEL 행<br/>input_snapshot · model_version")]

    B["S-07 검진 저장<br/>최근 검진 수정 · 삭제<br/>4-1 · 4-4"] --> RE["최근 설문으로 다시 예측<br/>(위 ②부터 같은 순서)"]
    RE --> P1
    P1 -- "아니오 (기준표는 모델과 따로)" --> K1
    K1{"⑥ 쓸 수 있는 검진인가<br/>설문 날짜 1년 안<br/>또는 설문보다 늦은 검진"}
    K1 -- "아니오" --> NK["기준표 행 없음"]
    K1 -- "예" --> K2{"⑦ 기준 이상 값이 있거나<br/>그 질환 값이 다 있나"}
    K2 -- "아니오" --> NK
    K2 -- "예" --> CR[("risk_predictions<br/>CHECKUP_CRITERIA 행")]

    DB -- "input_snapshot (조회 때 계산)" --> FA["요인 상위 3개 · 건강 나이<br/>7문항 가감 나이, 10살 단위"]
    DB --> S09["S-09 위험도 결과<br/>5-2 · 5-3"]
    CR --> S09
    FA --> S09
    MG --> S09
    SKP --> S09
    SKA --> S09
    DB --> D["대시보드<br/>7-1 추이 · 7-3 요약"]

    S09 --> R1{"⑧ 바꿀 수 있는 습관인가<br/>체중 · 음주 · 흡연"}
    R1 -- "아니오" --> E2["422"]
    R1 -- "예" --> R2{"⑨ 지금 해당하는 습관인가<br/>예: 술을 마셔 본 적 있음"}
    R2 -- "아니오" --> E3["409"]
    R2 -- "예" --> R3{"⑩ 음주 빈도와 양이 맞나<br/>마시면 한 번 양 필요<br/>안 마시면 양 없음"}
    R3 -- "아니오" --> E4["409"]
    R3 -- "예" --> S10["S-10 습관 시뮬레이션<br/>5-4 같은 모델로 다시 계산, 저장 안 함"]
```
## 단계별 규칙 (요약)
| 단계 | 하는 일 | 코드 | 규칙 근거 |
|---|---|---|---|
| 입력 | 설문 저장 시 바로 예측, 검진 저장 때와 최근 검진을 수정·삭제할 때 최근 설문으로 다시 예측 (그래서 검진도 ② 임신부터 같은 순서를 거침) | `services/health_profiles.py`, `services/checkup_records.py` | api.md 3-1, 4장 |
| ① 검증 | 형식·범위 오류(예: 체중 25 미만)는 FastAPI 기본 422(`detail` 배열, `field` 없음), 건너뛰기·성별 조건 같은 문항 규칙 위반은 422 + `SURVEY_FIELD_INVALID` + `field` (12/10 400 대신 422) | `services/survey/validation.py` | api.md 3-1 |
| ②③④ 대상 고르기 | 질환마다 따로: 그 질환 진단 "예"면 그 질환만 관리 중, 임신·30~69세 밖 → 두 모델 다 안 함. 관리 중·나이 범위 밖도 기준표 판정은 하고, 임신 중은 기준표도 안 함 (#203) | `services/prediction/plan.py` | api.md 5-0 |
| 전처리 | 설문 코드 → 모델 입력 12개 (학습과 같은 함수) | `services/prediction/features.py` | survey-mapping.md |
| 모델 | 계수·평균이 든 JSON, `model_version`·`mlflow_run_id` 같이 저장 | `services/prediction/model.py` | ml/README.md |
| ⑤ 위험 단계 | 반올림한 score 기준 30/60 | `model.py` `to_level` | api.md 5-0 |
| 요인 | 조회 때 7문항 가감 나이(같은 성별 평균 기준), 0살 빼고 큰 순 3개 | `model.py` `factors` | api.md 5-0·5-3 |
| ⑥⑦ 기준표 | 설문 날짜 기준 1년 안 검진(검진일이 설문 날짜보다 늦으면 기간 상관없이 유효)·임신 아님 + 그 질환 값 중 기준 이상이 있거나 값이 다 있을 때만 같은 질환에 별도 행 (일부만 있고 정상이면 행 없음), 1년 지나면 숨김. 값마다 구간은 5-2 `checkup_bands`로 따로 (#209) | `services/prediction/criteria.py`, `views.py` | api.md 5-1·5-2 |
| ⑧⑨⑩ 시뮬레이션 | 체중·음주·흡연 밖의 필드는 422, 최근 설문에서 해당하지 않는 습관(술을 마셔 본 적 없음 등)은 409, 최근 설문과 합친 음주 빈도와 양이 안 맞으면(마시는데 양이 없음, 안 마시는데 양을 보냄) 409. 통과하면 최근 설문 값에 덮어 같은 모델로 계산, 저장 안 함 | `services/prediction/simulation.py` | api.md 5-4 |
| 화면 | "위험도 참고값", "의료 진단이 아니며 전문가 상담 필요" 안내 | 프론트 S-09·S-10 | CLAUDE.md 5장 |

## 학습 → 서빙 → 재학습 순환
학습(성은)과 서빙(현영)이 어디서 이어지고, 사용자 데이터가 어떻게 다음 모델로 돌아오는지 (4주차 멘토링 6번). 자세한 규칙은 학습 [ml/README.md](../ml/README.md), 재학습 [feedback-loop.md](feedback-loop.md)

```mermaid
flowchart LR
    subgraph T["학습 (성은 · ml/)"]
        K["국민건강영양조사<br/>2022~2024"] --> TR["train.py<br/>로지스틱 회귀"]
        TR --> CK{"계수 방향이<br/>진료지침과 맞나"}
        CK -- "아니오" --> STOP["멈춤<br/>파일 안 만듦"]
        CK -- "예" --> MF[("MLflow 기록<br/>지표 · 계수 · 원본 해시")]
    end

    MF -- "결과 확인 뒤 PR" --> J["모델 JSON<br/>model_files/ (v2)"]

    subgraph S["서빙 (현영 · app/)"]
        J --> API["FastAPI가 JSON으로 바로 계산<br/>설문 저장 · 검진 수정 때"]
        API --> RP[("risk_predictions<br/>input_snapshot · model_version")]
    end

    subgraph R["재학습 (REQ-NFR-018)"]
        RP --> AG{"모델 개선에<br/>동의했나 (최근 동의 행)"}
        CR[("checkup_records<br/>설문 앞뒤 30일 검진")] --> EX
        AG -- "아니오" --> OUT["뽑을 때 제외"]
        AG -- "예" --> EX["export_feedback.py<br/>(입력, 정답) 쌍"]
        EX --> N{"쌍이 충분한가<br/>위험 100명 + 정상 100명 이상"}
        N -- "아니오" --> KEEP
        N -- "예" --> RT["국건영 + 사용자 쌍으로<br/>다시 학습"]
        RT --> G{"기준을 모두 통과하나<br/>사용자 쌍 AUROC · 단계별 보정<br/>국건영 성적 · 계수 방향"}
        G -- "아니오" --> KEEP["지금 모델 유지"]
        G -- "예" --> NEW["새 model_version (v3…)<br/>MLflow 기록"]
    end

    NEW -- "JSON 교체 PR" --> J
    RP -. "입력 분포 감시<br/>check_input_drift" .-> RT
```

- 쌍이 모자라면 판정하지 않고 지금 모델 유지. 지금은 실제 사용자가 없어서 항상 유지 (feedback-loop.md ④)
- 서버는 학습 코드를 돌리지 않음. 바뀌는 건 `model_files/`의 JSON뿐이라, 새 버전도 PR 하나로 올리고 되돌릴 수 있음
- 예전 버전으로 계산한 행은 `model_version`과 보관한 그 버전 JSON으로 다시 보여 줌 (요인 · 건강 나이가 갑자기 바뀌지 않게, #160)

## 건강 나이 (11/25 재결정)
- 곡선 방식(#102·#110) → **자가검진 7문항 + 산식**: 실제 나이 + Σ 계수 × (내 값 − 같은 성별 평균) ÷ 나이 계수 (BMI는 17–35로 잘라서, ±15 제한 없음, 11/30) → 10살 단위. 자세한 규칙은 api.md 5-2 `health_age`
- `risk_predictions`에 저장하지 않고 5-2·5-3 조회 때 행의 `input_snapshot`으로 계산 (예전 `model_version` 행은 보관한 그 버전 JSON으로, #160)
- 새로 학습하지 않아서 과적합 걱정이 없고, 항목별로 "+5살"처럼 설명할 수 있음 (멘토 의견: 모델링 대신 산식 + 자가검진)

## 입력 분포 확인 (12/3, 멘토님 질문 "입력이 국건영과 얼마나 다른지")
- `scripts/check_input_drift.py`: 모델이 실제로 받은 값(MODEL 행 `input_snapshot.model_inputs`, 사용자마다 질환별 최근 1개)을 모델 파일의 학습 평균(국건영 집계값)과 입력별로 비교. 국건영 원본은 안 씀
- 차이 크기는 표준화 평균 차(SMD), |SMD| 0.1 이상이면 "다름". 0/1 값(성별·가족력·흡연)은 두 비율로, 나이·BMI·음주 코드는 학습 SD가 모델 파일에 없어 사용자 SD로 나눈 참고값
- 데모·테스트(@example.com)·탈퇴 계정 제외, 사용자 30명 미만이면 평균도 안 보여 줌(적은 인원의 평균으로 개인 값을 짐작하지 않게). 결과는 집계 표만
- 그 질환 모델이 안 쓰는 입력(계수 0)은 "모델 미사용" (#249 리뷰). 예전 모델 버전(v1) 행도 같이 비교함: v1·v2 학습 평균이 같음 (12/3 확인, 테스트로 지킴)
- 운영 서버는 이미지에 scripts/가 없어서 데모 시드처럼 잠깐 넣고 돌린 뒤 지움 (명령은 스크립트 docstring)
- 자동으로 막는 장치가 아니라 사람이 보는 표. "다름"이 많으면 재학습 판정(feedback-loop.md) 때 같이 봄
