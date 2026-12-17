// frontend/src/components/challenge/HabitIcon.tsx
// 8-1 기본 목록 category → 습관 아이콘 (Figma M06과 같은 연한 원 뱃지, 고르면 파란 원 + 흰 아이콘)
import type { ChallengeCategory } from '../../api/challenges'
import {
  BeerIcon,
  DropIcon,
  NoSmokeIcon,
  NoteIcon,
  RunIcon,
  ScaleIcon,
  StretchIcon,
  WalkIcon,
} from '../common/UiIcons'

const ICON_BY_CATEGORY: Record<ChallengeCategory, typeof WalkIcon> = {
  WALK: WalkIcon,
  WATER: DropIcon,
  EXERCISE: RunIcon,
  STRETCH: StretchIcon,
  LESS_ALCOHOL: BeerIcon,
  WEIGHT: ScaleIcon,
  NO_SMOKING: NoSmokeIcon,
}

/** category가 null이면 직접 만든 챌린지 (메모 아이콘, 12/16) */
export default function HabitIcon({ category, selected = false }: { category: ChallengeCategory | null; selected?: boolean }) {
  const Icon = category === null ? NoteIcon : (ICON_BY_CATEGORY[category] ?? WalkIcon)
  return (
    <span className={`habit-badge${selected ? ' is-selected' : ''}`} aria-hidden="true">
      <Icon size={26} />
    </span>
  )
}
