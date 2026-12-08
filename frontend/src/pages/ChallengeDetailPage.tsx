import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { readCrisisNotice } from '../api/crisisNotice'
import { hasPreviousEntry, withoutRouteState } from '../navigation/historyState'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import { checkChallenge, dateInSeoul, readChallenge, readChallengeProgress, undoChallengeCheck, type ChallengeProgress } from '../api/challenges'
import { isPairChallengeEnabled } from '../api/pairs'
import { WEEKDAY_LABEL, memberSummary, slots, weekStartOf } from '../challenges/progress'
import '../components/challenge/challenge.css'
import '../components/pair/pair.css'

export default function ChallengeDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  // 만들기(S-14)에서 넘겨준 109 안내 (REQ-NFR-015). 처음 열 때 한 번 담아 두고, 브라우저 기록에선 바로 지움
  // → 새로고침하거나 목록에서 다시 들어오면 안 나옴 (#275 CodeRabbit)
  // 받은 챌린지 id에 묶어서, 화면을 다시 그리지 않고 다른 챌린지 상세로 넘어가도 따라가지 않게 함
  const [notice] = useState(() => ({ forId: id, value: readCrisisNotice(location.state) }))
  const crisisNotice = notice.forId === id ? notice.value : null
  useEffect(() => {
    const cleared = withoutRouteState(window.history.state)
    if (cleared) window.history.replaceState(cleared, '') // key, idx는 그대로라 뒤로 가기 판단이 안 바뀜
  }, [])
  // 온 곳(홈, 목록)으로 돌아감. 이 탭에 앞 화면이 없으면(주소로 바로 열거나 새 탭에서 만들기) 챌린지 목록으로
  const back = () => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/challenges'))
  const [result, setResult] = useState<Awaited<ReturnType<typeof readChallenge>>>()
  const [error, setError] = useState('')
  const [saveError, setSaveError] = useState('')
  const [saving, setSaving] = useState(false)
  const challengeId = Number(id)
  // 8-11 함께 채운 칸 (짝꿍 API와 같이 생김). 못 불러와도 상세는 그대로 보이게 카드만 뺌
  // 받은 챌린지 id와 같이 저장해서, 다른 챌린지로 넘어갔을 때 앞 챌린지 칸이 남지 않게 (#283 CodeRabbit)
  const [progressState, setProgress] = useState<{ forId: number; value: ChallengeProgress } | null>(null)
  const progress = progressState?.forId === challengeId ? progressState.value : null
  const [progressKey, setProgressKey] = useState(0) // 체크를 바꾸면 늘려서 다시 부름

  useEffect(() => {
    if (!isPairChallengeEnabled || !Number.isSafeInteger(challengeId) || challengeId < 1) return
    const controller = new AbortController()
    readChallengeProgress(challengeId, weekStartOf(dateInSeoul()), controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setProgress({ forId: challengeId, value })
      })
      .catch(() => {
        if (!controller.signal.aborted) setProgress(null)
      })
    return () => controller.abort()
  }, [challengeId, progressKey])

  useEffect(() => {
    if (!Number.isSafeInteger(challengeId) || challengeId < 1) return
    const controller = new AbortController()
    void readChallenge(challengeId, controller.signal).then((challenge) => {
      if (!controller.signal.aborted) setResult(challenge)
    }).catch((problem: unknown) => {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : '챌린지를 불러오지 못했어요.')
    })
    return () => controller.abort()
  }, [challengeId])

  async function toggleCheck() {
    if (!result?.canCheck || saving) return
    const checkedToday = result.checkedToday
    setSaving(true)
    setSaveError('')
    try {
      if (checkedToday) await undoChallengeCheck(challengeId)
      else await checkChallenge(challengeId)
      setResult((current) => current?.id === challengeId ? { ...current, checkedToday: !checkedToday } : current)
      setProgressKey((key) => key + 1)
    } catch (problem) {
      setSaveError(problem instanceof Error ? problem.message : '완료 체크를 저장하지 못했어요.')
    } finally {
      setSaving(false)
    }
  }

  const validId = Number.isSafeInteger(challengeId) && challengeId > 0
  return (
    <div className="challenge-detail">
      <TopBar title="챌린지" onBack={back} />
      <div className="challenge-detail__body">
        {crisisNotice && <CrisisNoticeCard notice={crisisNotice} />}
        <section className="challenge-detail__card" aria-live="polite">
          {!validId || error ? (
            <p className="challenge-alert" role="alert">
              {error || '챌린지를 찾을 수 없어요.'}
            </p>
          ) : result?.id === challengeId ? (
            <>
              <h1 className="challenge-detail__title">{result.title}</h1>
              <p className="challenge-muted">주 {result.timesPerWeek}회</p>
              {result.checkedToday && <p role="status">오늘 완료했어요.</p>}
              {result.canCheck && (
                <Button
                  variant={result.checkedToday ? 'secondary' : 'primary'}
                  fullWidth
                  loading={saving}
                  onClick={() => {
                    void toggleCheck()
                  }}
                >
                  {result.checkedToday ? '완료 체크 취소' : '오늘 완료 체크'}
                </Button>
              )}
              {saveError && (
                <p className="challenge-alert" role="alert">
                  {saveError}
                </p>
              )}
            </>
          ) : (
            <p role="status">챌린지를 불러오고 있어요.</p>
          )}
        </section>
        {progress && validId && result?.id === challengeId && (
          <section className="challenge-detail__card" aria-labelledby="progress-title">
            <h2 id="progress-title" className="challenge-section__title">
              {progress.members.length > 1 ? '이번 주 함께 채운 칸' : '이번 주 채운 칸'}
            </h2>
            <p className="pair-progress__total">
              {progress.total}칸 중 {progress.filled}칸
            </p>
            {progress.members.map((member) => (
              <div key={member.nickname + String(member.is_me)} className="pair-progress__member" aria-label={memberSummary(member)} role="group">
                <span className="pair-progress__who" aria-hidden="true">
                  {member.is_me ? '나' : member.nickname}
                </span>
                <span className="pair-slots" aria-hidden="true">
                  {slots(member.filled, member.target).map((filled, index) => (
                    <span key={index} className={filled ? 'pair-slot is-filled' : 'pair-slot'} />
                  ))}
                </span>
                <span className="pair-progress__days" aria-hidden="true">
                  {member.checked_days.length > 0 ? member.checked_days.map((day) => WEEKDAY_LABEL[day]).join(', ') + ' 완료' : '이번 주 아직 없음'}
                </span>
              </div>
            ))}
            {progress.members.length > 1 && <p className="challenge-muted">짝꿍에게는 날짜별 완료 여부만 보여요.</p>}
          </section>
        )}
      </div>
    </div>
  )
}
