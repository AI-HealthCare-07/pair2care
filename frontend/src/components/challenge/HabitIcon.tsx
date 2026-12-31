// frontend/src/components/challenge/HabitIcon.tsx
// 8-1 기본 목록 category → 습관 아이콘 (12/30 확정 D안, 사물 모양에 그라데이션). 그림은 public/habits
import type { ChallengeCategory } from '../../api/challenges'

const ICON_BY_CATEGORY: Record<ChallengeCategory, string> = {
  WALK: 'walk',
  WATER: 'water',
  EXERCISE: 'exercise',
  STRETCH: 'stretch',
  LESS_ALCOHOL: 'less-alcohol',
  WEIGHT: 'weight',
  NO_SMOKING: 'no-smoking',
}

/** category가 null이면 직접 만든 챌린지 (메모 아이콘, 12/16) */
export default function HabitIcon({ category }: { category: ChallengeCategory | null }) {
  const icon = category === null ? 'custom' : (ICON_BY_CATEGORY[category] ?? 'walk')
  return (
    <span className="habit-badge" aria-hidden="true">
      <img src={`/habits/${icon}.svg`} width={26} height={26} alt="" />
    </span>
  )
}
