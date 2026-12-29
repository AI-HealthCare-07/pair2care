// frontend/src/pages/CheckupPage.tsx
// S-07 검진 수치 입력 (Figma M03, wireframe.md S-07) · api.md 4-1
//  - 날짜 + 혈압·공복혈당·허리둘레, 중성지방·HDL·당화혈색소는 "더 입력하기"로 접어 둠. 모두 선택이지만 최소 1개
//  - 보내기 전에 checkCheckup으로 범위까지 막고(서버 422는 칸별 문구가 없어서), 400은 서버 문구를 그대로 보여 줌
//  - 저장하면 서버가 예측을 다시 계산 → S-09로. prediction_error면 검진은 저장됐다고 알리고 머묾
//  - ?focus=fasting_glucose 처럼 오면 그 칸으로 바로 이동 (S-09 "검진 수치를 더 입력하면" 링크용, 접힌 칸이면 펼침)
//  - 화면 개선안 M03 (12/15) : 결과지 버튼을 맨 위 진한 버튼으로, 사진 저장 안 함과 걸리는 시간 한 줄, "또는 직접 입력" 구분,
//    (가림은 CLOVA가 읽은 뒤 LLM 전에 해서 "가린 뒤 읽어요"라고 쓰지 않음, #417 CodeRabbit)
//    인식 뒤 "확인 필요 N개"와 첫 칸 이동, 확인 안 한 칸이 남으면 저장 전에 한 번 더 물음 (막지는 않음, 현영 제안)
//    확인 필요 칸 안의 체크를 누르면 노란 표시가 꺼지고 저장 때 안 물음. 풀면 다시 켜짐 (12/22 지연 QA)
//  - "결과지 사진 찍기, PDF 올리기" : 4-6으로 읽은 값을 칸에 채움. 확인 필요 칸은 안내를 붙이고, 사용자가 고친 뒤 저장하면 source OCR (12/12)
//    비밀번호가 걸린 PDF면 비밀번호 칸이 나오고 같은 파일을 다시 올림. 비밀번호는 화면을 떠나거나 열리면 버림 (12/26)
//    두 번째부터는 빈 칸만 채움 : 종합검진은 수치가 여러 쪽에 흩어져 있어 쪽마다 캡처해 올림
// 빠진 것: 지난 검진 고치기(4-2·4-4, 마이)

import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { dateInSeoul } from '../api/challenges'
import { readCheckupPhoto, type OcrKey, type OcrValues } from '../api/checkupOcr'
import { createCheckup } from '../api/checkups'
import { ApiError, DEFAULT_ERROR_DETAIL, hasServerDetail } from '../api/client'
import Button from '../components/common/Button'
import Checkbox from '../components/common/Checkbox'
import Input from '../components/common/Input'
import TopBar from '../components/common/TopBar'
import { useConfirm } from '../components/common/useConfirm'
import { AlertIcon, CameraIcon, LockIcon } from '../components/common/UiIcons'
import CheckupGuide from '../components/record/CheckupGuide'
import PdfPasswordField from '../components/record/PdfPasswordField'
import '../components/record/record.css'
import { CHECKUP_FIELDS, checkCheckup, isCheckupKey, type CheckupField, type CheckupKey } from '../checkup/checkupFields'
import { firstToCheck, uncheckedConfirmText } from '../checkup/needsCheck'
import { INDEX_NAME } from '../prediction/labels'

