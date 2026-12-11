// frontend/src/pages/ChallengesPage.tsx
// S-13 챌린지 목록 (Figma M21, api.md 8-9 + 8-1). 위: 진행 중인 내 챌린지, 아래: 해 볼 수 있는 기본 습관 7종 (12/4)
//  - 이미 진행 중인 기본 습관은 아래 목록에서 뺌 (8-9 challenge_template_id). 7종을 다 하고 있으면 한 줄 안내
//  - 없을 때 "만들기" 버튼을 한 번 더 누르지 않게, 기본 습관을 바로 보여 주고 누르면 만들기(S-14)에 그 습관이 골라진 채로 감
//  - 줄을 누르면 상세(S-15)로. 오늘 체크는 홈과 상세에서 함
//  - 맨 아래 지난 챌린지 (8-9 view=PAST, #354): 기간이 다 됐거나 직접 끝낸 것. 오른쪽은 "4주 중 3주 달성"(끝난 방식이 아니라 얼마나 했는지), 종료일 전에 끝낸 것만 "기간 전 마침". 누르면 끝난 챌린지 상세
//    못 불러오면 칸만 숨김 (보조 목록). 서버가 view를 모르면 빈 목록이라 칸이 안 보임
//  - 짝꿍 API(8-2~8-6) 전이라 짝꿍 이름, 계속할지 고르기(decision_required)는 아직 안 보여 줌
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { listChallengeTemplates, listChallenges, listPastChallenges, type Challenge, type ChallengeTemplate, type PastChallenge } from '../api/challenges'
import { ApiError } from '../api/client'
import ChallengeRow from '../components/common/ChallengeRow'
import { ChallengeIcon } from '../components/common/NavIcons'
import HabitIcon from '../components/challenge/HabitIcon'
import '../components/challenge/challenge.css'
import { availableTemplates, challengeSubText, pastChallengeText } from '../challenges/challengeForm'

type View = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; items: Challenge[] }
type Templates = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; items: ChallengeTemplate[] }

const errorText = (problem: unknown, fallback: string) => (problem instanceof ApiError ? problem.message : fallback)

