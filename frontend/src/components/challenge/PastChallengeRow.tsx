// frontend/src/components/challenge/PastChallengeRow.tsx
// 지난 챌린지 한 줄 (S-13 목록 아래 최근 3개, 지난 챌린지 모두 보기 화면에서 같이 씀)
//  - 아래 "11/9 ~ 12/6, 누적 9회" (종료일 전에 끝냈으면 ", 기간 전 마침"), 오른쪽 주별 칸. 누르면 끝난 챌린지 상세
import { useNavigate } from 'react-router-dom'
import type { PastChallenge } from '../../api/challenges'
import { pastChallengeText } from '../../challenges/challengeForm'
import ChallengeRow from '../common/ChallengeRow'
import WeekMeter from './WeekMeter'

export default function PastChallengeRow({ item }: { item: PastChallenge }) {
  const navigate = useNavigate()
  const text = pastChallengeText(item)
  return (
    <ChallengeRow
      title={item.title}
      sub={text.sub}
      meta={text.meta ? <WeekMeter total={item.total_weeks} achieved={item.achieved_weeks} label={text.meta} /> : undefined}
      showCircle={false}
      onOpen={() => navigate(`/challenges/${item.id}`)}
    />
  )
}
