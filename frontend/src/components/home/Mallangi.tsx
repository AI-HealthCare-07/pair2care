// frontend/src/components/home/Mallangi.tsx
// 오늘의 나를 표현하는 말랑이. 같은 말랑이가 컨디션에 따라 색과 자세만 달라짐 (좋고 나쁨을 평가하지 않음)
// 버튼에 넣는 22px 그림. 눌렀을 때 나오는 큰 그림은 TodakDuo

import type { ConditionValue } from '../../api/healthLogs'

export default function Mallangi({ value }: { value: ConditionValue }) {
  const id = `mallangi-${value}`
  return (
    <svg className="mallangi" width={22} height={22} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      {value === 2 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#2BD3A7"/>
        <stop offset="1" stopColor="#00856F"/>
        </linearGradient>
        </defs>
        <ellipse cx="24" cy="44" rx="12" ry="2" fill="#E3E5F6"/>
        <g>
        <path d="M14 27L8 34M31 26L39 30M11 22Q5 21 3 14M36 19Q42 16 42 10" fill="none" stroke="#009D80" strokeLinecap="round" strokeWidth="5"/>
        <path d="M7 22C6 10 14 4 24 4C34 4 41 13 40 22C39 31 31 34 22 34C13 34 8 30 7 22" fill={`url(#${id})`}/>
        <path d="M13 17Q16 11 19 16M27 15Q29 9 33 14" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.7"/>
        <path d="M18 21L29 19C29 30 20 31 18 21" fill="#20204B"/>
        <path d="M21 26Q24 23 27 25Q24 29 21 26" fill="#FF8796"/>
        </g>
        <path d="M6 1L7.6 5L11 6L7.6 7.3L6 11L4.6 7.3L1 6L4.6 5Z" fill="#FFB224"/>
      </>}
      {value === 1 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#FFC04C"/>
        <stop offset="1" stopColor="#E17C06"/>
        </linearGradient>
        </defs>
        <ellipse cx="24" cy="44" rx="12" ry="2" fill="#E3E5F6"/>
        <ellipse cx="15" cy="41" rx="5" ry="2.7" fill="#DE790C"/>
        <ellipse cx="33" cy="41" rx="5" ry="2.7" fill="#DE790C"/>
        <path d="M10 24L5 32" stroke="#ED930D" strokeLinecap="round" strokeWidth="5"/>
        <path d="M38 24L43 32" fill="none" stroke="#ED930D" strokeLinecap="round" strokeWidth="5"/>
        <path d="M6 29C6 16 13 7 24 7S42 16 42 29Q42 41 24 41T6 29" fill={`url(#${id})`}/>
        <path d="M16 22V24M32 22V24" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="3.3"/>
        <path d="M20 28Q24 32 28 28" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.5"/>
      </>}
      {value === 0 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#AB93FF"/>
        <stop offset="1" stopColor="#6942C9"/>
        </linearGradient>
        </defs>
        <ellipse cx="24" cy="42" rx="22" ry="2" fill="#E3E5F6"/>
        <ellipse cx="7" cy="39" rx="6.7" ry="3" fill="#7951CF"/>
        <ellipse cx="41" cy="39" rx="6.7" ry="3" fill="#7951CF"/>
        <path d="M5 36C5 32 8 32 10 27C14 16 33 16 38 27C40 32 43 32 43 36Q43 41 24 41T5 36" fill={`url(#${id})`}/>
        <path d="M13 32Q16 33.5 19 33M29 33Q32 33.5 35 32" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.8"/>
        <ellipse cx="24" cy="36" rx="2.2" ry="1.5" fill="#20204B"/>
        <path d="M38 21Q44 20 42 16Q40 12 45 11" fill="none" stroke="#9788DB" strokeLinecap="round" strokeWidth="2.5"/>
      </>}
    </svg>
  )
}
