---
language: ko
license: other
license_name: dinov3-license
license_link: https://ai.meta.com/resources/models-and-libraries/dinov3-license/
base_model: facebook/dinov3-vits16-pretrain-lvd1689m
pipeline_tag: image-classification
---

# food-cls-v2: 한식 18종 사진 분류

Pair n Care 서비스의 식단 기록에서 쓰는 모델. 사진 한 장을 받아 한식 18종 중 가능성이 높은 후보 5개를 돌려줌.

**비공개로 유지함.** 학습 사진의 라이선스가 확인되지 않아 학습과 데모 목적으로만 씀. 팀 밖에 공유하지 않음.

Built with DINOv3

## 쓰는 곳과 쓰면 안 되는 곳
- 후보를 보여 주고 **사용자가 직접 고르는 것**을 전제로 함. 1순위를 자동으로 확정하지 않음
- 영양값은 이 모델이 내는 값이 아님. 고른 음식의 식약처 1인분 값을 서비스가 따로 계산함
- 의학적 판단에 쓰지 않음

## 파일
| 항목 | 값 |
|---|---|
| 파일 | `linear_head.pt` (선형 헤드만. DINOv3 백본은 들어 있지 않음) |
| SHA-256 | `5e085d79e0155b21d97c467d065b839dc6d2c4ac9ee97ae5714963d6c5b02ef6` |
| 들어 있는 값 | `head`(weight, bias), `mu`, `sd`, `class_names`, `model_id`, `img_size`, `num_register_tokens`, `backbone_revision` |
| 백본 | `facebook/dinov3-vits16-pretrain-lvd1689m` (고정, 접근 승인 필요) |
| 백본 버전 | `114c1379950215c8b35dfcd4e90a5c251dde0d32` |

백본 버전이 다르면 특징이 달라질 수 있어서 위 버전으로 고정해서 씀. 파일은 `torch.load(..., weights_only=True)`로 읽음.

## 입력과 계산
1. EXIF 방향 반영 → RGB → 224×224 (bicubic) → ImageNet 평균과 표준편차로 정규화
2. 특징 = CLS + 패치 평균 (레지스터 토큰은 건너뜀)
3. (특징 - `mu`) / `sd` → 선형 헤드 → softmax → 확률 높은 순 5개

코드는 [pair2care 레포](https://github.com/AI-HealthCare-07/pair2care)의 `ai_worker/tasks/meal_classify.py`.

## 학습 데이터
- Kaggle "Korean Food Categories"에서 고른 18종 5,383장. 학습 4,306장 / 검증 538장 / 테스트 539장 (음식별 비율 유지, 시드 42)
- 사진은 이 저장소에 없음

18종: 간장게장, 갈비탕, 감자탕, 김치찌개, 냉면, 닭개장, 닭볶음탕, 된장찌개, 떡만두국, 삼계탕, 설렁탕, 수제비, 순두부찌개, 육개장, 잔치국수, 짬뽕, 칼국수, 콩나물국

## 성적 (테스트 539장)
| | 정확도 | 95% 신뢰구간 |
|---|---|---|
| 1순위 | 85.7% | 82.5~88.4% |
| 상위 5개 안 | 98.3% | 96.9~99.1% |

1순위를 가장 자주 틀리는 음식은 닭개장(56.7%)과 육개장(73.3%)이고, 서로 가장 많이 헷갈림. 음식마다 약 30장이라 음식별 숫자는 크게 흔들릴 수 있음.

## 한계
- 18종에 없는 음식도 18종 중 하나로 답함. 확률로 구분하는 힘은 AUROC 0.733이라 확률만으로는 잘 걸러지지 않음
- 테스트 사진도 학습과 같은 데이터에서 나옴. 실제 사용자가 찍은 사진에서는 더 낮을 수 있고 아직 평가하지 않음
- 사진 한 장에 음식 하나만 답함. 한 상 사진은 평가하지 않음

## 기록
- 학습: MLflow 실험 `pair2care-meal`, run `47b15de136174569974444995a8fe1e6`, `4d868953e29242ac9fd3dab736ecb9d9`
- 평가: run `d8e90d06f55341aa829d1730eb05af4a`
- 데이터 버전: `c33df177fde1023e7a3cd0489d23e41bf23c267610e50b701b43da0a3b61668e`
- 전체 표: 레포의 `docs/meal-model-evaluation.md`

## 라이선스
백본은 DINOv3 라이선스를 따름 (위 링크). 선형 헤드가 파생물인지는 라이선스에 적혀 있지 않아 같은 조건으로 봄. 저장소를 공개하거나 팀 밖에 주게 되면 라이선스 사본을 함께 넣어야 함.
