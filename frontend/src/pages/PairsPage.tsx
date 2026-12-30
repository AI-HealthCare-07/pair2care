// frontend/src/pages/PairsPage.tsx
// 짝꿍 탭 S-16 (Figma M09, api.md 8-2 초대 만들기, 8-5 목록, 8-6 취소와 끊기) (12/4)
//  - 위에서부터 내 짝꿍 → 초대 링크 만들기 → 보낸 초대. 짝꿍에게 보이는 건 닉네임과 완료 여부뿐이라고 먼저 알려 줌 (REQ-PAIR-003)
//  - 짝꿍 API가 서버에 생기기 전(PAIR_API_READY = false)엔 실서버에서 "준비 중"만 보여 주고, 가짜 모드에선 화면이 다 열림
//  - 링크는 복사하거나, 휴대폰이면 공유 시트로 보냄. 받은 사람은 /invite/<코드>에서 수락 (InvitePage)
//  - 이메일 초대는 가입 전인 사람에게도 메일이 감. 메일의 링크로 가입하면 설문 뒤 초대로 이어짐 (8-2, pendingInvite.ts, 12/21)
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getAuthGeneration } from '../api/client'
import {
  createEmailInvite,
  createInvite,
  endPair,
  isPairChallengeEnabled,
  isPairEnabled,
  isPairStatusChanged,
  listPairs,
  type Pair,
} from '../api/pairs'
import { EMAIL_RULE } from '../auth/emailRule'
import Button from '../components/common/Button'
import Input from '../components/common/Input'
import ComingSoon from '../components/common/ComingSoon'
import { useConfirm } from '../components/common/useConfirm'
import { PairIcon } from '../components/common/NavIcons'
import { copyText, copyWhenReady } from '../pair/copyText'
import { keepSentInvites, readSentInvites, saveSentInvite } from '../pair/sentInvites'
import { INDEX_NAME } from '../prediction/labels'
import '../components/pair/pair.css'
import Skeleton from '../components/common/Skeleton'

// 짝꿍 목록과 보낸 초대는 따로 불러옴 : 하나가 실패해도 다른 쪽의 끊기, 취소 버튼은 남게 (#283 CodeRabbit)
type Load = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; items: Pair[] }

const errorText = (problem: unknown, fallback: string) => (problem instanceof ApiError ? problem.message : fallback)
const DAY = 24 * 60 * 60 * 1000
const TOAST_MS = 2500
const monthDay = (iso: string, plusDays = 0) =>
  new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric' }).format(new Date(new Date(iso).getTime() + plusDays * DAY))

// 보낸 초대가 여러 개일 때 언제 보낸 것인지로도 구분하게 (12/21 QA)
const dayTime = (iso: string) =>
  new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(iso))

export default function PairsPage() {
  if (!isPairEnabled)
    return (
      <ComingSoon title="짝꿍" icon={<PairIcon size={40} />}>
        곧 짝꿍을 초대해 함께 챌린지를 하고
        <br />
        서로 응원할 수 있어요.
      </ComingSoon>
    )
  return <Pairs />
}