const SAVE_FAILED = '저장하지 못했어요. 잠시 후 다시 시도해 주세요.'
const PREDICTION_FAILED = `검진은 저장했어요. ${INDEX_NAME} 계산만 잠깐 안 됐어요. 검진을 다시 저장하면 다시 계산돼요.`
const PHOTO_FAILED = '결과지를 읽지 못했어요. 다시 올리거나 직접 입력해 주세요.'
const PHOTO_EMPTY = '결과지에서 수치를 찾지 못했어요. 직접 입력해 주세요.'
const CHECK_HINT = '결과지와 같으면 체크, 다르면 고쳐 주세요'
// 결과지에서 날짜를 못 읽으면 기본값(오늘)이 검진일로 저장되지 않게 고르라고 알림 (#392 CodeRabbit)
const DATE_UNREAD_HINT = '결과지에서 날짜를 못 읽었어요. 검진 받은 날짜를 골라 주세요'
const DATE_UNREAD_ERROR = '결과지에서 날짜를 못 읽었어요. 검진 받은 날짜가 맞는지 확인하고 다시 저장해 주세요'
// iOS는 accept에 jpeg가 있으면 HEIC를 jpg로 바꿔 줌. 건강in 등에서 받은 PDF도 됨 (api.md 4-6-1)
const PHOTO_ACCEPT = 'image/jpeg,image/png,image/webp,application/pdf'

// 4-6-1의 413(10MB), 429(하루 10번), 503 문장도 그대로 보여 줌 (#382 CodeRabbit)
function uploadErrorText(error: unknown) {
  if (hasServerDetail(error)) return error.message
  if (error instanceof ApiError && [413, 429, 503].includes(error.status) && error.message !== DEFAULT_ERROR_DETAIL) return error.message
  return PHOTO_FAILED
}

function photoNote(foundCount: number, newCount: number, hasEmpty: boolean) {
  if (foundCount === 0) return { text: PHOTO_EMPTY, isError: true }
  if (newCount === 0) return { text: '새로 채울 빈 칸이 없어요. 이미 채운 칸은 그대로 뒀어요.', isError: false }
  const more = hasEmpty ? ' 빈 칸은 다른 쪽을 캡처해 올리면 이어서 채워요.' : ''
  return { text: `결과지에서 ${newCount}칸을 채웠어요. 원본과 비교해 확인한 뒤 저장해 주세요.${more}`, isError: false }
}

