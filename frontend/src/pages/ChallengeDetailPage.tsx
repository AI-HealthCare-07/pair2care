import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { readCrisisNotice } from '../api/crisisNotice'
import { hasPreviousEntry, withoutRouteState } from '../navigation/historyState'
import { useStayOnCard } from '../navigation/useStayOnCard'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import { useConfirm } from '../components/common/useConfirm'
import { checkChallenge, continueSolo, dateInSeoul, declineChallenge, deleteChallenge, endChallenge, joinChallenge, leaveChallenge, readChallenge, readChallengeProgress, undoChallengeCheck, type ChallengeProgress } from '../api/challenges'
import { isPairChallengeEnabled } from '../api/pairs'
import { WEEKDAYS, WEEKDAY_LABEL, memberSummary, sharedDays, slots, weekStartOf, withToday } from '../challenges/progress'
import { useSeoulToday } from '../challenges/seoulToday'
import { retryChallengePath } from '../challenges/challengeForm'
import { monthDay, periodText, recordWeeks } from '../challenges/record'
import { DELETE_CONFIRM, END_CONFIRM, leaveConfirm, manageActions } from '../challenges/manage'
import ChallengeIndexLink from '../components/challenge/ChallengeIndexLink'
import GoalSurveyNote from '../components/challenge/GoalSurveyNote'
import NewOwnerOptions from '../components/challenge/NewOwnerOptions'
import { ChallengeCheers } from '../components/pair/CheerBox'
import '../components/challenge/challenge.css'
import '../components/pair/pair.css'

