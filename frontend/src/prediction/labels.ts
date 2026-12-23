// frontend/src/prediction/labels.ts
// S-09 화면 문구 상수. 서버는 코드값만 주고 문구는 프론트가 정함 (api.md 5-3 "feature → 화면 문구는 프론트 상수").
// 확정: 단계별 한 줄(성은 님), 요인 14개·ℹ️ 나이 안내(#107 성은 님, 술 DOWN 문구 11/25 수정), 범위 밖 건강 나이(#102 "30세 미만 / 69세 초과")

import type { BloodPressureBand, CheckupBands, Disease, Factor, GlucoseBand, MetabolicSyndrome, RiskLevel } from '../api/predictions'

/** 화면 카드 순서: Figma M04 (고혈압 → 당뇨). 서버 응답 순서(당뇨 → 고혈압)와 다름 */
export const DISEASE_ORDER: readonly Disease[] = ['HYPERTENSION', 'DIABETES']

export const DISEASE_LABEL: Record<Disease, string> = {
  HYPERTENSION: '고혈압',
  DIABETES: '당뇨',
}

/**
 * 점수 이름 (서버 display_text.py INDEX_NAME, INDEX_NAME_BY_DISEASE와 같은 글). 복지부 비의료 건강관리서비스
 * 가이드라인(2차) 20쪽 "발병위험도 등 … 다른 용어로 대체 필요"로 "위험도"를 바꿈 (12/14 팀 결정).
 * 복지부 답이 안 된다면 여기와 display_text.py만 고침. 받침 없는 이름만: 문장에 조사(가, 를, 는)가 붙어 있음
 */
export const INDEX_NAME = '관리 지수' // 두 질환을 같이 말할 때
export const INDEX_NAME_BY_DISEASE: Record<Disease, string> = {
  HYPERTENSION: '혈압 관리 지수',
  DIABETES: '혈당 관리 지수',
}

/** 단계 글자: 색만으로 구분하지 않도록 배지·게이지 라벨에 항상 같이 보여 줌 (팀장님 11/25) */
export const LEVEL_LABEL: Record<RiskLevel, string> = {
  LOW: '낮음',
  CAUTION: '주의',
  HIGH: '높음',
}

/**
 * 모델 행 카드의 단계별 한 줄.
 * LOW: 정답이 "전단계 이상"이라 LOW에도 실제 위험한 분이 섞여 있어서 "상대적으로 낮은 편" (성은 님 11/25).
 *   "지금처럼 유지해도 좋아요"는 뺌 — 흡연·과음해도 낮음이 나올 수 있어서 (12/1 검진 문구 안건 1-⑦)
 * CAUTION·HIGH: #111 리뷰에서 성은 님 확정
 */
export const LEVEL_MESSAGE: Record<RiskLevel, string> = {
  LOW: '상대적으로 낮은 편이에요',
  CAUTION: '생활습관을 조금씩 바꿔 보면 좋아요',
  HIGH: '보건소나 병원에서 한 번 확인해 보길 권해요',
}

/** 영향을 준 요인 카드 맨 아래 ℹ️ 안내 (#107, 요인 후보에서 나이를 뺀 이유) */
// 화면에 점수 숫자가 없고 이름이 관리 지수라 "점수" 대신 "관리 지수" (12/15 성은 점검)
export const AGE_IN_SCORE_NOTICE = '관리 지수에는 나이도 반영돼요. 나이는 바꿀 수 없어서 요인에서는 뺐어요'

/** 요인 줄의 "+5~9살"이 무슨 숫자인지 (#123 성은 님 제안, 11/27 범위 표시로 "정도" 추가). 숫자가 하나라도 보일 때만 ℹ️ 맨 위에 */
export const YEARS_NOTICE = '숫자는 같은 성별 평균인 사람보다 건강 나이를 몇 살 정도 높이거나 낮추는지예요'

