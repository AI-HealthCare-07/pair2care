import { useEffect, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import type { NavigateFunction } from 'react-router-dom'
import { readDropBalance, isGameSpendUnsure, spendGameDrops, type GameDropUse } from '../api/drops'
import { hasServerDetail } from '../api/client'
import { useAuth } from '../auth/useAuth'
import TopBar from '../components/common/TopBar'
import CatMemoryGame, { CatArt } from '../components/games/CatMemoryGame'
import MemoryGame from '../components/games/MemoryGame'
import DifferenceGame from '../components/games/DifferenceGame'
import SudokuGame from '../components/games/SudokuGame'
import { maxGameLevel, maxPictureMisses, maxSudokuMistakes, maxTriesPerPair } from '../components/games/GameRound'
import { dailyHearts, usePreviewRewards } from '../components/games/previewRewards'
import { useServerValue } from '../components/garden/useServerValue'
import { sendGameLevel, syncGameLevels } from '../components/games/syncGameLevels'
import './games.css'
import { BulbIcon, DropIcon, LifeIcon, RetryIcon, SkipIcon, SparkIcon, TrophyIcon } from '../components/common/UiIcons'

const games = [
  { id: 'cats', title: '고양이 찾기', rule: '고양이들이 숨기 전에 위치를 기억하고 다시 찾아요.', failRule: '채점해서 틀리면', Board: CatMemoryGame },
  { id: 'memory', title: '카드 뒤집기', rule: '카드 두 장을 뒤집어 같은 과일끼리 짝을 맞춰요.', failRule: `짝 수의 ${maxTriesPerPair}배만큼 시도해도 다 못 맞추면`, Board: MemoryGame },
  { id: 'differences', title: '틀린 그림 찾기', rule: '두 그림을 비교하고 다른 곳 다섯 군데를 눌러요.', failRule: `다르지 않은 곳을 ${maxPictureMisses}번 누르면`, Board: DifferenceGame },
  { id: 'sudoku', title: '스도쿠', rule: '가로줄, 세로줄, 2×2 칸마다 1부터 4까지 한 번씩 넣어요.', failRule: `겹치는 숫자를 ${maxSudokuMistakes}번 넣으면`, Board: SudokuGame },
] as const

type GameId = (typeof games)[number]['id']

const levelSkipCost = 2   // 실제로 빼는 개수는 서버가 정함 (api.md 8-18)

const confettiColors = ['#fa6687', '#ffc83f', '#6e78ff', '#43d4a4', '#ff8a48', '#43b8fa']
const confetti = Array.from({ length: 36 }, (_, index) => {
  const angle = index * 2.399963
  const distance = 95 + (index % 9) * 16
  return {
    '--burst-x': `clamp(-45vw, ${Math.cos(angle) * distance}px, 45vw)`,
    '--burst-y': `${Math.sin(angle) * distance - 34}px`,
    '--spin': `${(index % 2 ? 1 : -1) * (200 + index * 29)}deg`,
    '--delay': `${index % 6 * 32}ms`,
    backgroundColor: confettiColors[index % confettiColors.length],
  } as CSSProperties
})

// 앱 안에서 들어왔으면 한 칸 뒤로, 주소로 바로 열었으면 fallback으로 바꿔 끼움 (뒤로 가기로 게임에 다시 들어가지 않게)
// replace한 항목도 key가 새로 생겨서, 바로 열고 들어온 흐름인지 state로 따로 표시함
function goBack(navigate: NavigateFunction, hasHistory: boolean, fallback: string) {
  if (hasHistory) navigate(-1)
  else navigate(fallback, { replace: true, state: { directEntry: true } })
}

function useHasHistory() {
  const { key, state } = useLocation()
  return key !== 'default' && !(state as { directEntry?: boolean } | null)?.directEntry
}

function GameThumbnail({ game }: { game: GameId }) {
  const artwork = {
    cats: <><span className="game-thumb-cat game-thumb-cat--back"><CatArt coat={3} /></span><span className="game-thumb-cat game-thumb-cat--front"><CatArt coat={0} /></span></>,
    memory: <><i className="game-thumb-card game-thumb-card--back"><SparkIcon size={16} /></i><i className="game-thumb-card game-thumb-card--front"><LifeIcon size={16} /></i></>,
    differences: <><i className="game-thumb-picture" /><i className="game-thumb-picture game-thumb-picture--changed" /></>,
    sudoku: <span className="game-thumb-grid">{['1', '', '', '4', '', '4', '', '', '', '', '4', '', '4', '', '', '1'].map((digit, index) => <i key={index}>{digit}</i>)}</span>,
  }
  return <span className="game-thumb" data-game={game} aria-hidden="true">{artwork[game]}</span>
}

function Hearts({ left, size = 18 }: { left: number; size?: number }) {
  return (
    <span className="games-hearts" role="img" aria-label={`하트 ${left}개`}>
      {Array.from({ length: dailyHearts }, (_, index) => <span key={index} data-full={index < left}><LifeIcon size={size} /></span>)}
    </span>
  )
}

/** 줄어드는 하트나 물방울. 아이콘은 화면 낭독기가 안 읽어서 글자로도 넣음 */
function Cost({ kind, amount }: { kind: 'heart' | 'drop'; amount: number }) {
  return (
    <span className="games-cost" data-kind={kind}>
      <span className="ui-visually-hidden">{kind === 'heart' ? '하트' : '물방울'}</span>
      {kind === 'heart' ? <LifeIcon size={16} /> : <DropIcon size={16} />} {amount}개
    </span>
  )
}

function HeartRules({ failRule }: { failRule?: string }) {
  const heartLoss = <><Cost kind="heart" amount={1} /> 줄어요</>
  const rules = [
    { when: '성공하거나, 누르기 전에 나가기', effect: '하트 그대로' },
    { when: failRule ?? '게임마다 정해진 만큼 틀리면', effect: heartLoss },
    { when: '정답 보기, 다시 하기, 하다가 나가기', effect: heartLoss },
    { when: '다 쓴 하트 1개 채우기', effect: <><Cost kind="drop" amount={1} /> 써요</> },
    { when: '다음 레벨로 건너뛰기', effect: <><Cost kind="drop" amount={levelSkipCost} /> 써요</> },
  ]
  return (
    <div className="games-rules">
      <p>하트는 네 게임이 같이 쓰고, 매일 밤 12시에 {dailyHearts}개로 채워져요.</p>
      <ul>
        {rules.map(({ when, effect }) => <li key={when}><span>{when}</span><strong>{effect}</strong></li>)}
      </ul>
    </div>
  )
}

function RulesFold({ failRule }: { failRule?: string }) {
  return (
    <details className="games-fold">
      <summary>하트 규칙 <span aria-hidden="true">›</span></summary>
      <HeartRules failRule={failRule} />
    </details>
  )
}

export default function GamesPage() {
  const { gameId } = useParams()
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const { state } = useAuth()
  const userId = state.status === 'authed' ? state.me.id : 0   // RequireAuth 안이라 늘 authed
  const rewards = usePreviewRewards(userId)
  const drops = useServerValue(readDropBalance)
  const game = games.find(({ id }) => id === gameId)
  const [isSynced, setIsSynced] = useState(false)
  const { gameLevel, saveGameLevel } = rewards
  const sync = useRef(() => syncGameLevels(games.map(({ id }) => id), gameLevel, saveGameLevel))

  useEffect(() => {
    let isCurrent = true
    void sync.current().then(() => { if (isCurrent) setIsSynced(true) })
    return () => { isCurrent = false }
  }, [])

  // 다른 기기에서 연 레벨을 받은 뒤에 시작함
  if (game && !isSynced) return (
    <div className="games-screen">
      <TopBar title={game.title} onBack={() => goBack(navigate, hasHistory, '/games')} />
      <div className="games-content"><p role="status">게임을 불러오고 있어요.</p></div>
    </div>
  )
  if (game) return <GameScreen key={game.id} game={game} userId={userId} rewards={rewards} drops={drops} />

  return (
    <div className="games-screen">
      <TopBar title="미니게임" onBack={() => goBack(navigate, hasHistory, '/home')} />
      <div className="games-content">
        {gameId && <p role="status">게임을 찾을 수 없어요. 아래에서 선택해 주세요.</p>}
        <section className="games-rewards" aria-label="오늘 하트와 내 물방울">
          <div className="games-wallet">
            <div>
              <h2>오늘 하트</h2>
              <Hearts left={rewards.hearts} size={28} />
            </div>
            <div>
              <h2>내 물방울</h2>
              <strong><DropIcon size={28} /> {balanceText(drops)}</strong>
            </div>
          </div>
          <div className="games-earn">
            <p>챌린지를 완료하면 이틀 뒤에 물방울을 받아요.</p>
            <Link to="/garden">정원 열기 <span aria-hidden="true">›</span></Link>
          </div>
          <RulesFold />
        </section>
        <ul className="games-list">
          {games.map(({ id, title, rule }) => (
            <li key={id}>
              <Link className="games-link" to={`/games/${id}`}>
                <GameThumbnail game={id} />
                <span><strong>{title}</strong><small>{rule}</small></span>
                <span aria-hidden="true">›</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

function balanceText({ value, hasFailed }: { value: number | null; hasFailed: boolean }) {
  return value !== null ? `${value}개` : hasFailed ? '못 불러옴' : '확인 중'
}

function GameScreen({ game, userId, rewards, drops }: {
  game: (typeof games)[number]
  userId: number
  rewards: ReturnType<typeof usePreviewRewards>
  drops: ReturnType<typeof useServerValue<number>>
}) {
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const [round, setRound] = useState(0)
  const [outcome, setOutcome] = useState<'playing' | 'success' | 'fail' | null>(() => rewards.hearts > 0 ? 'playing' : null)   // null이면 하트가 없어 못 하는 중
  const [level, setLevel] = useState(() => rewards.gameLevel(game.id))
  const [charged, setCharged] = useState(false)   // 이번 판에 하트를 뺐는지
  const [showResult, setShowResult] = useState(false)
  const [revealed, setRevealed] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const isPending = useRef(false)
  const heart = useRef<Promise<boolean> | null>(null)   // 이번 판에 뺀 하트. null이면 아직 판을 안 누름
  const isMounted = useRef(false)
  const [pending, setPending] = useState(false)
  const { Board, id, title, rule, failRule } = game
  const [spendError, setSpendError] = useState('')
  const balance = drops.value ?? 0   // 불러오기 전에는 쓰는 버튼을 막음
  // 결과를 모르는 요청을 이어 갈 때 구분하는 이름. 하트는 네 게임이 같이 씀
  const items = { HEART: `${userId}`, SKIP: `${userId} ${id} ${level}` }
  const canPay = (use: GameDropUse, cost: number) => !pending && (balance >= cost || isGameSpendUnsure(use, items[use]))
  // 하는 동안에는 미리 뺀 하트를 아직 가진 것으로 보여 줌
  const shownHearts = Math.min(rewards.hearts + (outcome !== 'fail' && charged ? 1 : 0), dailyHearts)

  useEffect(() => {
    isMounted.current = true
    return () => { isMounted.current = false }
  }, [])

  useEffect(() => {
    const layer = dialog.current
    if (showResult && layer && !layer.open) layer.showModal()
  }, [showResult])

  /** 판을 처음 누를 때 하트 1개를 뺌. 들어왔다가 그냥 나가면 줄지 않게 */
  function charge() {
    if (outcome !== 'playing' || heart.current) return
    const taking = rewards.takeHeart()
    heart.current = taking
    void taking.then((taken) => {
      if (heart.current !== taking) return
      setCharged(taken)
      if (taken) return
      heart.current = null
      setOutcome(null)   // 다른 탭에서 하트를 다 쓴 경우
    })
  }

  function openLevel(opened: number) {
    void rewards.saveGameLevel(id, opened)
    sendGameLevel(id, opened)
  }

  function finish(completed: boolean) {
    if (outcome !== 'playing' || isPending.current) return
    setOutcome(completed ? 'success' : 'fail')
    if (!completed) return
    const taking = heart.current
    void taking?.then(async (taken) => {
      if (taken) await rewards.returnHeart()
      if (heart.current === taking) setCharged(false)
    })
    openLevel(Math.min(level + 1, maxGameLevel))   // 성공하고 여기서 나가도 다음 레벨부터 이어 함
    setShowResult(true)
  }

  function reveal() {
    charge()
    setRevealed(true)
    if (outcome === 'playing') setOutcome('fail')
  }

  /** 물방울을 쓰는 동안 버튼을 막음. 쓴 뒤에 화면을 나가도 받은 것(save)은 남기고, 아직 있으면 done을 부름 */
  async function pay(use: GameDropUse, save: () => unknown, done: () => void) {
    if (isPending.current) return
    isPending.current = true
    setPending(true)
    setSpendError('')
    try {
      const left = await spendGameDrops(use, items[use])
      drops.show(left)   // 잔액은 게임 목록과 같이 써서 이 화면을 나갔어도 맞춤
      await save()
      if (!isMounted.current) return
      done()
    } catch (problem) {
      drops.reload()
      if (!isMounted.current) return
      setSpendError(hasServerDetail(problem) ? problem.message : '결과를 받지 못했어요. 다시 누르면 이어서 처리해요.')
    } finally {
      isPending.current = false
      if (isMounted.current) setPending(false)
    }
  }

  function startRound(nextLevel: number) {
    setOutcome('playing')
    setLevel(nextLevel)
    if (nextLevel > rewards.gameLevel(id)) openLevel(nextLevel)
    setRevealed(false)
    setShowResult(false)
    setRound((previous) => previous + 1)
  }

  /** 새 판. 하트는 판을 누를 때 새로 뺌 */
  function play(nextLevel: number) {
    heart.current = null
    setCharged(false)
    startRound(nextLevel)
  }
  // 건너뛰면 이번 판에 뺀 하트를 다음 판에서 이어 씀
  const skip = () => void pay('SKIP', () => openLevel(level + 1), () => startRound(level + 1))

  const refill = (
    <div className="games-choices">
      <p role="status">오늘 하트를 다 썼어요. 밤 12시에 {dailyHearts}개로 채워져요.</p>
      <button className="ui-btn ui-btn--primary ui-btn--full" type="button" disabled={!canPay('HEART', 1)}
        onClick={() => void pay('HEART', rewards.refillHeart, () => play(level))}>하트 1개 채우기 (물방울 1개)</button>
      {drops.value === 0 && <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/challenges">챌린지로 물방울 모으기</Link>}
    </div>
  )

  return (
    <div className="games-screen">
      <TopBar title={title} onBack={() => goBack(navigate, hasHistory, '/games')} />
      <div className="games-content">
        <div className="games-bar">
          <div><span>레벨</span><strong>{level}</strong></div>
          <div><span>오늘 하트</span><Hearts left={shownHearts} size={22} /></div>
          <div><span>내 물방울</span><strong><DropIcon size={22} /> {balanceText(drops)}</strong></div>
        </div>
        <p className="games-note">{rule} {failRule} 하트가 1개 줄어요.</p>
        {spendError && <p role="alert">{spendError}</p>}
        {!outcome ? (rewards.hearts === 0 ? refill : (
          <button className="ui-btn ui-btn--primary ui-btn--full" type="button" onClick={() => play(level)}>게임 시작</button>
        )) : <>
          <div inert={pending} onClickCapture={charge}
            onKeyDownCapture={(event: KeyboardEvent) => { if (/^[1-4]$/.test(event.key)) charge() }}>
            <Board key={round} round={round} level={level} revealed={revealed} onFinish={finish} />
          </div>
          {outcome === 'playing' && (
            <div className="games-tools">
              <button type="button" disabled={pending} onClick={reveal}>
                <BulbIcon size={24} /><span>정답 보기</span><Cost kind="heart" amount={1} />
              </button>
              <button type="button" disabled={pending || !charged || rewards.hearts === 0} onClick={() => play(level)}>
                <RetryIcon size={24} /><span>다시 하기</span><Cost kind="heart" amount={1} />
              </button>
              {level < maxGameLevel && (
                <button type="button" disabled={!canPay('SKIP', levelSkipCost)} onClick={skip}>
                  <SkipIcon size={24} /><span>건너뛰기</span><Cost kind="drop" amount={levelSkipCost} />
                </button>
              )}
            </div>
          )}
          {outcome === 'fail' && <>
            <p role="status">{revealed ? '정답을 표시했어요.' : '아쉬워요, 이번 판은 실패했어요.'} 하트가 1개 줄었어요.</p>
            {rewards.hearts === 0 ? refill : (
              <button className="ui-btn ui-btn--primary ui-btn--full" type="button" disabled={pending}
                onClick={() => play(level)}>다시 도전하기</button>
            )}
            {/* 고양이 찾기는 실패하면 판에 답이 바로 보임 */}
            {!revealed && id !== 'cats' && <button className="ui-btn ui-btn--secondary ui-btn--full" type="button" onClick={reveal}>정답 보기</button>}
          </>}
          {outcome === 'success' && (
            <button className="ui-btn ui-btn--primary ui-btn--full" type="button"
              onClick={() => setShowResult(true)}>성공 결과 보기</button>
          )}
          {level > 1 && (outcome === 'fail' ? rewards.hearts > 0 : outcome === 'playing' && !charged) && (
            <button className="games-restart" type="button" disabled={pending} onClick={() => play(1)}>레벨 1부터 하기</button>
          )}
          {showResult && (
            <dialog className="games-success-dialog" ref={dialog} aria-labelledby="games-success-title"
              aria-describedby="games-success-message" onClose={() => setShowResult(false)}>
              <div className="games-confetti" aria-hidden="true">
                {confetti.map((style, index) => <i key={index} style={style} />)}
              </div>
              <div className="games-success-panel">
                <button className="games-success-close" type="button" aria-label="성공 결과 닫기"
                  onClick={() => dialog.current?.close()}>×</button>
                <div className="games-success-icon" aria-hidden="true"><TrophyIcon size={44} /></div>
                <h2 id="games-success-title">성공~!</h2>
                <p id="games-success-message">{level === maxGameLevel ? '최고 레벨 완료!' : `레벨 ${level} 완료!`}</p>
                <div className="games-choices">
                  <button className="ui-btn ui-btn--secondary ui-btn--full" type="button" disabled={pending} onClick={() => play(level)}>
                    같은 레벨로 계속하기
                  </button>
                  {level < maxGameLevel && (
                    <button className="ui-btn ui-btn--primary ui-btn--full" type="button" disabled={pending} onClick={() => play(level + 1)}>
                      레벨 업 해서 계속하기
                    </button>
                  )}
                </div>
              </div>
            </dialog>
          )}
        </>}
        <RulesFold failRule={failRule} />
      </div>
    </div>
  )
}
