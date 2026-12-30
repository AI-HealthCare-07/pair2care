// frontend/src/components/home/TodayChallenges.tsx
// 홈 "오늘 할 챌린지" + 맨 위 "다음 챌린지"(11-8). 체크·추천 흐름은 민준 님 임시 홈(#92) 그대로 옮김
// 8장 챌린지 API가 머지되기 전 진짜 서버에서는 404 → "챌린지 서비스를 준비하고 있어요"

import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  dateInSeoul,
  checkChallenge,
  isChallengeDemo,
  listChallenges,
  readNextChallenge,
  undoChallengeCheck,
  type Challenge,
  type NextChallenge,
} from '../../api/challenges'
import { ApiError } from '../../api/client'
import { challengeWho } from '../../challenges/challengeForm'
import { useSeoulToday } from '../../challenges/seoulToday'
import Button from '../common/Button'
import ChallengeRow from '../common/ChallengeRow'
import { ChallengeIcon } from '../common/NavIcons'
import '../challenge/challenge.css'
import { applyCheck, showsChallengeSkeleton, type TodayProgress } from '../../home/homeView'
import Skeleton from '../common/Skeleton'

const remaining = (challenge: Challenge) => challenge.this_week.target - challenge.this_week.checked

const progressOf = (items: Challenge[]): TodayProgress => ({ done: items.filter(({ checked_today }) => checked_today).length, total: items.length })

type Props = {
  /** 체크하거나 취소한 챌린지 (바뀐 값) */
  onToggled: (challenge: Challenge) => void
  /** 홈 맨 위 한 줄에 쓸 오늘 챌린지 수 */
  onProgress: (progress: TodayProgress) => void
}

export default function TodayChallenges({ onToggled, onProgress }: Props) {
  const navigate = useNavigate()
  const [challenges, setChallenges] = useState<Challenge[]>([])
  const [loading, setLoading] = useState(true)
  const [next, setNext] = useState<NextChallenge | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [today] = useSeoulToday() // 자정이 지나면 목록을 다시 불러옴 (어제 체크, 지난주 횟수가 남지 않게)
  const [checks, setChecks] = useState(0) // 체크하거나 취소한 횟수 → 다음 챌린지만 다시 불러옴
  const [checking, setChecking] = useState<number>()
  const [error, setError] = useState<unknown>(null)
  const checkInFlight = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    void listChallenges(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setChallenges(items)
        setError(null) // 자정에 저절로 다시 불러와도 앞의 오류 안내가 남지 않게
        onProgress(progressOf(items))
      })
      .catch((problem: unknown) => {
        if (!controller.signal.aborted) setError(problem)
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [refresh, today, onProgress])

  useEffect(() => {
    const controller = new AbortController()
    void readNextChallenge(controller.signal)
      .then((recommendation) => {
        if (!controller.signal.aborted) setNext(recommendation)
      })
      .catch(() => {
        if (!controller.signal.aborted) setNext(null)
      })
    return () => controller.abort()
  }, [refresh, today, checks])

  const eligible = challenges.filter(
    (challenge) => !challenge.checked_today && !challenge.decision_required && remaining(challenge) > 0,
  )
  const recommended = eligible.find((challenge) => challenge.id === next?.challenge_id)
  const { done: completed } = progressOf(challenges)

  async function toggleCheck(challenge: Challenge) {
    if (checkInFlight.current) return
    checkInFlight.current = true
    setChecking(challenge.id)
    setError(null)
    const day = dateInSeoul()
    try {
      const week = challenge.checked_today ? await undoChallengeCheck(challenge.id) : await checkChallenge(challenge.id)
      if (day !== dateInSeoul()) return reload() // 기다리는 사이 자정이 지났으면 어제 체크라 오늘 목록에 표시하지 않음
      const items = applyCheck(challenges, challenge.id).map((item) => (item.id === challenge.id && week ? { ...item, this_week: week } : item))
      setChallenges(items)
      onProgress(progressOf(items))
      onToggled(items.find(({ id }) => id === challenge.id) ?? challenge) // 목록은 다시 안 부름 : 바뀐 줄을 이미 앎 (12/25 멘토링, 체크 한 번에 요청이 너무 많음)
      setChecks((count) => count + 1)
    } catch (problem) {
      setError(problem)
    } finally {
      checkInFlight.current = false
      setChecking(undefined)
    }
  }

  function reload() {
    setError(null)
    setLoading(true)
    setRefresh((value) => value + 1)
  }

  return (
    <section className="home-challenges" aria-labelledby="home-challenges-title">
      <div className="home-challenges__head">
        <h2 id="home-challenges-title" className="home-section-title">
          오늘 할 챌린지{challenges.length > 0 && ` ${completed}/${challenges.length}`}
        </h2>
        <Link className="home-link" to="/challenges">
          전체 보기
        </Link>
      </div>
      {isChallengeDemo && <p className="home-muted">체험 모드 (예시 챌린지)</p>}

      {!showsChallengeSkeleton(loading, challenges.length) && !error && recommended && next && (
        <div className="home-card" aria-live="polite">
          <h3 className="home-card__eyebrow">다음 챌린지</h3>
          <strong>{next.message}</strong>
          {next.source_url && /^https:\/\//.test(next.source_url) && (
            <a className="home-muted" href={next.source_url} target="_blank" rel="noreferrer">
              {next.source_title}
            </a>
          )}
          <p className="home-muted">이번 주 목표까지 {remaining(recommended)}회 남았어요.</p>
          <Link className="ui-btn ui-btn--secondary" to={`/challenges/${recommended.id}`}>
            이 챌린지 보기
          </Link>
        </div>
      )}

      {showsChallengeSkeleton(loading, challenges.length) && (
        <Skeleton card label="챌린지를 불러오고 있어요." lines={[55, 35]} />
      )}
      {error != null && (
        <div className="home-card">
          <p role="alert">
            {error instanceof ApiError && error.status === 404
              ? '챌린지 서비스를 준비하고 있어요.'
              : error instanceof Error
                ? error.message
                : '챌린지 상태를 확인하지 못했어요.'}
          </p>
          <Button variant="secondary" onClick={reload}>
            다시 확인
          </Button>
        </div>
      )}
      {/* 없을 때도 카드로 (한 줄만 있으면 비어 보임, 12/4). "챌린지 만들기"는 홈 맨 위에 있어 여기엔 안 둠 (12/23) */}
      {!loading && !error && challenges.length === 0 && (
        <div className="home-card home-challenges__empty">
          <span className="habit-badge" aria-hidden="true">
            <ChallengeIcon />
          </span>
          <strong>아직 참여 중인 챌린지가 없어요</strong>
          <p className="home-muted">걷기, 물 마시기처럼 작은 습관 하나부터 시작해 볼까요?</p>
        </div>
      )}
      {challenges.map((challenge) => (
        <ChallengeRow
          key={challenge.id}
          title={challenge.title}
          sub={`이번 주 ${challenge.this_week.checked}/${challenge.this_week.target}회`}
          who={challengeWho(challenge)}
          checked={challenge.checked_today}
          meta={checking === challenge.id ? '저장 중' : undefined}
          onToggle={
            !loading && !error && !challenge.decision_required && checking === undefined
              ? () => {
                  void toggleCheck(challenge)
                }
              : undefined
          }
          onOpen={() => navigate(`/challenges/${challenge.id}`)}
        />
      ))}
    </section>
  )
}
