// frontend/src/components/record/ChallengeRateCard.tsx
// 기록 탭 위 "이번 주 챌린지 달성률" 카드 · REQ-DASH-002·004 · api.md 8-9(목록), 8-13(계산식)
//  - 참여 중(JOINED)인 진행 중 챌린지의 이번 주 체크를 모아 % + 막대, 챌린지별 N/목표
//  - 문구는 달성률로만 (REQ-NFR-003): 다 채우면 "이번 주 목표를 달성했어요!"
//  - 참여 중인 챌린지가 없으면 안내 문구만 (챌린지 목록 화면이 붙으면 [챌린지 보러 가기] 추가), 못 불러오면 조용히 숨김
//  - 기록 탭(RecordsPage)과 식단 탭(MealsPage) 위에 같은 카드
// 7-3 summary.challenge와 같은 식이지만 8-9로 직접 계산함: 챌린지별 줄은 8-9에만 있고, 7-3 achievement_rate(소수 둘째 자리)는 23/40 같은 경계에서 1%p 어긋날 수 있음

import { useEffect, useState } from 'react'
import { listChallenges, type Challenge } from '../../api/challenges'
import { weeklyChallengeRate } from '../../records/challengeRate'
import './record.css'

export default function ChallengeRateCard() {
  const [challenges, setChallenges] = useState<Challenge[] | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    listChallenges(controller.signal)
      .then(setChallenges)
      .catch(() => {
        // 보조 카드라 실패하면 숨김
      })
    return () => controller.abort()
  }, [])

  if (!challenges) return null
  const rate = weeklyChallengeRate(challenges)

  return (
    <section className="record-card" aria-labelledby="challenge-rate-title">
      <div className="record-card__head">
        <h2 id="challenge-rate-title" className="record-card__title">
          이번 주 챌린지
        </h2>
        {rate && <span className="challenge-rate__percent">{rate.percent}%</span>}
      </div>
      {rate ? (
        <>
          <div
            className="challenge-rate__track"
            role="progressbar"
            aria-labelledby="challenge-rate-title"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={rate.percent}
          >
            <span className="challenge-rate__bar" style={{ width: `${rate.percent}%` }} />
          </div>
          <p className="record-muted">
            {rate.filled === rate.target
              ? '이번 주 목표를 달성했어요!'
              : `목표 ${rate.target}번 중 ${rate.filled}번 채웠어요.`}
          </p>
          <ul className="record-list">
            {challenges.map((challenge) => (
              <li key={challenge.id} className="record-list__row">
                <span>{challenge.title}</span>
                <span className="record-muted">
                  {Math.min(challenge.this_week.checked, challenge.this_week.target)}/{challenge.this_week.target}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="record-muted">아직 참여 중인 챌린지가 없어요.</p>
      )}
    </section>
  )
}
