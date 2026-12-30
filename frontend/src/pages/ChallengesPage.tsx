// frontend/src/pages/ChallengesPage.tsx
// S-13 챌린지 목록 (Figma M21, api.md 8-9 + 8-1). 위: 진행 중인 내 챌린지, 아래: 해 볼 수 있는 기본 습관 7종 (12/4)
//  - 이미 진행 중인 기본 습관은 아래 목록에서 뺌 (8-9 challenge_template_id). 7종을 다 하고 있으면 한 줄 안내
//  - 없을 때 "만들기" 버튼을 한 번 더 누르지 않게, 기본 습관을 바로 보여 주고 누르면 만들기(S-14)에 그 습관이 골라진 채로 감
//  - 줄을 누르면 상세(S-15)로. 왼쪽 원을 누르면 오늘 체크, 다시 누르면 취소 (홈과 같은 동작, 12/14 지연)
//  - 진행 중 줄 오른쪽 : 지난 주들 칸(목표 채운 주만 오른쪽부터 칠함) + 채운 칸 바로 왼쪽에 이번 주 칸(깜빡임, 목표 채우면 칠함) (12/11 지연)
//  - 맨 아래 지난 챌린지는 최근 3개만, 더 있으면 "지난 챌린지 모두 보기"(/challenges/past) (12/11 지연)
//    (8-9 view=PAST, #354): 기간이 다 됐거나 직접 끝낸 것. 오른쪽은 "4주 중 3주 달성"(끝난 방식이 아니라 얼마나 했는지), 종료일 전에 끝낸 것만 "기간 전 마침". 누르면 끝난 챌린지 상세
//    못 불러오면 칸만 숨김 (보조 목록). 서버가 view를 모르면 빈 목록이라 칸이 안 보임
//  - 맨 위 "초대받은 챌린지" : 짝꿍이 보낸 1:1 초대(INVITED)를 함께하기(8-8 join) / 거절(decline) (12/17 짝꿍 챌린지 켜기)
//  - 짝꿍이 나가 계속할지 골라야 하는 챌린지(decision_required)는 줄 아래 문구로 알리고, 누르면 상세에서 고름
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { checkChallenge, dateInSeoul, listChallengeInvites, listChallengeTemplates, listChallenges, listPastChallenges, undoChallengeCheck, type Challenge, type ChallengeTemplate, type PastChallenge } from '../api/challenges'
import { isPairChallengeEnabled } from '../api/pairs'
import { ApiError } from '../api/client'
import ChallengeRow from '../components/common/ChallengeRow'
import ChallengeInvites from '../components/challenge/ChallengeInvites'
import { ChallengeIcon } from '../components/common/NavIcons'
import GoalSurveyNote from '../components/challenge/GoalSurveyNote'
import HabitIcon from '../components/challenge/HabitIcon'
import PastChallengeRow from '../components/challenge/PastChallengeRow'
import WeekMeter from '../components/challenge/WeekMeter'
import '../components/challenge/challenge.css'
import { applyTodayCheck, availableTemplates, challengeSubText, challengeWho, templateLabel } from '../challenges/challengeForm'
import { useSeoulToday } from '../challenges/seoulToday'
import Skeleton from '../components/common/Skeleton'

type View = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; items: Challenge[] }
type Templates = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; items: ChallengeTemplate[] }

const errorText = (problem: unknown, fallback: string) => (problem instanceof ApiError ? problem.message : fallback)

