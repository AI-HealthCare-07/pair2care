import { describe, expect, it } from 'vitest'
import { clearSentInvites, keepSentInvites, readSentInvites, saveSentInvite } from './sentInvites'

function fakeStore(initial?: string) {
  const data = new Map<string, string>(initial === undefined ? [] : [['pair2care.sentInvites', initial]])
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  }
}

describe('sentInvites', () => {
  it('보낸 초대마다 받는 이메일을 찾음', () => {
    const store = fakeStore()
    saveSentInvite(21, 'a@example.com', store)
    saveSentInvite(22, 'b@example.com', store)
    expect(readSentInvites(store)).toEqual({ 21: 'a@example.com', 22: 'b@example.com' })
  })

  it('목록에 없는(취소, 수락, 만료) 초대의 주소는 지우고, 하나도 안 남으면 저장값도 없앰', () => {
    const store = fakeStore()
    saveSentInvite(21, 'a@example.com', store)
    saveSentInvite(22, 'b@example.com', store)
    expect(keepSentInvites([22, 30], ['21', '22'], store)).toEqual({ 22: 'b@example.com' })
    expect(readSentInvites(store)).toEqual({ 22: 'b@example.com' })
    keepSentInvites([], ['22'], store)
    expect(store.data.size).toBe(0)
  })

  it('목록을 부르는 사이 다른 탭에서 보낸 초대의 주소는 남김', () => {
    const store = fakeStore()
    saveSentInvite(21, 'a@example.com', store)
    const known = Object.keys(readSentInvites(store))
    saveSentInvite(22, 'b@example.com', store)
    expect(keepSentInvites([], known, store)).toEqual({ 22: 'b@example.com' })
  })

  it('로그아웃하면 모두 지움', () => {
    const store = fakeStore()
    saveSentInvite(21, 'a@example.com', store)
    clearSentInvites(store)
    expect(store.data.size).toBe(0)
  })

  it('저장값이 깨졌거나 저장소를 못 쓰면 빈 값', () => {
    expect(readSentInvites(fakeStore('{깨짐'))).toEqual({})
    expect(readSentInvites(fakeStore('null'))).toEqual({})
    expect(readSentInvites(fakeStore('{"21": 3}'))).toEqual({})
    expect(readSentInvites(null)).toEqual({})
    expect(() => saveSentInvite(21, 'a@example.com', null)).not.toThrow()
  })
})
