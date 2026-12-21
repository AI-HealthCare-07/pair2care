// frontend/src/pages/ChatPage.tsx
// 건강 도우미 챗봇 (S-xx 번호 미정, REQ-LLM-006, api.md 13장). 탭 화면 오른쪽 아래 버튼으로 들어옴
//  - 대화는 서버에 저장하지 않음 → 이 화면을 떠나면 사라짐 (최근 3턴만 질문과 같이 보냄, 13-1)
//  - 위기 표현은 109 카드, 나머지 멈춤 답은 받은 문장 그대로 (13-2 hold_reason)
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { askQuestion, isChatBusy, isChatEnabled, waitAnswer, withRecheckedAnswer, type ChatTurn } from '../api/chat'
import { ApiError } from '../api/client'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import { MEDICAL_NOTICE_LINES } from '../components/common/medicalNoticeText'
import TopBar from '../components/common/TopBar'
import { nextActions } from '../components/chat/nextActions'
import { CHAT_WAIT_STEPS } from '../components/chat/waitSteps'
import { hasPreviousEntry } from '../navigation/historyState'
import { INDEX_NAME } from '../prediction/labels'
import '../components/chat/chat.css'

const MAX_QUESTION_LENGTH = 300 // 13-1
// 범위 밖 안내(fixed_answers.py out_of_scope)의 예시와 같음
const EXAMPLES = ['나 오늘 너무 짜게 먹었나?', '요즘 내 혈압 괜찮아?', '짬뽕이랑 냉면 중에 뭐가 더 짜?']
// AI 기본법(2026-01-22 시행) 제31조 생성형 AI 사전 고지 (#373 현영 리뷰). 처음 안내는 첫 질문 뒤 사라져서 고정 줄에 둠
const AI_NOTICE = 'AI가 내 기록으로 만든 답이에요.'
// 서버 CRISIS_NOTICE, EMERGENCY_NOTICE의 title, phone과 같음 (13-1, 13-2는 message만 answer로 줌)
const CRISIS_CARD = { title: '혹시 마음이 힘드신가요?', phone: '109' }
const EMERGENCY_CARD = { title: '지금 몸이 많이 불편하신가요?', phone: '119' }

