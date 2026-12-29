// frontend/src/pages/StartPage.tsx
// S-01 시작 (Figma M00 126:535): 로고 → 한 줄 소개 → 설명 → (빈 공간) → 가입하기·로그인 → 동의 안내 → 개인정보 처리방침 링크(12/29, 가입 전에도 볼 수 있게)
// 로그인한 사람은 GuestOnly가 홈(설문 전이면 설문)으로 보내서 여기 안 옴

import { Link } from 'react-router-dom'
import logo from '../assets/logo.png'
import { PRIVACY_POLICY } from '../auth/privacyPolicy'
import { PRIVACY_POLICY_PATH } from '../auth/termsRoute'
import '../components/auth/auth.css'

export default function StartPage() {
  return (
    <main className="auth start">
      <div className="start__body">
        <span className="auth__logo" aria-hidden="true">
          <img src={logo} alt="" />
        </span>
        <h1 className="auth__greeting">
          혼자 하면 작심삼일,
          <br />
          함께하면 나의 습관
        </h1>
        <p className="start__desc">혈압, 혈당 경계 판정을 받았다면, 사진 한 장과 짝꿍 한 명으로 생활습관을 바꿔 보세요.</p>
      </div>
      <div className="start__actions">
        <Link to="/signup" className="ui-btn ui-btn--primary ui-btn--full">
          가입하기
        </Link>
        <Link to="/login" className="ui-btn ui-btn--ghost ui-btn--full">
          로그인
        </Link>
        <p className="start__note">가입하면 이용약관, 개인정보, 건강정보 처리에 각각 동의를 받아요</p>
        <Link to={PRIVACY_POLICY_PATH} className="start__policy">
          {PRIVACY_POLICY.title}
        </Link>
      </div>
    </main>
  )
}
