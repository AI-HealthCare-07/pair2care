// frontend/src/components/common/Icons.tsx
// 앱 아이콘 (12/14, 피그마 "00 디자인 가이드, 아이콘" 페이지와 같은 모양. Shield는 12/17 백오피스 입구로 추가)
// 24 격자, 선 1.75, 끝과 모서리 둥글게, 색은 currentColor라 글자색을 따라감. 글자 옆 장식이라 aria-hidden
// 기존 NavIcons 5개, UiIcons 16개 이름은 그대로 두고 새 이름만 더함
type Props = {size?:number; className?:string; accent?:string}
const paths = {
  "Home": [
    "M3 10L10 3.8Q12 2 14 3.8L21 10V18Q21 21 18 21H6Q3 21 3 18Z",
    "M9 17H15"
  ],
  "Challenge": [
    "M5 21V4Q8 2 13 4T21 4V14Q18 16 13 14T5 14",
    "M10 9L12 11L16 7"
  ],
  "Pair": [
    "M2 19Q2 14 7 14H9Q14 14 14 19M11 7.5A3.5 3.5 0 1 1 4 7.5A3.5 3.5 0 1 1 11 7.5",
    "M15 4Q19 4 19 7.5T15 11M17 14Q22 14 22 19"
  ],
  "Record": [
    "M3 4V18Q3 21 6 21H21M8 16V11M13 16V6M18 16V9",
    "M8 7L13 2.5L18 5"
  ],
  "My": [
    "M16 7.5A4 4 0 1 1 8 7.5A4 4 0 1 1 16 7.5M4 20Q4 15 10 15H14Q20 15 20 20Z"
  ],
  "Bell": [
    "M5 10Q5 4 12 4T19 10V13L21 17H3L5 13ZM12 2V4",
    "M9.5 20Q12 23 14.5 20"
  ],
  "Walk": [
    "M3 6L6 5Q10 10 14 7L16 12L20 14Q22 15 21 19H4Q2 19 3 15ZM3 15L11 16H21",
    "M12 10L14 9M13.5 13L15.5 12"
  ],
  "Drop": [
    "M12 2C10 5 4.5 11 4.5 14A7.5 7.5 0 0 0 19.5 14C19.5 11 14 5 12 2Z",
    "M8.5 14Q8.5 17 12 17.5"
  ],
  "Run": [
    "M5 7V17H8V7ZM16 7V17H19V7ZM2 10V14M22 10V14M8 12H16"
  ],
  "Stretch": [
    "M14 5A2 2 0 1 1 10 5A2 2 0 1 1 14 5M3 6Q12 15 21 6M12 10V14L6 21M12 14L18 21"
  ],
  "Beer": [
    "M4 6H16V19Q16 21 14 21H6Q4 21 4 19ZM16 9H19Q21 9 21 11V14Q21 17 16 17M4 10H16",
    "M8 14V17M12 14V17M15 2H21"
  ],
  "Soda": [
    "M5 8H19L17 21H7ZM3 8H21M13 8L15 3H19",
    "M7 13Q10 11 13 13T18 13"
  ],
  "Scale": [
    "M7 3H17Q21 3 21 7V17Q21 21 17 21H7Q3 21 3 17V7Q3 3 7 3ZM7 9Q12 5 17 9L15 13H9Z",
    "M12 13L14 10"
  ],
  "NoSmoke": [
    "M7 13H2V17H11M13 13H21V17H17M18 13V17M15 3C13 7 21 5 19 9",
    "M3 3L21 21"
  ],
  "Meal": [
    "M2 11H22Q21 20 12 20T2 11ZM9 21H15",
    "M12 11Q11 4 20 3Q20 10 12 11ZM11 10Q10 5 4 6Q4 9 7 11"
  ],
  "Sleep": [
    "M19 15Q10 16 10 4A9 9 0 1 0 20 15Z",
    "M18 3V9M15 6H21"
  ],
  "Smile": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M9 10V11M15 10V11",
    "M8.5 14Q12 19 15.5 14"
  ],
  "Neutral": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M9 10V11M15 10V11",
    "M9 15H15"
  ],
  "Frown": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M9 10V11M15 10V11",
    "M9 16Q12 12 15 16"
  ],
  "Bulb": [
    "M9 17C9 14 5 14 5 9A7 7 0 1 1 19 9C19 14 15 14 15 17ZM10 21H14",
    "M10 9L12 11L14 9M12 11V16"
  ],
  "Streak": [
    "M13 2Q13 8 17 10L18 7Q24 17 16 21Q12 23 8 21Q1 17 6 9L8 12Q8 6 13 2Z",
    "M9 20Q8 17 12 14Q16 17 15 20"
  ],
  "Cheer": [
    "M12 21L4 13C-1 7 7 2 12 9C17 2 25 7 20 13Z",
    "M12 2V4M4 2L5 3M20 2L19 3"
  ],
  "Trophy": [
    "M6 3H18V9Q18 15 12 16Q6 15 6 9ZM6 6H2Q2 12 7 12M18 6H22Q22 12 17 12M12 16V21M8 21H16",
    "M10 9L12 11L15 7"
  ],
  "Invite": [
    "M13 8A4 4 0 1 1 5 8A4 4 0 1 1 13 8M2 20Q2 15 9 15T16 20",
    "M19 7V13M16 10H22"
  ],
  "Chat": [
    "M9 3H15Q22 3 22 11T15 19H10L5 22V18Q2 16 2 11Q2 3 9 3Z",
    "M8 10V11M16 10V11M10 14Q12 16 14 14"
  ],
  "Camera": [
    "M5 7H7L9 4H15L17 7H19Q22 7 22 10V17Q22 20 19 20H5Q2 20 2 17V10Q2 7 5 7ZM16 13A4 4 0 1 1 8 13A4 4 0 1 1 16 13"
  ],
  "Scan": [
    "M3 8V5Q3 3 5 3H8M16 3H19Q21 3 21 5V8M21 16V19Q21 21 19 21H16M8 21H5Q3 21 3 19V16M8 8H16M8 16H13",
    "M3 12H21"
  ],
  "Pressure": [
    "M5 15C-3 7 7 1 12 7C17 1 27 7 19 15L12 21L8 17",
    "M2 13H8L10 10L13 16L15 13H22"
  ],
  "Sugar": [
    "M12 2C10 5 4.5 11 4.5 14A7.5 7.5 0 0 0 19.5 14C19.5 11 14 5 12 2Z",
    "M12 11V17M9 14H15"
  ],
  "Game": [
    "M9 6H15Q20 6 21 13L22 17Q22 22 16 17L15 16H9L8 17Q2 22 2 17L3 13Q4 6 9 6Z",
    "M6 11H10M8 9V13M15 12H15.2M17 10H17.2"
  ],
  "Alert": [
    "M10 4Q12 1 14 4L22 18Q23 21 20 21H4Q1 21 2 18Z",
    "M12 9V13M12 17V17.2"
  ],
  "Info": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12",
    "M12 11V16.5M12 7.5V7.7"
  ],
  "Pill": [
    "M5.6 18.4A5.6 5.6 0 0 1 5.6 10.4L10.4 5.6A5.6 5.6 0 0 1 18.4 13.6L13.6 18.4A5.6 5.6 0 0 1 5.6 18.4Z",
    "M8.1 8.1L15.9 15.9"
  ],
  "Phone": [
    "M8 2.5H16Q18.5 2.5 18.5 5V19Q18.5 21.5 16 21.5H8Q5.5 21.5 5.5 19V5Q5.5 2.5 8 2.5Z",
    "M10 5H14M12 18V18.2"
  ],
  "Hourglass": [
    "M5 3H19M5 21H19M7 3V5C7 8 9 10 12 12C15 10 17 8 17 5V3M7 21V19C7 16 9 14 12 12C15 14 17 16 17 19V21",
    "M9 18H15"
  ],
  "Sprout": [
    "M12 21V13M12 15C12 10 9 7 4 7C4 12 7 15 12 15ZM12 12C12 7 15 4 20 4C20 9 17 12 12 12Z",
    "M7 21H17"
  ],
  "Check": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12",
    "M8 12L11 15L16 9"
  ],
  "Lock": [
    "M6 10H18Q20 10 20 12V19Q20 21 18 21H6Q4 21 4 19V12Q4 10 6 10ZM7 10V7A5 5 0 1 1 17 7V10",
    "M12 14V17"
  ],
  "Shield": [
    "M12 3L19 6V11Q19 17 12 21Q5 17 5 11V6Z",
    "M9 12L11 14L15 10"
  ],
  "Retry": [
    "M4 10A8.5 8.5 0 1 1 5 17M3 5V11H9",
    "M9 13L12 16L16 10"
  ],
  "Calendar": [
    "M6 5H18Q21 5 21 8V18Q21 21 18 21H6Q3 21 3 18V8Q3 5 6 5ZM8 3V7M16 3V7M3 10H21",
    "M8 15L11 18L16 13"
  ],
  "Note": [
    "M11 4H6Q3 4 3 7V18Q3 21 6 21H17Q20 21 20 18V13",
    "M9 12L18 3L21 6L12 15L8 16Z"
  ],
  "Apple": [
    "M12 8C1 2 2 20 9 21L12 20L15 21C22 20 23 2 12 8ZM12 8L10 3",
    "M13 6Q13 2 19 2Q18 6 13 6Z"
  ],
  "Banana": [
    "M14 3H18V7Q24 20 8 21L3 19V17Q16 16 15 7Z",
    "M17 11Q16 18 6 19"
  ],
  "Grape": [
    "M10 8A3 3 0 1 1 4 8A3 3 0 1 1 10 8M16 8A3 3 0 1 1 10 8A3 3 0 1 1 16 8M10 11A3 3 0 1 1 6 11M16 11A3 3 0 1 1 12 13M14 16A3 3 0 1 1 9 17",
    "M12 5Q14 1 21 3Q20 7 16 7"
  ],
  "Berry": [
    "M12 7C-4 4 6 21 12 22C18 21 28 4 12 7ZM8 12H8.2M16 12H16.2M12 16H12.2",
    "M6 3L12 7V2M12 7L18 3"
  ],
  "Lemon": [
    "M3 17C2 9 8 3 16 4Q21 1 20 7C23 15 15 21 8 20Q2 23 3 17Z",
    "M7 13Q8 9 12 8"
  ],
  "Pear": [
    "M8 9C8 2 16 2 16 9C16 12 21 13 19 18Q18 22 12 21Q6 22 5 18C3 13 8 12 8 9Z",
    "M12 5L15 2M9 17L10 18"
  ],
  "Cherry": [
    "M10 17A4 4 0 1 1 2 17A4 4 0 1 1 10 17M22 16A4 4 0 1 1 14 16A4 4 0 1 1 22 16M6 13Q12 10 14 3Q19 6 18 12",
    "M14 3Q7 1 6 7Q11 8 14 3Z"
  ],
  "Kiwi": [
    "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M14 12A2 3 0 1 1 10 12A2 3 0 1 1 14 12",
    "M7 12H7.4M17 12H16.6M9 7L9.4 7.5M15 7L14.6 7.5M9 17L9.4 16.5M15 17L14.6 16.5"
  ],
  "Peach": [
    "M12 8C3 3 -1 16 12 22C25 16 21 3 12 8ZM12 8Q16 12 13 17",
    "M12 7Q11 2 4 2Q5 7 12 7Z"
  ],
  "Pineapple": [
    "M5 15Q5 8 12 8T19 15Q19 22 12 22T5 15ZM9 8L6 3L11 5L12 2L14 5L18 3L15 8",
    "M8 13L14 19M11 11L16 16M8 16L13 11M10 19L16 13"
  ],
  "Skip": [
    "M4 6.5Q4 4.5 5.8 5.6L13 10.6Q14.8 12 13 13.4L5.8 18.4Q4 19.5 4 17.5Z",
    "M19 5V19"
  ],
  "Life": [
    "M12 21L4 13C-1 6 7 2 12 8C17 2 25 6 20 13Z"
  ],
  "Spark": [
    "M10 4Q11 12 18 13Q11 14 10 22Q9 14 2 13Q9 12 10 4Z",
    "M19 2V8M16 5H22"
  ]
} as const
export type IconName = keyof typeof paths
// accent : 두 번째 선(체크, 잎 같은 보조 선)만 다른 색으로 칠할 때
export function CareIcon({ name, size = 22, className, accent = 'currentColor' }: Props & { name: IconName }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {paths[name].map((d, i) => (
        <path key={i} stroke={i ? accent : 'currentColor'} d={d} />
      ))}
    </svg>
  )
}
export function HomeIcon(props: Props){return <CareIcon name="Home" size={26} {...props} />}
export function ChallengeIcon(props: Props){return <CareIcon name="Challenge" size={26} {...props} />}
export function PairIcon(props: Props){return <CareIcon name="Pair" size={26} {...props} />}
export function RecordIcon(props: Props){return <CareIcon name="Record" size={26} {...props} />}
export function MyIcon(props: Props){return <CareIcon name="My" size={26} {...props} />}
export function BellIcon(props: Props){return <CareIcon name="Bell" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function WalkIcon(props: Props){return <CareIcon name="Walk" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function DropIcon(props: Props){return <CareIcon name="Drop" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function RunIcon(props: Props){return <CareIcon name="Run" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function StretchIcon(props: Props){return <CareIcon name="Stretch" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function BeerIcon(props: Props){return <CareIcon name="Beer" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SodaIcon(props: Props){return <CareIcon name="Soda" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function ScaleIcon(props: Props){return <CareIcon name="Scale" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function NoSmokeIcon(props: Props){return <CareIcon name="NoSmoke" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function MealIcon(props: Props){return <CareIcon name="Meal" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SleepIcon(props: Props){return <CareIcon name="Sleep" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SmileIcon(props: Props){return <CareIcon name="Smile" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function NeutralIcon(props: Props){return <CareIcon name="Neutral" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function FrownIcon(props: Props){return <CareIcon name="Frown" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function BulbIcon(props: Props){return <CareIcon name="Bulb" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function StreakIcon(props: Props){return <CareIcon name="Streak" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function CheerIcon(props: Props){return <CareIcon name="Cheer" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function TrophyIcon(props: Props){return <CareIcon name="Trophy" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function InviteIcon(props: Props){return <CareIcon name="Invite" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function ChatIcon(props: Props){return <CareIcon name="Chat" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function CameraIcon(props: Props){return <CareIcon name="Camera" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function ScanIcon(props: Props){return <CareIcon name="Scan" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PressureIcon(props: Props){return <CareIcon name="Pressure" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SugarIcon(props: Props){return <CareIcon name="Sugar" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function GameIcon(props: Props){return <CareIcon name="Game" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function AlertIcon(props: Props){return <CareIcon name="Alert" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function InfoIcon(props: Props){return <CareIcon name="Info" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PillIcon(props: Props){return <CareIcon name="Pill" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PhoneIcon(props: Props){return <CareIcon name="Phone" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function HourglassIcon(props: Props){return <CareIcon name="Hourglass" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SproutIcon(props: Props){return <CareIcon name="Sprout" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function CheckIcon(props: Props){return <CareIcon name="Check" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function LockIcon(props: Props){return <CareIcon name="Lock" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function ShieldIcon(props: Props){return <CareIcon name="Shield" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function RetryIcon(props: Props){return <CareIcon name="Retry" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function CalendarIcon(props: Props){return <CareIcon name="Calendar" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function NoteIcon(props: Props){return <CareIcon name="Note" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function AppleIcon(props: Props){return <CareIcon name="Apple" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function BananaIcon(props: Props){return <CareIcon name="Banana" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function GrapeIcon(props: Props){return <CareIcon name="Grape" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function BerryIcon(props: Props){return <CareIcon name="Berry" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function LemonIcon(props: Props){return <CareIcon name="Lemon" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PearIcon(props: Props){return <CareIcon name="Pear" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function CherryIcon(props: Props){return <CareIcon name="Cherry" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function KiwiIcon(props: Props){return <CareIcon name="Kiwi" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PeachIcon(props: Props){return <CareIcon name="Peach" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function PineappleIcon(props: Props){return <CareIcon name="Pineapple" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SkipIcon(props: Props){return <CareIcon name="Skip" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function LifeIcon(props: Props){return <CareIcon name="Life" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
export function SparkIcon(props: Props){return <CareIcon name="Spark" {...props} className={['ui-icon',props.className].filter(Boolean).join(' ')} />}