export default function ChallengeDetailPage() {
  const [ask, confirmDialog] = useConfirm()
  const { id } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const bodyRef = useRef<HTMLDivElement>(null)
  useStayOnCard(bodyRef, 'cheer') // 응원 푸시(#cheer)로 열면 짝꿍 응원 카드로 (12/23 QA : 맨 위가 열려서 응원이 안 보임)
  // 만들기(S-14)에서 넘겨준 109 안내 (REQ-NFR-015). 처음 열 때 한 번 담아 두고, 브라우저 기록에선 바로 지움
  // → 새로고침하거나 목록에서 다시 들어오면 안 나옴 (#275 CodeRabbit)
  // 받은 챌린지 id에 묶어서, 화면을 다시 그리지 않고 다른 챌린지 상세로 넘어가도 따라가지 않게 함
  const [notice] = useState(() => ({ forId: id, value: readCrisisNotice(location.state) }))
  const crisisNotice = notice.forId === id ? notice.value : null
  // 짝꿍 없이 막 만들었으면 짝꿍 초대를 한 번 안내 (만들기에서 넘김, 109 안내와 같이 한 번만, 12/11 팀 의견)
  const [pairHint] = useState(() => ({ forId: id, value: (location.state as { pair_hint?: unknown } | null)?.pair_hint === true }))
  const showPairHint = pairHint.forId === id && pairHint.value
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
  // 화면 기준 날짜 (KST). 자정, 화면 복귀, 체크 응답 때 다시 확인 → 버튼, 시작과 종료 여부, 진행도, 기록이 같은 날짜로 (지희 #353)
  const [today, refreshToday] = useSeoulToday()
  const thisWeek = weekStartOf(today)
  // 8-11 함께 채운 칸 (짝꿍 API와 같이 생김). 못 불러와도 상세는 그대로 보이게 카드만 뺌
  // 받은 챌린지 id와 같이 저장해서, 다른 챌린지로 넘어갔을 때 앞 챌린지 칸이 남지 않게 (#283 CodeRabbit)
  // 주도 같이 저장해서, 날짜가 바뀌어 새 주가 되면 새 응답이 오기 전까지 지난주 칸을 숨김
  const [progressState, setProgress] = useState<{ forId: number; forWeek: string; value: ChallengeProgress } | null>(null)
  const progress = progressState?.forId === challengeId && progressState.forWeek === thisWeek ? progressState.value : null
  const together = progress ? sharedDays(progress.members) : [] // 둘 다 체크한 요일
  const [progressKey, setProgressKey] = useState(0) // 체크를 바꾸면 늘려서 다시 부름
  const [managing, setManaging] = useState<'end' | 'delete' | 'join' | 'decline' | 'solo' | 'leave' | null>(null)
  const [manageError, setManageError] = useState('')
  // 끝내기, 삭제 응답이 왔을 때 아직 이 챌린지 화면인지 (떠난 뒤 이동, 상태 갱신이 일어나지 않게, #410 CodeRabbit)
  const activeId = useRef(challengeId)
  useEffect(() => {
    activeId.current = challengeId
    return () => {
      activeId.current = Number.NaN
    }
  }, [challengeId])

  useEffect(() => {
    if (!isPairChallengeEnabled || !Number.isSafeInteger(challengeId) || challengeId < 1) return
    const controller = new AbortController()
    readChallengeProgress(challengeId, thisWeek, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setProgress({ forId: challengeId, forWeek: thisWeek, value })
      })
      .catch(() => {
        if (!controller.signal.aborted) setProgress(null)
      })
    return () => controller.abort()
  }, [challengeId, progressKey, thisWeek])

  useEffect(() => {
    if (!Number.isSafeInteger(challengeId) || challengeId < 1) return
    const controller = new AbortController()
    void readChallenge(challengeId, controller.signal).then((challenge) => {
      if (controller.signal.aborted) return
      setResult(challenge)
      setError('') // 끝낸 뒤 다시 부르다 실패했던 오류도 지움
    }).catch((problem: unknown) => {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : '챌린지를 불러오지 못했어요.')
    })
    return () => controller.abort()
  }, [challengeId])

  // 종료 여부와 체크 가능은 불러온 날이 아니라 화면 기준 날짜로 다시 계산
  // (불러온 뒤 종료일이 지나면 마지막 주를 기록에 넣고, 시작 전엔 체크를 막음. 서버도 시작 전 체크는 거절)
  const detail = result && result.id === challengeId ? withToday(result, today) : undefined

  async function toggleCheck() {
    // 새 체크는 canCheck, 오늘 체크 취소는 canUndo (고르는 중에도 취소는 됨, #514 CodeRabbit)
    if (!detail || saving || !(detail.myChecks.includes(dateInSeoul()) ? canUndo : detail.canCheck)) return
    // 요청에 쓴 날짜로 달력도 고침 (자정 넘어 응답이 와도 같은 날, CodeRabbit #353)
    const day = dateInSeoul()
    // 화면을 그린 뒤 자정이 지났으면 쓰지 않고 오늘 기준으로 다시 그림 (어제 버튼으로 오늘 체크가 생기지 않게, CodeRabbit #353)
    if (day !== today) {
      refreshToday()
      setSaveError('날짜가 바뀌었어요. 오늘 기준으로 다시 확인하고 눌러 주세요.')
      return
    }
    setSaving(true)
    setSaveError('')
    // 체크할지 취소할지도 그 날짜에 기록이 있는지로 (자정이 지난 화면에서 어제 값으로 뒤집지 않게, 지희 #353)
    const wasChecked = detail.myChecks.includes(day)
    try {
      if (wasChecked) await undoChallengeCheck(challengeId, day)
      else await checkChallenge(challengeId, day)
      // 달력과 누적도 같이 (CodeRabbit #353). checkedToday는 바뀐 기록과 지금 날짜로 다시 계산
      setResult((current) => {
        if (current?.id !== challengeId) return current
        const myChecks = wasChecked ? current.myChecks.filter((date) => date !== day) : [...current.myChecks, day]
        return { ...current, myChecks, checkedToday: myChecks.includes(dateInSeoul()) }
      })
      setProgressKey((key) => key + 1)
      refreshToday() // 응답이 자정을 넘겨 왔으면 화면도 새 날짜로
    } catch (problem) {
      setSaveError(problem instanceof Error ? problem.message : '완료 체크를 저장하지 못했어요.')
    } finally {
      setSaving(false)
    }
  }

  // 끝내기 : 기록은 지난 챌린지로 남고, 이 화면은 끝난 챌린지로 다시 그림 (다시 도전하기가 보임)
  // 삭제 : 되돌릴 수 없어서 확인을 받고, 지운 뒤엔 목록으로 (뒤로 가기로 지운 화면에 오지 않게 replace)
  async function manage(action: 'end' | 'delete') {
    if (managing) return
    const ok = await ask(action === 'end' ? { message: END_CONFIRM, confirmLabel: '끝내기' } : { message: DELETE_CONFIRM, confirmLabel: '지우기' })
    if (!ok) return
    const startedFor = challengeId
    setManaging(action)
    setManageError('')
    try {
      if (action === 'end') {
        const ended = await endChallenge(startedFor)
        // end 200이 상세와 같은 본문이라 다시 불러오지 않고 그대로 그림 → 끝낸 날까지만 기록, 끝내기 버튼 없음 (#408, #410 지희, CodeRabbit)
        if (activeId.current === startedFor) setResult(ended)
      } else {
        await deleteChallenge(startedFor)
        if (activeId.current === startedFor) navigate('/challenges', { replace: true })
      }
    } catch (problem) {
      if (activeId.current === startedFor) setManageError(problem instanceof Error ? problem.message : '처리하지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setManaging(null)
    }
  }

  // 나가기 (8-8 leave). 그룹 호스트면 넘길 사람을 고르고, 후보가 한 명이면 그 사람에게 넘김
  async function leave() {
    if (managing || !detail) return
    const startedFor = challengeId
    const candidates = detail.mode === 'GROUP' && detail.isOwner ? detail.members : []
    let newOwnerId = candidates[0]?.userId
    const ok = await ask(
      candidates.length > 1
        ? {
            message: '새 호스트를 골라 주세요',
            content: <NewOwnerOptions members={candidates} onChange={(userId) => { newOwnerId = userId }} />,
            confirmLabel: '넘기고 나가기',
          }
        : { message: leaveConfirm(detail.mode, candidates[0]?.nickname), confirmLabel: '나가기' },
    )
    if (!ok) return
    setManaging('leave')
    setManageError('')
    try {
      await leaveChallenge(startedFor, newOwnerId)
      if (activeId.current === startedFor) navigate('/challenges', { replace: true })
    } catch (problem) {
      if (activeId.current === startedFor) setManageError(problem instanceof Error ? problem.message : '처리하지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setManaging(null)
    }
  }

  // 초대 수락, 거절 (8-8 join, decline), 짝꿍이 나갔을 때 혼자 계속 (continue-solo). 끝내기는 manage('end')와 같음
  async function answer(action: 'join' | 'decline' | 'solo') {
    if (managing) return
    if (action === 'decline' && !(await ask({ message: '초대를 거절할까요? 거절하면 이 챌린지가 내 목록에서 사라져요.', confirmLabel: '거절' }))) return
    const startedFor = challengeId
    setManaging(action)
    setManageError('')
    try {
      if (action === 'decline') {
        await declineChallenge(startedFor)
        if (activeId.current === startedFor) navigate('/challenges', { replace: true })
        return
      }
      const updated = action === 'join' ? await joinChallenge(startedFor) : await continueSolo(startedFor)
      if (activeId.current === startedFor) {
        setResult(updated)
        setProgressKey((key) => key + 1) // 수락하면 함께 채운 칸을 새로 부름
      }
    } catch (problem) {
      if (activeId.current === startedFor) setManageError(problem instanceof Error ? problem.message : '처리하지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setManaging(null)
    }
  }

  // 취소는 withToday가 다시 계산한 종료 여부까지 봄 (끝난 챌린지는 고칠 수 없음)
  const canUndo = Boolean(detail?.canUndo && !detail.isOver)

  const validId = Number.isSafeInteger(challengeId) && challengeId > 0
  // 버튼과 완료 안내는 기록과 지금 한국 날짜로 판단 (달력과 같은 기준, 지희 #353)
  const checkedToday = detail ? detail.myChecks.includes(today) : false
  const isThisWeekMet = detail
    ? recordWeeks(detail.startsOn, detail.endsOn, detail.myChecks, detail.timesPerWeek, today).some((week) => week.weekStart === thisWeek && week.isMet)
    : false
  return (
    <div className="challenge-detail">
      <TopBar title="챌린지" onBack={back} />
      <div ref={bodyRef} className="challenge-detail__body">
        {crisisNotice && <CrisisNoticeCard notice={crisisNotice} />}
        <section className="challenge-detail__card" aria-live="polite">
          {!validId || error ? (
            <p className="challenge-alert" role="alert">
              {error || '챌린지를 찾을 수 없어요.'}
            </p>
          ) : result?.id === challengeId ? (
            <>
              <h1 className="challenge-detail__title">{result.title}</h1>
              <p className="challenge-muted">{detail && periodText(detail.startsOn, detail.endsOn, today, detail.isOver).where}</p>
              {checkedToday && <p role="status">오늘 완료했어요.</p>}
              {detail?.myStatus === 'INVITED' && !detail.isOver && (
                <>
                  <p>짝꿍이 함께하자고 초대했어요. 함께하면 오늘부터 체크할 수 있어요.</p>
                  <div className="challenge-invite__actions">
                    <Button loading={managing === 'join'} disabled={managing !== null} onClick={() => void answer('join')}>
                      함께하기
                    </Button>
                    <Button variant="secondary" loading={managing === 'decline'} disabled={managing !== null} onClick={() => void answer('decline')}>
                      거절
                    </Button>
                  </div>
                </>
              )}
              {detail?.decisionRequired && (
                <>
                  <p>짝꿍이 챌린지에서 나갔어요. 혼자 계속할지, 여기서 끝낼지 골라 주세요. 그동안 한 기록은 그대로 남아요.</p>
                  <div className="challenge-invite__actions">
                    <Button loading={managing === 'solo'} disabled={managing !== null} onClick={() => void answer('solo')}>
                      혼자 계속하기
                    </Button>
                    <Button variant="secondary" loading={managing === 'end'} disabled={managing !== null} onClick={() => void manage('end')}>
                      끝내기
                    </Button>
                  </div>
                </>
              )}
              {(detail?.myStatus === 'INVITED' || detail?.decisionRequired) && manageError && (
                <p className="challenge-alert" role="alert">
                  {manageError}
                </p>
              )}
              {(detail?.canCheck || (checkedToday && canUndo)) && (
                <Button
                  variant={checkedToday ? 'secondary' : 'primary'}
                  fullWidth
                  loading={saving}
                  onClick={() => {
                    void toggleCheck()
                  }}
                >
                  {checkedToday ? '완료 체크 취소' : '오늘 완료 체크'}
                </Button>
              )}
              {saveError && (
                <p className="challenge-alert" role="alert">
                  {saveError}
                </p>
              )}
              {/* 끝난 챌린지는 같은 습관, 같은 주 목표로 다시 시작 (#354 1차, 지희 리뷰) */}
              {detail?.isOver && (
                <Link className="ui-btn ui-btn--primary ui-btn--full" to={retryChallengePath(detail.templateId, detail.timesPerWeek)}>
                  다시 도전하기
                </Link>
              )}
            </>
          ) : (
            <p role="status">챌린지를 불러오고 있어요.</p>
          )}
        </section>
        {showPairHint && (
          <p className="challenge-detail__card challenge-muted">
            짝꿍을 초대하면 함께하는 챌린지도 만들 수 있어요. <Link to="/pairs">짝꿍 초대하러 가기 →</Link>
          </p>
        )}
        {detail && !detail.isOver && isThisWeekMet && <GoalSurveyNote title="이번 주 목표를 채웠어요" />}
        {detail && <ChallengeSettings challenge={detail} today={today} />}
        {progress && detail && !detail.isOver && (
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
                {progress.members.length > 1 ? (
                  // 모두의 요일 칸을 위아래로 맞춰 둠. 모두 체크한 날만 진하게 (12/23 현영 의견)
                  <span className="pair-week" aria-hidden="true">
                    {WEEKDAYS.map((day) => (
                      <span key={day} className={`pair-week__day${together.includes(day) ? ' is-together' : member.checked_days.includes(day) ? ' is-checked' : ''}`}>
                        {WEEKDAY_LABEL[day]}
                      </span>
                    ))}
                  </span>
                ) : (
                  <span className="pair-progress__days" aria-hidden="true">
                    {member.checked_days.length > 0 ? member.checked_days.map((day) => WEEKDAY_LABEL[day]).join(', ') + ' 완료' : '이번 주 아직 없음'}
                  </span>
                )}
              </div>
            ))}
            {progress.members.length > 1 && (
              <>
                <p className={together.length > 0 ? 'pair-week__together' : 'challenge-muted'}>
                  {together.length > 0 ? `이번 주 ${together.length}일을 함께 해냈어요 (${together.map((day) => WEEKDAY_LABEL[day]).join(', ')})` : `${progress.members.length > 2 ? '모두' : '둘 다'} 체크한 날은 진하게 칠해져요.`}
                </p>
                <p className="challenge-muted">함께하는 사람에게는 닉네임, 챌린지 이름, 주간 목표 횟수, 날짜별 완료 여부가 보여요. 건강 수치는 보이지 않아요.</p>
              </>
            )}
          </section>
        )}
        {/* 응원 푸시를 누르면 여기로 옴 (8-12). 짝꿍이 나간 뒤에도 오늘 받은 응원은 보임 */}
        {isPairChallengeEnabled && detail && !detail.isOver && detail.myStatus === 'JOINED' && (detail.partners.length === 1 || detail.decisionRequired) && (
          <ChallengeCheers key={`${challengeId} ${today}`} challengeId={challengeId} nickname={detail.partners[0] ?? null} refreshKey={progressKey} />
        )}
        {detail && <ChallengeRecord challenge={detail} today={today} />}
        {/* 초대 수락 전, 계속할지 고르는 중엔 위 카드의 버튼만 (끝내기가 두 번 보이지 않게) */}
        {detail && detail.myStatus === 'JOINED' && !detail.decisionRequired && (
          <ChallengeManage
            actions={manageActions({ isOwner: detail.isOwner, memberCount: detail.members.length, hasOthers: detail.hasOthers, isOver: detail.isOver, checkCount: detail.myChecks.length })}
            busy={managing}
            error={manageError}
            onLeave={() => void leave()}
            onEnd={() => void manage('end')}
            onDelete={() => void manage('delete')}
          />
        )}
      </div>
      {confirmDialog}
    </div>
  )
}

