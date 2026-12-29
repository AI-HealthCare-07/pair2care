// frontend/src/components/common/Select.tsx
// 목록에서 고르는 칸. Figma 컴포넌트 "Select": 높이 56px, 반경 12px, 왼쪽 16px, 오른쪽 12px, 오른쪽에 chevron(20px)
// 아직 안 고르면(Empty) 회색 "년", "월", "일", 고르면 진한 글자
// 네이티브 <select> 대신 직접 그리는 목록: 연도 90여 개가 브라우저 목록으로 화면을 덮어 고장처럼 보였음 (4주차 멘토링).
// 목록 높이를 정할 수 있고(최대 6줄쯤), 키보드와 스크린리더는 WAI-ARIA "select-only combobox" 모양을 따름

import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import chevronIcon from '../../assets/icon-chevron-down.svg'
import { moveIndex } from './selectKeys'
import './common.css'

interface Option {
  value: string
  label: string
}

interface Props {
  id?: string
  /** 화면에 라벨 글자가 따로 없어서 스크린리더용 이름이 꼭 필요함 ("태어난 해") */
  'aria-label': string
  placeholder: string // 안 골랐을 때 보이는 글자 ("년")
  options: Option[]
  value: string
  onChange: (value: string) => void
  /** 아직 안 골랐을 때 목록을 열면 이 값 근처를 보여 줌 (연도 1980 등). 없으면 맨 위 */
  openAt?: string
  disabled?: boolean
  className?: string
}

const LIST_MAX_HEIGHT = 264 // .ui-select__list max-height와 같게. 아래 공간이 이보다 좁으면 위로 펼침

export default function Select({ id: idProp, 'aria-label': ariaLabel, placeholder, options, value, onChange, openAt, disabled, className }: Props) {
  const autoId = useId()
  const id = idProp ?? autoId
  const listId = `${id}-list`
  const [isOpen, setIsOpen] = useState(false)
  if (disabled && isOpen) setIsOpen(false) // 열어 둔 채 막히면(저장, 열매가 열림) 닫음. 다시 풀려도 저절로 안 열리게 상태까지 바꿈
  const [isUpward, setIsUpward] = useState(false)
  const [active, setActive] = useState(-1)
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const isJustOpened = useRef(false) // 막 열었으면 고른 줄을 가운데로 (아래 effect)

  const selectedIndex = options.findIndex((o) => o.value === value)
  const selected = selectedIndex >= 0 ? options[selectedIndex] : undefined

  function open() {
    const rect = buttonRef.current?.getBoundingClientRect()
    const below = rect ? window.innerHeight - rect.bottom : Infinity
    setIsUpward(!!rect && below < LIST_MAX_HEIGHT && rect.top > below)
    const startAt = selectedIndex >= 0 ? selectedIndex : Math.max(0, options.findIndex((o) => o.value === openAt))
    setActive(startAt)
    isJustOpened.current = true
    setIsOpen(true)
  }

  function close() {
    setIsOpen(false)
    buttonRef.current?.focus()
  }

  function choose(index: number) {
    const option = options[index]
    if (option && option.value !== value) onChange(option.value)
    close()
  }

  // 열려 있는 동안 바깥을 누르면 닫음
  useEffect(() => {
    if (!isOpen) return
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setIsOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [isOpen])

  // 열 때는 고른 줄을 목록 가운데에, 키로 옮길 때는 보이는 만큼만 스크롤 (scrollIntoView는 페이지까지 움직여서 안 씀)
  useEffect(() => {
    const list = listRef.current
    const item = list?.children[active] as HTMLElement | undefined
    if (!isOpen || !list || !item) return
    if (isJustOpened.current) {
      list.scrollTop = item.offsetTop - (list.clientHeight - item.offsetHeight) / 2
      isJustOpened.current = false
    } else if (item.offsetTop < list.scrollTop) {
      list.scrollTop = item.offsetTop
    } else if (item.offsetTop + item.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = item.offsetTop + item.offsetHeight - list.clientHeight
    }
  }, [isOpen, active])

  function onKeyDown(e: KeyboardEvent<HTMLButtonElement>) {
    if (!isOpen) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(e.key)) {
        e.preventDefault()
        open()
      }
      return
    }
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      choose(active)
    } else if (e.key === 'Tab') {
      setIsOpen(false) // 포커스는 다음 칸으로 그대로 넘어감
    } else {
      const next = moveIndex(e.key, active, options.length)
      if (next !== null) {
        e.preventDefault()
        setActive(next)
      }
    }
  }

  return (
    <div ref={rootRef} className={['ui-select', className].filter(Boolean).join(' ')}>
      <button
        ref={buttonRef}
        id={id}
        type="button"
        role="combobox"
        className={`ui-select__control${selected ? '' : ' is-empty'}`}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls={listId}
        aria-activedescendant={isOpen && active >= 0 ? `${listId}-${active}` : undefined}
        onClick={() => (isOpen ? setIsOpen(false) : open())}
        onKeyDown={onKeyDown}
      >
        {selected ? selected.label : placeholder}
      </button>
      <img className="ui-select__icon" src={chevronIcon} width={20} height={20} alt="" aria-hidden="true" />
      {isOpen && (
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          aria-label={ariaLabel}
          className={`ui-select__list${isUpward ? ' is-upward' : ''}`}
          // 줄 사이 여백이나 스크롤바를 눌러도 포커스가 버튼에 남게 (안 그러면 Esc, Enter가 안 먹음, #336 현지, CodeRabbit).
          // 스크롤바 끌기는 그대로 됨
          onMouseDown={(e) => e.preventDefault()}
        >
          {options.map((o, i) => (
            <li
              key={o.value}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={o.value === value}
              className={`ui-select__option${i === active ? ' is-active' : ''}`}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(i)}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
