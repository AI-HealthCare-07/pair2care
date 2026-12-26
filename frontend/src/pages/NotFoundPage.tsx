import { Link } from 'react-router-dom'
import '../auth/auth.css'

export default function NotFoundPage() {
  return (
    <main className="auth-status">
      <h1>없는 주소예요</h1>
      <p>주소가 바뀌었거나 잘못 들어왔어요.</p>
      <Link className="ui-btn ui-btn--primary" to="/">
        홈으로 가기
      </Link>
    </main>
  )
}
