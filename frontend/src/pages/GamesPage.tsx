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
import { maxGameLevel } from '../components/games/GameRound'
import { usePreviewRewards } from '../components/games/previewRewards'
import './games.css'
import { DropIcon, LifeIcon, SparkIcon, TrophyIcon } from '../components/common/UiIcons'

const games = [
  { id: 'cats', title: '고양이 찾기', rule: '고양이들이 숨기 전에 위치를 기억하고 다시 찾아요.', Board: CatMemoryGame },
  { id: 'memory', title: '카드 뒤집기', rule: '카드 두 장을 뒤집어 같은 과일끼리 짝을 맞춰요.', Board: MemoryGame },
  { id: 'differences', title: '틀린 그림 찾기', rule: '두 그림을 비교하고 다른 곳 다섯 군데를 눌러요.', Board: DifferenceGame },
  { id: 'sudoku', title: '스도쿠', rule: '가로줄, 세로줄, 2×2 칸마다 1부터 4까지 한 번씩 넣어요.', Board: SudokuGame },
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

export default function GamesPage() {
  const { gameId } = useParams()
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const { state } = useAuth()
  const rewards = usePreviewRewards(state.status === 'authed' ? state.me.id : 0)   // RequireAuth 안이라 늘 authed
  const game = games.find(({ id }) => id === gameId)

  if (game) return <GameScreen key={game.id} game={game} balance={rewards.balance} spendDrop={rewards.spendDrop}
    savedLevel={rewards.gameLevel(game.id)} saveLevel={(level) => void rewards.saveGameLevel(game.id, level)} />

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
          <p>물방울은 걷기 챌린지를 체크하면 받아요. 게임에 다시 들어와 시작할 때 1개를 쓰고, 성공하면 무료로 다음 레벨에 가요. 플레이 중에는 물방울 {levelSkipCost}개로 건너뛸 수 있어요.</p>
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

function GameScreen({ game, balance, spendDrop, savedLevel, saveLevel }: {
  game: (typeof games)[number]
  balance: number
  spendDrop: (amount?: number, canSave?: () => boolean) => Promise<boolean>
  savedLevel: number
  saveLevel: (level: number) => void
}) {
  const navigate = useNavigate()
  const hasHistory = useHasHistory()
  const [round, setRound] = useState(0)
  const [started, setStarted] = useState(false)
  const [noDrops, setNoDrops] = useState(false)
  const [skipMessage, setSkipMessage] = useState('')
  const [level, setLevel] = useState(1)
  const [success, setSuccess] = useState(false)
  const [showResult, setShowResult] = useState(false)
  const [revealed, setRevealed] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const paymentPending = useRef(false)
  const isMounted = useRef(false)
  const [paying, setPaying] = useState(false)
  const { Board, title, rule } = game

  useEffect(() => {
    isMounted.current = true
    return () => { isMounted.current = false }
  }, [])

  useEffect(() => {
    const layer = dialog.current
    if (showResult && layer && !layer.open) layer.showModal()
  }, [showResult])

  function finish(completed: boolean) {
    if (!completed || paymentPending.current) return
    saveLevel(Math.min(level + 1, maxGameLevel))   // 성공하면 다음 레벨이 무료라, 여기서 나가도 다음 레벨부터 이어 함
    setSuccess(true)
    setShowResult(true)
  }

  function startRound(nextLevel: number) {
    setStarted(true)
    setNoDrops(false)
    setSkipMessage('')
    setLevel(nextLevel)
    saveLevel(nextLevel)
    setSuccess(false)
    setRevealed(false)
    setShowResult(false)
    setRound((previous) => previous + 1)
  }

  async function payAndStartRound(nextLevel: number, cost: number) {
    if (paymentPending.current) return
    paymentPending.current = true
    setPaying(true)
    try {
      const paid = await spendDrop(cost, () => isMounted.current)
      if (!isMounted.current) return
      if (!paid) {
        if (started) setSkipMessage('물방울이 부족해 레벨을 건너뛸 수 없어요.')
        else setNoDrops(true)
        return
      }
      startRound(nextLevel)
      if (started) setSkipMessage(`물방울 ${cost}개를 쓰고 다음 레벨을 시작했어요.`)
    } finally {
      paymentPending.current = false
      if (isMounted.current) setPaying(false)
    }
  }

  return (
    <div className="games-screen">
      <TopBar title={title} onBack={() => goBack(navigate, hasHistory, '/games')} />
      <div className="games-content">
        <p>{rule}</p>
        <p className="games-balance"><DropIcon size={18} className="ui-icon--inline" /> 남은 물방울 {balance}개</p>
        {balance === 0 && !started && (
          <p className="games-no-drops" role="status">
            {noDrops ? '물방울이 부족해 게임을 시작할 수 없어요. ' : ''}
            <Link to="/garden">물방울 받으러 가기</Link>
          </p>
        )}
        {!started ? (
          <div className="games-choices">
            <button className="ui-btn ui-btn--primary ui-btn--full" type="button"
              disabled={paying || balance === 0} onClick={() => void payAndStartRound(savedLevel, 1)}>
              {savedLevel > 1 ? `레벨 ${savedLevel}부터 이어 하기` : '게임 시작'} (물방울 1개)
            </button>
            {savedLevel > 1 && (
              <button className="ui-btn ui-btn--secondary ui-btn--full" type="button"
                disabled={paying || balance === 0} onClick={() => void payAndStartRound(1, 1)}>레벨 1부터 하기 (물방울 1개)</button>
            )}
          </div>
        ) : <>
          <p className="games-level">레벨 {level}</p>
          {skipMessage && <p role="status">{skipMessage}</p>}
          {!success && (
            <div className="games-answer-controls">
              {revealed ? <p role="status">정답을 표시했어요.</p> : (
                <button type="button" disabled={paying} onClick={() => setRevealed(true)}>정답 보기</button>
              )}
            </div>
          )}
          <div inert={paying}><Board key={round} round={round} level={level} revealed={revealed} onFinish={finish} /></div>
          {success ? (
            <button className="ui-btn ui-btn--primary ui-btn--full" type="button"
              onClick={() => setShowResult(true)}>성공 결과 보기</button>
          ) : (
            <div className="games-choices">
              <button className="ui-btn ui-btn--secondary ui-btn--full" type="button" disabled={paying} onClick={() => startRound(level)}>같은 레벨 다시 하기</button>
              {level < maxGameLevel && (
                <button className="ui-btn ui-btn--secondary ui-btn--full" type="button"
                  disabled={paying || balance < levelSkipCost} onClick={() => void payAndStartRound(level + 1, levelSkipCost)}>
                  다음 레벨로 건너뛰기 (물방울 {levelSkipCost}개)
                </button>
              )}
            </div>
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
                <p className="games-balance"><DropIcon size={18} className="ui-icon--inline" /> 남은 물방울 {balance}개</p>
                <div className="games-choices">
                  <button className="ui-btn ui-btn--secondary ui-btn--full" type="button" onClick={() => startRound(level)}>
                    같은 레벨로 계속하기
                  </button>
                  {level < maxGameLevel && (
                    <button className="ui-btn ui-btn--primary ui-btn--full" type="button" onClick={() => startRound(level + 1)}>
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
