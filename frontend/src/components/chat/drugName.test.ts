import { describe, expect, it } from 'vitest'
import { splitDrugName } from './drugName'

describe('splitDrugName', () => {
  it('약 정보 답은 제품 이름만 떼고, 이어 붙이면 원래 글', () => {
    const answer = '식약처가 안내하는 겔포스엠현탁액 정보예요. 먹어도 되는지는 제가 정할 수 없어요.\n\n어디에 쓰나요\n이 약은'
    const parts = splitDrugName(answer)
    expect(parts?.[1]).toBe('겔포스엠현탁액')
    expect(parts?.join('')).toBe(answer)
  })
  it('다른 답은 그대로', () => {
    expect(splitDrugName('약은 마음대로 끊거나 양을 바꾸지 말아 주세요.')).toBeNull()
  })
})
