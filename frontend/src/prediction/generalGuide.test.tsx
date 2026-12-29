// frontend/src/prediction/generalGuide.test.tsx
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { LatestPredictionsResponse, SkippedReason } from '../api/predictions'
import GeneralGuide from '../components/prediction/GeneralGuide'
import { buildPredictionView } from './view'

function guide(skipped_reason: SkippedReason, managed_diseases: LatestPredictionsResponse['managed_diseases']): string {
  const view = buildPredictionView({ health_profile_id: 1, predictions: [], managed_diseases, skipped_reason, metabolic_syndrome: null })
  if (view.kind !== 'GENERAL') throw new Error(view.kind)
  return renderToStaticMarkup(<GeneralGuide reason={view.reason} isDiagnosed={view.isDiagnosed} />)
}

describe('GeneralGuide (M04-b 일반 안내)', () => {
  it.each(['AGE_OUT_OF_RANGE', 'PREGNANT'] as const)('%s : 진단받은 사람에게는 1년에 한 번 재 보라고 하지 않음 (12/28 현지 E2E)', (reason) => {
    expect(guide(reason, [])).toContain('1년에 한 번 혈압, 혈당 재 보기')
    for (const disease of ['HYPERTENSION', 'DIABETES'] as const) {
      const html = guide(reason, [disease])
      expect(html).not.toContain('1년에 한 번')
      expect(html).toContain('국, 찌개 국물은 덜 먹기')
    }
  })
})
