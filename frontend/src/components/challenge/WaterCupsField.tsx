// frontend/src/components/challenge/WaterCupsField.tsx
// S-14 물 마시기의 하루 잔 수 칸. 잔 수는 자동으로 만든 이름("물 9잔 마시기")에만 저장되므로,
// 이름에 들어가지 않을 때(짝꿍과 함께, 이름을 직접 씀)는 고르기를 숨기고 이유를 알려 줌
// 짝꿍과 함께여도 내 잔 수는 여기서 바로 보여 줌. 이름에 쓴 잔 수는 서버가 짝꿍 화면에서만 뺌 (api.md 8-9, 12/24)
import { CUP_ML, DEFAULT_CUPS, MAX_CUPS, MIN_CUPS, clampCups, hasCupsInTitle } from '../../challenges/waterGoal'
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

const LIMIT_TEXT = ` 건강한 어른은 하루 1.5~2L면 충분해서 ${MAX_CUPS}잔까지만 권해요.`

/** 짝꿍과 함께일 때 : 이름에 잔 수를 썼으면 누구에게 어떻게 보이는지, 아니면 내 잔 수 */
function pairText(title: string, recommended: number | null | undefined): string {
  if (hasCupsInTitle(title)) return '내 화면에는 쓴 이름 그대로 보이고, 짝꿍 화면에는 잔 수를 뺀 이름이 보여요.'
  if (recommended === undefined) return '나에게 맞는 잔 수를 계산하고 있어요.'
  const mine =
    recommended === null
      ? `나는 하루 ${DEFAULT_CUPS}잔부터 시작해 보세요 (한 잔 ${CUP_ML}mL).`
      : `나는 하루 ${recommended}잔쯤이에요 (한 잔 ${CUP_ML}mL).${recommended === MAX_CUPS ? LIMIT_TEXT : ''}`
  return `${mine} 짝꿍 화면에는 짝꿍에게 맞는 잔 수가 따로 나와요.`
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
            {cups === MAX_CUPS && LIMIT_TEXT}
          </p>
        </>
      ) : (
        <p className="challenge-muted">
          {isPair
            ? pairText(title, recommended)
            : hasCupsInTitle(title)
              ? '이름에 쓴 잔 수를 목표로 해요.'
              : '이름을 직접 쓰면 잔 수는 따로 저장되지 않아요. 정해 둔 잔 수가 있으면 이름에 같이 써 주세요. 예) 아침 물 3잔'}
        </p>
      )}
      <WaterCaution />
    </fieldset>
  )
}
