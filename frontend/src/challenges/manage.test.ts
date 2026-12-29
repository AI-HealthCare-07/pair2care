import { describe, expect, it } from 'vitest'
import { leaveConfirm, manageActions } from './manage'

const base = { isOwner: true, memberCount: 0, hasOthers: false, isOver: false, checkCount: 0 }

describe('manageActions', () => {
  it('삭제 API가 들어오기 전엔 삭제 버튼 없이 끝내기만 (12/15)', () => {
    expect(manageActions(base)).toEqual({ canLeave: false, canEnd: true, canDelete: false })
  })

  it('혼자이고 기록이 없으면 끝내기와 삭제 둘 다', () => {
    expect(manageActions(base, true)).toEqual({ canLeave: false, canEnd: true, canDelete: true })
  })

  it('기록이 있으면 끝내기만', () => {
    expect(manageActions({ ...base, checkCount: 3 }, true)).toEqual({ canLeave: false, canEnd: true, canDelete: false })
  })

  it('함께 참여 중인 사람이 있으면 호스트든 아니든 나가기만', () => {
    const together = { ...base, memberCount: 1, hasOthers: true }
    expect(manageActions(together, true)).toEqual({ canLeave: true, canEnd: false, canDelete: false })
    expect(manageActions({ ...together, isOwner: false }, true)).toEqual({ canLeave: true, canEnd: false, canDelete: false })
    expect(manageActions({ ...together, isOver: true }, true)).toEqual({ canLeave: false, canEnd: false, canDelete: false })
  })

  it('초대만 보내고 아무도 수락하지 않았으면 끝내기 (나가기는 서버가 409)', () => {
    expect(manageActions({ ...base, hasOthers: true }, true)).toEqual({ canLeave: false, canEnd: true, canDelete: false })
  })

  it('이미 끝났으면 끝내기는 없고, 기록이 없을 때만 삭제', () => {
    expect(manageActions({ ...base, isOver: true }, true)).toEqual({ canLeave: false, canEnd: false, canDelete: true })
    expect(manageActions({ ...base, isOver: true, checkCount: 1 }, true)).toEqual({ canLeave: false, canEnd: false, canDelete: false })
  })
})

describe('leaveConfirm', () => {
  it('1:1은 남은 짝꿍이 고른다고, 그룹은 넘겨받는 사람이 있을 때만 호스트를 말함', () => {
    expect(leaveConfirm('PAIR')).toContain('짝꿍은 혼자 계속할지 끝낼지')
    expect(leaveConfirm('GROUP')).not.toContain('호스트')
    expect(leaveConfirm('GROUP', '현영')).toContain('현영님이 새 호스트가 돼요.')
  })
})
