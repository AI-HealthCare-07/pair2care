// frontend/src/components/my/DataConsents.tsx
// 마이 화면 "데이터 활용" : 선택 동의 2종 켜기, 끄기 (api.md 2-6)
import { useEffect, useState } from 'react'
import type { Agreement } from '../../api/auth'
import { ApiError } from '../../api/client'
import { getConsents, saveConsent } from '../../api/consents'
import Switch from '../common/Switch'

const OPTIONS = [
  {
    key: 'MODEL_IMPROVEMENT',
    label: '예측 모델과 식단 사진 분류 개선에 내 데이터 활용',
    note: '동의한 뒤의 설문, 검진, 식단 사진만 이름 없이 학습에 사용해요. 끄면 다음 학습부터 사용하지 않아요.',
    on: '저장했어요. 이제부터 학습에 사용해요.',
    off: '저장했어요. 다음 학습부터 사용하지 않아요.',
  },
  {
    key: 'USAGE_ANALYTICS',
    label: '서비스 개선을 위한 이용 기록',
    note: '챌린지 만들기, 챗봇, 가입 설문을 어디까지 했는지 횟수만 기록해요. 끄면 쌓인 기록도 지워요.',
    on: '저장했어요. 이제부터 횟수를 기록해요.',
    off: '저장했어요. 쌓인 기록도 지웠어요.',
  },
] as const satisfies readonly { key: Agreement; label: string; note: string; on: string; off: string }[]

type OptionKey = (typeof OPTIONS)[number]['key']

export default function DataConsents() {
  const [values, setValues] = useState<Record<OptionKey, boolean> | null>(null) // null = 불러오는 중, 실패
  const [saving, setSaving] = useState(false)
  const [savedKey, setSavedKey] = useState<OptionKey | null>(null) // 방금 저장한 동의 (확인 문구용)
  const [error, setError] = useState<{ key: OptionKey | null; text: string } | null>(null) // key가 null이면 불러오기 실패

  useEffect(() => {
    let alive = true
    getConsents()
      .then((items) => {
        const isOn = (key: OptionKey) => items.find((item) => item.agreement === key)?.is_agreed ?? false
        if (alive) setValues({ MODEL_IMPROVEMENT: isOn('MODEL_IMPROVEMENT'), USAGE_ANALYTICS: isOn('USAGE_ANALYTICS') })
      })
      .catch(() => {
        if (alive) setError({ key: null, text: '동의 상태를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.' })
      })
    return () => {
      alive = false
    }
  }, [])

  async function toggle(key: OptionKey) {
    if (!values) return
    setSaving(true)
    setError(null)
    setSavedKey(null)
    try {
      const saved = await saveConsent(key, !values[key])
      setValues({ ...values, [key]: saved.is_agreed })
      setSavedKey(key)
    } catch (err) {
      setError({ key, text: err instanceof ApiError ? err.message : '저장하지 못했어요. 다시 시도해 주세요.' })
    } finally {
      setSaving(false)
    }
  }

  const alert = error && (
    <p className="ui-field__note is-error" role="alert">
      {error.text}
    </p>
  )
  return (
    <>
      {OPTIONS.map(({ key, label, note, on, off }) => (
        <div key={key}>
          <Switch checked={values?.[key] === true} disabled={!values || saving} onChange={() => void toggle(key)}>
            {label}
          </Switch>
          <p className="home-muted">{note}</p>
          {/* status 문단은 항상 두고 글자만 바꿈: 문단이 글자와 같이 새로 생기면 VoiceOver가 안 읽을 때가 있음 (#193 현지 리뷰) */}
          <p className="home-muted home-live" role="status">
            {savedKey === key && values ? `✓ ${values[key] ? on : off}` : ''}
          </p>
          {error?.key === key && alert}
        </div>
      ))}
      {error?.key === null && alert}
    </>
  )
}
