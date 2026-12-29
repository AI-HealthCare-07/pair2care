// frontend/src/components/challenge/WaterGoalNote.tsx
// 물 마시기 챌린지 안내 : 만들기(S-14)의 주의와 출처, 상세(S-15)의 내 잔 수
// 짝꿍과 함께하면 이름이 "물 마시기"라서, 각자 자기 화면에서만 자기 몸무게로 계산한 잔 수를 봄
import { useRecommendedCups } from '../../challenges/useRecommendedCups'
import { CUP_ML, DEFAULT_CUPS, hasCupsInTitle, WATER_SOURCE_URL } from '../../challenges/waterGoal'
import './challenge.css'

/** 물을 줄여야 할 수 있는 사람에게 하는 안내 + 출처 */
export function WaterCaution() {
  return (
    <p className="challenge-muted">
      심부전이나 콩팥병이 있으면 물의 양을 조절해야 할 수 있어요. 담당 의료진과 먼저 상의해 주세요.
      <br />
      <a href={WATER_SOURCE_URL} target="_blank" rel="noopener noreferrer">
        출처: 질병관리청 국가건강정보포털
      </a>
    </p>
  )
}

/** cups가 undefined면 불러오는 중 : 6잔이 잠깐 보였다 바뀌지 않게 잔 수를 비워 둠 */
export function WaterGoalNoteView({ title, cups }: { title: string; cups: number | null | undefined }) {
  return (
    <>
      {!hasCupsInTitle(title) && cups !== undefined && (
        <p className="challenge-index-link">
          <strong>나에게 맞는 물의 양</strong>
          {cups === null
            ? `하루 ${DEFAULT_CUPS}잔을 목표로 해 보세요 (한 잔 ${CUP_ML}mL).`
            : `설문에 답한 몸무게로 계산하면 하루 ${cups}잔쯤이에요 (한 잔 ${CUP_ML}mL). 이 잔 수는 나에게만 보여요.`}
        </p>
      )}
      <WaterCaution />
    </>
  )
}

export default function WaterGoalNote({ title }: { title: string }) {
  const cups = useRecommendedCups(!hasCupsInTitle(title))
  return <WaterGoalNoteView title={title} cups={cups} />
}