/** S-09 "지난번과 비교" 카드 제목. 5-3 previous는 이전 설문이라 지난주가 아닐 수 있음 (12/1 성은 님) */
export const COMPARE_TITLE = '지난번과 비교'
/** 처음 계산한 결과라 지난번이 없을 때 (화면 개선안 M04, 12/15) */
export const COMPARE_FIRST_NOTE = '처음 계산한 결과라 비교할 지난번이 없어요. 다음 주간 재설문 뒤에 달라진 점을 보여 드려요'
/** 지난번과 비교 아래 "그동안 한 챌린지" (12/23). 지수가 바뀐 원인처럼 읽히지 않게 계산 기준을 같이 적음 */
export const DONE_CHALLENGES_TITLE = '그동안 한 챌린지'
export const CHALLENGE_NOT_IN_INDEX_NOTE = `${INDEX_NAME}는 챌린지 체크가 아니라 설문 답으로 계산해요`
/** 결과 화면 다음 행동 (화면 개선안 M04, 원래 이름 유지 : 성은 12/15) */
export const NEXT_ACTION_BUTTON = '건강 습관 챌린지 만들기'
/** 지수는 낮음인데 건강 나이는 실제보다 높을 때, 둘이 왜 다른지 (멘토님 질문, 성은 님 문구 12/22) */
export const LOW_BUT_OLDER_NOTE = '관리 지수는 낮은 편이지만, 같은 나이와 성별의 평균보다는 높아서 건강 나이가 높게 나왔어요'
export const METHOD_TITLE = '계산 방법'
/** 계산 방법 칸 : 병원에서 재는 건강 나이와 다르다는 설명 (12/15 성은 점검). 건강 나이는 BMI를 17~35로 잘라 계산해서 "같은" 대신 "비슷한 … 참고 나이" (CodeRabbit, 성은 리뷰) */
export const HEALTH_AGE_METHOD_NOTICE =
  '건강 나이는 같은 성별에서 체중, 음주, 흡연, 가족력이 평균인 사람과 비교해, 내 위험이 몇 살 사람과 비슷한지로 나타낸 참고 나이예요. 설문 답으로 계산해서 병원 검사로 재는 건강 나이와는 다를 수 있어요.'

/** 관리 중 카드 (진단 "예" → 예측 안 함, api.md 5-0 managed_diseases). 진단만 받고 치료는 안 받는 분도 있어서 "진료를 이어 가세요" 대신 (12/1 1-⑧). 챗봇 위험도 Tool과 같은 문장 (#321 성은 리뷰) */
export const MANAGED_TITLE = '관리 중'
export const MANAGED_MESSAGE = `이미 진단받은 질환은 ${INDEX_NAME}를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요.`

/** 질환 하나만 계산이 안 됐을 때 그 카드에 보이는 문구 */
export const MISSING_MESSAGE = `이번에는 ${INDEX_NAME}를 계산하지 못했어요`

// 예측 실패 화면 (5-5 다시 계산)
export const FAILED_TITLE = `${INDEX_NAME}를 계산하지 못했어요`
export const FAILED_MESSAGE = `설문은 저장됐고, ${INDEX_NAME} 계산만 실패했어요. 아래 버튼으로 다시 계산해 볼 수 있어요.`
export const RETRY_BUTTON = '다시 계산하기'
export const RETRY_BUSY = '계산하고 있어요'
export const RETRY_FAILED_AGAIN = '지금은 계산할 수 없어요. 잠시 후 다시 시도해 주세요.'

/**
 * 요인 문구 14개 (#107 성은 님 초안, #114에서 기준이 같은 성별 평균으로 바뀌어 체중·음주 4개 수정). 질환 소제목 아래라 질환 이름은 뺌.
 * 가족력은 질환 상관없이 "누구의 가족력"만: father_diabetes_history·father_hypertension_history → 'father'
 * 술: 안 마시는 분은 빈도 1·양 0으로 들어가 둘 다 DOWN이 나올 수 있음 → DOWN은 안 마시는 분에게도 맞는 문장으로
 *     (양 DOWN은 "한 번에"를 뺌, 빈도 DOWN은 그대로도 맞음. UP은 마시는 분만 나옴, 성은 님 11/25)
 */
