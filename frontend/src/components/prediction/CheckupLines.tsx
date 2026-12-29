// frontend/src/components/prediction/CheckupLines.tsx
// 검진 줄 (api.md 5-1 "검진 줄 문구", 5-2 checkup_bands). 넣은 값마다 한 줄 + (있으면) 병원 권유.
// 질환 카드(결과·관리 중) 안과 일반 안내(나이 범위 밖)의 검진 카드가 같이 씀. 문구·색은 prediction/view.ts에서 정함

import { CHECKUP_ADVICE, checkupHeading } from '../../prediction/labels'
import type { CheckupLine, GeneralCheckup } from '../../prediction/view'
import './prediction.css'

interface LinesProps {
  lines: CheckupLine[]
  showAdvice: boolean
}

export function CheckupLines({ lines, showAdvice }: LinesProps) {
  return (
    <>
      {lines.map((line) => (
        <p key={line.text} className={`pred-checkup__range pred-checkup__range--${line.tone}`}>
          {line.text}
        </p>
      ))}
      {showAdvice && <p className="pred-card__note">{CHECKUP_ADVICE}</p>}
    </>
  )
}

/** 일반 안내(나이 범위 밖) 위에 붙는 검진 카드. 위험도는 계산하지 않아도 넣은 검진 수치에 맞는 말은 함 (#203) */
export function GeneralCheckupCard({ checkup }: { checkup: GeneralCheckup }) {
  return (
    <section className="pred-card" aria-labelledby="pred-general-checkup-title">
      <h3 className="pred-card__name" id="pred-general-checkup-title">
        {checkupHeading(checkup.checkedOn)}
      </h3>
      <CheckupLines lines={checkup.lines} showAdvice={checkup.showAdvice} />
    </section>
  )
}