export default function ChatPage() {
  const navigate = useNavigate()
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [searchParams, setSearchParams] = useSearchParams()
  // 기록 화면 "지난주랑 비교해 줘" 칩(M07)이 ?q=로 질문을 넘김. 입력칸만 채우고 보내기는 사용자가 누름
  const [draft, setDraft] = useState(() => (searchParams.get('q') ?? '').slice(0, MAX_QUESTION_LENGTH))
  const [pending, setPending] = useState<string | null>(null) // 답을 기다리는 질문
  const [rechecking, setRechecking] = useState<number | null>(null) // 늦은 답을 다시 확인하는 턴
  const [error, setError] = useState<string | null>(null)
  const [waitStep, setWaitStep] = useState(0) // 기다리는 동안 문구 단계 (CHAT_WAIT_STEPS)
  const controller = useRef<AbortController | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => () => controller.current?.abort(), []) // 화면을 떠나면 기다리던 답은 버림
  // ?q=는 처음 한 번만 읽고 주소에서 지움 : 남아 있으면 보낸 뒤 새로고침할 때 질문이 다시 채워짐 (#426 현영 리뷰)
  useEffect(() => {
    if (searchParams.has('q')) setSearchParams({}, { replace: true })
  }, [searchParams, setSearchParams])
  // 중괄호로 감쌈 : 요즘 크롬은 scrollIntoView가 Promise를 돌려줘서, 그대로 돌려주면 React가 정리 함수로 부르다 깨짐
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [turns, pending])
  // 기다리는 동안 문구를 단계별로 바꿈 (첫 단계는 ask에서 맞춤). 답이 오면(pending null) 타이머를 지움
  useEffect(() => {
    if (pending === null) return
    const timers = CHAT_WAIT_STEPS.slice(1).map((step, index) => setTimeout(() => setWaitStep(index + 1), step.afterMs))
    return () => timers.forEach(clearTimeout)
  }, [pending])

  async function ask(text: string) {
    const question = text.trim()
    if (!question || isChatBusy(pending, rechecking)) return // 다시 확인하는 중엔 새 질문을 막음 (취소가 엉키지 않게)
    setDraft('')
    setError(null)
    setWaitStep(0)
    setPending(question)
    const current = new AbortController() // 끝날 때 ref가 아니라 이 요청의 신호를 봄 (#381 CodeRabbit)
    controller.current = current
    try {
      const answer = await askQuestion(question, turns, current.signal)
      setTurns((prev) => [...prev, { question, ...answer }])
    } catch (problem) {
      if (current.signal.aborted) return
      setError(problem instanceof ApiError ? problem.message : '답을 받지 못했어요. 잠시 후 다시 물어봐 주세요.')
      setDraft(question) // 다시 보내기 쉽게 되돌려 둠
    } finally {
      setPending(null)
    }
  }

  // 늦은 답(PENDING 그대로)은 같은 작업 ID로 이어서 확인 (#375). 질문을 다시 보내지 않아 하루 횟수도 안 씀
  async function recheck(index: number, taskId: string) {
    if (isChatBusy(pending, rechecking)) return
    setError(null)
    setRechecking(index)
    const current = new AbortController()
    controller.current = current
    try {
      const answer = await waitAnswer(taskId, current.signal)
      setTurns((prev) => withRecheckedAnswer(prev, index, answer))
    } catch (problem) {
      if (current.signal.aborted) return
      setError(problem instanceof ApiError ? problem.message : '답을 받지 못했어요. 잠시 후 다시 물어봐 주세요.')
    } finally {
      setRechecking(null)
    }
  }

  // CHAT_API_READY를 끄면 주소로 들어와도 홈으로 (버튼도 안 보임)
  if (!isChatEnabled) return <Navigate to="/home" replace />

  function submit(event: FormEvent) {
    event.preventDefault()
    void ask(draft)
  }

  return (
    <div className="chat-page">
      <TopBar title="건강 도우미" onBack={() => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/home'))} />
      <div className="chat-page__body" aria-live="polite">
        {/* AI 고지와 의료 안내는 본문 맨 위 한 줄, 스크롤해도 붙어 있음 (CLAUDE.md 5장, 12/11 지연) */}
        <p className="chat-notice" role="note">
          <span className="ui-notice__icon" aria-hidden="true">
            !
          </span>
          <span>{[AI_NOTICE, ...MEDICAL_NOTICE_LINES].join(' ')}</span>
        </p>
        {turns.length === 0 && !pending && (
          <>
            <p className="chat-intro">
              내 건강 기록, 식단, 챌린지, {INDEX_NAME} 결과를 물어보세요.
              <br />
              기록에 있는 값으로만 답해요.
            </p>
            <div className="chat-examples">
              {EXAMPLES.map((example) => (
                <Chip key={example} mode="action" onClick={() => void ask(example)}>
                  {example}
                </Chip>
              ))}
            </div>
          </>
        )}
        {turns.map((turn, index) => (
          <div key={index} className="chat-turn">
            <p className="chat-bubble chat-bubble--me">{turn.question}</p>
            {turn.holdReason === 'crisis' || turn.holdReason === 'emergency' ? (
              <CrisisNoticeCard notice={{ ...(turn.holdReason === 'crisis' ? CRISIS_CARD : EMERGENCY_CARD), message: turn.answer }} />
            ) : (
              <p className="chat-bubble chat-bubble--bot">{turn.answer}</p>
            )}
            {index === turns.length - 1 && !pending && <NextActionRow turn={turn} onAsk={(text) => void ask(text)} />}
            {turn.lateTaskId && (
              <Button
                variant="secondary"
                className="chat-recheck"
                loading={rechecking === index}
                disabled={pending !== null || (rechecking !== null && rechecking !== index)}
                onClick={() => void recheck(index, turn.lateTaskId!)}
              >
                다시 확인하기
              </Button>
            )}
          </div>
        ))}
        {pending && (
          <>
            <p className="chat-bubble chat-bubble--me">{pending}</p>
            <div className="chat-bubble chat-bubble--bot chat-wait">
              <span className="chat-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
              {/* 모든 문구를 한 칸에 겹쳐 가장 긴 문구 너비를 잡아 둠 (안 보이고 안 읽힘). 읽히는 건 role="status" 하나 */}
              <span className="chat-wait__text">
                {CHAT_WAIT_STEPS.map((step) => (
                  <span key={step.text} className="chat-wait__ghost" aria-hidden="true">
                    {step.text}
                  </span>
                ))}
                <span role="status">{CHAT_WAIT_STEPS[waitStep].text}</span>
              </span>
            </div>
          </>
        )}
        {error && (
          <p className="chat-alert" role="alert">
            {error}
          </p>
        )}
        <p className="chat-note">대화는 30일 동안 보관돼요. 지난 대화 보기는 준비 중이에요.</p>
        <div ref={bottom} className="chat-end" />
      </div>
      <form className="chat-form" onSubmit={submit}>
        <input
          className="chat-form__input"
          aria-label="질문"
          placeholder="궁금한 걸 물어보세요"
          maxLength={MAX_QUESTION_LENGTH}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <Button type="submit" className="chat-form__send" aria-label="보내기" loading={pending !== null} disabled={!draft.trim() || rechecking !== null}>
          {/* 종이비행기 (12/11 지연) */}
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M22 2 11 13" />
            <path d="M22 2 15 22l-4-9-9-4 20-7z" />
          </svg>
        </Button>
      </form>
    </div>
  )
}

/** 마지막 답 아래 다음 행동 : 근거 화면 버튼, 기록이 없으면 기록하러 가기, 꼬리 질문 (12/15 멘토링) */
function NextActionRow({ turn, onAsk }: { turn: ChatTurn; onAsk: (text: string) => void }) {
  const { links, followUps } = nextActions(turn)
  if (links.length === 0 && followUps.length === 0) return null
  return (
    <div className="chat-next" aria-label="다음에 할 수 있는 것">
      {links.map((link) => (
        <Link key={link.to} className="ui-btn ui-btn--secondary chat-next__link" to={link.to}>
          {link.label}
        </Link>
      ))}
      {followUps.map((text) => (
        <Chip key={text} mode="action" onClick={() => onAsk(text)}>
          {text}
        </Chip>
      ))}
    </div>
  )
}