const FACTOR_TEXT: Record<string, Record<Factor['direction'], string>> = {
  bmi: { UP: '체중(BMI)이 같은 성별 평균보다 높아요', DOWN: '체중(BMI)이 같은 성별 평균보다 낮아요' },
  father: { UP: '아버지 가족력이 있어요', DOWN: '아버지 가족력이 없어요' },
  mother: { UP: '어머니 가족력이 있어요', DOWN: '어머니 가족력이 없어요' },
  sibling: { UP: '형제자매 가족력이 있어요', DOWN: '형제자매 가족력이 없어요' },
  alcohol_frequency: { UP: '술 마시는 횟수가 같은 성별 평균보다 많아요', DOWN: '술 마시는 횟수가 같은 성별 평균보다 적어요' },
  alcohol_amount: { UP: '한 번에 마시는 양이 같은 성별 평균보다 많아요', DOWN: '술 마시는 양이 같은 성별 평균보다 적어요' },
  smoking_current: {
    UP: '지금 담배(궐련형 전자담배 포함)를 피워요',
    DOWN: '지금 담배(궐련형 전자담배 포함)를 피우지 않아요',
  },
}

/**
 * 가감 나이 구간 (11/27 성은 님 안건 확정, 경계는 api.md 5장): 1~4 / 5~9 / 10~19 / 20 이상.
 * 서버 years는 정수 그대로 받고 화면에서만 나눔. 서버 반올림 경계(4.5·9.5·19.5)와 구간 경계가 같아 결과가 같음.
 * 체중 0.5kg 같은 작은 변화에 숫자가 바뀌지 않게 하려는 것 (바뀌는 사람 50% → 16~18%)
 */
export type YearsRange = { min: number; max: number | null } // max null = "이상"

export function yearsRange(years: number | null | undefined): YearsRange | null {
  if (typeof years !== 'number' || !Number.isFinite(years)) return null
  const n = Math.round(Math.abs(years))
  if (n === 0) return null
  if (n <= 4) return { min: 1, max: 4 }
  if (n <= 9) return { min: 5, max: 9 }
  if (n <= 19) return { min: 10, max: 19 }
  return { min: 20, max: null }
}

/** 가감 나이 표시: 5 → "+5~9살", -2 → "−1~4살"(마이너스 기호 U+2212), 23 → "+20살 이상". null·0·숫자 아님은 null → 숨김 */
export function yearsText(years: number | null | undefined): string | null {
  const range = yearsRange(years)
  if (!range) return null
  const sign = (years as number) > 0 ? '+' : '\u2212'
  return range.max === null ? `${sign}${range.min}살 이상` : `${sign}${range.min}~${range.max}살`
}

/** 화면 읽기 프로그램용 ("+5~9살"의 "~"·"−"를 말로): "5~9살 정도 높여요" / "20살 이상 낮춰요" */
export function yearsSpoken(years: number | null | undefined): string | null {
  const range = yearsRange(years)
  if (!range) return null
  const verb = (years as number) > 0 ? '높여요' : '낮춰요'
  return range.max === null ? `${range.min}살 이상 ${verb}` : `${range.min}에서 ${range.max}살 정도 ${verb}`
}

/**
 * years가 null(또는 없음)이면 서버가 예측 때 저장한 옛 기준(남녀 합친 학습 평균) 요인을 줌 (means_by_sex 없음·예전 모델 행, api.md 5-3)
 * → 체중·음주 3개만 "같은 성별" 없이 원래 문구(#107)로. 가족력·흡연은 평균과 상관없는 문장이라 그대로 (#123 현영 님)
 */
