import { expect, it } from 'vitest'
import { toApiError } from '../api/client'
import { createLock, leftText, secondsLeft } from './loginLock'

const NOW = 1_000_000

it('잠근 이메일만 막음 (대소문자, 앞뒤 빈칸은 서버처럼 같게 봄)', () => {
  const lock = createLock(' Minsu@example.com', 600, NOW)
  expect(secondsLeft(lock, 'minsu@example.com', NOW)).toBe(600)
  expect(secondsLeft(lock, 'other@example.com', NOW)).toBe(0)
  expect(secondsLeft(null, 'minsu@example.com', NOW)).toBe(0)
})

it('시간이 지나면 풀림. 폰이 잠들었다 깨도 시각으로 계산', () => {
  const lock = createLock('a@b.c', 600, NOW)
  expect(secondsLeft(lock, 'a@b.c', NOW + 1_500)).toBe(599)
  expect(secondsLeft(lock, 'a@b.c', NOW + 600_000)).toBe(0)
  expect(secondsLeft(lock, 'a@b.c', NOW + 9_999_999)).toBe(0)
})

it('남은 시간 글자', () => {
  expect(leftText(600)).toBe('10분 0초')
  expect(leftText(598)).toBe('9분 58초')
  expect(leftText(45)).toBe('45초')
})

it('Retry-After가 있는 429만 남은 초를 가짐 (nginx 429에는 없음)', async () => {
  const locked = new Response('{"detail":"잠금"}', { status: 429, headers: { 'Retry-After': '421' } })
  expect((await toApiError(locked)).retryAfter).toBe(421)
  expect((await toApiError(new Response('{}', { status: 429 }))).retryAfter).toBeNull()
})
