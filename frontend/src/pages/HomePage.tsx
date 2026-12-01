import { Link } from 'react-router-dom'
import TopBar from '../components/common/TopBar'
import './games.css'

export default function HomePage() {
  return (
    <>
      <TopBar title="홈" />
      <div className="games-content">
        <Link className="games-link" to="/games">
          <span className="games-icon" aria-hidden="true">▦</span>
          <span><strong>미니게임</strong><small>고양이 찾기 · 카드 뒤집기 · 틀린 그림 찾기 · 스도쿠</small></span>
          <span aria-hidden="true">›</span>
        </Link>
      </div>
    </>
  )
}
