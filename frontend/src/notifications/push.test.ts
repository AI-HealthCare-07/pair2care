import { describe, expect, it } from 'vitest'
import { urlBase64ToUint8Array } from './push'

describe('VAPID 공개키 바꾸기', () => {
  it('Base64URL(패딩 없음)을 원래 바이트로', () => {
    // "hi?>" → base64 "aGk/Pg==" → base64url "aGk_Pg"
    expect(Array.from(urlBase64ToUint8Array('aGk_Pg'))).toEqual([104, 105, 63, 62])
  })
})
