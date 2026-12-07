// frontend/src/api/predictions.mockScenarios.ts
// 가짜 예측 응답의 경우 이름. predictionsApi.ts가 가짜 데이터(predictions.mock.ts)를 정적으로 import하지 않고도
// 이름을 쓸 수 있게 따로 둔 작은 파일 (meals.mockDate.ts와 같은 이유).

export const MOCK_PREDICTION_SCENARIOS = [
  'normal', // 고혈압 주의(건강 나이 높게) · 당뇨 낮음(30세 미만 수준)
  'similar', // 고혈압 낮음(비슷한 수준, 요인 0개) · 당뇨 높음(69세 초과 수준, 요인 1개 + 예전 행의 age, years 없음)
  'health_age_null', // 건강 나이 null + 요인 years null (means_by_sex 없음·예전 모델 행) → 줄·숫자 숨김 확인
  'managed_one', // 당뇨 진단 "예" → 당뇨는 관리 중, 고혈압만 결과
  'managed_both', // 둘 다 관리 중
  'pregnant', // 일반 안내 (M04-b)
  'age_out', // 일반 안내 (M04-b)
  'failed', // 예측 실패 (행 없음 + 관리 중 없음 + skipped_reason null). "다시 계산"하면 성공 → normal 결과
  'failed_again', // 예측 실패 + "다시 계산"도 503 → 실패 화면 그대로 + 안내 문구
  'partial_failed', // 고혈압만 행이 있고 당뇨는 실패
  'checkup', // 혈압 전단계(기준표 주의) · 당뇨는 공복혈당 정상만(기준표 없음 → 당화혈색소 링크) · 대사증후군 판단 어려움
  'checkup_met', // 고혈압 기준표 높음 · 당뇨 기준표 주의 · 대사증후군 해당
  'checkup_normal_high', // 모델 둘 다 높음 + 검진 둘 다 정상 → "최근 검진 수치는 전단계 기준 아래예요…" 주의 톤 + 건강 나이 아래 회색 한 줄
  'managed_checkup', // 둘 다 관리 중 + 검진(고혈압 범위·당뇨 전단계) → 관리 중 카드에 검진 줄만, 대사증후군 해당 (#203)
  'age_out_checkup', // 나이 범위 밖 + 검진 → 일반 안내 위에 검진 카드(혈압 전단계 + 병원 권유) · 대사증후군 해당 아님
  'checkup_severe', // 185/95 매우 높음 → 모델 주의여도 "가능한 빨리 진료" 줄, 병원 권유 생략 · 당뇨 공복혈당 링크
  'checkup_one_side', // ① 수축기 125만·공복혈당 92만 → 기준표 행 없이 검진 줄 + 이완기·당화혈색소 링크
  'checkup_stale', // ② 기준표 행만(1년 넘은 검진, bands null) → 검진 줄 없음, 모델 높음 문구 그대로 + "검진 수치를 넣으면" 링크
  'compare_mixed', // S-11 뒤: 고혈압은 지난번보다 낮아짐(달라진 응답 2개) · 당뇨는 높아짐 → "지난번과 비교"에 고혈압만
  'sixties', // 만 63세 → 결과 아래 60대 안내 줄 (12/7 특강 반영)
  'no_survey', // 5-2 404
] as const

export type MockPredictionScenario = (typeof MOCK_PREDICTION_SCENARIOS)[number]
