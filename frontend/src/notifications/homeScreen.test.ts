import { describe, expect, it } from 'vitest'
import { needsHomeScreenForPush, needsSafariFirst } from './homeScreen'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
const IPAD_AS_MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15'
const ANDROID = 'Mozilla/5.0 (Linux; Android 14; SM-S921N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'

describe('needsHomeScreenForPush', () => {
  it('아이폰 사파리에서 홈 화면 앱이 아니면 안내', () => {
    expect(needsHomeScreenForPush(IPHONE, 5, false)).toBe(true)
  })
  it('홈 화면 앱으로 열었으면 안내 안 함', () => {
    expect(needsHomeScreenForPush(IPHONE, 5, true)).toBe(false)
  })
  it('맥으로 보고하는 아이패드는 터치로 구분', () => {
    expect(needsHomeScreenForPush(IPAD_AS_MAC, 5, false)).toBe(true)
    expect(needsHomeScreenForPush(IPAD_AS_MAC, 0, false)).toBe(false) // 진짜 맥
  })
  it('안드로이드는 브라우저에서 바로 받을 수 있어 안내 안 함', () => {
    expect(needsHomeScreenForPush(ANDROID, 5, false)).toBe(false)
  })
})

describe('needsSafariFirst (사파리가 아니면 "사파리로 열기"부터)', () => {
  it('카톡 인앱·iOS 크롬은 사파리로 열기부터, 사파리는 바로', () => {
    expect(needsSafariFirst(`${IPHONE} KAKAOTALK 10.8.0`)).toBe(true)
    expect(needsSafariFirst(IPHONE.replace('Version/17.5', 'CriOS/131.0'))).toBe(true)
    expect(needsSafariFirst(IPHONE)).toBe(false)
  })
})
