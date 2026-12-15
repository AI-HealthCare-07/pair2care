// S-07 결과지로 채운 뒤 "확인 필요" 칸 (화면 개선안 M03, 12/15)
//  - 위에 "확인 필요 N개"와 첫 칸으로 이동, 저장 전엔 막지 않고 한 번 더 물음 (현영 제안 : 결과지를 보고 맞다고 판단할 수도 있어서)
import type { OcrKey } from '../api/checkupOcr'
import { CHECKUP_FIELDS } from './checkupFields'

const CHECK_ORDER: OcrKey[] = ['checked_on', ...CHECKUP_FIELDS.map((field) => field.key)]

/** 화면 위에서부터 첫 번째 확인 필요 칸 (없으면 null) */
export function firstToCheck(keys: ReadonlySet<OcrKey>): OcrKey | null {
  return CHECK_ORDER.find((key) => keys.has(key)) ?? null
}

export const uncheckedConfirmText = (count: number) => `확인 안 한 칸이 ${count}개 있어요. 이대로 저장할까요?`
