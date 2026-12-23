// frontend/src/components/meal/mealPhotoFile.ts
// 올릴 수 있는 식단 사진인지 (api.md 10-1: jpg / png / webp, 최대 10MB). 올리기(S-21)와 사진 바꾸기(S-22)가 같이 씀

export const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_IMAGE_BYTES = 10 * 1024 * 1024

/** 올릴 수 없으면 안내 문구, 괜찮으면 null */
export function photoFileError(file: Pick<File, 'type' | 'size'>): string | null {
  if (!IMAGE_TYPES.includes(file.type)) return 'jpg, png, webp 사진만 올릴 수 있어요.'
  if (file.size > MAX_IMAGE_BYTES) return '사진은 10MB까지 올릴 수 있어요.'
  return null
}
