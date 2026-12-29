// frontend/src/pages/WeeklyRecordPage.tsx
// S-11 뒷부분: 주간 기록 6종 (Figma M02-b는 아직 없어서 12/1 팀 결정대로 세로 한 화면) · REQ-DASH-001 · api.md 6-4·6-5
//  - 주간 재설문(3-1 WEEKLY)을 저장한 뒤 여기로 옴 → 저장하거나 건너뛰면 S-09
//  - 모두 선택. 이번 주(KST 월요일, 설문한 날이 속한 주) 기록이 있으면 미리 채움
//  - 바뀐 칸만 보냄 (비운 칸은 null = 삭제, 수면은 주중·주말 같이). 예측에는 안 씀 (REQ-NFR-003)
//  - 저장이 실패해도 설문은 이미 저장됨 → 다시 저장하거나 건너뛸 수 있게

import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, hasServerDetail } from '../api/client'
import { getWeeklyLog, saveWeeklyLog, type WeeklyLogField } from '../api/healthLogs'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import NumberAnswer from '../components/survey/NumberAnswer'
import OptionList from '../components/survey/OptionList'
import type { Question } from '../survey/types'
import { thisMondayInSeoul } from '../weekly/week'
import { INDEX_NAME } from '../prediction/labels'
import {
  buildWeeklyBody,
  formFromWeeklyLog,
  hoursError,
  SLEEP_LABEL,
  validateWeeklyForm,
  WEEKLY_ITEMS,
  type WeeklyForm,
} from '../weekly/weeklyRecord'
import '../components/survey/survey.css'

const AFTER_PATH = '/prediction' // S-09 (지난 설문과 비교는 S-09에서)
const TITLE = '이번 주 기록'

/** NumberAnswer가 받는 모양 (단위만 씀) */
const hoursQuestion = (field: string, text: string): Question => ({ no: 0, field, text, type: 'NUMBER', unit: '시간' })

type Load = { status: 'loading' } | { status: 'ready'; initial: WeeklyForm; loadFailed: boolean }

export default function WeeklyRecordPage() {
  const weekStart = useMemo(() => thisMondayInSeoul(), [])
  const [load, setLoad] = useState<Load>({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    getWeeklyLog(weekStart, controller.signal)
      .then((log) => setLoad({ status: 'ready', initial: formFromWeeklyLog(log), loadFailed: false }))
      .catch(() => {
        // 못 불러와도 입력은 받음: 바뀐 칸만 보내서 기존 기록을 지우지 않음
        if (!controller.signal.aborted) setLoad({ status: 'ready', initial: formFromWeeklyLog(null), loadFailed: true })
      })
    return () => controller.abort()
  }, [weekStart])

  if (load.status === 'loading') {
    return (
      <div className="survey-screen">
        <TopBar title={TITLE} />
        <div className="survey-body">
          <p className="survey-help">불러오는 중이에요.</p>
        </div>
      </div>
    )
  }
  return <WeeklyRecordForm weekStart={weekStart} initial={load.initial} loadFailed={load.loadFailed} />
}

interface FormProps {
  weekStart: string
  initial: WeeklyForm
  loadFailed: boolean
}

