// frontend/src/components/record/CheckupGuide.tsx
// "결과지가 없으면" 펼쳐 보는 안내 (S-07, 12/26). 메뉴 이름은 국민건강보험공단 누리집 전체메뉴 그대로 (12/26 확인)
//  - 3, 4번 버튼은 로그인한 화면에서 확인함 (12/26 지연). 저장 버튼은 글자 없이 디스켓 그림만 있음
//  - 앱 안의 메뉴 이름은 확인하지 못해 적지 않음
const NHIS_URL = 'https://www.nhis.or.kr'

export default function CheckupGuide() {
  return (
    <details className="checkup-guide">
      <summary>결과지가 없으면 공단에서 받을 수 있어요</summary>
      <ol>
        <li>국민건강보험공단 누리집에 로그인해요</li>
        <li>건강모아 → 나의 건강 → 건강검진 결과조회로 들어가요</li>
        <li>받은 검진 옆의 검진결과 버튼을 눌러요</li>
        <li>결과지 위쪽의 디스켓 모양 버튼으로 PDF를 저장해서 위 버튼으로 올려요</li>
      </ol>
      <p>건강보험25시 앱에서 본 결과 화면을 캡처해서 올려도 돼요.</p>
      <a href={NHIS_URL} target="_blank" rel="noopener noreferrer">
        공단 누리집 열기
      </a>
    </details>
  )
}
