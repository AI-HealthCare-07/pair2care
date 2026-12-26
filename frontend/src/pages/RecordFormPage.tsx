// frontend/src/pages/RecordFormPage.tsx
// 기록 입력 (Figma M07-c 혈압 기록, 다른 항목도 같은 틀) · api.md 6-1
//  - 고치기, 지우기(6-3)도 같은 화면. 고칠 기록은 목록(RecordsPage)이 state로 넘기고, 주소만 열면 목록으로 돌아감
//    바뀐 칸만 보냄. 값을 안 바꾸고 메모나 시각만 고치면 "맞게 넣었나요?"와 119, 진료 안내는 또 띄우지 않음
//  - 칸이 비었거나 숫자가 아니면 보내기 전에 막음. 범위·소수점은 서버가 검사하고 400 문구를 그대로 보여 줌
//  - 날짜·시간 기본값은 지금(서울), 미래는 못 고르게 max (서버도 5분 여유 두고 막음)
//  - 저장하면 그 항목 탭으로 돌아감. 메모에 위기 표현이 있으면 돌아가지 않고 저장했다는 말 + 109 안내 카드를 보여 줌 (REQ-NFR-015, #259)
//  - 혈압이 180 또는 120 이상이어도 돌아가지 않고 119, 재측정 안내 카드를 보여 줌 (규칙만, LLM 안 씀)
//  - 혈당 300 이상, 70 미만도 저장 뒤 재측정, 진료 안내 카드 (#349 성은 리뷰)
//  - 혈당, 혈압이 평소 범위를 크게 벗어나면 저장 전에 "맞게 넣었나요?" 한 번 물음 (오타 막기, 4주차 멘토링 8번)
// 빠진 것: Figma의 아침·저녁 칩은 저장할 칸이 없어서(6-1에 필드 없음) 이번엔 시각으로만 구분

import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import type { CrisisNotice } from '../api/crisisNotice'
import { createHealthLog, deleteHealthLog, updateHealthLog, type HealthLog } from '../api/healthLogs'
import { useAuth } from '../auth/useAuth'
import Button from '../components/common/Button'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import Input from '../components/common/Input'
import MedicalNotice from '../components/common/MedicalNotice'
import BloodPressureAlertCard from '../components/record/BloodPressureAlertCard'
import GlucoseAlertCard from '../components/record/GlucoseAlertCard'
import TopBar from '../components/common/TopBar'
import { useConfirm } from '../components/common/useConfirm'
import '../components/record/record.css'
import {
  formatLogValue,
  isSevereBloodPressure,
  impossibleValueText,
  isUnusualValue,
  glucoseAlert,
  parseFieldValue,
  recordTypeOf,
  type RecordField,
  type RecordType,
} from '../records/recordTypes'
import { changedFields, logTimeLabel, nowInSeoulInput, toRecordCard } from '../records/recordView'

export default function RecordFormPage({ isEdit = false }: { isEdit?: boolean }) {
  const { kind } = useParams()
  const state = useLocation().state as { log?: HealthLog; userId?: number } | null
  const { state: auth } = useAuth()
  const type = recordTypeOf(kind)
  if (!type) return <Navigate to="/records" replace />
  if (!isEdit) return <RecordForm type={type} />
  // 넘겨받은 기록은 방문 기록에 남음 → 같은 탭에서 다른 계정으로 들어와 뒤로 가도 앞 사람 기록을 보여 주지 않음 (#670 CodeRabbit)
  const isMine = auth.status === 'authed' && state?.userId === auth.me.id
  if (!isMine || state?.log?.log_type !== type.logType) return <Navigate to={`/records/${type.kind}`} replace />
  return <RecordForm type={type} log={state.log} />
}

