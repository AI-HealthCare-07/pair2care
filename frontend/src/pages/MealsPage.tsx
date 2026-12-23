// frontend/src/pages/MealsPage.tsx
// S-21 기록 > 식단 탭 (Figma M07-b) · REQ-FOOD-001 · api.md 10-1, 10-3
// 기록 화면의 항목 탭(혈압·혈당·…·식단)은 RecordTabs 공통 컴포넌트 (식단 탭을 누르면 이 화면)

import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { mealsApi } from '../api/mealsApi'
import { MealApiError, isMealFeatureMissing, type MealListResponse } from '../api/meals'
import Button from '../components/common/Button'
import ChallengeRateCard from '../components/record/ChallengeRateCard'
import RecordTabs from '../components/record/RecordTabs'
import MedicalNotice from '../components/common/MedicalNotice'
import MealDayNav from '../components/meal/MealDayNav'
import { dayFromQuery, mealListPath, mealToday } from '../components/meal/mealDays'
import {
  DAILY_KCAL,
  firstEmptySlot,
  mealRoute,
  rowSummary,
  slotOf,
  slotUpload,
  type Slot,
} from '../components/meal/mealSlots'
import PhotoCropModal from '../components/meal/PhotoCropModal'
import '../components/meal/meal.css'
import { CameraIcon } from '../components/common/UiIcons'
import Skeleton from '../components/common/Skeleton'

// api.md 10-1: jpg / png / webp, 최대 10MB (정할 것 16번 제안값)
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_IMAGE_BYTES = 10 * 1024 * 1024

/** 한 날짜의 조회 결과. day가 지금 보는 날짜와 다르면 아직 불러오는 중 */
type DayResult = { day: string; data?: MealListResponse; error?: string }

