// frontend/src/components/record/CheckupGuide.tsx
// "결과지가 없으면" 펼쳐 보는 안내 (S-07, 12/26). 메뉴 이름은 국민건강보험공단 누리집 전체메뉴 그대로 (12/26 확인)
//  - 앱 안의 메뉴 이름과 저장 버튼 이름은 로그인해야 보여서 적지 않음
const NHIS_URL = 'https://www.nhis.or.kr'

export default function CheckupGuide() {
  return (
    <details className="checkup-guide">
      <summary>결과지가 없으면 공단에서 받을 수 있어요</summary>
      <ol>
        <li>국민건강보험공단 누리집에 로그인해요</li>
        <li>건강모아 → 나의 건강 → 건강검진 결과조회로 들어가요</li>
        <li>결과지를 PDF로 저장해서 위 버튼으로 올려요</li>
      </ol>
      <p>건강보험25시 앱에서 본 결과 화면을 캡처해서 올려도 돼요.</p>
      <a href={NHIS_URL} target="_blank" rel="noopener noreferrer">
        공단 누리집 열기
      </a>
    </details>
  )
}
