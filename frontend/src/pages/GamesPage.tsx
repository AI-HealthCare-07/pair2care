import { useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import type { NavigateFunction } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import TopBar from '../components/common/TopBar'
import CatMemoryGame, { CatArt } from '../components/games/CatMemoryGame'
import MemoryGame from '../components/games/MemoryGame'
import DifferenceGame from '../components/games/DifferenceGame'
import SudokuGame from '../components/games/SudokuGame'
import { maxGameLevel, maxPictureMisses, maxSudokuMistakes, maxTriesPerPair } from '../components/games/GameRound'
import { dailyHearts, usePreviewRewards } from '../components/games/previewRewards'
import './games.css'
import { DropIcon, LifeIcon, SparkIcon, TrophyIcon } from '../components/common/UiIcons'

const games = [
  { id: 'cats', title: '고양이 찾기', rule: '고양이들이 숨기 전에 위치를 기억하고 다시 찾아요.', failRule: '채점해서 틀리면', Board: CatMemoryGame },
  { id: 'memory', title: '카드 뒤집기', rule: '카드 두 장을 뒤집어 같은 과일끼리 짝을 맞춰요.', failRule: `짝 수의 ${maxTriesPerPair}배만큼 시도해도 다 못 맞추면`, Board: MemoryGame },
  { id: 'differences', title: '틀린 그림 찾기', rule: '두 그림을 비교하고 다른 곳 다섯 군데를 눌러요.', failRule: `다르지 않은 곳을 ${maxPictureMisses}번 누르면`, Board: DifferenceGame },
  { id: 'sudoku', title: '스도쿠', rule: '가로줄, 세로줄, 2×2 칸마다 1부터 4까지 한 번씩 넣어요.', failRule: `겹치는 숫자를 ${maxSudokuMistakes}번 넣으면`, Board: SudokuGame },
] as const

type GameId = (typeof games)[number]['id']

const levelSkipCost = 2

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

function Hearts({ left }: { left: number }) {
  return (
    <span className="games-hearts" role="img" aria-label={`하트 ${left}개`}>
      {Array.from({ length: dailyHearts }, (_, index) => <span key={index} data-full={index < left}><LifeIcon size={18} /></span>)}
    </span>
  )
}

function HeartRules({ failRule }: { failRule?: string }) {
  return (
    <ul className="games-rules">
      <li>하트는 매일 밤 12시에 {dailyHearts}개로 채워지고, 네 게임이 같이 써요.</li>
      <li>성공하면 하트가 줄지 않고 다음 레벨로 가요.</li>
      <li>{failRule ?? '게임마다 정해진 만큼 틀리면'} 하트가 1개 줄어요.</li>
      <li>정답 보기, 다시 하기를 누르거나 하다가 나가도 1개 줄어요.</li>
      <li>하트를 다 쓰면 물방울 1개로 하트 1개를 채울 수 있어요.</li>
      <li>물방울 {levelSkipCost}개로 다음 레벨로 건너뛸 수 있어요. 하트는 줄지 않아요.</li>
    </ul>
  )
}

export default function GamesPage() {
  const { gameId } = useParams()
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const { state } = useAuth()
  const rewards = usePreviewRewards(state.status === 'authed' ? state.me.id : 0)   // RequireAuth 안이라 늘 authed
  const game = games.find(({ id }) => id === gameId)

  if (game) return <GameScreen key={game.id} game={game} rewards={rewards} />

  return (
    <div className="games-screen">
      <TopBar title="미니게임" onBack={() => goBack(navigate, hasHistory, '/home')} />
      <div className="games-content">
        {gameId && <p role="status">게임을 찾을 수 없어요. 아래에서 선택해 주세요.</p>}
        <section className="games-rewards" aria-labelledby="games-rewards-title">
          <div className="games-wallet">
            <h2 id="games-rewards-title">내 물방울</h2>
            <strong><DropIcon size={18} className="ui-icon--inline" /> {rewards.balance}개</strong>
          </div>
          <div className="games-wallet">
            <h2>오늘 하트</h2>
            <Hearts left={rewards.hearts} />
          </div>
          <details>
            <summary>하트 규칙 보기</summary>
            <HeartRules />
          </details>
          <p>물방울은 걷기 챌린지를 체크하면 받아요.</p>
          <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/garden">정원 열기</Link>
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

function GameScreen({ game, rewards }: { game: (typeof games)[number]; rewards: ReturnType<typeof usePreviewRewards> }) {
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const [round, setRound] = useState(0)
  const [outcome, setOutcome] = useState<'playing' | 'success' | 'fail' | null>(null)   // null이면 아직 시작 전
  const [level, setLevel] = useState(1)
  const [showResult, setShowResult] = useState(false)
  const [revealed, setRevealed] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const isPending = useRef(false)
  const isMounted = useRef(false)
  const [pending, setPending] = useState(false)
  const { Board, id, title, rule, failRule } = game
  const { balance } = rewards
  const savedLevel = rewards.gameLevel(id)
  // 하는 동안에는 미리 뺀 하트를 아직 가진 것으로 보여 줌
  const shownHearts = Math.min(rewards.hearts + (outcome === 'playing' ? 1 : 0), dailyHearts)

  useEffect(() => {
    isMounted.current = true
    return () => { isMounted.current = false }
  }, [])

  useEffect(() => {
    const layer = dialog.current
    if (showResult && layer && !layer.open) layer.showModal()
  }, [showResult])

  function finish(completed: boolean) {
    if (outcome !== 'playing' || isPending.current) return
    setOutcome(completed ? 'success' : 'fail')
    if (!completed) return
    void rewards.returnHeart()
    void rewards.saveGameLevel(id, Math.min(level + 1, maxGameLevel))   // 성공하고 여기서 나가도 다음 레벨부터 이어 함
    setShowResult(true)
  }

  function reveal() {
    setRevealed(true)
    if (outcome === 'playing') setOutcome('fail')
  }

  /** 하트나 물방울을 쓰는 동안 버튼을 막고, 썼으면 done을 부름 */
  async function pay(spend: () => Promise<boolean>, done?: () => void) {
    if (isPending.current) return
    isPending.current = true
    setPending(true)
    try {
      if (await spend() && isMounted.current) done?.()
    } finally {
      isPending.current = false
      if (isMounted.current) setPending(false)
    }
  }

  function startRound(nextLevel: number) {
    setOutcome('playing')
    setLevel(nextLevel)
    void rewards.saveGameLevel(id, nextLevel)
    setRevealed(false)
    setShowResult(false)
    setRound((previous) => previous + 1)
  }

  const play = (nextLevel: number) => void pay(() => rewards.takeHeart(() => isMounted.current), () => startRound(nextLevel))
  const skip = () => void pay(() => rewards.spendDrop(levelSkipCost, () => isMounted.current), () => startRound(level + 1))

  const refill = (
    <div className="games-choices">
      <p role="status">오늘 하트를 다 썼어요. 밤 12시에 {dailyHearts}개로 채워져요.</p>
      <button className="ui-btn ui-btn--primary ui-btn--full" type="button" disabled={pending || balance < 1}
        onClick={() => void pay(rewards.refillHeart)}>하트 1개 채우기 (물방울 1개)</button>
      {balance < 1 && <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/garden">물방울 받으러 가기</Link>}
    </div>
  )

  return (
    <div className="games-screen">
      <TopBar title={title} onBack={() => goBack(navigate, hasHistory, '/games')} />
      <div className="games-content">
        <div className="games-bar">
          {outcome && <strong>레벨 {level}</strong>}
          <Hearts left={shownHearts} />
          <span aria-label={`남은 물방울 ${balance}개`}><DropIcon size={18} className="ui-icon--inline" /> {balance}개</span>
        </div>
        {!outcome ? <>
          <p>{rule}</p>
          {rewards.hearts === 0 ? refill : (
            <div className="games-choices">
              <button className="ui-btn ui-btn--primary ui-btn--full" type="button" disabled={pending}
                onClick={() => play(savedLevel)}>{savedLevel > 1 ? `레벨 ${savedLevel}부터 이어 하기` : '게임 시작'}</button>
              {savedLevel > 1 && (
                <button className="ui-btn ui-btn--secondary ui-btn--full" type="button" disabled={pending}
                  onClick={() => play(1)}>레벨 1부터 하기</button>
              )}
            </div>
          )}
          <h2 className="games-rules-title">하트 규칙</h2>
          <HeartRules failRule={failRule} />
        </> : <>
          {outcome === 'playing' && <p className="games-note">{failRule} 하트가 1개 줄어요.</p>}
          <div inert={pending}><Board key={round} round={round} level={level} revealed={revealed} onFinish={finish} /></div>
          {outcome === 'playing' && (
            <div className="games-tools">
              <button type="button" disabled={pending} onClick={reveal}>정답 보기<small>하트 1개 줄어요</small></button>
              <button type="button" disabled={pending || rewards.hearts === 0} onClick={() => play(level)}>다시 하기<small>하트 1개 줄어요</small></button>
              {level < maxGameLevel && (
                <button type="button" disabled={pending || balance < levelSkipCost} onClick={skip}>건너뛰기<small>물방울 {levelSkipCost}개 써요</small></button>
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
      </div>
    </div>
  )
}
