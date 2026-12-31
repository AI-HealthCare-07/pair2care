// frontend/src/pages/MealsPage.tsx
// S-21 기록 > 식단 탭 (Figma M07-b) · REQ-FOOD-001 · api.md 10-1, 10-3
// 식단 탭의 내용만. 위 카드와 항목 탭(혈압·혈당·…·식단), 의료 안내는 layouts/RecordsLayout

import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { mealsApi } from '../api/mealsApi'
import { MealApiError, isMealFeatureMissing, type MealListResponse } from '../api/meals'
import Button from '../components/common/Button'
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
import { IMAGE_TYPES, photoFilesError } from '../components/meal/mealPhotoFile'
import PhotoCropModal from '../components/meal/PhotoCropModal'
import { afterUpload, eatenAtToSend, isUploadMissing, uploadMeals, uploadNotice } from '../components/meal/uploadMeals'
import '../components/meal/meal.css'
import { RECORD_CARD_ID } from '../records/recordView'
import { CameraIcon } from '../components/common/UiIcons'
import Skeleton from '../components/common/Skeleton'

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
  const [progress, setProgress] = useState<{ photo: number; total: number } | null>(null) // 여러 장을 올리는 중이면 몇 번째인지
  const [uploadError, setUploadError] = useState<string | null>(null) // 올리기 전 안내 (끼니 시간, 파일 형식). 오늘에만 보임
  // 올리다 실패한 안내. 올리는 중에 뒤로 가기로 지난날로 옮겨도 보여야 해서 따로 둠 (#607 CodeRabbit)
  const [uploadFailure, setUploadFailure] = useState<string | null>(null)
  const [picked, setPicked] = useState<{ file: File; url: string } | null>(null) // 음식 부분을 고르는 중인 사진
  // 서버에 식단 API가 아직 없음 (404) → 오류 대신 준비 중 안내, 올리기 막음
  const [unavailable, setUnavailable] = useState(false)

  // 여러 장을 올리는 중에 화면을 떠나면 다음 사진부터 멈추고, 음식 고르기로 끌고 가지 않음
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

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
    const files = Array.from(e.target.files ?? []) // 아래에서 값을 비우면 files도 비므로 먼저 옮겨 둠
    e.target.value = '' // 같은 사진을 다시 골라도 change가 일어나도록
    if (files.length === 0) return
    const problem = photoFilesError(files)
    setUploadError(problem)
    if (problem) return
    if (files.length > 1) void uploadAll(files) // 여러 장이면 자르기 없이 바로 올림
    else setPicked({ file: files[0], url: URL.createObjectURL(files[0]) })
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
      const eatenAt = target ? eatenAtToSend(target.date, target.slot, new Date()) : undefined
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

  async function uploadAll(files: File[]) {
    const target = slotRef.current
    const uploadDay = target?.date ?? mealToday() // 사진이 저장되는 날짜 (올리기 시작한 날)
    setUploading(true)
    setUploadFailure(null)
    const uploaded = await uploadMeals(files, {
      target,
      shouldStop: () => !mounted.current,
      onProgress: (photo) => setProgress({ photo, total: files.length }),
    })
    if (!mounted.current) return
    setUploading(false)
    setProgress(null)
    const next = afterUpload(uploaded)
    if (next.openId !== null) {
      navigate(`/records/meals/${next.openId}`, { state: { day: target?.date, ...next.state } })
      return
    }
    if (isUploadMissing(uploaded)) {
      setUnavailable(true)
      return
    }
    setUploadFailure(uploadNotice(uploaded))
    setToday(uploadDay) // 자정을 넘겨 켜 둔 화면이면 옛 날짜 대신 올라간 사진이 있는 날의 목록을 보여 줌
    setReloadKey((key) => key + 1) // 올라간 사진이 있을 수 있어 목록을 다시 불러옴
  }

  const loading = result?.day !== date
  const { data, error: loadError } = loading ? {} : result
  const items = data?.items ?? []
  const totalKcal = data?.daily_total.kcal ?? 0
  const percent = Math.min(100, (totalKcal / DAILY_KCAL) * 100)
  const emptySlot = isToday ? firstEmptySlot(items) : null // 지난날은 보기만

  return (
    <div className="meal-page" ref={pageRef} style={{ minHeight, boxSizing: 'border-box' }}>
      <section id={RECORD_CARD_ID} className="meal-card" aria-labelledby="meal-day-title">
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
                          {s.extras && <span className="meal-row__extras">+ {s.extras}</span>}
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
        {/* 떠나면 남은 사진은 안 올라감. 늘 그려 두어야 바뀔 때마다 화면 읽기가 읽음 */}
        <div role="status">
          {progress && (
            <p className="meal-status">
              {progress.total}장 중 {progress.photo}장 올리는 중이에요. 다 올릴 때까지 이 화면에 있어 주세요.
            </p>
          )}
        </div>
        <input
          ref={fileRef}
          type="file"
          accept={IMAGE_TYPES.join(',')}
          onChange={handleFile}
          multiple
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
    </div>
  )
}
