// frontend/src/components/pair/CheerBox.tsx
// 짝꿍 응원 (api.md 8-12, REQ-PAIR-004). 홈 짝꿍 카드와 챌린지 상세가 같이 씀
//  - 받은 응원, 고를 말 3개, 직접 쓰기(50자). 챌린지마다 하루 1번이라 보내면 버튼 대신 보낸 말을 보임
//  - 위기 표현이면 서버가 보내지 않고 상담 안내를 줌 (REQ-NFR-015)
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useLocation } from 'react-router-dom'
import { CHEER_MAX, readCheers, sendCheer, type Cheers, type CheerResult } from '../../api/pairToday'
import Button from '../common/Button'
import Chip from '../common/Chip'
import CrisisNoticeCard from '../common/CrisisNoticeCard'
import Input from '../common/Input'
import './pair.css'

interface Props {
  challengeId: number
  nickname: string | null // 짝꿍이 챌린지에서 나갔으면 모름
  cheers: Cheers
  onSent: (message: string) => void
}

export default function CheerBox({ challengeId, nickname, cheers, onSent }: Props) {
  const [writing, setWriting] = useState(false)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState<CheerProblemResult | null>(null)
  const inFlight = useRef(false)
  const who = nickname ? `${nickname}님` : '짝꿍'
  const canSend = cheers.sent_cheer === null && cheers.cheer_options.length > 0 && !(problem?.kind === 'failed' && problem.closed)

  async function send(message: string) {
    if (inFlight.current || !message.trim()) return
    inFlight.current = true
    setSending(true)
    setProblem(null)
    const result = await sendCheer(challengeId, message)
    inFlight.current = false
    setSending(false)
    if (result.kind === 'sent') onSent(result.message)
    else setProblem(result)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  if (!canSend && !problem && cheers.sent_cheer === null && cheers.received_cheer === null) return null
  return (
    <div className="pair-cheer" aria-live="polite">
      {cheers.received_cheer !== null && (
        <div className="pair-cheer__said">
          <p className="pair-cheer__who">{cheers.is_received_yesterday ? `${who}이 어제 보낸 응원` : `${who}의 응원`}</p>
          <p className="pair-cheer__words">{cheers.received_cheer}</p>
        </div>
      )}
      {cheers.sent_cheer !== null && (
        <div className="pair-cheer__said pair-cheer__said--mine">
          <p className="pair-cheer__who">{who}에게 응원을 보냈어요</p>
          <p className="pair-cheer__words">{cheers.sent_cheer}</p>
        </div>
      )}
      {canSend && (
        <>
          <p className="pair-cheer__title">{who}에게 응원 한마디</p>
          <div className="pair-cheer__options">
            {cheers.cheer_options.map((option) => (
              <Chip key={option} mode="action" disabled={sending} onClick={() => void send(option)}>
                {option}
              </Chip>
            ))}
            <Chip mode="action" aria-expanded={writing} onClick={() => setWriting((open) => !open)}>
              직접 쓰기
            </Chip>
          </div>
          {writing && (
            <form className="pair-cheer__form" onSubmit={submit}>
              <Input label="직접 쓴 응원" hideLabel hint="짝꿍에게 그대로 보여요" placeholder={`${CHEER_MAX}자까지 쓸 수 있어요`} maxLength={CHEER_MAX} autoComplete="off" value={draft} onChange={(event) => setDraft(event.target.value)} />
              <Button type="submit" variant="accent" loading={sending} disabled={!draft.trim()}>
                보내기
              </Button>
            </form>
          )}
        </>
      )}
      {problem && <CheerProblem result={problem} />}
    </div>
  )
}

type CheerProblemResult = Exclude<CheerResult, { kind: 'sent' }>

/** 보내지 못한 이유. 위기 표현이면 상담 안내까지 */
export function CheerProblem({ result }: { result: CheerProblemResult }) {
  return (
    <>
      <p className={result.kind === 'crisis' ? 'pair-muted' : 'pair-alert'} role="alert">
        {result.message}
      </p>
      {result.kind === 'crisis' && <CrisisNoticeCard notice={result.notice} />}
    </>
  )
}

/** 챌린지 상세의 응원 카드. 따로 불러오고, 못 불러오거나 보여 줄 것이 없으면 카드를 뺌. 날짜나 챌린지가 바뀌면 key로 새로 시작 */
export function ChallengeCheers({ challengeId, nickname, refreshKey }: { challengeId: number; nickname: string | null; refreshKey: number }) {
  const [cheers, setCheers] = useState<Cheers | null>(null)
  const location = useLocation() // 이 화면을 보던 중에 응원 푸시를 눌러도 새 응원을 다시 부름
  useEffect(() => {
    let controller = new AbortController()
    const load = () => {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      readCheers(challengeId, signal).then(
        (value) => {
          if (!signal.aborted) setCheers(value)
        },
        () => undefined, // 보조 카드라 오류를 띄우지 않음. 다시 부르다 실패하면 보던 그대로
      )
    }
    // 폰에서 앱으로 돌아오면 그사이 온 응원이 보이게 (홈 짝꿍 카드와 같게, #595 현지 리뷰)
    const onVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      controller.abort()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [challengeId, refreshKey, location])

  if (!cheers || (cheers.cheer_options.length === 0 && cheers.sent_cheer === null && cheers.received_cheer === null)) return null
  return (
    <section id="cheer" className="challenge-detail__card" aria-labelledby="cheer-title">
      <h2 id="cheer-title" className="challenge-section__title">
        짝꿍 응원
      </h2>
      <CheerBox challengeId={challengeId} nickname={nickname} cheers={cheers} onSent={(message) => setCheers((current) => current && { ...current, sent_cheer: message })} />
    </section>
  )
}
