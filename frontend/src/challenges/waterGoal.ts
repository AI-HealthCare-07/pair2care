// frontend/src/challenges/waterGoal.ts
// 물 마시기 챌린지의 하루 잔 수 (12/15 멘토링 : 모두에게 6잔 말고 몸무게에 맞게)
// 근거 : 질병관리청 국가건강정보포털 "탈수" (체중(kg) x 30(mL), 건강한 성인은 하루 1.5~2L면 충분), 식약처 "건강한 물 마시기" (한 번에 200mL)

export const CUP_ML = 200
const ML_PER_KG = 30
/** 권하는 잔 수의 범위. 위는 2L(10잔), 아래는 기본 습관 "물 6잔 마시기"와 같게 */
const MIN_RECOMMENDED = 6
const MAX_RECOMMENDED = 10
/** 몸무게가 없거나 못 불러왔을 때 */
export const DEFAULT_CUPS = 6
/** 직접 고를 수 있는 범위. 물을 줄여야 하는 사람도 있어서 권하는 범위보다 아래까지 */
export const MIN_CUPS = 1
export const MAX_CUPS = 10

export const WATER_SOURCE_URL =
  'https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=6551'

export function clampCups(value: number): number {
  return Math.min(MAX_CUPS, Math.max(MIN_CUPS, Math.round(value)))
}

/** 설문 몸무게로 권하는 하루 잔 수. 몸무게가 없으면 null */
export function recommendedCups(weightKg: unknown): number | null {
  if (typeof weightKg !== 'number' || !Number.isFinite(weightKg) || weightKg <= 0) return null
  return Math.min(MAX_RECOMMENDED, Math.max(MIN_RECOMMENDED, Math.round((weightKg * ML_PER_KG) / CUP_ML)))
}

/** 이름에 물의 양이 이미 있는지 ("물 9잔 마시기", "물 2L"). 있으면 그 양이 목표라 따로 권하지 않음. 단위는 서버 WATER_AMOUNT와 같게 */
export function hasCupsInTitle(title: string): boolean {
  return /\d\s*(?:잔|컵|밀리리터|리터|m?ℓ|㎖|㏄|(?:ml|l|cc)(?![a-z]))/i.test(title)
}
