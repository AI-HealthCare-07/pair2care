// frontend/src/components/record/RecordChart.tsx
// 최근 2주 꺾은선 (Figma M07 혈압 카드). 혈압은 수축기·이완기 2줄, 나머지는 1줄. 점은 하루 평균(7-2 bucket=day), 가로 위치는 날짜
// 라이브러리 없이 SVG polyline 하나: 값 개수가 적고(2주) 상호작용이 없어서 충분함
// 왼쪽 세로축 숫자(최댓값·가운데·최솟값)와 연한 가로선: 숫자 없이는 10 떨어진 것도 평평해 보여서 (11/30 현영 데모 점검 6번)

import { TODAY_AVERAGE } from '../../records/labels'
import { chartLines, chartTicks, type ChartPoint } from '../../records/recordView'

const WIDTH = 300
const HEIGHT = 120
const PAD = 8 // chartLines 기본 여백과 같음 (가로선·숫자 위치를 맞춤)

interface Props {
  series: { label: string; points: ChartPoint[] }[]
  summary: string // 스크린리더용 한 줄 ("최근 2주 혈압 기록 5개, 마지막 132/84 mmHg")
  todayAverage?: string
  isWhole?: boolean // 눈금을 정수로 (혈압, 혈당, 걸음)
  unusualNote?: string // 빨간 점 설명 + 날짜와 값 (화면에도, 화면 읽기에도 보임)
}

export default function RecordChart({ series, summary, todayAverage, isWhole, unusualNote }: Props) {
  const lines = chartLines(
    series.map((line) => line.points),
    WIDTH,
    HEIGHT,
    PAD,
  )
  const ticks = chartTicks(series.map((line) => line.points), isWhole)
  // 평소 범위를 크게 벗어난 점 : 빨간 점 + 값 (멘토링 8번). 값 글자는 svg가 가로로 늘어나 찌그러지니 HTML로 올림
  const flags = lines.flatMap((points, i) =>
    points
      .split(' ')
      .filter(Boolean)
      .flatMap((xy, j) => {
        const flag = series[i].points[j]?.flag
        if (flag === undefined) return []
        const [x, y] = xy.split(',').map(Number)
        return [{ key: `${i}-${xy}`, x, y, text: chartTicks([[{ x: 0, y: flag }]])[0] }]
      }),
  )
  const gridYs = ticks.length === 1 ? [HEIGHT / 2] : ticks.length === 2 ? [PAD, HEIGHT - PAD] : [PAD, HEIGHT / 2, HEIGHT - PAD]
  return (
    <figure className="record-chart">
      <div className="record-chart__plot">
        {/* svg는 가로로 늘어나서(preserveAspectRatio="none") 글자가 찌그러짐 → 숫자는 svg 밖 HTML로 */}
        <div className={`record-chart__axis${ticks.length === 1 ? ' is-single' : ''}`} aria-hidden="true">
          {ticks.map((tick, i) => (
            <span key={i}>{tick}</span>
          ))}
        </div>
        <div className="record-chart__canvas">
          {todayAverage && <div className="record-chart__today-guide" aria-hidden="true" style={{ right: `${(PAD / WIDTH) * 100}%` }} />}
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={summary} preserveAspectRatio="none">
            {ticks.length > 0 &&
              gridYs.map((y) => <line key={y} x1={0} y1={y} x2={WIDTH} y2={y} className="record-chart__grid" />)}
            {lines.map((points, i) => (
              <g key={series[i].label} className={`record-chart__series record-chart__series--${i}`}>
                <polyline points={points} className="record-chart__line" />
                {/* 점: 기록이 하루뿐이면 선이 안 보여서 점으로 표시.
                    preserveAspectRatio="none"이라 circle은 타원으로 늘어나서, 길이 0인 선의 둥근 끝(non-scaling-stroke)으로 그림 */}
                {points.split(' ').filter(Boolean).map((xy, j) => {
                  const [x, y] = xy.split(',')
                  const point = series[i].points[j]
                  const mark = point.flag !== undefined ? 'record-chart__dot-mark is-unusual' : 'record-chart__dot-mark'
                  const coords = { x1: x, y1: y, x2: x, y2: y }
                  return point.isToday ? (
                    <g key={xy} className="record-chart__today">
                      <line {...coords} className="record-chart__dot-mark record-chart__ring" />
                      <line {...coords} className={mark} />
                    </g>
                  ) : <line key={xy} {...coords} className={mark} />
                })}
              </g>
            ))}
          </svg>
          {flags.map((flag) => (
            <span
              key={flag.key}
              className={`record-chart__flag${flag.x > WIDTH * 0.85 ? ' is-end' : ''}`}
              style={{ left: `${(flag.x / WIDTH) * 100}%`, top: `${(flag.y / HEIGHT) * 100}%` }}
              aria-hidden="true"
            >
              {flag.text}
            </span>
          ))}
        </div>
      </div>
      {unusualNote && <p className="record-chart__note">{unusualNote}</p>}
      {(series.length > 1 || todayAverage) && (
        <figcaption className="record-chart__legend">
          {series.length > 1 && series.map((line, i) => (
            <span key={line.label}>
              <i className={`record-chart__dot record-chart__dot--${i}`} aria-hidden="true" />
              {line.label}
            </span>
          ))}
          {todayAverage && (
            <span className="record-chart__today-average">{TODAY_AVERAGE} <strong>{todayAverage}</strong></span>
          )}
        </figcaption>
      )}
    </figure>
  )
}
