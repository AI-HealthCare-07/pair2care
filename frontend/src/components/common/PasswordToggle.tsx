// frontend/src/components/common/PasswordToggle.tsx
// 비밀번호 칸 오른쪽 보기·숨기기 버튼 (Input의 trailing에 넣음). 로그인 S-04·회원가입 S-02가 같이 씀
// 아이콘은 지금 상태를 보여 줌: 숨김이면 사선 눈, 보이면 눈 (Feather eye / eye-off). 스타일은 common.css .ui-field__toggle

import './common.css'

interface Props {
  shown: boolean
  onToggle: () => void
}

export default function PasswordToggle({ shown, onToggle }: Props) {
  return (
    <button
      type="button"
      className="ui-field__toggle"
      aria-pressed={shown}
      aria-label={shown ? '비밀번호 숨기기' : '비밀번호 보기'}
      onClick={onToggle}
    >
      <EyeIcon off={!shown} />
    </button>
  )
}

/** off면 사선 눈 */
function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {off ? (
        <>
          <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" />
          <line x1="1" y1="1" x2="23" y2="23" />
        </>
      ) : (
        <>
          <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
          <circle cx="12" cy="12" r="3" />
        </>
      )}
    </svg>
  )
}
