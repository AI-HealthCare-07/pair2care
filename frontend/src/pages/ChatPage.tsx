// frontend/src/pages/ChatPage.tsx
// 건강 도우미 챗봇 (S-xx 번호 미정, REQ-LLM-006, api.md 13장). 탭 화면 오른쪽 아래 버튼으로 들어옴
//  - 대화는 서버에 저장하지 않음 → 이 화면을 떠나면 사라짐 (최근 3턴만 질문과 같이 보냄, 13-1)
//  - 위기 표현은 109 카드, 나머지 멈춤 답은 받은 문장 그대로 (13-2 hold_reason)
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { askQuestion, isChatEnabled, isChatPreview, type ChatTurn } from '../api/chat'
import { ApiError } from '../api/client'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import { MEDICAL_NOTICE_LINES } from '../components/common/medicalNoticeText'
import TopBar from '../components/common/TopBar'
import { hasPreviousEntry } from '../navigation/historyState'
import '../components/chat/chat.css'

const MAX_QUESTION_LENGTH = 300 // 13-1
const EXAMPLES = ['이번 주 혈압 어땠어?', '오늘 나트륨 얼마나 먹었어?', '챌린지 몇 번 채웠어?']
// AI 기본법(2026-01-22 시행) 제31조 생성형 AI 사전 고지 (#373 현영 리뷰). 처음 안내는 첫 질문 뒤 사라져서 고정 줄에 둠
const AI_NOTICE = 'AI가 내 기록으로 만든 답이에요.'
// 팀 미리보기(?chat-preview=1)는 답이 예시라서, 고정 줄도 예시라고 말함 (내 기록이라는 말과 같이 보이지 않게, #373 CodeRabbit)
const PREVIEW_NOTICE = '미리보기예요. 답은 정해 둔 예시 문장이고 내 기록이 아니에요.'
const CRISIS_TITLE = '혹시 마음이 힘드신가요?' // 서버 CRISIS_NOTICE title과 같음 (13-2는 message만 answer로 줌)

export default function ChatPage() {
  const navigate = useNavigate()
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<string | null>(null) // 답을 기다리는 질문
  const [error, setError] = useState<string | null>(null)
  const controller = useRef<AbortController | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => () => controller.current?.abort(), []) // 화면을 떠나면 기다리던 답은 버림
  // 중괄호로 감쌈 : 요즘 크롬은 scrollIntoView가 Promise를 돌려줘서, 그대로 돌려주면 React가 정리 함수로 부르다 깨짐
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [turns, pending])

  async function ask(text: string) {
    const question = text.trim()
    if (!question || pending) return
    setDraft('')
    setError(null)
    setPending(question)
    controller.current = new AbortController()
    try {
      const answer = await askQuestion(question, turns, controller.current.signal)
      setTurns((prev) => [...prev, { question, ...answer }])
    } catch (problem) {
      if (controller.current.signal.aborted) return
      setError(problem instanceof ApiError ? problem.message : '답을 받지 못했어요. 잠시 후 다시 물어봐 주세요.')
      setDraft(question) // 다시 보내기 쉽게 되돌려 둠
    } finally {
      setPending(null)
    }
  }

  // 서버 13-1이 생기기 전엔 주소로 들어와도 홈으로 (버튼도 안 보임)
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
        <p className={isChatPreview ? 'chat-notice chat-notice--preview' : 'chat-notice'} role="note">
          <span className="ui-notice__icon" aria-hidden="true">
            !
          </span>
          <span>{[isChatPreview ? PREVIEW_NOTICE : AI_NOTICE, ...MEDICAL_NOTICE_LINES].join(' ')}</span>
        </p>
        {turns.length === 0 && !pending && (
          <>
            <p className="chat-intro">
              내 건강 기록, 식단, 챌린지, 위험도 결과를 물어보세요.
              <br />
              기록에 있는 값으로만 답해요.
            </p>
            <div className="chat-examples">
              {EXAMPLES.map((example) => (
                <Chip key={example} onClick={() => void ask(example)}>
                  {example}
                </Chip>
              ))}
            </div>
          </>
        )}
        {turns.map((turn, index) => (
          <div key={index} className="chat-turn">
            <p className="chat-bubble chat-bubble--me">{turn.question}</p>
            {turn.holdReason === 'crisis' ? (
              <CrisisNoticeCard notice={{ title: CRISIS_TITLE, message: turn.answer, phone: '109' }} />
            ) : (
              <p className="chat-bubble chat-bubble--bot">{turn.answer}</p>
            )}
          </div>
        ))}
        {pending && (
          <>
            <p className="chat-bubble chat-bubble--me">{pending}</p>
            <p className="chat-bubble chat-bubble--bot" role="status">
              기록을 찾아보고 있어요…
            </p>
          </>
        )}
        {error && (
          <p className="chat-alert" role="alert">
            {error}
          </p>
        )}
        <p className="chat-note">대화는 저장되지 않아요. 이 화면을 나가면 사라져요.</p>
        <div ref={bottom} />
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
        <Button type="submit" className="chat-form__send" aria-label="보내기" loading={pending !== null} disabled={!draft.trim()}>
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
