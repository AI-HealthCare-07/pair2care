// frontend/src/components/common/UiIcons.tsx
// 화면 이모지 대신 쓰는 선 아이콘 (3주차 멘토링 "이모티콘 빼기", 12/3). 하단 메뉴(NavIcons)와 같은 모양 규칙:
// 26 격자, 기본 22px(버튼 글자 18px 옆), 선 굵기 2, 끝 둥글게, 색은 currentColor라 글자색을 그대로 따라감. 글자 옆 장식이라 스크린리더엔 안 읽힘
import type { ReactNode } from 'react'
import './common.css'

type IconProps = { size?: number; className?: string }

const common = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
}

function Icon({ size = 22, className, children }: IconProps & { children: ReactNode }) {
  return (
    <svg
      className={['ui-icon', className].filter(Boolean).join(' ')}
      width={size}
      height={size}
      viewBox="0 0 26 26"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  )
}

/** 식단 사진 (📷 대신) */
export function CameraIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M4 8.5h3.5l2-3h7l2 3H22a1 1 0 0 1 1 1V20a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9.5a1 1 0 0 1 1-1Z" />
      <circle {...common} cx="13" cy="14.5" r="4" />
    </Icon>
  )
}

/** 오늘의 한 가지 (💡 대신) */
export function BulbIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M13 3.5a6.5 6.5 0 0 0-3.9 11.7c.6.5.9 1.1.9 1.8v1.5h6V17c0-.7.3-1.3.9-1.8A6.5 6.5 0 0 0 13 3.5Z" />
      <path {...common} d="M10.5 22h5" />
    </Icon>
  )
}

/** 미니게임 물방울 (💧 대신) */
export function DropIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M13 3.5S6.5 10.6 6.5 15a6.5 6.5 0 0 0 13 0C19.5 10.6 13 3.5 13 3.5Z" />
    </Icon>
  )
}

/** 미니게임 성공 (🏆 대신) */
export function TrophyIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M8 4h10v6a5 5 0 0 1-10 0V4Z" />
      <path {...common} d="M8 6H4.5v1.5A3.5 3.5 0 0 0 8 11" />
      <path {...common} d="M18 6h3.5v1.5A3.5 3.5 0 0 1 18 11" />
      <path {...common} d="M13 15v4" />
      <path {...common} d="M9 22h8" />
    </Icon>
  )
}

/** 컨디션 좋음 (😊 대신) */
export function SmileIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle {...common} cx="13" cy="13" r="9.75" />
      <path {...common} d="M9.5 10.5h.01M16.5 10.5h.01" />
      <path {...common} d="M9 15a5 5 0 0 0 8 0" />
    </Icon>
  )
}

/** 컨디션 보통 (🙂 대신) */
export function NeutralIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle {...common} cx="13" cy="13" r="9.75" />
      <path {...common} d="M9.5 10.5h.01M16.5 10.5h.01" />
      <path {...common} d="M9.5 16h7" />
    </Icon>
  )
}

/** 컨디션 나쁨 (😣 대신) */
export function FrownIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle {...common} cx="13" cy="13" r="9.75" />
      <path {...common} d="M9.5 10.5h.01M16.5 10.5h.01" />
      <path {...common} d="M9 17.5a5 5 0 0 1 8 0" />
    </Icon>
  )
}

/** 오류 안내 (⚠️ 대신) */
export function AlertIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <circle {...common} cx="13" cy="13" r="9.75" />
      <path {...common} d="M13 8.5v5" />
      <path {...common} d="M13 17.5h.01" />
    </Icon>
  )
}

/** 미니게임 (홈 "미니게임 둘러보기") */
export function GameIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M7 8.5h12a4 4 0 0 1 4 4v1.5a4 4 0 0 1-4 4h-1.5L16 16h-6l-1.5 2H7a4 4 0 0 1-4-4v-1.5a4 4 0 0 1 4-4Z" />
      <path {...common} d="M8 11.5v4M6 13.5h4" />
      <path {...common} d="M17 12.5h.01M19 14.5h.01" />
    </Icon>
  )
}

// 챌린지 습관 아이콘 (물 마시기는 DropIcon). 챌린지 만들기 화면용이라 아직 안 씀.
// Figma M06처럼 연한 파랑 원(48px) 안에 26px로 넣고, 고른 칸은 파랑 원 + 흰 아이콘 (12/3)

/** 걷기 */
export function WalkIcon(props: IconProps) {
  // 발자국 (24 격자 그림을 26 격자 가운데로 옮김)
  return (
    <Icon {...props}>
      <g transform="translate(1 1)">
        <path {...common} d="M5 16v-2.4C5 11.5 4 10.5 4 8c0-2.7 1.5-6 4.5-6C10.4 2 11 3.8 11 5.5c0 3.1-2 5.7-2 8.7V16a2 2 0 1 1-4 0Z" />
        <path {...common} d="M19 20v-2.4c0-2.1 1-3.1 1-5.6 0-2.7-1.5-6-4.5-6C13.6 6 13 7.8 13 9.5c0 3.1 2 5.7 2 8.7V20a2 2 0 1 0 4 0Z" />
        <path {...common} d="M5 17h4M15 21h4" />
      </g>
    </Icon>
  )
}

/** 운동 */
export function RunIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M3 13h4l2.5-6 4 12 2.5-6H23" />
    </Icon>
  )
}

/** 스트레칭 */
export function StretchIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <g transform="translate(1 1)">
        <circle {...common} cx="12" cy="5" r="1.5" />
        <path {...common} d="M9 20l3-6 3 6M6 8l6 2 6-2M12 10v4" />
      </g>
    </Icon>
  )
}

/** 술 줄이기 */
export function BeerIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M6 8h10v12a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8Z" />
      <path {...common} d="M16 11h2.5a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H16" />
      <path {...common} d="M9.5 12v6M12.5 12v6" />
      <path {...common} d="M6 8a2.5 2.5 0 0 1 2.5-3 3 3 0 0 1 5 0A2.5 2.5 0 0 1 16 8" />
    </Icon>
  )
}

/** 단 음료 줄이기 */
export function SodaIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M7 8h12l-1.5 13.5a1.5 1.5 0 0 1-1.5 1.5h-6a1.5 1.5 0 0 1-1.5-1.5L7 8Z" />
      <path {...common} d="M6 8h14" />
      <path {...common} d="M14 8l2-5h3" />
    </Icon>
  )
}

/** 체중 관리 */
export function ScaleIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path {...common} d="M5 4h16a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z" />
      <path {...common} d="M8.5 10a5.5 5.5 0 0 1 9 0" />
      <path {...common} d="M13 10l1.5-2.5" />
    </Icon>
  )
}

/** 금연 (담배와 연기에 빗금) */
export function NoSmokeIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <g transform="translate(1 1)">
        <path {...common} d="M12 12H3a1 1 0 0 0-1 1v2a1 1 0 0 0 1 1h13M7 12v4" />
        <path {...common} d="M21 12a1 1 0 0 1 1 1v2a1 1 0 0 1-.5.866" />
        <path {...common} d="M18 8c0-2.5-2-2.5-2-5M22 8c0-2.5-2-2.5-2-5" />
        <path {...common} d="M2 2l20 20" />
      </g>
    </Icon>
  )
}
