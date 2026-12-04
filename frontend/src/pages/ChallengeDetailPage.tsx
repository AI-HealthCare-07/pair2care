import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { readCrisisNotice } from '../api/crisisNotice'
import { hasPreviousEntry, withoutRouteState } from '../navigation/historyState'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import { checkChallenge, readChallenge, undoChallengeCheck } from '../api/challenges'
import '../components/challenge/challenge.css'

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
      </div>
    </div>
  )
}
