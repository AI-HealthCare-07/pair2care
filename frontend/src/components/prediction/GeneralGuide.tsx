// frontend/src/components/prediction/GeneralGuide.tsx
// M04-b 일반 안내 (위험도 계산 제외: 임신 중 · 만 30~69세 밖, api.md 5-0 skipped_reason). 문구는 Figma M04-b 기준,
// 운동 줄만 12/1 검진 문구 안건 1-⑨로 바꿈 (주 150분 권장).
// 아래 안내 문장은 왜 빠졌는지 이유 하나만 보여 줌 (12/9, 두 이유를 한 문장에 묶어 두면 내가 어느 쪽인지 모름).
// 문장은 챗봇 위험도 Tool의 "결과 없을 때" 문장과 같게 씀 (#321 성은 리뷰)
// 하단 "건강 습관 챌린지 만들기" 버튼은 챌린지 만들기 화면이 생기면 붙임 (팀장님 11/25: 화면 전까지 숨김)

import type { SkippedReason } from '../../api/predictions'
import { INDEX_NAME } from '../../prediction/labels'
import './prediction.css'
import { InfoIcon } from '../common/UiIcons'

const TIPS = ['몸 상태에 맞게 걷기 같은 운동을 꾸준히 (일주일에 150분 이상이 권장돼요)', '국, 찌개 국물은 덜 먹기']
// 고혈압이나 당뇨 진단을 받은 사람은 더 자주 재야 해서 뺌 (12/28 현지 E2E)
const YEARLY_CHECK_TIP = '1년에 한 번 혈압, 혈당 재 보기'

const REASON_TEXT: Record<SkippedReason, string> = {
  AGE_OUT_OF_RANGE: `입력하신 나이에서는 ${INDEX_NAME}를 보여 드리기 어려워요. ${INDEX_NAME}는 만 30~69세를 대상으로 만들었어요.`,
  PREGNANT: `임신 중에는 몸 상태가 달라져 ${INDEX_NAME}가 정확하지 않아요. 담당 의료진과 먼저 상의해 주세요.`,
}

export default function GeneralGuide({ reason, isDiagnosed }: { reason: SkippedReason; isDiagnosed: boolean }) {
  const tips = isDiagnosed ? TIPS : [...TIPS, YEARLY_CHECK_TIP]
  return (
    <section className="pred-card" aria-labelledby="pred-guide-title">
      <h3 className="pred-guide__title" id="pred-guide-title">이렇게 관리해 보세요</h3>
      <ul className="pred-guide__list">
        {tips.map((tip) => (
          <li key={tip}>{tip}</li>
        ))}
      </ul>
      <p className="pred-info">
        <InfoIcon className="pred-info__icon" size={18} />
        <span>{REASON_TEXT[reason]}</span>
      </p>
    </section>
  )
}