export default function ChallengesPage() {
  const navigate = useNavigate()
  const [view, setView] = useState<View>({ kind: 'loading' })
  const [templates, setTemplates] = useState<Templates>({ kind: 'loading' })
  const [past, setPast] = useState<PastChallenge[]>([])
  const [invites, setInvites] = useState<Challenge[]>([])
  const [invitesFailed, setInvitesFailed] = useState(false)
  const [invitesKey, setInvitesKey] = useState(0) // 거절하면 늘려서 초대 목록만 다시 부름
  const [checkError, setCheckError] = useState<string>()
  const checkInFlight = useRef(false)
  const isAlive = useRef(true) // 화면을 떠난 뒤 체크 응답이 와도 상태를 안 바꿈 (#397 CodeRabbit)
  // 목록의 checked_today는 불러온 날짜 기준이라, KST 날짜가 바뀌면(자정, 화면 복귀) 다시 불러오고 그 전엔 원을 못 누름 (#397 CodeRabbit)
  const [today] = useSeoulToday()
  const [listDay, setListDay] = useState<string>()
  const listDayRef = useRef<string | undefined>(undefined) // 응답이 늦게 올 때 그 사이 목록 날짜가 바뀌었는지 비교용 (#397 CodeRabbit)

  useEffect(() => {
    isAlive.current = true
    return () => {
      isAlive.current = false
    }
  }, [])

  // 오늘 체크, 취소 (홈 TodayChallenges와 같은 API). 저장되면 그 줄을 바로 바꾸고, 목록을 다시 받아 이번 주 칸까지 맞춤.
  // 다시 받기만 실패하면 저장 실패와 따로 알림 (저장은 됐으니 같은 요청을 또 보내지 않게, #397 CodeRabbit)
  async function toggleCheck(challenge: Challenge) {
    // 자정 직후 훅이 날짜를 바꾸기 전(최대 1초) 눌러도, 누른 순간의 KST 날짜가 목록 날짜와 같을 때만
    const day = dateInSeoul()
    if (checkInFlight.current || listDayRef.current !== day) return
    checkInFlight.current = true
    setCheckError(undefined)
    const wasChecked = challenge.checked_today
    const isStillSameDay = () => isAlive.current && listDayRef.current === day // 응답 사이 날짜가 바뀌면 새 날짜 목록을 덮어쓰지 않음
    try {
      try {
        if (wasChecked) await undoChallengeCheck(challenge.id, day)
        else await checkChallenge(challenge.id, day)
      } catch (problem) {
        if (isStillSameDay()) setCheckError(errorText(problem, '체크를 저장하지 못했어요. 잠시 후 다시 시도해 주세요.'))
        return
      }
      if (!isStillSameDay()) return
      setView((prev) => (prev.kind === 'ready' ? { kind: 'ready', items: applyTodayCheck(prev.items, challenge.id, !wasChecked) } : prev))
      try {
        const items = await listChallenges(new AbortController().signal)
        if (isStillSameDay()) setView({ kind: 'ready', items })
      } catch {
        if (isStillSameDay()) setCheckError('체크는 저장했어요. 이번 주 칸은 화면을 다시 열면 맞춰져요.')
      }
    } finally {
      checkInFlight.current = false
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    listChallenges(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setView({ kind: 'ready', items })
        listDayRef.current = today
        setListDay(today)
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setView({ kind: 'error', message: errorText(problem, '챌린지를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.') })
      })
    return () => controller.abort()
  }, [today])

  useEffect(() => {
    const controller = new AbortController()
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

  // 초대받은 챌린지 : 못 불러오면 안내와 다시 불러오기 (초대를 볼 수 있는 곳이 여기뿐이라 숨기지 않음)
  useEffect(() => {
    if (!isPairChallengeEnabled) return
    const controller = new AbortController()
    listChallengeInvites(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setInvites(items)
        setInvitesFailed(false)
      })
      .catch(() => {
        if (!controller.signal.aborted) setInvitesFailed(true) // 빈 목록과 구분 (#514 CodeRabbit)
      })
    return () => controller.abort()
  }, [invitesKey])

  // 내 목록을 기다리는 동안은 보여 주지 않음 (진행 중인 습관이 잠깐 섞여 보이지 않게, #264 CodeRabbit).
  // 내 목록을 못 불러왔으면 빼지 않고 7종을 다 보여 줌
  const waitingMine = view.kind === 'loading'
  const offered =
    templates.kind === 'ready' && !waitingMine
      ? availableTemplates(templates.items, view.kind === 'ready' ? view.items : [])
      : []

  return (
    <section className="challenge-page" aria-labelledby="challenge-title">
      <h1 id="challenge-title" className="ui-visually-hidden">챌린지</h1>
      <div className="wide-grid">
        <div className="wide-main">
          <ChallengeInvites items={invites} loadFailed={invitesFailed} onChanged={() => setInvitesKey((key) => key + 1)} />
          {view.kind === 'loading' && <Skeleton card label="챌린지를 불러오고 있어요." lines={[55, 35]} />}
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
              <p className="challenge-muted">작은 습관 하나부터 시작해 볼까요?</p>
            </div>
          )}
          {view.kind === 'ready' && view.items.length > 0 && (
            <div className="challenge-section">
              <h2 className="challenge-section__title">진행 중 {view.items.length}개</h2>
              {checkError && (
                <p className="challenge-alert" role="alert">
                  {checkError}
                </p>
              )}
              <ul className="challenge-list">
                {view.items.map((challenge) => (
                  <li key={challenge.id}>
                    <ChallengeRow
                      title={challenge.title}
                      sub={challenge.decision_required ? '짝꿍이 나갔어요. 계속할지 골라 주세요' : challengeSubText(challenge)}
                      who={challengeWho(challenge)}
                      meta={
                        // 지난 주들 달성 칸은 서버가 total_weeks를 줄 때만 (#354), 그 전엔 이번 주 횟수만
                        challenge.total_weeks === undefined || challenge.achieved_weeks === undefined ? (
                          `${challenge.this_week.checked}/${challenge.this_week.target}`
                        ) : (
                          <WeekMeter
                            total={challenge.total_weeks}
                            achieved={challenge.achieved_weeks}
                            current={challenge.this_week}
                            label={`지난 ${challenge.total_weeks}주 중 ${challenge.achieved_weeks}주 달성, 이번 주 ${challenge.this_week.target}번 중 ${challenge.this_week.checked}번`}
                          />
                        )
                      }
                      checked={challenge.checked_today}
                      // 저장 중 두 번 눌러도 checkInFlight가 막음 (원 모양이 깜빡이지 않게 버튼은 그대로 둠)
                      onToggle={
                        !challenge.decision_required && listDay === today
                          ? () => {
                              void toggleCheck(challenge)
                            }
                          : undefined
                      }
                      onOpen={() => navigate(`/challenges/${challenge.id}`)}
                    />
                  </li>
                ))}
              </ul>
              {/* 오늘 받은 목록일 때만. 켜 둔 채 새 주가 되면 지난주 달성과 설문 완료가 남지 않게 (#616 CodeRabbit) */}
              {listDay === today && view.items.some((item) => item.this_week.checked >= item.this_week.target) && (
                <GoalSurveyNote title="이번 주 목표를 채운 챌린지가 있어요" />
              )}
            </div>
          )}
        </div>
        <div className="wide-side">
          <div className="challenge-section">
            <h2 className="challenge-section__title">해 볼 수 있는 챌린지</h2>
            {(templates.kind === 'loading' || (templates.kind === 'ready' && waitingMine)) && (
              <Skeleton card label="습관 목록을 불러오고 있어요." lines={[40, 60, 40]} />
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
            {templates.kind === 'ready' && !waitingMine && (
              <ul className="habit-grid habit-grid--list">
                {/* 직접 만들기를 맨 앞에 (S-14와 같게, 하단 탭으로 와도 보이게 12/18) */}
                <li>
                  <Link className="habit-tile" to="/challenges/new?template=custom">
                    <HabitIcon category={null} />
                    <span>직접 만들기</span>
                    <span className="habit-tile__sub">이름과 횟수를 정해요</span>
                  </Link>
                </li>
                {offered.map((template) => (
                  <li key={template.id}>
                    <Link className="habit-tile" to={`/challenges/new?template=${template.id}`}>
                      <HabitIcon category={template.category} />
                      <span>{templateLabel(template)}</span>
                      <span className="habit-tile__sub">기본 주 {template.default_times_per_week}회</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
        <div className="wide-below">
          {past.length > 0 && (
            <div className="challenge-section">
              <h2 className="challenge-section__title">지난 챌린지</h2>
              <ul className="challenge-list">
                {past.slice(0, RECENT_PAST).map((item) => (
                  <li key={item.id}>
                    <PastChallengeRow item={item} />
                  </li>
                ))}
              </ul>
              {past.length > RECENT_PAST && (
                <Link className="challenge-more" to="/challenges/past">
                  지난 챌린지 모두 보기 ({past.length}) →
                </Link>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

const RECENT_PAST = 3 // 목록 아래엔 최근 것만, 나머지는 지난 챌린지 모두 보기 (12/11 지연, 화면이 길어지지 않게)