function Pairs() {
  const [ask, confirmDialog] = useConfirm()
  const [partners, setPartners] = useState<Load>({ kind: 'loading' })
  const [sent, setSent] = useState<Load>({ kind: 'loading' })
  const [sentEmails, setSentEmails] = useState<Record<string, string>>({}) // pair_id → 내가 입력한 받는 이메일 (이 기기에만)
  const [reloadKey, setReloadKey] = useState(0)
  const [newLink, setNewLink] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [email, setEmail] = useState('')
  const [emailError, setEmailError] = useState<string>()
  const [sending, setSending] = useState(false)
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null)
  const [failedCopy, setFailedCopy] = useState<string | null>(null) // 복사 못 한 링크 : 직접 고를 수 있게 보여 줌
  const [openPairId, setOpenPairId] = useState<number | null>(null) // ⋯를 눌러 "짝꿍 해제"를 펼친 짝꿍
  const canceled = useRef(new Set<string>()) // 취소한 초대 링크 : 늦게 끝난 복사 실패가 다시 보여 주지 않게
  const reload = () => setReloadKey((key) => key + 1)

  // 잘된 알림(복사, 취소, 끊기)은 화면 아래 팝업으로 잠깐 띄웠다 지움. 오류는 읽을 때까지 위에 남김
  useEffect(() => {
    if (!message || message.isError) return
    const timer = window.setTimeout(() => setMessage(null), TOAST_MS)
    return () => window.clearTimeout(timer)
  }, [message])

  useEffect(() => {
    const controller = new AbortController()
    const known = Object.keys(readSentInvites())
    const load = (status: 'ACCEPTED' | 'PENDING', set: (value: Load) => void, fallback: string) =>
      listPairs(status, controller.signal)
        .then((items) => {
          if (controller.signal.aborted) return
          if (status === 'PENDING') setSentEmails(keepSentInvites(items.map((item) => item.pair_id), known))
          set({ kind: 'ready', items })
        })
        .catch((problem: unknown) => {
          if (!controller.signal.aborted) set({ kind: 'error', message: errorText(problem, fallback) })
        })
    void load('ACCEPTED', setPartners, '짝꿍 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
    void load('PENDING', setSent, '보낸 초대를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
    return () => controller.abort()
  }, [reloadKey])

  async function makeInvite() {
    if (creating) return
    setCreating(true)
    setMessage(null)
    const creatingInvite = createInvite()
    // 누른 순간 복사를 걸어 둠 (사파리는 응답을 기다린 뒤 복사하면 막음). 링크 복사 버튼은 그대로 둠
    const copying = copyWhenReady(creatingInvite.then((invite) => invite.invite_url))
    try {
      const invite = await creatingInvite
      setNewLink(invite.invite_url)
      reload()
      const isCopied = await copying
      // 복사를 기다리는 사이 그 초대를 취소했으면 취소 안내를 덮지 않음 (#339 CodeRabbit)
      if (canceled.current.has(invite.invite_url)) return
      setMessage(
        isCopied
          ? { text: '초대 링크를 만들고 복사했어요. 짝꿍에게 보내 주세요.', isError: false }
          : { text: '초대 링크를 만들었어요. 링크 복사를 눌러 보내 주세요.', isError: false },
      )
    } catch (problem) {
      setMessage({ text: errorText(problem, '초대 링크를 만들지 못했어요. 잠시 후 다시 시도해 주세요.'), isError: true })
    } finally {
      setCreating(false)
    }
  }

  async function sendEmailInvite(event: FormEvent) {
    event.preventDefault()
    if (sending) return
    const to = email.trim()
    if (!EMAIL_RULE.test(to)) return setEmailError('이메일 형식을 확인해 주세요.')
    const generation = getAuthGeneration()
    setSending(true)
    setEmailError(undefined)
    setMessage(null)
    try {
      const invite = await createEmailInvite(to)
      // 기다리는 사이 로그아웃했으면 받는 이메일을 이 기기에 다시 남기지 않음 (#554 CodeRabbit)
      if (generation === getAuthGeneration()) saveSentInvite(invite.pair_id, to)
      setEmail('')
      setMessage({ text: '초대했어요. 곧 메일이 도착해요.', isError: false })
      reload()
    } catch (problem) {
      const isFormatError = problem instanceof ApiError && problem.status === 422
      setEmailError(isFormatError ? '이메일 형식을 확인해 주세요.' : errorText(problem, '초대 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.'))
    } finally {
      setSending(false)
    }
  }

  async function copy(url: string) {
    if (await copyText(url)) {
      setFailedCopy(null)
      setMessage({ text: '링크를 복사했어요. 짝꿍에게 보내 주세요.', isError: false })
      return
    }
    if (canceled.current.has(url)) return
    setFailedCopy(url)
    setMessage({ text: '복사하지 못했어요. 아래 링크를 길게 눌러 직접 복사해 주세요.', isError: true })
  }

  async function share(url: string) {
    try {
      await navigator.share({ title: 'Pair n Care 짝꿍 초대', text: '같이 건강 습관 만들어요!', url })
    } catch {
      // 공유 창을 닫은 경우도 여기로 옴. 따로 알리지 않음
    }
  }

  async function end(pair: Pair) {
    const question = pair.partner
      ? `${pair.partner.nickname}님과 짝꿍을 해제할까요?` +
        // 남은 사람이 고르는 건 8-8이 생긴 뒤라 짝꿍 챌린지가 열릴 때만 안내
        (isPairChallengeEnabled ? ' 둘이 하던 챌린지는 남은 사람이 계속할지 고르고, 같이 하던 그룹 챌린지에서는 내가 나가게 돼요.' : '')
      : `${sentEmails[pair.pair_id] ? `${sentEmails[pair.pair_id]}에 보낸` : '이'} 초대를 취소할까요? 보낸 링크는 더 이상 쓸 수 없어요.`
    if (!(await ask({ message: question, confirmLabel: pair.partner ? '해제하기' : '초대 취소', cancelLabel: '그대로 두기' }))) return
    setMessage(null)
    // 이 초대 링크는 더 못 씀 (취소, 그사이 수락, 이미 없음) : 띄워 둔 링크와 늦게 끝난 복사 실패를 같이 치움 (#338 CodeRabbit 리뷰)
    const dropInvite = () => {
      if (pair.partner || !pair.invite_url) return
      const url = pair.invite_url
      canceled.current.add(url)
      // 취소 요청이 도는 사이에 바뀐 값도 지우려고 지금 값으로 비교
      setNewLink((current) => (current === url ? null : current))
      setFailedCopy((current) => (current === url ? null : current))
    }
    try {
      await endPair(pair.pair_id, pair.partner ? 'ACCEPTED' : 'PENDING')
      setMessage({ text: pair.partner ? '짝꿍을 해제했어요.' : '초대를 취소했어요.', isError: false })
      dropInvite()
      reload()
    } catch (problem) {
      if (isPairStatusChanged(problem)) {
        // 초대를 보고 취소했는데 그사이 수락됨 → 끊지 않고 목록만 새로 (#306)
        const text = pair.partner
          ? '그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러올게요.'
          : '그사이 상대가 초대를 수락해서 짝꿍이 됐어요. 목록을 다시 불러올게요.'
        setMessage({ text, isError: true })
        dropInvite()
        reload()
        return
      }
      if (problem instanceof ApiError && problem.status === 404) {
        // 그사이 상대가 먼저 해제했거나 다른 탭에서 취소한 관계 → 끝난 줄이 남지 않게 목록만 새로 (#338 현지 리뷰)
        const text = pair.partner ? '이미 끝난 짝꿍이에요. 목록을 다시 불러올게요.' : '이미 취소된 초대예요. 목록을 다시 불러올게요.'
        setMessage({ text, isError: true })
        dropInvite()
        reload()
        return
      }
      setMessage({ text: errorText(problem, '처리하지 못했어요. 잠시 후 다시 시도해 주세요.'), isError: true })
    }
  }

  const canShare = typeof navigator.share === 'function'

  return (
    <section className="pair-page" aria-labelledby="pair-title">
      <h1 id="pair-title" className="ui-visually-hidden">짝꿍</h1>
      <p className="pair-muted">짝꿍에게는 닉네임과 정원, 함께하는 챌린지의 이름, 주간 목표 횟수, 완료 여부가 보여요. 건강 수치나 {INDEX_NAME}는 보이지 않아요.</p>

      {message?.isError && (
        <p className="pair-alert" role="alert">
          {message.text}
        </p>
      )}
      {/* 읽기 영역은 늘 두고 글만 바꿈 : 새로 생긴 영역은 화면 낭독기가 못 읽을 수 있어서 */}
      <div className="pair-live" role="status">{message && !message.isError && <p className="pair-toast">{message.text}</p>}</div>

      {failedCopy && failedCopy !== newLink && (
        <input className="pair-link" readOnly value={failedCopy} aria-label="초대 링크" onFocus={(event) => event.currentTarget.select()} />
      )}

      <div className="wide-grid">
        <div className="wide-main">
          {partners.kind === 'loading' && <Skeleton card label="짝꿍 목록을 불러오고 있어요." lines={[45, 70]} />}
          {partners.kind === 'error' && (
            <div className="pair-card">
              <p className="pair-alert" role="alert">
                {partners.message}
              </p>
              <Button variant="secondary" onClick={reload}>
                다시 시도
              </Button>
            </div>
          )}

          {partners.kind === 'ready' && (
            <div className="pair-section">
              <h2 className="pair-section__title">내 짝꿍 {partners.items.length > 0 && partners.items.length}</h2>
              {partners.items.length === 0 ? (
                <div className="pair-card">
                  <p>
                    <strong>아직 짝꿍이 없어요</strong>
                  </p>
                  <p className="pair-muted">초대 링크를 만들어 보내면, 받은 사람이 수락하는 순간 짝꿍이 돼요.</p>
                </div>
              ) : (
                <>
                <ul className="pair-list pair-list--joined">
                  {partners.items.map((pair) => (
                    <li key={pair.pair_id} className="pair-row pair-row--side">
                      <span className="pair-avatar" aria-hidden="true">
                        {pair.partner?.nickname.slice(0, 1)}
                      </span>
                      <div>
                        <p className="pair-row__name">{pair.partner?.nickname}</p>
                        {pair.accepted_at && <p className="pair-muted">{monthDay(pair.accepted_at)}부터 짝꿍</p>}
                      </div>
                      {/* 거의 안 쓰는 해제는 ⋯ 안에. 큰 버튼이 짝꿍 수만큼 반복돼 어지러워서 목록 아래 하나로 모음 (12/30) */}
                      <button
                        type="button"
                        className="pair-row__more"
                        aria-label={`${pair.partner?.nickname}님 더보기`}
                        aria-expanded={openPairId === pair.pair_id}
                        onClick={() => setOpenPairId((current) => (current === pair.pair_id ? null : pair.pair_id))}
                      >
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                          <circle cx="5" cy="12" r="1.8" />
                          <circle cx="12" cy="12" r="1.8" />
                          <circle cx="19" cy="12" r="1.8" />
                        </svg>
                      </button>
                      {openPairId === pair.pair_id && (
                        <div className="pair-row__actions">
                          <Button variant="secondary" fullWidth aria-label={`${pair.partner?.nickname}님과 짝꿍 해제`} onClick={() => void end(pair)}>
                            짝꿍 해제
                          </Button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
                {isPairChallengeEnabled && (
                  // 한 명이면 그 짝꿍을 골라 둔 채로, 여러 명이면 만들기 화면 맨 위에서 고름
                  <Link
                    className="ui-btn ui-btn--accent ui-btn--full"
                    to={partners.items.length === 1 ? `/challenges/new?partner=${partners.items[0].partner?.user_id}` : '/challenges/new?with=pair'}
                  >
                    같이 챌린지 만들기
                  </Link>
                )}
                </>
              )}
            </div>
          )}
        </div>
        <div className="wide-side">
          <div className="pair-section">
            <h2 className="pair-section__title">짝꿍 초대하기</h2>
            <div className="pair-card">
              <p className="pair-muted">링크는 7일 동안 쓸 수 있어요.</p>
              {newLink ? (
                <>
                  <p className="pair-link">{newLink}</p>
                  <div className="pair-actions">
                    <Button variant="accent" onClick={() => void copy(newLink)}>
                      링크 복사
                    </Button>
                    {canShare && (
                      <Button variant="secondary" onClick={() => void share(newLink)}>
                        공유하기
                      </Button>
                    )}
                  </div>
                </>
              ) : (
                <Button variant="accent" fullWidth loading={creating} onClick={() => void makeInvite()}>
                  {creating ? '초대 링크를 만들고 있어요' : '초대 링크 만들기'}
                </Button>
              )}
            </div>
            <form className="pair-card" noValidate onSubmit={(event) => void sendEmailInvite(event)}>
              <Input
                label="이메일로 초대하기"
                type="email"
                name="invite-email"
                autoComplete="off"
                inputMode="email"
                maxLength={255}
                placeholder="example@email.com"
                hint={'아직 가입 전인 사람도 초대할 수 있어요.\n메일의 링크로 가입하면 초대가 이어져요.\n메일이 안 보이면 스팸함도 확인해 달라고 전해 주세요.'}
                value={email}
                error={emailError}
                onChange={(event) => {
                  setEmail(event.target.value)
                  setEmailError(undefined)
                }}
              />
              <Button type="submit" variant="secondary" fullWidth loading={sending}>
                {sending ? '초대 메일을 보내고 있어요' : '초대 메일 보내기'}
              </Button>
            </form>
          </div>
        </div>
        <div className="wide-below">
          {sent.kind === 'loading' && partners.kind !== 'loading' && <Skeleton card label="보낸 초대를 불러오고 있어요." lines={[50, 30]} />}

          {sent.kind === 'error' && (
            <div className="pair-card">
              <p className="pair-alert" role="alert">
                {sent.message}
              </p>
              <Button variant="secondary" onClick={reload}>
                다시 시도
              </Button>
            </div>
          )}

          {sent.kind === 'ready' && sent.items.length > 0 && (
            <div className="pair-section">
              <h2 className="pair-section__title">보낸 초대 {sent.items.length}</h2>
              <ul className="pair-list">
                {sent.items.map((pair) => (
                  <li key={pair.pair_id} className="pair-row pair-row--side">
                    {/* 줄을 누르면 그 초대 링크 복사 (나갔다 와도 예전 초대를 다시 보낼 수 있게), 취소는 오른쪽 */}
                    <button
                      type="button"
                      className="pair-row__main"
                      disabled={!pair.invite_url}
                      onClick={() => pair.invite_url && void copy(pair.invite_url)}
                    >
                      <span className="pair-avatar" aria-hidden="true">
                        ?
                      </span>
                      <span>
                        <span className="pair-row__name">{sentEmails[pair.pair_id] ?? (pair.invite_url ? '초대 링크' : '이메일로 보낸 초대')}</span>
                        {pair.created_at && (
                          <span className="pair-muted">
                            {dayTime(pair.created_at)}에 {pair.invite_url ? '만듦' : '초대함'}
                          </span>
                        )}
                        {pair.created_at && <span className="pair-muted">{monthDay(pair.created_at, 7)}까지 쓸 수 있어요</span>}
                        {pair.invite_url && <span className="pair-row__hint">눌러서 링크 복사</span>}
                      </span>
                    </button>
                    <Button
                      variant="secondary"
                      aria-label={`${sentEmails[pair.pair_id] ?? (pair.created_at ? `${dayTime(pair.created_at)}에 보낸` : '보낸')} 초대 취소`}
                      onClick={() => void end(pair)}>
                      취소
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
      {confirmDialog}
    </section>
  )
}
