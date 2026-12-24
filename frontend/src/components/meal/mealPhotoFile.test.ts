import { describe, expect, it } from 'vitest'
import { MAX_PHOTOS, photoFilesError } from './mealPhotoFile'

const jpg = { type: 'image/jpeg', size: 1000 }
const gif = { type: 'image/gif', size: 1000 }
const tooBig = { type: 'image/png', size: 10 * 1024 * 1024 + 1 }

describe('photoFilesError', () => {
  it('5장까지는 올릴 수 있음', () => {
    expect(photoFilesError([jpg])).toBeNull()
    expect(photoFilesError(Array(MAX_PHOTOS).fill(jpg))).toBeNull()
  })

  it('5장을 넘으면 고른 수와 함께 안내', () => {
    expect(photoFilesError(Array(6).fill(jpg))).toBe('사진은 한 번에 5장까지 올릴 수 있어요. 지금 6장을 골랐어요.')
  })

  it('여러 장이면 몇 번째 사진이 왜 안 되는지 알려 줌', () => {
    expect(photoFilesError([jpg, gif, tooBig])).toBe('2번째 사진: jpg, png, webp 사진만 올릴 수 있어요.')
    expect(photoFilesError([jpg, jpg, tooBig])).toBe('3번째 사진: 사진은 10MB까지 올릴 수 있어요.')
  })

  it('한 장이면 지금과 같은 문구', () => {
    expect(photoFilesError([gif])).toBe('jpg, png, webp 사진만 올릴 수 있어요.')
  })
})