function WeeklyRecordForm({ weekStart, initial, loadFailed }: FormProps) {
  const navigate = useNavigate()
  const [form, setForm] = useState<WeeklyForm>(initial)
  const [tried, setTried] = useState(false) // 저장을 한 번 눌렀으면 수면 짝 안내도 보여 줌
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const errors = validateWeeklyForm(form)
  const hasError = Object.keys(errors).length > 0

  function set(field: WeeklyLogField, value: number | null) {
    setSaveError(null)
    setForm((prev) => ({ ...prev, [field]: value }))
  }

  /** 시간 칸 안내: 범위·소수 오류는 바로, 수면 짝 안내는 저장을 누른 뒤에 */
  function hoursMessage(field: WeeklyLogField): string | undefined {
    return hoursError(form[field]) ?? (tried ? errors[field] : undefined) ?? undefined
  }

  const finish = () => navigate(AFTER_PATH, { replace: true })

  async function handleSave() {
    setTried(true)
    if (hasError || saving) return
    const body = buildWeeklyBody(initial, form)
    if (Object.keys(body).length === 0) {
      finish() // 바뀐 게 없음
      return
    }
    setSaving(true)
    setSaveError(null)
    try {
      await saveWeeklyLog(weekStart, body)
      finish()
    } catch (err) {
      const message =
        hasServerDetail(err) ? err.message : err instanceof ApiError && err.status === 422 ? '입력값을 확인해 주세요.' : '기록을 저장하지 못했어요.'
      setSaveError(`${message} 설문은 저장됐어요. 다시 저장하거나 건너뛸 수 있어요.`)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="survey-screen">
      <TopBar title={TITLE} />
      <div className="survey-body">
        <h2 className="survey-title weekly-title">지난 1주일은 어땠나요?</h2>
        <p className="survey-help">모두 선택이에요. {INDEX_NAME} 계산에는 쓰지 않고 기록과 추천에만 써요.</p>
        {loadFailed && (
          <p className="survey-notice" role="status">
            이번 주 기록을 불러오지 못했어요. 입력한 칸만 저장돼요.
          </p>
        )}

        {WEEKLY_ITEMS.map((item) => {
          if (item.kind === 'CHOICE') {
            const id = `weekly-${item.field}`
            return (
              <section key={item.field} className="weekly-item">
                <h3 id={id} className="weekly-item__title">
                  {item.title}
                </h3>
                {item.help && <p className="survey-help weekly-item__help">{item.help}</p>}
                <OptionList
                  labelledBy={id}
                  className="weekly-options"
                  options={item.options}
                  value={form[item.field]}
                  onChange={(v) => set(item.field, typeof v === 'number' ? v : null)}
                />
              </section>
            )
          }
          if (item.kind === 'HOURS') {
            return (
              <section key={item.field} className="weekly-item">
                <h3 className="weekly-item__title">{item.title}</h3>
                {item.help && <p className="survey-help weekly-item__help">{item.help}</p>}
                <NumberAnswer
                  question={hoursQuestion(item.field, item.title)}
                  labelText={item.title}
                  value={form[item.field]}
                  onChange={(v) => set(item.field, v ?? null)}
                  error={hoursMessage(item.field)}
                />
              </section>
            )
          }
          return (
            <section key="sleep" className="weekly-item">
              <h3 className="weekly-item__title">{item.title}</h3>
              <div className="weekly-sleep">
                <div>
                  <p className="weekly-sleep__label">{SLEEP_LABEL.sleep_weekday_hours}</p>
                  <NumberAnswer
                    question={hoursQuestion('sleep_weekday_hours', SLEEP_LABEL.sleep_weekday_hours)}
                    labelText={`${SLEEP_LABEL.sleep_weekday_hours} 하루 수면 시간`}
                    value={form.sleep_weekday_hours}
                    onChange={(v) => set('sleep_weekday_hours', v ?? null)}
                    error={hoursMessage('sleep_weekday_hours')}
                  />
                </div>
                <div>
                  <p className="weekly-sleep__label">{SLEEP_LABEL.sleep_weekend_hours}</p>
                  <NumberAnswer
                    question={hoursQuestion('sleep_weekend_hours', SLEEP_LABEL.sleep_weekend_hours)}
                    labelText={`${SLEEP_LABEL.sleep_weekend_hours} 하루 수면 시간`}
                    value={form.sleep_weekend_hours}
                    onChange={(v) => set('sleep_weekend_hours', v ?? null)}
                    error={hoursMessage('sleep_weekend_hours')}
                  />
                </div>
              </div>
            </section>
          )
        })}

        {saveError && (
          <p className="survey-error" role="alert">
            {saveError}
          </p>
        )}

        <div className="survey-actions">
          <Button fullWidth onClick={handleSave} loading={saving}>
            저장하고 결과 보기
          </Button>
          <Button variant="ghost" fullWidth onClick={finish} disabled={saving}>
            건너뛰기
          </Button>
        </div>
      </div>
    </div>
  )
}