/** log가 있으면 그 기록 고치기, 없으면 새로 기록 */
function RecordForm({ type, log }: { type: RecordType; log?: HealthLog }) {
  const navigate = useNavigate()
  const [now] = useState(nowInSeoulInput)
  const [texts, setTexts] = useState<Record<RecordField['key'], string>>({ value: `${log?.value ?? ''}`, value2: `${log?.value2 ?? ''}` })
  const [measuredAt, setMeasuredAt] = useState(log ? nowInSeoulInput(new Date(log.measured_at)) : now)
  const [memo, setMemo] = useState(log?.memo ?? '')
  // 저장했고 안내를 보여 줘야 해서 이 화면에 머무는 경우 (109 안내, 혈압 매우 높음)
  const [saved, setSaved] = useState<{ notice: CrisisNotice | null; isSevereBp: boolean; glucose: 'high' | 'low' | null } | null>(null)
  const [missing, setMissing] = useState<RecordField['key'] | null>(null) // 비어 있는 첫 칸
  const [serverError, setServerError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const [ask, confirmDialog] = useConfirm()
  const [unusualText, setUnusualText] = useState<string | null>(null) // 평소 범위를 크게 벗어난 값 확인 문구 (있으면 한 번 더 눌러야 저장)
  const back = () => navigate(log ? toRecordCard(`/records/${type.kind}`) : `/records/${type.kind}`, { replace: true })
  const topTitle = log ? `${type.title} 기록 고치기` : `오늘 ${type.title} 기록`
  // 저장 중에 취소나 뒤로가기로 떠났으면 응답이 와도 이 화면 상태를 바꾸거나 다시 이동하지 않음 (CodeRabbit #280)
  const isActiveRef = useRef(true)
  useEffect(() => {
    isActiveRef.current = true // StrictMode가 effect를 두 번 돌려도 다시 켜지게
    return () => {
      isActiveRef.current = false
    }
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving || isDeleting) return
    const values = type.fields.map((field) => [field.key, parseFieldValue(texts[field.key])] as const)
    const empty = values.find(([, value]) => value === null)
    if (empty) {
      setMissing(empty[0])
      document.getElementById(`record-${empty[0]}`)?.focus()
      return
    }
    setMissing(null)
    setServerError(null) // 확인 문구로 멈출 때도 이전 저장 오류가 같이 남지 않게 (CodeRabbit #349)
    const [[, firstValue], secondValue] = values as [readonly ['value', number], (readonly ['value2', number])?]
    const impossible = impossibleValueText(type.logType, firstValue, secondValue?.[1])
    if (impossible) {
      setUnusualText(null) // 확인 문구가 떠 있던 뒤에 고친 값이 불가능해도 "맞아요" 버튼이 남지 않게
      setServerError(impossible)
      return
    }
    if (!measuredAt) {
      setServerError('측정 시각을 입력해 주세요.')
      return
    }
    const isSameValue = log !== undefined && firstValue === log.value && (secondValue?.[1] ?? null) === log.value2
    if (!isSameValue && !unusualText && values.some(([key, value]) => isUnusualValue(type.logType, key, value as number))) {
      const [[, first], second] = values as [readonly ['value', number], (readonly ['value2', number])?]
      setUnusualText(`${formatLogValue(type, first, second?.[1] ?? null)}은 평소 범위를 크게 벗어난 값이에요. 맞게 넣었는지 한 번만 확인해 주세요.`)
      return
    }
    setSaving(true)
    try {
      const [[, value], second] = values as [readonly ['value', number], (readonly ['value2', number])?]
      const trimmedMemo = memo.trim()
      const changes = log && changedFields(log, { value, value2: second?.[1], measuredAt, memo })
      if (changes === null) return back() // 바뀐 것이 없음
      const notice = log
        ? await updateHealthLog(log.id, changes!)
        : await createHealthLog({
            log_type: type.logType,
            value,
            ...(second ? { value2: second[1] } : {}),
            measured_at: measuredAt,
            ...(trimmedMemo ? { memo: trimmedMemo } : {}),
          })
      if (!isActiveRef.current) return
      const isSevereBp = !isSameValue && isSevereBloodPressure(type.logType, value, second?.[1])
      const glucose = isSameValue ? null : glucoseAlert(type.logType, value)
      if (notice || isSevereBp || glucose) {
        setSaved({ notice, isSevereBp, glucose }) // 바로 돌아가면 안내를 못 봐서 이 화면에 머묾
        setSaving(false)
        return
      }
      back()
    } catch (error) {
      if (!isActiveRef.current) return
      setServerError(error instanceof ApiError ? error.message : '저장하지 못했어요. 잠시 후 다시 시도해 주세요.')
      setSaving(false)
    }
  }

  async function remove(target: HealthLog) {
    const message = `${logTimeLabel(target.measured_at)} ${type.title} 기록을 지울까요? 그래프와 평균에서도 빠져요.\n지우면 되돌릴 수 없어요.`
    if (!(await ask({ message, confirmLabel: '지우기' }))) return
    setIsDeleting(true)
    setServerError(null)
    try {
      await deleteHealthLog(target.id)
      if (isActiveRef.current) back()
    } catch {
      if (!isActiveRef.current) return
      setServerError('기록을 지우지 못했어요. 잠시 후 다시 시도해 주세요.')
      setIsDeleting(false)
    }
  }

  if (saved) {
    return (
      <div className="record-form-screen">
        <TopBar title={topTitle} onBack={back} />
        <div className="record-form">
          <p className="record-form__title" role="status">
            {type.title} 기록을 저장했어요.
          </p>
          {saved.isSevereBp && <BloodPressureAlertCard />}
          {saved.glucose && <GlucoseAlertCard level={saved.glucose} />}
          {saved.notice && <CrisisNoticeCard notice={saved.notice} />}
          {(saved.isSevereBp || saved.glucose) && <MedicalNotice />}
          <Button type="button" variant="secondary" fullWidth onClick={back}>
            기록으로 돌아가기
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="record-form-screen">
      <TopBar title={topTitle} onBack={back} />
      <form className="record-form" onSubmit={(event) => void submit(event)} noValidate>
        <h2 className="record-form__title">{log ? `${logTimeLabel(log.measured_at)} 기록` : `${type.title} 기록하기`}</h2>
        {type.hint && !log && <p className="record-muted">{type.hint}</p>}

        <div className={type.fields.length > 1 ? 'record-form__pair' : undefined}>
          {type.fields.map((field) => (
            <Input
              key={field.key}
              id={`record-${field.key}`}
              label={field.label}
              placeholder={field.placeholder}
              inputMode={field.decimal ? 'decimal' : 'numeric'}
              value={texts[field.key]}
              onChange={(event) => {
                setTexts((prev) => ({ ...prev, [field.key]: event.target.value }))
                setUnusualText(null) // 값을 고치면 다시 확인
              }}
              error={missing === field.key ? '숫자를 입력해 주세요.' : undefined}
            />
          ))}
        </div>

        <Input
          label="날짜와 시간"
          type="datetime-local"
          value={measuredAt}
          max={now}
          onChange={(event) => setMeasuredAt(event.target.value)}
        />

        <Input
          label="메모 (선택)"
          placeholder="예) 아침 약 먹기 전"
          maxLength={500}
          value={memo}
          onChange={(event) => setMemo(event.target.value)}
        />

        {serverError && (
          <p className="record-form__error" role="alert">
            {serverError}
          </p>
        )}
        {unusualText && (
          <p className="record-form__confirm" role="alert">
            {unusualText}
          </p>
        )}
        <Button type="submit" fullWidth loading={saving} disabled={isDeleting}>
          {unusualText ? '맞아요, 이 값으로 저장' : log ? '고친 값 저장하기' : '저장하기'}
        </Button>
        <Button type="button" variant="ghost" fullWidth onClick={back}>
          취소
        </Button>
        {log && (
          <button type="button" className="record-form__delete" onClick={() => void remove(log)} disabled={saving || isDeleting}>
            {isDeleting ? '지우고 있어요' : '이 기록 지우기'}
          </button>
        )}
      </form>
      {confirmDialog}
    </div>
  )
}
