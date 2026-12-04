// frontend/src/api/crisisNotice.test.ts
import { describe, expect, it } from 'vitest'
import { readCrisisNotice } from './crisisNotice'

const notice = { title: '혹시 마음이 힘드신가요?', message: '자살예방 상담전화 109', phone: '109' }

describe('readCrisisNotice (REQ-NFR-015)', () => {
  it('응답에 있으면 그대로 꺼냄', () => {
    expect(readCrisisNotice({ id: 1, crisis_notice: notice })).toEqual(notice)
  })

  it('없거나 null이거나 모양이 다르면 null', () => {
    expect(readCrisisNotice({ id: 1 })).toBeNull()
    expect(readCrisisNotice({ id: 1, crisis_notice: null })).toBeNull()
    expect(readCrisisNotice({ crisis_notice: { title: '제목만' } })).toBeNull()
    expect(readCrisisNotice(null)).toBeNull()
  })
})
