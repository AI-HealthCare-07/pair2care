// frontend/src/components/challenge/WeekMeter.tsx
// S-13 챌린지 목록 오른쪽 주별 칸 (12/11 지연)
//  - 주마다 칸 하나, 목표 채운 주만 오른쪽부터 칠함 (상세 "내 기록"의 주 단위와 같은 기준)
//  - current가 있으면(진행 중) 이번 주 칸을 채운 칸 바로 왼쪽(다음에 찰 자리)에 : 아직이면 깜빡임, 목표를 채우면 칠함. 움직임 줄이기 설정이면 깜빡이지 않음
//  - 칸이 너무 많으면 지난 주들은 막대로
import './challenge.css'

const MAX_WEEK_CELLS = 8 // 8칸(두 달)까지, 넘으면 막대 (375px에서 한 줄에 들어가게)

interface Props {
  total: number // 지난 주 수 (진행 중이면 이번 주 빼고)
  achieved: number
  current?: { checked: number; target: number } // 진행 중일 때 이번 주
  label: string // 화면 읽기용 한 문장
}

export default function WeekMeter({ total, achieved, current, label }: Props) {
  const cells = total + (current ? 1 : 0)
  const currentMet = current !== undefined && current.checked >= current.target
  const text = current ? `이번 주 ${current.checked}/${current.target}` : total > 0 && achieved === total ? '모두 달성' : `${achieved}/${total}주`
  const nowCell = current && <span className={`week-meter__cell week-meter__cell--now${currentMet ? ' is-met' : ''}`} />
  return (
    <span className="week-meter" role="img" aria-label={label}>
      {cells <= MAX_WEEK_CELLS ? (
        // 오른쪽부터 참 : [못 채운 주] [이번 주] [채운 주]. 이번 주 칸은 다음에 찰 자리(채운 칸 바로 왼쪽)
        <span className="week-meter__cells" aria-hidden="true">
          {Array.from({ length: total - achieved }, (_, i) => (
            <span key={`miss-${i}`} className="week-meter__cell" />
          ))}
          {nowCell}
          {Array.from({ length: achieved }, (_, i) => (
            <span key={`met-${i}`} className="week-meter__cell is-met" />
          ))}
        </span>
      ) : (
        <span className="week-meter__cells" aria-hidden="true">
          {nowCell}
          <span className="week-meter__bar">
            <span style={{ width: `${Math.round((achieved * 100) / total)}%`, marginLeft: 'auto' }} />
          </span>
        </span>
      )}
      <span className="week-meter__text" aria-hidden="true">
        {text}
      </span>
    </span>
  )
}
