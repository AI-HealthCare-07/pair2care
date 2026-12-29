// frontend/src/components/challenge/ChallengeInvites.tsx
// S-13 위 "초대받은 챌린지" (api.md 8-8 join, decline, 12/17 짝꿍 챌린지 켜기)
//  - 짝꿍이 1:1 챌린지를 만들면 나는 INVITED. 수락하면 상세로 가서 바로 체크할 수 있고, 거절하면 목록에서 사라짐
//  - 수락 전에는 체크, 함께 채운 칸(8-11)이 안 됨 (서버가 JOINED만 받음)
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { declineChallenge, joinChallenge, type Challenge } from '../../api/challenges'
import { ApiError } from '../../api/client'
import Button from '../common/Button'

interface Props {
  items: Challenge[]
  /** 초대 목록을 못 불러옴 : 빈 목록과 구분해 안내와 다시 불러오기를 보여 줌 (#514 CodeRabbit) */
  loadFailed?: boolean
  /** 거절하거나 수락에 실패해 목록이 바뀌었을 수 있을 때 다시 불러오기 */
  onChanged: () => void
}

export default function ChallengeInvites({ items, loadFailed = false, onChanged }: Props) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState<{ id: number; action: 'join' | 'decline' } | null>(null)
  const [error, setError] = useState('')
  // 응답을 기다리는 사이 화면을 떠났으면 이동, 다시 불러오기, 상태 바꾸기를 하지 않음 (#514 CodeRabbit)
  const isAlive = useRef(true)
  useEffect(() => {
    isAlive.current = true
    return () => {
      isAlive.current = false
    }
  }, [])

  async function answer(challenge: Challenge, action: 'join' | 'decline') {
    if (busy) return
    setBusy({ id: challenge.id, action })
    setError('')
    try {
      if (action === 'join') {
        await joinChallenge(challenge.id)
        if (isAlive.current) navigate(`/challenges/${challenge.id}`)
        return
      }
      await declineChallenge(challenge.id)
      if (isAlive.current) onChanged()
    } catch (problem) {
      if (!isAlive.current) return
      setError(problem instanceof ApiError ? problem.message : '처리하지 못했어요. 잠시 후 다시 시도해 주세요.')
      onChanged() // 짝꿍 관계가 끝났거나 이미 끝난 챌린지면 목록을 맞춤
    } finally {
      if (isAlive.current) setBusy(null)
    }
  }

  if (loadFailed)
    return (
      <div className="challenge-section">
        <p className="challenge-alert" role="alert">
          초대받은 챌린지를 불러오지 못했어요.
        </p>
        <Button variant="secondary" fullWidth onClick={onChanged}>
          초대 다시 불러오기
        </Button>
      </div>
    )
  if (items.length === 0) return null
  return (
    <div className="challenge-section" aria-labelledby="invite-title">
      <h2 id="invite-title" className="challenge-section__title">
        초대받은 챌린지 {items.length}개
      </h2>
      {error && (
        <p className="challenge-alert" role="alert">
          {error}
        </p>
      )}
      <ul className="challenge-list">
        {items.map((challenge) => (
          <li key={challenge.id} className="challenge-invite">
            <p className="challenge-invite__title">{challenge.title}</p>
            <p className="challenge-muted">짝꿍이 함께하자고 초대했어요, 주 {challenge.this_week.target}회</p>
            <div className="challenge-invite__actions">
              <Button
                variant="primary"
                loading={busy?.id === challenge.id && busy.action === 'join'}
                disabled={busy !== null}
                onClick={() => void answer(challenge, 'join')}
              >
                함께하기
              </Button>
              <Button
                variant="secondary"
                loading={busy?.id === challenge.id && busy.action === 'decline'}
                disabled={busy !== null}
                onClick={() => void answer(challenge, 'decline')}
              >
                거절
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
