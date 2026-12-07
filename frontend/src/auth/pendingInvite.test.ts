import { describe, expect, it } from 'vitest'
import { clearPendingInvite, inviteCodeFromPath, readPendingInvite, savePendingInvite } from './pendingInvite'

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

describe('inviteCodeFromPath', () => {
  it('초대 주소에서 코드를 꺼냄', () => {
    expect(inviteCodeFromPath('/invite/Xk3_a-9')).toBe('Xk3_a-9')
    expect(inviteCodeFromPath('/invite/demo/')).toBe('demo')
  })
  it('초대 주소가 아니면 null', () => {
    expect(inviteCodeFromPath('/home')).toBeNull()
    expect(inviteCodeFromPath('/invite')).toBeNull()
    expect(inviteCodeFromPath('/invite/a/b')).toBeNull()
  })
  it('코드에 허용하지 않는 글자가 있으면 null', () => {
    expect(inviteCodeFromPath('/invite/%3Cscript%3E')).toBeNull()
    expect(inviteCodeFromPath('/invite/%E0%A4%A')).toBeNull() // 깨진 인코딩
  })
})

describe('받은 초대 코드 저장', () => {
  it('저장한 코드를 읽고, 지우면 null', () => {
    const store = memoryStore()
    savePendingInvite('demo', store)
    expect(readPendingInvite(store)).toBe('demo')
    clearPendingInvite(store)
    expect(readPendingInvite(store)).toBeNull()
  })
  it('나중에 연 초대가 앞 초대를 덮음', () => {
    const store = memoryStore()
    savePendingInvite('first', store)
    savePendingInvite('second', store)
    expect(readPendingInvite(store)).toBe('second')
  })
  it('형식이 맞지 않는 값은 저장하지도 읽지도 않음', () => {
    const store = memoryStore()
    savePendingInvite('<b>', store)
    expect(readPendingInvite(store)).toBeNull()
    store.setItem('pair2care.pendingInvite', '../home')
    expect(readPendingInvite(store)).toBeNull()
  })
  it('저장소를 못 쓰면 오류 없이 건너뜀', () => {
    expect(() => savePendingInvite('demo', blockedStore)).not.toThrow()
    expect(readPendingInvite(blockedStore)).toBeNull()
    expect(() => clearPendingInvite(blockedStore)).not.toThrow()
    expect(readPendingInvite(null)).toBeNull()
  })
})
