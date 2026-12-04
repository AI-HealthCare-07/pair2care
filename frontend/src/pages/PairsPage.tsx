// frontend/src/pages/PairsPage.tsx
// 짝꿍 탭 (S-16~S-18, Figma M08,M09,M17). 짝꿍 API(api.md 8-2~8-6)가 아직 없어 "서비스 준비 중" 안내만 보여 줌 (12/3)
import ComingSoon from '../components/common/ComingSoon'
import { PairIcon } from '../components/common/NavIcons'

export default function PairsPage() {
  return (
    <ComingSoon title="짝꿍" icon={<PairIcon size={40} />}>
      곧 짝꿍을 초대해 함께 챌린지를 하고
      <br />
      서로 응원할 수 있어요.
    </ComingSoon>
  )
}
