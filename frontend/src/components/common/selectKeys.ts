// frontend/src/components/common/selectKeys.ts
// 직접 그린 Select 목록에서 키로 옮길 줄 번호. 모르는 키면 null (기본 동작 그대로)

const PAGE = 6 // 목록에 한 번에 보이는 줄 수쯤

export function moveIndex(key: string, active: number, count: number): number | null {
  if (count === 0) return null
  const clamp = (i: number) => Math.min(count - 1, Math.max(0, i))
  switch (key) {
    case 'ArrowDown':
      return clamp(active + 1)
    case 'ArrowUp':
      return clamp(active - 1)
    case 'PageDown':
      return clamp(active + PAGE)
    case 'PageUp':
      return clamp(active - PAGE)
    case 'Home':
      return 0
    case 'End':
      return count - 1
    default:
      return null
  }
}
