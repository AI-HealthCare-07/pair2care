import { describe, expect, it } from 'vitest'
import { clearPendingInvite, invitePathFrom, inviteTokenFromHash, readPendingInvite, savePendingInvite } from './pendingInvite'

function memoryStore() {
  const data = new Map<string, string>()
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  }
}

const blockedStore = {
  getItem: () => {
    throw new Error('blocked')
  },
  setItem: () => {
    throw new Error('blocked')
  },
  removeItem: () => {
    throw new Error('blocked')
  },
}

describe('invitePathFrom', () => {
  it('초대 주소를 다시 열 수 있는 모양으로 돌려줌', () => {
    expect(invitePathFrom('/invite/Xk3_a-9')).toBe('/invite/Xk3_a-9')
    expect(invitePathFrom('/invite/demo/')).toBe('/invite/demo')
  })
  it('메일 링크는 # 뒤 토큰까지 남김', () => {
    expect(invitePathFrom('/invite', '#t=Q2w_x-1')).toBe('/invite#t=Q2w_x-1')
    expect(inviteTokenFromHash('#t=Q2w_x-1')).toBe('Q2w_x-1')
    for (const hash of ['', '#t=', '#x=abc', '#t=<b>', '#t=' + 'a'.repeat(129)]) expect(invitePathFrom('/invite', hash)).toBeNull()
  })
  it('초대 주소가 아니면 null', () => {
    expect(invitePathFrom('/home')).toBeNull()
    expect(invitePathFrom('/invite')).toBeNull()
    expect(invitePathFrom('/invite/a/b')).toBeNull()
  })
  it('코드에 허용하지 않는 글자가 있으면 null', () => {
    expect(invitePathFrom('/invite/%3Cscript%3E')).toBeNull()
    expect(invitePathFrom('/invite/%E0%A4%A')).toBeNull() // 깨진 인코딩
  })
})

describe('받은 초대 코드 저장', () => {
  it('저장한 코드를 읽고, 지우면 null', () => {
    const store = memoryStore()
    savePendingInvite('/invite/demo', store)
    expect(readPendingInvite(store)).toBe('/invite/demo')
    clearPendingInvite(store)
    expect(readPendingInvite(store)).toBeNull()
  })
  it('나중에 연 초대가 앞 초대를 덮음', () => {
    const store = memoryStore()
    savePendingInvite('/invite/first', store)
    savePendingInvite('/invite#t=second', store)
    expect(readPendingInvite(store)).toBe('/invite#t=second')
  })
  it('형식이 맞지 않는 값은 저장하지도 읽지도 않음', () => {
    const store = memoryStore()
    savePendingInvite('/invite#t=<b>', store)
    expect(readPendingInvite(store)).toBeNull()
    store.setItem('pair2care.pendingInvite', '../home')
    expect(readPendingInvite(store)).toBeNull()
  })
  it('저장소를 못 쓰면 오류 없이 건너뜀', () => {
    expect(() => savePendingInvite('/invite/demo', blockedStore)).not.toThrow()
    expect(readPendingInvite(blockedStore)).toBeNull()
    expect(() => clearPendingInvite(blockedStore)).not.toThrow()
    expect(readPendingInvite(null)).toBeNull()
  })
})
