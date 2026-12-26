// 화면을 그리다 오류가 났을 때 (router errorElement). 없으면 라우터가 영어로 된 개발자용 화면을 보여 줌
// 오류 내용은 화면에 안 적음. 홈도 새로 불러오게 Link가 아니라 a를 씀 (오류 상태가 남지 않게).
// /가 아니라 /home : 서버가 끊긴 때 /는 시작 화면이라 "다시 시도"가 없음 (로그인 안 했으면 /home이 로그인으로 보냄)
import Button from '../components/common/Button'
import '../auth/auth.css'

export default function ErrorPage() {
  return (
    <main className="auth-status" role="alert">
      <h1>화면을 보여 주지 못했어요</h1>
      <p>
        잠시 후 다시 시도해 주세요.
        <br />
        저장한 기록은 그대로 있어요.
      </p>
      <Button onClick={() => window.location.reload()}>다시 시도</Button>
      <a className="ui-btn ui-btn--secondary" href="/home">
        홈으로 가기
      </a>
    </main>
  )
}
