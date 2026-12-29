// frontend/src/components/record/RecordTabs.tsx
// 기록 화면 맨 위 항목 탭 (식단·혈압·혈당·체중·걸음·운동·음주, Figma M07·M07-b)
// 가로 스크롤 탭. 화면을 열면 선택된 탭이 보이게 자동으로 스크롤함 (12/17부터 식단이 맨 앞)
// 옆에 탭이 더 있으면 그쪽 끝을 흐리게 하고 › 버튼 : 더 있다는 걸 알기 어렵다는 멘토링 의견 (12/10)
// 왼쪽에도 ‹ 버튼 : 오른쪽으로 넘긴 뒤 돌아오기 편하게 (12/15 팀 의견)

import { useEffect, useRef, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { MEALS_TAB, RECORD_TYPES } from '../../records/recordTypes'
import { tabScrollStep } from '../../records/recordView'
import './record.css'

// 식단이 맨 앞 : 매일 기록하는 항목이라 (12/17 멘토 피드백)
const TABS = [MEALS_TAB, ...RECORD_TYPES.map((type) => ({ kind: type.kind, tab: type.tab, path: `/records/${type.kind}` }))]

export default function RecordTabs() {
  const listRef = useRef<HTMLElement>(null)
  const [more, setMore] = useState({ left: false, right: false }) // 그쪽으로 가려진 탭이 있는지

  useEffect(() => {
    // 선택된 탭(aria-current="page")을 가운데쯤으로 (처음 한 번, 애니메이션 없이)
    listRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [])

  useEffect(() => {
    const list = listRef.current
    if (!list) return
    const update = () =>
      setMore({ left: list.scrollLeft > 4, right: list.scrollLeft + list.clientWidth < list.scrollWidth - 4 })
    // ResizeObserver는 처음 붙일 때도 한 번 불러 줌 → 처음 상태도 여기서 잡힘
    const observer = new ResizeObserver(update)
    observer.observe(list)
    list.addEventListener('scroll', update, { passive: true })
    return () => {
      observer.disconnect()
      list.removeEventListener('scroll', update)
    }
  }, [])

  const scrollTabs = (direction: 'left' | 'right') =>
    listRef.current?.scrollBy({ left: tabScrollStep(direction, listRef.current.clientWidth), behavior: 'smooth' })

  return (
    <div className={`record-tabs-wrap${more.left ? ' has-left' : ''}${more.right ? ' has-right' : ''}`}>
      <nav ref={listRef} className="record-tabs" aria-label="기록 항목">
        {TABS.map((tab) => (
          // 탭만 바꾸는 거라 ScrollRestoration이 맨 위로 올리지 않게 (12/15 폰에서 탭 누르면 맨 위로 튐)
          <NavLink key={tab.kind} to={tab.path} end preventScrollReset className={({ isActive }) => `record-tab${isActive ? ' record-tab--active' : ''}`}>
            {tab.tab}
          </NavLink>
        ))}
      </nav>
      {/* 키보드와 화면 낭독기는 탭을 차례로 다 지나가서 따로 안 둠 (손가락, 마우스용) */}
      {more.left && (
        <button type="button" className="record-tabs__more record-tabs__more--left" aria-hidden="true" tabIndex={-1} onClick={() => scrollTabs('left')}>
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d="M10 3l-5 5 5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      )}
      {more.right && (
        <button type="button" className="record-tabs__more" aria-hidden="true" tabIndex={-1} onClick={() => scrollTabs('right')}>
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      )}
    </div>
  )
}