export default function CheckupPage() {
  const [ask, confirmDialog] = useConfirm()
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const focusKey = params.get('focus')
  const [today] = useState(() => dateInSeoul())
  const [checkedOn, setCheckedOn] = useState(today)
  const [texts, setTexts] = useState<Partial<Record<CheckupKey, string>>>({})
  const [showMore, setShowMore] = useState(() => CHECKUP_FIELDS.some((field) => field.more && field.key === focusKey))
  const [fieldError, setFieldError] = useState<{ key: CheckupKey | 'checked_on'; message: string } | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [reading, setReading] = useState(false)
  const [photoMessage, setPhotoMessage] = useState<{ text: string; isError: boolean } | null>(null)
  const [locked, setLocked] = useState<{ file: File; isWrong: boolean } | null>(null) // 비밀번호를 기다리는 PDF
  const [needsCheck, setNeedsCheck] = useState<ReadonlySet<OcrKey>>(new Set())
  const [askedKeys, setAskedKeys] = useState<ReadonlySet<OcrKey>>(new Set()) // 칸 안에 체크를 보일 칸. 체크해도 남아 있어 되돌릴 수 있음
  const [isDateUnread, setIsDateUnread] = useState(false)
  const [fromPhoto, setFromPhoto] = useState(false)
  const [dateFromPhoto, setDateFromPhoto] = useState(false)
  // 사용자가 날짜를 직접 골랐으면 사진이 덮어쓰지 않음 (#382 현지 리뷰). 읽는 동안 고를 수도 있어서 ref
  const dateEditedRef = useRef(false)
  // 결과지를 읽는 동안 바뀐 칸을 보려고 최신 값을 ref로도 들고 있음
  const textsRef = useRef(texts)
  const checkedOnRef = useRef(checkedOn)
  useEffect(() => {
    textsRef.current = texts
    checkedOnRef.current = checkedOn
  }, [texts, checkedOn])
  const photoInput = useRef<HTMLInputElement>(null)
  const reader = useRef<AbortController | null>(null)
  const [saving, setSaving] = useState(false)

  // 앱 안에서 들어왔으면 뒤로, 주소로 바로 열었으면 홈으로
  const back = () => (location.key === 'default' ? navigate('/home', { replace: true }) : navigate(-1))

  useEffect(() => () => reader.current?.abort(), []) // 화면을 떠나면 기다리던 결과는 버림

  useEffect(() => {
    if (isCheckupKey(focusKey)) document.getElementById(`checkup-${focusKey}`)?.focus()
  }, [focusKey])

  function focusField(key: CheckupKey | 'checked_on') {
    if (CHECKUP_FIELDS.some((field) => field.more && field.key === key)) setShowMore(true)
    // 펼친 뒤 그려진 칸에 포커스
    requestAnimationFrame(() => document.getElementById(`checkup-${key}`)?.focus())
  }

  function fillFromPhoto(values: OcrValues, check: OcrKey[], foundCount: number) {
    // 응답을 기다리는 동안 사용자가 칸을 고쳤을 수 있어서, 지금 칸 상태(ref)를 기준으로 빈 칸만 채움 (#382 CodeRabbit)
    const current = textsRef.current
    const filled: Partial<Record<CheckupKey, string>> = {}
    for (const field of CHECKUP_FIELDS) {
      const value = values[field.key]
      if (value !== null && value !== undefined && !current[field.key]?.trim()) filled[field.key] = String(value)
    }
    // 날짜는 비었거나, 사용자가 안 고른 기본값(오늘)이고 사진으로도 아직 안 채웠을 때만 채움
    const isDateEmpty = !checkedOnRef.current || (!dateEditedRef.current && !dateFromPhoto)
    const isDateFilled = typeof values.checked_on === 'string' && isDateEmpty
    setTexts((prev) => ({ ...prev, ...filled }))
    if (isDateFilled) {
      setCheckedOn(values.checked_on as string)
      setDateFromPhoto(true)
      setIsDateUnread(false) // 앞 사진에서 날짜를 못 읽었어도 다음 사진에서 읽었으면 안내를 지움 (#401 CodeRabbit)
      setFieldError((prev) => (prev?.key === 'checked_on' ? null : prev))
    }
    if (CHECKUP_FIELDS.some((field) => field.more && filled[field.key] !== undefined)) setShowMore(true)
    const newKeys = new Set<OcrKey>(Object.keys(filled) as OcrKey[])
    if (isDateFilled) newKeys.add('checked_on')
    else if (isDateEmpty && newKeys.size > 0) setIsDateUnread(true)
    // 새로 채운 칸만 확인 표시를 더함. 남겨 둔 칸의 표시는 그대로
    const newChecks = check.filter((key) => newKeys.has(key))
    setNeedsCheck((prev) => new Set([...prev, ...newChecks]))
    setAskedKeys((prev) => new Set([...prev, ...newChecks]))
    if (newKeys.size > 0) setFromPhoto(true)
    const hasEmpty = CHECKUP_FIELDS.some((field) => !current[field.key]?.trim() && filled[field.key] === undefined)
    setPhotoMessage(photoNote(foundCount, newKeys.size, hasEmpty))
  }

  function pickPhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = '' // 같은 사진을 다시 골라도 change가 오게
    if (!file || reading) return
    setLocked(null)
    void readPhoto(file)
  }

  async function readPhoto(file: File, pdfPassword?: string) {
    if (reading) return
    setReading(true)
    setPhotoMessage(null)
    setFieldError(null)
    reader.current = new AbortController()
    try {
      const read = await readCheckupPhoto(file, reader.current.signal, pdfPassword)
      setLocked(read.kind === 'locked' ? { file, isWrong: read.isWrong } : null)
      if (read.kind === 'done') fillFromPhoto(read.values, read.needsCheck, read.foundCount)
      else if (read.kind === 'failed') setPhotoMessage({ text: read.message, isError: true })
    } catch (error) {
      if (reader.current.signal.aborted) return
      setPhotoMessage({ text: uploadErrorText(error), isError: true })
    } finally {
      setReading(false)
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    setFieldError(null)
    setFormError(null)
    // 날짜를 못 읽었는데 그대로 저장하면 오늘이 검진일이 됨 → 한 번 멈춤. 오늘이 맞으면 같은 날짜는 다시 고를 수 없어서 두 번째 저장은 통과 (#392 CodeRabbit)
    if (isDateUnread) {
      setIsDateUnread(false)
      setFieldError({ key: 'checked_on', message: DATE_UNREAD_ERROR })
      focusField('checked_on')
      return
    }
    const check = checkCheckup(checkedOn, texts, today)
    if (!check.ok) {
      if (check.field) {
        setFieldError({ key: check.field, message: check.message })
        focusField(check.field)
      } else {
        setFormError(check.message)
      }
      return
    }
    // 확인 안 한 칸이 남으면 막지 않고 한 번 더 물음. 아니오면 첫 칸으로 (화면 개선안 M03, 현영 제안)
    const toCheck = firstToCheck(needsCheck)
    if (toCheck && !(await ask({ message: uncheckedConfirmText(needsCheck.size), confirmLabel: '이대로 저장', cancelLabel: '다시 볼게요' }))) {
      focusField(toCheck)
      return
    }
    setSaving(true)
    try {
      const saved = await createCheckup(check.checkedOn, check.values, fromPhoto ? 'OCR' : 'MANUAL')
      if (saved.predictionError) {
        setFormError(PREDICTION_FAILED)
        setSaving(false)
        return
      }
      navigate('/prediction', { replace: true, state: { savedCheckupOn: check.checkedOn } }) // S-09가 "검진을 저장했어요" 한 줄과 지난 검진과 비교를 보여 줌
    } catch (error) {
      setFormError(hasServerDetail(error) ? error.message : SAVE_FAILED)
      setSaving(false)
    }
  }

  const toggleKey = (set: typeof setNeedsCheck, key: OcrKey, isOn: boolean) =>
    set((prev) => {
      if (prev.has(key) === isOn) return prev
      const next = new Set(prev)
      if (isOn) next.add(key)
      else next.delete(key)
      return next
    })

  // 사용자가 고친 칸은 확인 표시와 체크를 모두 지움 (#382 현지 리뷰)
  const clearCheck = (key: OcrKey) => {
    toggleKey(setNeedsCheck, key, false)
    toggleKey(setAskedKeys, key, false)
  }

  const sameCheck = (key: OcrKey, name: string) =>
    askedKeys.has(key) ? (
      <Checkbox
        className="checkup-same"
        aria-label={`${name} 결과지와 같아요`}
        checked={!needsCheck.has(key)}
        onChange={(event) => toggleKey(setNeedsCheck, key, !event.target.checked)}
      >
        {null}
      </Checkbox>
    ) : undefined

  const renderField = (field: CheckupField) => (
    <Input
      key={field.key}
      id={`checkup-${field.key}`}
      label={`${field.label} (${field.unit})`}
      placeholder={field.placeholder}
      inputMode={field.decimal ? 'decimal' : 'numeric'}
      value={texts[field.key] ?? ''}
      onChange={(event) => {
        setTexts((prev) => ({ ...prev, [field.key]: event.target.value }))
        clearCheck(field.key)
      }}
      error={fieldError?.key === field.key ? fieldError.message : undefined}
      hint={needsCheck.has(field.key) ? CHECK_HINT : undefined}
      trailing={sameCheck(field.key, field.label)}
      className={needsCheck.has(field.key) ? 'checkup-field--check' : undefined}
    />
  )
  const [systolic, diastolic, ...basic] = CHECKUP_FIELDS.filter((field) => !field.more)

  return (
    <div className="record-form-screen">
      <TopBar title="검진 수치 (선택)" onBack={back} />
      <form className="record-form" onSubmit={(event) => void submit(event)} noValidate>
        <h2 className="record-form__title">
          검진 결과가 있으면
          <br />
          수치로도 확인할 수 있어요
        </h2>
        <p className="record-muted">없어도 괜찮아요. 설문만으로도 {INDEX_NAME}를 볼 수 있어요.</p>

        <input
          ref={photoInput}
          type="file"
          accept={PHOTO_ACCEPT}
          hidden
          aria-hidden="true"
          tabIndex={-1}
          onChange={pickPhoto}
        />
        <section className="checkup-photo" aria-label="결과지로 채우기">
          <p className="checkup-photo__lead">결과지가 있으면 사진이 제일 빨라요</p>
          <Button type="button" fullWidth loading={reading} onClick={() => photoInput.current?.click()}>
            {!reading && <CameraIcon size={20} />}
            {reading ? '결과지를 읽고 있어요' : '결과지 사진 찍기, PDF 올리기'}
          </Button>
          {locked && <PdfPasswordField isWrong={locked.isWrong} reading={reading} onSubmit={(password) => void readPhoto(locked.file, password)} />}
          <p className="checkup-photo__hint">
            <LockIcon size={14} />
            {/* span : flex 안 맨글자는 text-wrap이 안 먹어서 "몇 초 / 걸려요"처럼 끊김 (12/17) */}
            <span>사진은 글자만 읽고 저장하지 않아요. 읽는 데 몇 초 걸려요</span>
          </p>
          <CheckupGuide />
        </section>
        {photoMessage && (
          <p className={photoMessage.isError ? 'record-form__error' : 'checkup-photo-note'} role={photoMessage.isError ? 'alert' : 'status'}>
            {photoMessage.text}
          </p>
        )}
        {needsCheck.size > 0 && (
          <p className="checkup-check-summary">
            <AlertIcon size={18} />
            <span>확인 필요 {needsCheck.size}개.</span>
            <button type="button" className="checkup-check-summary__go" onClick={() => focusField(firstToCheck(needsCheck) ?? 'checked_on')}>
              첫 칸으로 이동
            </button>
          </p>
        )}
        <p className="checkup-divider">또는 직접 입력</p>

        <Input
          id="checkup-checked_on"
          label="검진 받은 날짜"
          type="date"
          value={checkedOn}
          max={today}
          onChange={(event) => {
            dateEditedRef.current = true
            setCheckedOn(event.target.value)
            clearCheck('checked_on')
            setIsDateUnread(false)
            setFieldError((prev) => (prev?.key === 'checked_on' ? null : prev)) // 날짜를 고치면 날짜 오류도 지움 (#401 CodeRabbit)
          }}
          error={fieldError?.key === 'checked_on' ? fieldError.message : undefined}
          hint={isDateUnread ? DATE_UNREAD_HINT : needsCheck.has('checked_on') ? CHECK_HINT : undefined}
          trailing={sameCheck('checked_on', '검진 받은 날짜')}
          className={isDateUnread || needsCheck.has('checked_on') ? 'checkup-field--check' : undefined}
        />

        <div className="record-form__pair">
          {renderField(systolic)}
          {renderField(diastolic)}
        </div>
        {basic.map(renderField)}

        <details className="checkup-more" open={showMore} onToggle={(event) => setShowMore(event.currentTarget.open)}>
          <summary>더 입력하기 (중성지방, HDL, 당화혈색소)</summary>
          <div className="checkup-more__fields">{CHECKUP_FIELDS.filter((field) => field.more).map(renderField)}</div>
        </details>

        {formError && (
          <p className="record-form__error" role="alert">
            {formError}
          </p>
        )}
        <Button type="submit" fullWidth loading={saving}>
          {saving ? '저장하고 있어요' : `${INDEX_NAME} 보기`}
        </Button>
        <Button type="button" variant="ghost" fullWidth onClick={back}>
          취소
        </Button>
      </form>
      {confirmDialog}
    </div>
  )
}