export default function MealsPage() {
  const navigate = useNavigate()
  const fileRef = useRef<HTMLInputElement>(null)
  // "+ 기록" 칸으로 파일 창을 열었으면 그 날짜와 끼니, "식단 사진 올리기"면 null. 창을 열 때마다 새로 씀.
  // 날짜도 담아 둠 → 사진을 고르는 중에 브라우저 뒤로 가기로 보는 날짜가 바뀌어도 누른 날에 저장됨
  const slotRef = useRef<{ date: string; slot: Slot } | null>(null)

  // 보는 날짜는 주소(?date=)에 둠 → 상세에서 돌아오거나 새로 고쳐도 그대로.
  // 오늘은 날짜를 옮길 때만 다시 셈 → 자정을 넘겨 켜 둔 화면에서도 "+ 기록"은 보던 날에 저장됨
  const [params] = useSearchParams()
  const [today, setToday] = useState(mealToday)
  const date = dayFromQuery(params.get('date'), today)
  const isToday = date === today
  const [result, setResult] = useState<DayResult | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  // 날짜를 옮길 때 페이지가 짧아져 ‹ ›가 손가락 밑에서 밀리지 않게, 옮기기 전 높이를 지킴
  const pageRef = useRef<HTMLDivElement>(null)
  const [minHeight, setMinHeight] = useState<number>()
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null) // 올리기 전 안내 (끼니 시간, 파일 형식). 오늘에만 보임
  // 올리다 실패한 안내. 올리는 중에 뒤로 가기로 지난날로 옮겨도 보여야 해서 따로 둠 (#607 CodeRabbit)
  const [uploadFailure, setUploadFailure] = useState<string | null>(null)
  const [picked, setPicked] = useState<{ file: File; url: string } | null>(null) // 음식 부분을 고르는 중인 사진
  // 서버에 식단 API가 아직 없음 (404) → 오류 대신 준비 중 안내, 올리기 막음
  const [unavailable, setUnavailable] = useState(false)

  // 날짜를 빨리 여러 번 옮기면 늦게 온 지난 응답은 버림
  useEffect(() => {
    let ignore = false
    mealsApi
      .listMeals(date)
      .then((data) => {
        if (ignore) return
        setResult({ day: date, data })
        setUnavailable(false) // 준비 중이었다가 API가 생겼으면 원래 화면으로 (#264 CodeRabbit)
      })
      .catch((err) => {
        if (ignore) return
        if (isMealFeatureMissing(err)) {
          setResult({ day: date }) // 오류 안내와 준비 중 안내가 같이 보이지 않게
          setUnavailable(true)
          return
        }
        setUnavailable(false)
        setResult({ day: date, error: err instanceof MealApiError ? err.message : '식단을 불러오지 못했어요.' })
      })
    return () => {
      ignore = true
    }
  }, [date, reloadKey])

  function retryLoad() {
    setResult(null)
    setReloadKey((key) => key + 1)
  }

  function moveTo(day: string, now = mealToday()) {
    setToday(now)
    setUploadError(null)
    setUploadFailure(null)
    setMinHeight(pageRef.current?.offsetHeight)
    navigate(mealListPath(day, now), { replace: true, preventScrollReset: true })
  }

  function openPicker(slot: Slot | null) {
    const blocked = slot ? slotUpload(date, slot, new Date()).blocked : undefined
    setUploadError(blocked ?? null)
    setUploadFailure(null)
    if (blocked) return
    slotRef.current = slot && { date, slot }
    fileRef.current?.click()
  }

  function handleFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = '' // 같은 사진을 다시 골라도 change가 일어나도록
    if (!file) return
    if (!IMAGE_TYPES.includes(file.type)) {
      setUploadError('jpg, png, webp 사진만 올릴 수 있어요.')
      return
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setUploadError('사진은 10MB까지 올릴 수 있어요.')
      return
    }
    setUploadError(null)
    setPicked({ file, url: URL.createObjectURL(file) })
  }

  function closeCrop() {
    if (picked) URL.revokeObjectURL(picked.url)
    setPicked(null)
  }

  async function upload(file: File) {
    closeCrop()
    setUploading(true)
    setUploadError(null)
    setUploadFailure(null)
    try {
      // 파일 창을 띄워 둔 사이 끼니가 바뀔 수 있어 올리기 직전에 계산
      const target = slotRef.current
      const eatenAt = target ? slotUpload(target.date, target.slot, new Date()).eatenAt : undefined
      const res = await mealsApi.uploadMeal(file, eatenAt)
      navigate(`/records/meals/${res.meal_id}`) // S-22에서 분석 결과를 기다림
    } catch (err) {
      if (isMealFeatureMissing(err)) {
        setUnavailable(true)
      } else if (err instanceof MealApiError) {
        setUploadFailure(err.message)
        // 503: 기록은 FAILED로 남아 있으므로 목록을 다시 불러와 보여 줌 (api.md 10-1)
        if (err.status === 503) setReloadKey((key) => key + 1)
      } else {
        setUploadFailure('사진을 올리지 못했어요. 잠시 후 다시 시도해 주세요.')
      }
    } finally {
      setUploading(false)
    }
  }

  const loading = result?.day !== date
  const { data, error: loadError } = loading ? {} : result
  const items = data?.items ?? []
  const totalKcal = data?.daily_total.kcal ?? 0
  const percent = Math.min(100, (totalKcal / DAILY_KCAL) * 100)
  const emptySlot = isToday ? firstEmptySlot(items) : null // 지난날은 보기만

  return (
    <div className="meal-page" ref={pageRef} style={{ minHeight, boxSizing: 'border-box' }}>
      <h1 className="ui-visually-hidden">기록</h1>
      <ChallengeRateCard />
      <RecordTabs />

      <section className="meal-card" aria-labelledby="meal-day-title">
        <MealDayNav
          id="meal-day-title"
          day={date}
          today={today}
          disabled={uploading}
          onChange={moveTo}
          onToday={() => {
            const now = mealToday()
            moveTo(now, now)
          }}
        />

        <div className="meal-total">
          <div>
            {/* 불러오기 전이나 실패면 0kcal로 보이지 않게 */}
            <span className="meal-total__value">{data ? Math.round(totalKcal) : '-'}</span>
            <span className="meal-total__unit">kcal</span>
          </div>
          <span className="meal-total__ref">기준 {DAILY_KCAL.toLocaleString('ko-KR')}kcal</span>
        </div>
        <div
          className="meal-bar"
          role="progressbar"
          aria-label="하루 열량"
          aria-valuemin={0}
          aria-valuemax={DAILY_KCAL}
          aria-valuenow={data ? Math.round(totalKcal) : undefined}
        >
          <div className="meal-bar__fill" style={{ width: `${percent}%` }} />
        </div>

        {loading && <Skeleton label="식단 기록을 불러오고 있어요." lines={[70, 50]} />}

        {loadError && !unavailable && (
          <p className="meal-status meal-status--error" role="alert">
            {loadError}
            <button type="button" className="meal-retry" onClick={retryLoad}>
              다시 불러오기
            </button>
          </p>
        )}

        {unavailable && (
          <p className="meal-status" role="status">
            식단 기록은 준비 중이에요. 곧 사진으로 기록할 수 있어요.
          </p>
        )}

        {!loading && !loadError && !unavailable && (
          <>
            {items.length > 0 && (
              <ul className="meal-list">
                {items.map((item) => {
                  const s = rowSummary(item)
                  return (
                    <li key={item.id}>
                      <button type="button" className="meal-row" onClick={() => navigate(mealRoute(item), { state: { day: date } })}>
                        <span className="meal-row__main">
                          <span className="meal-row__slot">{slotOf(item.eaten_at)}</span>
                          <span className="meal-row__title">{s.title}</span>
                        </span>
                        <span className="meal-row__side">
                          {s.picked && (s.kcal == null ? (
                            <span>정보 없음</span>
                          ) : (
                            <>
                              <span className="meal-row__kcal">{Math.round(s.kcal)}</span>
                              <span>kcal</span>
                            </>
                          ))}
                          <span className="meal-row__chevron" aria-hidden="true">›</span>
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}

            {!isToday && items.length === 0 && <p className="meal-status">이날은 식단 기록이 없어요.</p>}

            {emptySlot && (
              <button type="button" className="meal-empty" onClick={() => openPicker(emptySlot)} disabled={uploading}>
                <span className="meal-empty__text">
                  <span className="meal-empty__slot">{emptySlot}</span>
                  <span className="meal-empty__msg">아직 기록하지 않았어요</span>
                </span>
                <span className="meal-empty__add">+ 기록</span>
              </button>
            )}
          </>
        )}

        {isToday && (
          <Button
            variant="secondary"
            fullWidth
            className="meal-mt-16"
            onClick={() => openPicker(null)}
            loading={uploading}
            disabled={unavailable}
          >
            {uploading ? (
              '사진을 올리고 있어요'
            ) : (
              <span className="ui-icon-label">
                <CameraIcon />
                식단 사진 올리기
              </span>
            )}
          </Button>
        )}
        <input
          ref={fileRef}
          type="file"
          accept={IMAGE_TYPES.join(',')}
          onChange={handleFile}
          hidden
        />

        {picked && (
          <PhotoCropModal file={picked.file} url={picked.url} onDone={(file) => void upload(file)} onClose={closeCrop} />
        )}

        {(uploadFailure || (isToday && uploadError)) && (
          <p className="meal-status meal-status--error" role="alert">
            {uploadFailure ?? uploadError}
          </p>
        )}
      </section>

      <MedicalNotice />
    </div>
  )
}
