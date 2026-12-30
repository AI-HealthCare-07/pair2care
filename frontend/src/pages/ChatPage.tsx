// frontend/src/pages/ChatPage.tsx
// 챗봇 토닥 (S-xx 번호 미정, REQ-LLM-006, api.md 13장). 탭 화면 오른쪽 아래 버튼으로 들어옴
//  - 들어오면 최근 30일 대화를 위에 보여 줌 (13-4). 이어 묻기에는 오늘 나눈 최근 3턴을 보냄 (13-1)
//  - 위기 표현은 109 카드, 나머지 멈춤 답은 받은 문장 그대로 (13-2 hold_reason)
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { dateInSeoul } from '../api/challenges'
import { askQuestion, clearPastTurns, getPastTurns, isChatBusy, isChatEnabled, waitAnswer, withRecheckedAnswer, type ChatTurn, type PastTurn } from '../api/chat'
import { ApiError } from '../api/client'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import { MEDICAL_NOTICE_LINES } from '../components/common/medicalNoticeText'
import TopBar from '../components/common/TopBar'
import { useConfirm } from '../components/common/useConfirm'
import BotText from '../components/chat/BotText'
import Todak from '../components/chat/Todak'
import { nextActions } from '../components/chat/nextActions'
import { rememberNotice, todayTurns, withDayLabels, withoutShown } from '../components/chat/pastChat'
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
  // 지난 대화 (13-4). 못 불러와도 질문은 할 수 있음
  const [past, setPast] = useState<PastTurn[]>([])
  const [pastCursor, setPastCursor] = useState<number | null>(null)
  const [pastState, setPastState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [pastRequest, setPastRequest] = useState<{ cursor: number | null; shown: ChatTurn[] }>({ cursor: null, shown: [] })
  const [askConfirm, confirmDialog] = useConfirm()
  const [clearing, setClearing] = useState(false)
  const heightBefore = useRef<number | null>(null) // 더 보기 전 화면 높이. 위에 붙은 만큼 내려서 보던 자리를 지킴

  useEffect(() => () => controller.current?.abort(), []) // 화면을 떠나면 기다리던 답은 버림 (답은 서버에 저장돼 다시 들어오면 보임)

  useEffect(() => {
    if (!isChatEnabled) return
    const current = new AbortController()
    getPastTurns(pastRequest.cursor, current.signal)
      .then((page) => {
        if (current.signal.aborted) return
        heightBefore.current = pastRequest.cursor === null ? null : document.documentElement.scrollHeight
        setPast((prev) => (pastRequest.cursor === null ? withoutShown(page.turns, pastRequest.shown) : [...page.turns, ...prev]))
        setPastCursor(page.nextCursor)
        setPastState('ready')
      })
      .catch(() => {
        if (!current.signal.aborted) setPastState('error')
      })
    return () => current.abort()
  }, [pastRequest])
  useLayoutEffect(() => {
    if (past.length === 0) return
    if (heightBefore.current === null) bottom.current?.scrollIntoView({ block: 'end' })
    else window.scrollBy(0, document.documentElement.scrollHeight - heightBefore.current)
    heightBefore.current = null
  }, [past])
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

  // 지난 대화를 처음 불러오는 동안은 기다림 : 먼저 보내면 "응"이 무엇에 대한 답인지 못 보냄. 못 불러오면 그냥 물을 수 있음
  const isLoadingFirst = pastState === 'loading' && past.length === 0

  async function ask(text: string) {
    const question = text.trim()
    if (!question || clearing || isLoadingFirst || isChatBusy(pending, rechecking)) return // 다시 확인하는 중엔 새 질문을 막음 (취소가 엉키지 않게)
    setDraft('')
    setError(null)
    setWaitStep(0)
    setPending(question)
    const current = new AbortController() // 끝날 때 ref가 아니라 이 요청의 신호를 봄 (#381 CodeRabbit)
    controller.current = current
    try {
      const answer = await askQuestion(question, [...todayTurns(past, dateInSeoul()), ...turns], current.signal)
      if (answer.noticeAt) rememberNotice(answer.noticeAt)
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
      if (answer.noticeAt) rememberNotice(answer.noticeAt)
      setTurns((prev) => withRecheckedAnswer(prev, index, answer))
    } catch (problem) {
      if (current.signal.aborted) return
      setError(problem instanceof ApiError ? problem.message : '답을 받지 못했어요. 잠시 후 다시 물어봐 주세요.')
    } finally {
      setRechecking(null)
    }
  }

  // 13-5. 답을 기다리는 동안은 버튼을 막음 : 지운 뒤에 그 답이 화면에 다시 나타나지 않게
  async function clearAll() {
    if (!(await askConfirm({ message: '대화를 모두 지울까요? 지운 대화는 되돌릴 수 없어요.', confirmLabel: '지우기' }))) return
    setError(null)
    setClearing(true)
    try {
      await clearPastTurns()
      setPast([])
      setPastCursor(null)
      setTurns([])
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : '대화를 지우지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setClearing(false)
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
      <TopBar
        title="토닥"
        onBack={() => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/home'))}
        right={
          (past.length > 0 || turns.length > 0) && (
            <button
              type="button"
              className="chat-clear"
              disabled={isChatBusy(pending, rechecking) || clearing || pastState === 'loading'}
              onClick={() => void clearAll()}
            >
              대화 지우기
            </button>
          )
        }
      />
      {confirmDialog}
      <div className="chat-page__body" aria-live="polite">
        {/* AI 고지와 의료 안내는 본문 맨 위 한 줄, 스크롤해도 붙어 있음 (CLAUDE.md 5장, 12/11 지연) */}
        <p className="chat-notice" role="note">
          <span className="ui-notice__icon" aria-hidden="true">
            !
          </span>
          <span>{[AI_NOTICE, ...MEDICAL_NOTICE_LINES].join(' ')}</span>
        </p>
        <PastChat
          turns={past}
          state={pastState}
          hasMore={pastCursor !== null}
          onLoad={() => {
            setPastState('loading')
            setPastRequest({ cursor: past.length > 0 ? pastCursor : null, shown: turns })
          }}
        />
        {turns.length === 0 && !pending && past.length === 0 && pastState !== 'loading' && (
          <>
            <div className="chat-welcome">
              <Todak width={104} wave="once" />
              <strong>안녕하세요, 토닥이에요!</strong>
            </div>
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
              <BotRow>
                <p className="chat-bubble chat-bubble--bot"><BotText text={turn.answer} /></p>
              </BotRow>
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
            <BotRow>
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
            </BotRow>
          </>
        )}
        {error && (
          <p className="chat-alert" role="alert">
            {error}
          </p>
        )}
        <p className="chat-note">대화는 30일 동안 보관돼요.</p>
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
        <Button type="submit" className="chat-form__send" aria-label="보내기" loading={pending !== null} disabled={!draft.trim() || rechecking !== null || clearing || isLoadingFirst}>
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

interface PastChatProps {
  turns: PastTurn[]
  state: 'loading' | 'ready' | 'error'
  hasMore: boolean
  onLoad: () => void
}

/** 지난 대화 (13-4) : 오래된 것부터, 날짜가 바뀌면 구분선. 들어올 때 한꺼번에 읽히지 않게 aria-live를 끔 */
function PastChat({ turns, state, hasMore, onLoad }: PastChatProps) {
  const today = dateInSeoul()
  const labeled = withDayLabels(turns, today)
  return (
    <>
      {state === 'error' && (
        <p className="chat-note" role="alert">
          지난 대화를 불러오지 못했어요.
        </p>
      )}
      {(state === 'error' || hasMore || (state === 'loading' && turns.length > 0)) && (
        <Button variant="secondary" className="chat-more" loading={state === 'loading'} onClick={onLoad}>
          {state === 'error' ? '다시 불러오기' : '지난 대화 더 보기'}
        </Button>
      )}
      {state === 'loading' && turns.length === 0 && <p className="chat-note">지난 대화를 불러오고 있어요.</p>}
      {labeled.length > 0 && (
        <div className="chat-past" aria-live="off">
          {labeled.map((turn) => (
            <div key={turn.id} className="chat-turn">
              {turn.label && <p className="chat-day">{turn.label}</p>}
              <p className="chat-bubble chat-bubble--me">{turn.question}</p>
              <BotRow>
                <p className="chat-bubble chat-bubble--bot"><BotText text={turn.answer} /></p>
              </BotRow>
            </div>
          ))}
          {/* 오늘 대화가 있으면 그대로 이어지고, 없으면 여기부터 새 대화라고 알려 줌 (12/24 지연) */}
          {todayTurns(turns, today).length === 0 && (
            <>
              <p className="chat-day">새 대화</p>
              <p className="chat-note">
                오늘 나눈 대화만 이어서 물을 수 있어요.
                <br />
                “어제 나트륨 얼마나 먹었어?”처럼 풀어서 물어봐 주세요.
              </p>
            </>
          )}
        </div>
      )}
    </>
  )
}

/** 토닥이 하는 말 한 줄 : 얼굴과 말풍선. 위기, 응급 카드에는 웃는 얼굴을 안 붙임 (12/24) */
function BotRow({ children }: { children: ReactNode }) {
  return (
    <div className="chat-reply">
      <img src="/todak-face.webp" alt="" width="34" height="34" />
      {children}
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
