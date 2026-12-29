// frontend/src/components/meal/mealPhotoFile.ts
// 올릴 수 있는 식단 사진인지 (api.md 10-1: jpg / png / webp, 최대 10MB). 올리기(S-21)와 사진 바꾸기(S-22)가 같이 씀

export const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_IMAGE_BYTES = 10 * 1024 * 1024
/** 한 번에 고를 수 있는 사진 수 (api.md 10-1 "여러 장 올리기") */
export const MAX_PHOTOS = 5

/** 올릴 수 없으면 안내 문구, 괜찮으면 null */
export function photoFileError(file: Pick<File, 'type' | 'size'>): string | null {
  if (!IMAGE_TYPES.includes(file.type)) return 'jpg, png, webp 사진만 올릴 수 있어요.'
  if (file.size > MAX_IMAGE_BYTES) return '사진은 10MB까지 올릴 수 있어요.'
  return null
}

/** 한 번에 고른 사진들. 하나라도 안 되면 안내 문구(여러 장이면 몇 번째인지도), 모두 괜찮으면 null */
export function photoFilesError(files: Pick<File, 'type' | 'size'>[]): string | null {
  if (files.length > MAX_PHOTOS) return `사진은 한 번에 ${MAX_PHOTOS}장까지 올릴 수 있어요. 지금 ${files.length}장을 골랐어요.`
  for (const [index, file] of files.entries()) {
    const problem = photoFileError(file)
    if (problem) return files.length > 1 ? `${index + 1}번째 사진: ${problem}` : problem
  }
  return null
}
