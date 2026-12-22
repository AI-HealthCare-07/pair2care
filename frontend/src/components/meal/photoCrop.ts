// frontend/src/components/meal/photoCrop.ts
// 식단 사진에서 음식 부분만 고르는 계산 (12/22). 네모는 사진 크기에 대한 비율(0~1)로 다룸

export interface CropBox {
  x: number
  y: number
  w: number
  h: number
}
export type Corner = 'tl' | 'tr' | 'bl' | 'br'

export const FULL_BOX: CropBox = { x: 0, y: 0, w: 1, h: 1 }
const MIN_SIDE = 224 // 서버가 짧은 변 224px보다 작은 사진을 받지 않음 (app/services/meal_precheck.py MIN_SHORT_SIDE)
const MIN_TOUCH = 64 // 화면에서 이보다 작으면 모서리끼리 겹쳐 잡기 어려움
const MAX_SIDE = 2048

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

/** 한 변의 최소 비율. 원본이 작으면 1(그 방향으로는 못 줄임) */
export function minRatio(naturalPx: number, shownPx: number): number {
  return Math.min(1, Math.max(MIN_SIDE / naturalPx, MIN_TOUCH / shownPx))
}

export function moveBox(box: CropBox, dx: number, dy: number): CropBox {
  return { ...box, x: clamp(box.x + dx, 0, 1 - box.w), y: clamp(box.y + dy, 0, 1 - box.h) }
}

/** 잡은 모서리만 움직이고 맞은편 모서리는 그대로 둠 */
export function resizeBox(box: CropBox, corner: Corner, dx: number, dy: number, minW: number, minH: number): CropBox {
  const right = box.x + box.w
  const bottom = box.y + box.h
  const x = corner.endsWith('l') ? clamp(box.x + dx, 0, right - minW) : box.x
  const y = corner.startsWith('t') ? clamp(box.y + dy, 0, bottom - minH) : box.y
  const w = corner.endsWith('l') ? right - x : clamp(box.w + dx, minW, 1 - box.x)
  const h = corner.startsWith('t') ? bottom - y : clamp(box.h + dy, minH, 1 - box.y)
  return { x, y, w, h }
}

/** 거의 전체면 원본 파일을 그대로 올림 */
export const isFullBox = (box: CropBox) => box.w > 0.98 && box.h > 0.98

/** 원본에서 잘라 올 자리(px)와 저장할 크기 */
export function cropSize(box: CropBox, naturalW: number, naturalH: number) {
  const sx = Math.round(box.x * naturalW)
  const sy = Math.round(box.y * naturalH)
  const sw = Math.min(naturalW - sx, Math.round(box.w * naturalW))
  const sh = Math.min(naturalH - sy, Math.round(box.h * naturalH))
  const scale = Math.min(1, Math.max(MAX_SIDE / Math.max(sw, sh), MIN_SIDE / Math.min(sw, sh)))
  return { sx, sy, sw, sh, width: Math.round(sw * scale), height: Math.round(sh * scale) }
}

/** 고른 부분만 담은 jpg. 못 만들면 null */
export async function cropPhoto(image: HTMLImageElement, box: CropBox): Promise<File | null> {
  const { sx, sy, sw, sh, width, height } = cropSize(box, image.naturalWidth, image.naturalHeight)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d')
  if (!context) return null
  context.fillStyle = '#fff' // 투명한 png가 jpg에서 검게 되지 않게
  context.fillRect(0, 0, width, height)
  context.drawImage(image, sx, sy, sw, sh, 0, 0, width, height)
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
  return blob && new File([blob], 'meal.jpg', { type: 'image/jpeg' })
}