export default function ChallengesPage() {
  const navigate = useNavigate()
  const [view, setView] = useState<View>({ kind: 'loading' })
  const [templates, setTemplates] = useState<Templates>({ kind: 'loading' })
  const [past, setPast] = useState<PastChallenge[]>([])

  useEffect(() => {
    const controller = new AbortController()
    listChallenges(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setView({ kind: 'ready', items })
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setView({ kind: 'error', message: errorText(problem, '챌린지를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.') })
      })
    listChallengeTemplates(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setTemplates({ kind: 'ready', items })
      })
      .catch(() => {
        if (!controller.signal.aborted) setTemplates({ kind: 'error' })
      })
    listPastChallenges(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setPast(items)
      })
      .catch(() => {
        // 보조 목록이라 못 불러오면 칸을 숨김
      })
    return () => controller.abort()
  }, [])

  // 내 목록을 기다리는 동안은 보여 주지 않음 (진행 중인 습관이 잠깐 섞여 보이지 않게, #264 CodeRabbit).
  // 내 목록을 못 불러왔으면 빼지 않고 7종을 다 보여 줌
  const waitingMine = view.kind === 'loading'
  const offered =
    templates.kind === 'ready' && !waitingMine
      ? availableTemplates(templates.items, view.kind === 'ready' ? view.items : [])
      : []

  return (
    <section className="challenge-page" aria-labelledby="challenge-title">
      <h1 id="challenge-title">챌린지</h1>
      {view.kind === 'loading' && <p role="status">챌린지를 불러오고 있어요.</p>}
      {view.kind === 'error' && (
        <p className="challenge-alert" role="alert">
          {view.message}
        </p>
      )}
      {view.kind === 'ready' && view.items.length === 0 && (
        <div className="challenge-empty">
          <span className="habit-badge" aria-hidden="true">
            <ChallengeIcon />
          </span>
          <p>
            <strong>아직 진행 중인 챌린지가 없어요</strong>
          </p>
          <p className="challenge-muted">아래에서 작은 습관 하나부터 시작해 볼까요?</p>
        </div>
      )}
      {view.kind === 'ready' && view.items.length > 0 && (
        <div className="challenge-section">
          <h2 className="challenge-section__title">진행 중 {view.items.length}개</h2>
          <ul className="challenge-list">
            {view.items.map((challenge) => (
              <li key={challenge.id}>
                <ChallengeRow
                  title={challenge.title}
                  sub={challengeSubText(challenge)}
                  meta={`${challenge.this_week.checked}/${challenge.this_week.target}`}
                  checked={challenge.checked_today}
                  onOpen={() => navigate(`/challenges/${challenge.id}`)}
                />
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="challenge-section">
        <h2 className="challenge-section__title">해 볼 수 있는 챌린지</h2>
        {(templates.kind === 'loading' || (templates.kind === 'ready' && waitingMine)) && (
          <p role="status">습관 목록을 불러오고 있어요.</p>
        )}
        {templates.kind === 'error' && (
          <>
            <p className="challenge-alert" role="alert">
              습관 목록을 불러오지 못했어요.
            </p>
            <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/challenges/new">
              새 챌린지 만들기
            </Link>
          </>
        )}
        {templates.kind === 'ready' && !waitingMine && offered.length === 0 && (
          <p className="challenge-muted">기본 습관을 모두 하고 있어요. 멋져요!</p>
        )}
        {templates.kind === 'ready' && offered.length > 0 && (
          <ul className="habit-grid habit-grid--list">
            {offered.map((template) => (
              <li key={template.id}>
                <Link className="habit-tile" to={`/challenges/new?template=${template.id}`}>
                  <HabitIcon category={template.category} />
                  <span>{template.title}</span>
                  <span className="habit-tile__sub">기본 주 {template.default_times_per_week}회</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      {past.length > 0 && (
        <div className="challenge-section">
          <h2 className="challenge-section__title">지난 챌린지 {past.length}개</h2>
          <ul className="challenge-list">
            {past.map((item) => {
              const text = pastChallengeText(item)
              return (
                <li key={item.id}>
                  <ChallengeRow
                    title={item.title}
                    sub={text.sub}
                    meta={<WeekMeter total={item.total_weeks} achieved={item.achieved_weeks} label={text.meta} />}
                    showCircle={false}
                    onOpen={() => navigate(`/challenges/${item.id}`)}
                  />
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </section>
  )
}

/** 주마다 칸 하나, 목표 채운 주만 오른쪽부터 칠함 (12/11 지연) (상세 "내 기록"의 주 단위와 같은 그림). 칸이 너무 많으면 막대로 */
function WeekMeter({ total, achieved, label }: { total: number; achieved: number; label: string }) {
  const allMet = total > 0 && achieved === total
  return (
    <span className="week-meter" role="img" aria-label={label}>
      {total <= MAX_WEEK_CELLS ? (
        <span className="week-meter__cells" aria-hidden="true">
          {Array.from({ length: total }, (_, i) => (
            <span key={i} className={`week-meter__cell${i >= total - achieved ? ' is-met' : ''}`} />
          ))}
        </span>
      ) : (
        <span className="week-meter__bar" aria-hidden="true">
          <span style={{ width: `${Math.round((achieved * 100) / total)}%`, marginLeft: 'auto' }} />
        </span>
      )}
      <span className="week-meter__text" aria-hidden="true">
        {allMet ? '모두 달성' : `${achieved}/${total}주`}
      </span>
    </span>
  )
}

const MAX_WEEK_CELLS = 8 // 8주(두 달)까지는 칸, 넘으면 막대 (375px에서 한 줄에 들어가게)