const LEGACY_AVERAGE_TEXT: Record<string, Record<Factor['direction'], string>> = {
  bmi: { UP: '체중(BMI)이 평균보다 높아요', DOWN: '체중(BMI)이 평균보다 낮아요' },
  alcohol_frequency: { UP: '술 마시는 횟수가 평균보다 많아요', DOWN: '술 마시는 횟수가 평균보다 적어요' },
  alcohol_amount: { UP: '한 번에 마시는 양이 평균보다 많아요', DOWN: '술 마시는 양이 평균보다 적어요' },
}

const FAMILY_FEATURE = /^(father|mother|sibling)_(diabetes|hypertension)_history$/

/**
 * v1, v2 행은 일반담배만 흡연으로 셌음 → 궐련형만 쓰는 사람에게 "궐련형 포함 안 피워요"가 되지 않게 (#474 리뷰).
 * 서버 display_text._CIGARETTE_ONLY_TEXT, features.smoking_includes_heated와 같은 기준
 */
const CIGARETTE_ONLY_TEXT: Record<Factor['direction'], string> = {
  UP: '지금 일반담배를 피워요',
  DOWN: '지금 일반담배를 피우지 않아요',
}

/** 그 모델 버전의 흡연에 궐련형 전자담배가 들어가는지 (v3, 12/16부터). 버전을 모르면 지금 모델로 봄 */
export function smokingIncludesHeated(modelVersion: string | null | undefined): boolean {
  const match = /:v(\d+)$/.exec(modelVersion ?? '')
  return !match || Number(match[1]) >= 3
}

/**
 * 요인 한 개의 문구. 모르는 feature(예: #107 전에 저장된 age, sex)는 null → 화면에서 건너뜀. years 유무로 평균 기준 문구를 고름.
 * 흡연은 그 행 모델 버전 기준 (v1, v2는 일반담배만)
 */
export function factorText(factor: Factor, modelVersion?: string | null): string | null {
  const family = FAMILY_FEATURE.exec(factor.feature)
  const key = family ? family[1] : factor.feature
  if (key === 'smoking_current' && !smokingIncludesHeated(modelVersion)) return CIGARETTE_ONLY_TEXT[factor.direction]
  const sameSexBasis = typeof factor.years === 'number'
  if (!sameSexBasis && LEGACY_AVERAGE_TEXT[key]) return LEGACY_AVERAGE_TEXT[key][factor.direction]
  return FACTOR_TEXT[key]?.[factor.direction] ?? null
}

// ───── 12/4 범위: 검진 기준표 줄 · 대사증후군 · 빠진 검진 항목 → S-07 (wireframe.md S-09, api.md 5-1) ─────

/**
 * 검진 줄 문구 (api.md 5-1 "검진 줄 문구" 표, #208 성은 님). 5-2 checkup_bands 코드에 붙임 — 기준값은 서버에만.
 * "진단" 대신 "○○은 ○○ 범위예요". 혈압은 band로 한 줄, 혈당은 넣은 값마다 한 줄
 */
export const BLOOD_PRESSURE_BAND_TEXT: Record<BloodPressureBand, string> = {
  LOW: '혈압은 낮은 편이에요. 어지럼 같은 증상이 있으면 확인해 보세요',
  NORMAL: '혈압은 정상 범위예요',
  ELEVATED: '혈압은 주의혈압 범위예요',
  PRE: '혈압은 고혈압 전단계 범위예요',
  HIGH: '혈압은 고혈압 범위예요',
  SEVERE: '혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요',
}

export const GLUCOSE_BAND_TEXT: Record<'fasting_glucose' | 'hba1c', Record<GlucoseBand, string>> = {
  fasting_glucose: {
    LOW: '공복혈당은 낮은 편이에요. 어지럼이나 식은땀 같은 증상이 있으면 확인해 보세요',
    NORMAL: '공복혈당은 정상 범위예요',
    PRE: '공복혈당은 당뇨 전단계 범위예요',
    HIGH: '공복혈당은 당뇨 범위예요',
  },
  hba1c: {
    LOW: '당화혈색소는 낮게 나왔어요. 다른 수치와 같이 확인해 보세요',
    NORMAL: '당화혈색소는 정상 범위예요',
    PRE: '당화혈색소는 당뇨 전단계 범위예요',
    HIGH: '당화혈색소는 당뇨 범위예요',
  },
}

