// frontend/src/auth/redirect.test.ts
import { describe, expect, it } from 'vitest'
import { afterLoginPath, fromState, guardRedirect } from './redirect'

describe('afterLoginPath', () => {
  it('원래 주소가 있으면 거기로 (쿼리 포함)', () => {
    expect(afterLoginPath('/records/meals?date=2026-11-25', true)).toBe('/records/meals?date=2026-11-25')
    expect(afterLoginPath('/invite#t=Q2w', true)).toBe('/invite#t=Q2w') // 초대 메일 링크의 토큰
  })

  it('없으면 설문 여부로 홈 / 설문', () => {
    expect(afterLoginPath(undefined, true)).toBe('/home')
    expect(afterLoginPath(undefined, false)).toBe('/onboarding')
  })

  it('다른 사이트 주소·로그인 화면들·이상한 값은 무시', () => {
    expect(afterLoginPath('//evil.example.com', true)).toBe('/home')
    expect(afterLoginPath('https://evil.example.com', true)).toBe('/home')
    expect(afterLoginPath('/login', true)).toBe('/home')
    expect(afterLoginPath('/signup?x=1', false)).toBe('/onboarding')
    expect(afterLoginPath(42, true)).toBe('/home')
  })
})

describe('guardRedirect', () => {
  it('설문 안 한 사람은 어디서든 설문으로, 설문 화면에선 그대로', () => {
    expect(guardRedirect('/home', false)).toBe('/onboarding')
    expect(guardRedirect('/onboarding', false)).toBeNull()
  })

  it('설문 끝낸 사람이 /onboarding이면 홈이 아니라 예측 화면으로 (저장 직후 가드가 먼저 걸리는 문제)', () => {
    expect(guardRedirect('/onboarding', true)).toBe('/prediction')
  })

  it('설문 끝낸 사람의 다른 화면, 설문 고치기, 주간 설문은 그대로', () => {
    expect(guardRedirect('/home', true)).toBeNull()
    expect(guardRedirect('/survey/edit', true)).toBeNull()
    expect(guardRedirect('/survey/weekly', true)).toBeNull()
  })

  it('가짜 모드는 설문 끝낸 사람도 설문 화면을 볼 수 있음', () => {
    expect(guardRedirect('/onboarding', true, true)).toBeNull()
  })
})

describe('fromState', () => {
  it('state.from만 꺼냄', () => {
    expect(fromState({ from: '/my' })).toBe('/my')
    expect(fromState(null)).toBeUndefined()
    expect(fromState('x')).toBeUndefined()
  })
})
