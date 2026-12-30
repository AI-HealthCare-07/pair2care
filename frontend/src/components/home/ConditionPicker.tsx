// frontend/src/components/home/ConditionPicker.tsx
// 홈 "오늘 컨디션" (REQ-DASH-005, S-12). 좋음·보통·나쁨 중 하나, 누르면 바로 저장 (같은 날은 서버가 덮어씀)
// 저장이 실패하면 고르기 전 값으로 되돌리고 안내

import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'
import { getTodayCondition, saveCondition, type ConditionValue } from '../../api/healthLogs'
import Chip from '../common/Chip'
import Mallangi, { MallangiPop } from './Mallangi'

const OPTIONS: { value: ConditionValue; label: string }[] = [
  { value: 2, label: '좋음' },
  { value: 1, label: '보통' },
  { value: 0, label: '나쁨' },
]
const POP = 122 // 확대한 말랑이 크기 (home.css .mallangi-pop과 같게)

/** 누른 버튼 가운데에 맞춰 카드 바로 위. 카드 좌우와 화면 위로는 나가지 않게 함 */
function popPlace(button: HTMLElement) {
  const box = button.getBoundingClientRect()
  const card = button.closest('.home-card')?.getBoundingClientRect() ?? box
  return {
    left: Math.max(0, Math.min(card.width - POP, box.left + box.width / 2 - card.left - POP / 2)),
    top: Math.max(-POP - 3, 30 - card.top), // 30은 폴짝 뛰는 높이
  }
}

export default function ConditionPicker() {
  const [selected, setSelected] = useState<ConditionValue | null>(null)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const saved = useRef<ConditionValue | null>(null)
  const [pop, setPop] = useState<{ value: ConditionValue; key: number; left: number; top: number } | null>(null)
  const endPop = useCallback(() => setPop(null), [])

  useEffect(() => {
    const controller = new AbortController()
    getTodayCondition(controller.signal)
      .then((value) => {
        if (controller.signal.aborted) return
        saved.current = value
        setSelected(value)
      })
      .catch(() => {
        // 못 읽어도 고르기는 가능 (저장하면 오늘 값이 생김)
      })
    return () => controller.abort()
  }, [])

  async function choose(value: ConditionValue, event: MouseEvent<HTMLButtonElement>) {
    if (saving) return
    const place = popPlace(event.currentTarget)
    setPop((before) => ({ value, key: (before?.key ?? 0) + 1, ...place }))
    if (value === saved.current) return // 다시 누르면 말랑이만 움직이고 저장은 안 함
    setSelected(value)
    setSaving(true)
    setMessage(null)
    try {
      await saveCondition(value)
      saved.current = value
      setMessage('오늘 컨디션을 기록했어요.')
    } catch {
      setSelected(saved.current)
      setPop(null)
      setMessage('저장하지 못했어요. 다시 눌러 주세요.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="home-card home-card--condition" aria-labelledby="home-condition-title">
      <h2 id="home-condition-title" className="home-section-title">
        오늘 컨디션은 어때요?
      </h2>
      <div className="home-condition" role="radiogroup" aria-labelledby="home-condition-title" aria-busy={saving || undefined}>
        {OPTIONS.map((option) => (
          <Chip
            key={option.value}
            mode="radio"
            selected={selected === option.value}
            disabled={saving}
            onClick={(event) => void choose(option.value, event)}
          >
            <span className="ui-icon-label">
              <Mallangi value={option.value} />
              {option.label}
            </span>
          </Chip>
        ))}
      </div>
      {pop && <MallangiPop key={pop.key} value={pop.value} left={pop.left} top={pop.top} onEnd={endPop} />}
      {message && (
        <p className="home-muted" role="status">
          {message}
        </p>
      )}
    </section>
  )
}
