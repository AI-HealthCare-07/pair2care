import { describe, expect, it } from 'vitest'
import { manageActions } from './manage'

const base = { isOwner: true, hasOthers: false, isOver: false, checkCount: 0 }

describe('manageActions', () => {
  it('삭제 API가 들어오기 전엔 삭제 버튼 없이 끝내기만 (12/15)', () => {
    expect(manageActions(base)).toEqual({ canEnd: true, canDelete: false })
  })

  it('혼자이고 기록이 없으면 끝내기와 삭제 둘 다', () => {
    expect(manageActions(base, true)).toEqual({ canEnd: true, canDelete: true })
  })

  it('기록이 있으면 끝내기만', () => {
    expect(manageActions({ ...base, checkCount: 3 }, true)).toEqual({ canEnd: true, canDelete: false })
  })

  it('같이 하는 사람이 있거나 호스트가 아니면 둘 다 없음', () => {
    expect(manageActions({ ...base, hasOthers: true }, true)).toEqual({ canEnd: false, canDelete: false })
    expect(manageActions({ ...base, isOwner: false }, true)).toEqual({ canEnd: false, canDelete: false })
  })

  it('이미 끝났으면 끝내기는 없고, 기록이 없을 때만 삭제', () => {
    expect(manageActions({ ...base, isOver: true }, true)).toEqual({ canEnd: false, canDelete: true })
    expect(manageActions({ ...base, isOver: true, checkCount: 1 }, true)).toEqual({ canEnd: false, canDelete: false })
  })
})
