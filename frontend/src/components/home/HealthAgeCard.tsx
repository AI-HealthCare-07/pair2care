// frontend/src/components/home/HealthAgeCard.tsx
// 홈 건강 나이 한 줄 (S-12, 11/25 결정: 높은 쪽 하나·진단받은 질환 숨김). Figma M05에는 자리가 없어서 오늘의 한 가지 아래에 둠
// 5-2를 못 읽거나(설문 전 404 포함) 보여 줄 건강 나이가 없으면 카드 자체를 숨김 → 홈의 다른 카드는 그대로
// 단, 혈압 SEVERE면 건강 나이가 없어도(두 질환 다 관리 중 등) 빨강 한 줄은 꼭 보여 줌 (12/1). 제목은 검진 날짜, 문구는 S-09와 같음
// 불러오는 동안은 같은 크기로 자리를 잡아 둬서 아래 카드가 밀리지 않게 함 (#119 리뷰)

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { predictionsApi } from '../../api/predictionsApi'
import { homeSevereBloodPressure, pickHomeHealthAge, type HomeHealthAge, type HomeSevereBloodPressure } from '../../home/homeView'
import { DISEASE_LABEL, INDEX_NAME, KNHANES_SOURCE_NOTICE } from '../../prediction/labels'

export default function HealthAgeCard() {
  const [picked, setPicked] = useState<HomeHealthAge | null | 'loading'>('loading')
  const [severe, setSevere] = useState<HomeSevereBloodPressure | null>(null)

  useEffect(() => {
    let ignore = false
    predictionsApi
      .getLatestPredictions()
      .then((latest) => {
        if (ignore) return
        setPicked(pickHomeHealthAge(latest))
        setSevere(homeSevereBloodPressure(latest))
      })
      .catch(() => {
        if (!ignore) setPicked(null)
      })
    return () => {
      ignore = true
    }
  }, [])

  if (picked === 'loading')
    return (
      <section className="home-card home-card--age" aria-busy="true" aria-label="건강 나이">
        <p className="home-card__eyebrow">건강 나이</p>
        <p className="home-age__level home-placeholder" aria-hidden="true">
          &nbsp;
        </p>
        <p className="home-muted" role="status">
          불러오고 있어요.
        </p>
        <span className="home-link home-placeholder" aria-hidden="true">
          &nbsp;
        </span>
      </section>
    )
  if (!picked && !severe) return null
  return (
    <section className="home-card home-card--age" aria-labelledby="home-age-title">
      <h2 id="home-age-title" className="home-card__eyebrow">
        {picked ? `${DISEASE_LABEL[picked.disease]} 건강 나이` : severe?.heading}
      </h2>
      {picked && (
        <>
          <p className="home-age__level">{picked.line.level}</p>
          <p className="home-muted">{picked.line.compareText}</p>
          <p className="home-age__source">{KNHANES_SOURCE_NOTICE}</p>
        </>
      )}
      {/* 건강 나이엔 검진 수치가 안 들어가서, 빨간 줄은 건강 나이 아래에 검진 날짜 소제목과 따로 둠 (#225 리뷰) */}
      {severe && (
        <>
          {picked && <h3 className="home-card__eyebrow">{severe.heading}</h3>}
          <p className="home-age__alert">{severe.text.replace('. ', '.\n')}</p>
        </>
      )}
      <Link className="home-link" to="/prediction">
        {INDEX_NAME} 자세히 보기
      </Link>
    </section>
  )
}