type Detail = Awaited<ReturnType<typeof readChallenge>>

/** 기간과 설정 (12/10 "상세에 체크 버튼만 있음" 의견) */
function ChallengeSettings({ challenge, today }: { challenge: Detail; today: string }) {
  const period = periodText(challenge.startsOn, challenge.endsOn, today, challenge.isOver)
  return (
    <section className="challenge-detail__card" aria-labelledby="settings-title">
      <h2 id="settings-title" className="challenge-section__title">
        기간과 설정
      </h2>
      <dl className="challenge-facts">
        <div>
          <dt>기간</dt>
          <dd>{period.range}</dd>
        </div>
        <div>
          <dt>목표</dt>
          <dd>주 {challenge.timesPerWeek}회</dd>
        </div>
        {/* 짝꿍이 없는 챌린지는 줄을 뺌 ("혼자" 표현 안 씀, 12/11 팀 의견) */}
        {challenge.partners.length > 0 && (
          <div>
            <dt>함께</dt>
            <dd>{challenge.partners.join(', ')}님과 함께</dd>
          </div>
        )}
      </dl>
      {!challenge.isOver && <ChallengeIndexLink templateId={challenge.templateId} title={challenge.title} />}
    </section>
  )
}

/** 나가기, 끝내기, 삭제 (api.md 8-8). 할 수 있는 게 없으면 카드째 뺌 */
function ChallengeManage({ actions, busy, error, onLeave, onEnd, onDelete }: {
  actions: { canLeave: boolean; canEnd: boolean; canDelete: boolean }
  busy: 'end' | 'delete' | 'join' | 'decline' | 'solo' | 'leave' | null
  error: string
  onLeave: () => void
  onEnd: () => void
  onDelete: () => void
}) {
  if (!actions.canLeave && !actions.canEnd && !actions.canDelete) return null
  return (
    <section className="challenge-detail__card" aria-labelledby="manage-title">
      <h2 id="manage-title" className="challenge-section__title">
        챌린지 정리
      </h2>
      {actions.canLeave && (
        <>
          <p className="challenge-muted">나가도 함께하는 분은 계속할 수 있어요. 그동안 받은 물방울도 그대로 남아요.</p>
          <Button variant="secondary" fullWidth loading={busy === 'leave'} disabled={busy !== null} onClick={onLeave}>
            챌린지 나가기
          </Button>
        </>
      )}
      {actions.canEnd && (
        <>
          <p className="challenge-muted">끝내도 그동안 한 기록은 지난 챌린지에 남아요.</p>
          <Button variant="secondary" fullWidth loading={busy === 'end'} disabled={busy !== null} onClick={onEnd}>
            챌린지 끝내기
          </Button>
        </>
      )}
      {actions.canDelete && (
        <>
          <p className="challenge-muted">아직 체크한 기록이 없어서 지울 수 있어요. 잘못 만들었다면 지워 주세요.</p>
          <Button variant="ghost" fullWidth loading={busy === 'delete'} disabled={busy !== null} onClick={onDelete}>
            챌린지 삭제
          </Button>
        </>
      )}
      {error && (
        <p className="challenge-alert" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}

/** 내 기록 : 누적, 목표 채운 주, 주별 칸 (최신 주가 위) */
function ChallengeRecord({ challenge, today }: { challenge: Detail; today: string }) {
  const weeks = recordWeeks(challenge.startsOn, challenge.endsOn, challenge.myChecks, challenge.timesPerWeek, today)
  if (weeks.length === 0) return null
  const total = weeks.reduce((sum, week) => sum + week.checked, 0)
  // 이번 주는 아직 진행 중이라 "채운 주"에서 빼고 셈 (8-9 연속과 같은 기준). 끝난 챌린지는 마지막 주까지
  const finished = challenge.isOver ? weeks : weeks.filter((week) => week.weekStart !== weekStartOf(today))
  const met = finished.filter((week) => week.isMet).length
  return (
    <section className="challenge-detail__card" aria-labelledby="record-title">
      <h2 id="record-title" className="challenge-section__title">
        내 기록
      </h2>
      <p className="challenge-record__total">
        누적 {total}번{finished.length > 0 && <span className="challenge-muted">, 목표 채운 주 {finished.length}주 중 {met}주</span>}
      </p>
      <div className="challenge-record__head" aria-hidden="true">
        <span />
        {WEEKDAYS.map((day) => (
          <span key={day}>{WEEKDAY_LABEL[day]}</span>
        ))}
      </div>
      <ul className="challenge-record">
        {weeks.map((week) => (
          <li key={week.weekStart} className={week.isMet ? 'challenge-record__week is-met' : 'challenge-record__week'}>
            <span className="challenge-record__label">
              {monthDay(week.weekStart)}
              <span className="ui-visually-hidden">
                {' '}
                주, {week.checked}번{week.isMet ? ', 목표 채움' : ''}
                {week.checked > 0 && `, ${week.days.flatMap((day, i) => (day.isChecked && day.isInPeriod ? [WEEKDAY_LABEL[WEEKDAYS[i]]] : [])).join(' ')} 완료`}
              </span>
            </span>
            {week.days.map((day) => (
              <span
                key={day.date}
                aria-hidden="true"
                className={`challenge-record__day${day.isChecked && day.isInPeriod ? ' is-checked' : ''}${day.isInPeriod ? '' : ' is-out'}`}
              />
            ))}
          </li>
        ))}
      </ul>
      <p className="challenge-muted">진한 칸은 완료한 날, 테두리 주는 목표를 채운 주예요.</p>
    </section>
  )
}
