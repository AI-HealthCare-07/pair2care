// frontend/src/components/challenge/WaterCupsField.tsx
// S-14 물 마시기의 하루 잔 수 칸. 잔 수는 자동으로 만든 이름("물 9잔 마시기")에만 저장되므로,
// 이름에 들어가지 않을 때(짝꿍과 함께, 이름을 직접 씀)는 고르기를 숨기고 이유를 알려 줌
import { CUP_ML, MAX_CUPS, MIN_CUPS, clampCups, hasCupsInTitle } from '../../challenges/waterGoal'
import { WaterCaution } from './WaterGoalNote'
import './challenge.css'

interface Props {
  isPair: boolean
  /** 직접 쓴 챌린지 이름 (비웠으면 '') */
  title: string
  cups: number
  /** 몸무게로 권하는 잔 수. 불러오는 중이면 undefined, 없으면 null */
  recommended: number | null | undefined
  onChange: (cups: number) => void
}

export default function WaterCupsField({ isPair, title, cups, recommended, onChange }: Props) {
  const hasOwnTitle = title.trim() !== ''
  const canChoose = !isPair && !hasOwnTitle
  return (
    <fieldset>
      <legend>{canChoose ? '하루에 몇 잔 마실까요?' : '하루에 마실 물의 양'}</legend>
      {canChoose ? (
        <>
          <div className="times-stepper">
            <button type="button" aria-label="한 잔 줄이기" disabled={cups <= MIN_CUPS} onClick={() => onChange(clampCups(cups - 1))}>
              −
            </button>
            <output aria-live="polite">하루 {cups}잔</output>
            <button type="button" aria-label="한 잔 늘리기" disabled={cups >= MAX_CUPS} onClick={() => onChange(clampCups(cups + 1))}>
              +
            </button>
          </div>
          <p className="challenge-muted">
            {recommended === undefined
              ? '나에게 맞는 잔 수를 계산하고 있어요.'
              : recommended === null
                ? `한 잔은 ${CUP_ML}mL예요.`
                : `설문에 답한 몸무게로 계산하면 하루 ${recommended}잔쯤이에요 (한 잔 ${CUP_ML}mL).`}
          </p>
        </>
      ) : (
        <p className="challenge-muted">
          {isPair
            ? '짝꿍에게는 잔 수가 보이지 않아요. 나에게 맞는 잔 수는 챌린지를 시작한 뒤 내 화면에서 볼 수 있어요.'
            : hasCupsInTitle(title)
              ? '이름에 쓴 잔 수를 목표로 해요.'
              : '이름을 직접 쓰면 잔 수는 따로 저장되지 않아요. 정해 둔 잔 수가 있으면 이름에 같이 써 주세요. 예) 아침 물 3잔'}
        </p>
      )}
      <WaterCaution />
    </fieldset>
  )
}