/**
 * 혈압 한 줄. 한쪽만 넣었으면 "혈압" 대신 넣은 값 이름 ("수축기 혈압은 정상 범위예요", api.md 5-1).
 * 이완기를 모르는 수축기 125도 "수축기 혈압은 주의혈압 범위예요"처럼 이름을 붙여 말함
 */
export function bloodPressureText(bp: NonNullable<CheckupBands['blood_pressure']>): string {
  const text = BLOOD_PRESSURE_BAND_TEXT[bp.band]
  if (bp.systolic_bp && bp.diastolic_bp) return text
  const name = bp.systolic_bp ? '수축기 혈압' : '이완기 혈압'
  return name + text.slice('혈압'.length)
}

/** 기준표 CAUTION·HIGH일 때 병원 확인 권유 (wireframe.md S-09). 모델 HIGH 한 줄과 같은 문장 (#157 성은 님) */
export const CHECKUP_ADVICE = '보건소나 병원에서 한 번 확인해 보길 권해요'

/**
 * 모델은 HIGH인데 그 질환 검진 기준표가 LOW(정상)일 때 단계 한 줄 (11/30 팀장님 확정, 현영 님 안).
 * 설문만으로는 실제 혈압·혈당을 몰라서 습관이 나쁘면 수치가 정상이어도 높게 나옴 → 병원 권유 대신 이 문장,
 * 배지가 '높음'이라 왜 높은지는 남김. 글자색은 빨강 대신 주의 톤 (view.ts levelMessageTone).
 * 기준표 LOW에는 주의혈압(120–129)·낮은 수치도 들어가서 "정상 범위" 대신 "전단계 기준 아래" (12/1 1-⑥)
 */
export const HIGH_MESSAGE_WITH_NORMAL_CHECKUP = '최근 검진 수치는 전단계 기준 아래예요. 다만 지금 습관이 이어지면 위험이 높아질 수 있어요'

/** 검진 기준표 행이 있는 카드에만 건강 나이 줄 아래 작은 회색 한 줄 (11/30 팀장님 확정, 건강 나이 7문항엔 가족력도 있음) */
export const HEALTH_AGE_SURVEY_ONLY_NOTE = '설문 답(체중, 습관, 가족력)으로 계산한 나이예요. 검진 수치는 안 들어가요'

/** 검진 줄 머리 (날짜 = 5-2 checkup_bands.checked_on). 날짜가 없으면 날짜 없이 */
export function checkupHeading(checkedOn: string | null): string {
  return checkedOn ? `검진 수치(${checkedOn.replaceAll('-', '.')}) 기준` : '검진 수치 기준'
}

/** 질환 카드의 S-07 링크 문구. NONE = 유효한 검진 없음, MORE = 검진은 있는데 이 질환 항목이 빠짐 */
export const CHECKUP_PROMPT_TEXT = {
  NONE: '검진 수치를 넣으면 수치로도 확인할 수 있어요',
  MORE: '검진 수치를 더 입력하면 알 수 있어요',
} as const

/** 검진을 저장하고 S-09로 오면 맨 위에 한 줄. 검진 때문에 지수가 새로 계산된 줄 알게 돼서 (6주차 멘토링) */
export const CHECKUP_SAVED_NOTICE = `검진을 저장했어요. ${INDEX_NAME}는 설문 답으로 계산해서 검진 수치로는 바뀌지 않아요`

/** 검진을 저장하고 왔을 때 안내 줄 아래 카드 (checkup/compareCheckups.ts) */
export const CHECKUP_COMPARE_TITLE = '지난 검진과 비교'

/** 설문만으로는 알 수 없는 것 (REQ-PRED-002, wireframe.md S-09). 요인 카드 아래 ℹ️ */
export const SURVEY_LIMIT_NOTICE = `${INDEX_NAME}는 설문 답으로 계산해요. 실제 혈압, 혈당 수치는 설문만으로는 알 수 없어요`

/**
 * 예측 모델을 만든 자료의 출처. 결과(S-09)와 홈 건강 나이 카드에 한 줄 (12/14 장성은 님 요청).
 * 질병관리청이 국건영 자료(공공누리 제4유형) 결과 공개 조건으로 출처 표시를 걸었고, 복지부 가이드라인도 출처를 밝히라고 함
 */
export const KNHANES_SOURCE_NOTICE = '질병관리청 국민건강영양조사(2022-2024) 결과로 계산한 참고 정보예요'

/**
 * 60대(예측할 때 만 60~69세)에게만 결과 아래 한 줄 (12/7 Talos 특강 반영, "어떤 조건에서 덜 맞는지 알리기").
 * AUROC는 구분력이라 "정확도가 낮다"가 아니라 "가려내는 힘이 약하다"로 씀 (CodeRabbit #290)
 * 근거: v2 평가 세트 60대 AUROC 당뇨 0.619 / 고혈압 0.594, 전체 0.743 / 0.722 (docs/prediction-story.md 6. 한계)
 */
// 60대 분석에서 가려내는 힘이 약할 뿐 아니라 실제보다 높게 나오는 것도 확인 → 숫자는 그대로 두고 알리기만 (12/15 성은 점검)
export const SIXTIES_NOTICE =
  '60대에서는 관리 지수로 위험이 높은 사람과 낮은 사람을 가려내는 힘이 전체보다 약하고, 관리 지수와 건강 나이가 실제보다 높게 나올 수 있어요. 참고로만 보시고, 검진 수치와 전문가 상담으로 함께 확인해 주세요'

/** 초대 링크로 들어와 가입한 사람에게 결과 맨 아래 카드 (#287, 성은 님 문구 12/7). 초대 화면을 열 때까지 남김 */
export const INVITE_CARD_TITLE = '짝꿍 초대가 와 있어요'
export const INVITE_CARD_TEXT = '수락하면 짝꿍과 함께 챌린지를 할 수 있어요'
export const INVITE_CARD_BUTTON = '초대 확인하기'

export type MetabolicStatus = MetabolicSyndrome['status']

export const METABOLIC_TITLE = '대사증후군'

/** 배지 글자 (wireframe.md: 해당 / 해당 아님 / 판단 어려움) */
export const METABOLIC_BADGE: Record<MetabolicStatus, string> = {
  MET: '해당',
  NOT_MET: '해당 아님',
  UNKNOWN: '판단 어려움',
}

/** 대사증후군 기준 이름 → 화면 이름 (서버 criteria.py의 missing 값: 기준 이름이라 입력칸 이름과 다름) */
export const METABOLIC_CRITERION_LABEL: Record<string, string> = {
  waist: '허리둘레',
  triglyceride: '중성지방',
  hdl_cholesterol: 'HDL',
  blood_pressure: '혈압',
  fasting_glucose: '공복혈당',
}

export const METABOLIC_INFO = '허리둘레, 중성지방, HDL, 혈압, 공복혈당 5개 기준 중 3개 이상이면 해당돼요'

/** 받침 있으면 "을", 없으면 "를". 한글이 아니면(HDL) "을" */
function objectParticle(word: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00
  if (code < 0 || code > 11171) return '을'
  return code % 28 === 0 ? '를' : '을'
}

/** 대사증후군 카드 문구 (Figma M04 "5개 기준 중 2개 해당. 중성지방·HDL을 넣으면 알 수 있어요") */
export function metabolicMessage(status: MetabolicStatus, metCount: number, missingLabels: string[]): string {
  const count = `5개 기준 중 ${metCount}개 해당`
  if (status === 'MET') return `${count}. ${CHECKUP_ADVICE}`
  if (status === 'NOT_MET' || missingLabels.length === 0) return count
  const names = missingLabels.join(', ')
  return `${count}. ${names}${objectParticle(names)} 넣으면 알 수 있어요`
}
