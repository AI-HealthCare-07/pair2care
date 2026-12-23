// frontend/src/components/challenge/ChallengeIndexLink.tsx
// S-15 상세의 "관리 지수와 이어지는 점" 한 줄 (12/8 멘토링 : 챌린지와 관리 지수의 연결이 안 보임)
// 물 마시기면 아래에 내 잔 수와 심장, 콩팥 안내도 (12/23)
// 직접 만든 챌린지(기본 습관이 아님)나 습관 종류를 못 불러왔으면 안 그림
import { useEffect, useState } from 'react'
import { listChallengeTemplates, type ChallengeCategory } from '../../api/challenges'
import { INDEX_LINK_TEXT } from '../../challenges/indexLink'
import { INDEX_NAME } from '../../prediction/labels'
import WaterGoalNote from './WaterGoalNote'
import './challenge.css'

export default function ChallengeIndexLink({ templateId, title }: { templateId: number | null; title: string }) {
  const [found, setFound] = useState<{ templateId: number; category: ChallengeCategory } | null>(null)

  useEffect(() => {
    if (templateId === null) return
    const controller = new AbortController()
    listChallengeTemplates(controller.signal).then(
      (templates) => {
        const template = templates.find((item) => item.id === templateId)
        if (template && !controller.signal.aborted) setFound({ templateId, category: template.category })
      },
      () => undefined,
    )
    return () => controller.abort()
  }, [templateId])

  // 다른 챌린지로 넘어갔을 때 앞 챌린지 문구가 남지 않게 id를 같이 봄
  if (!found || found.templateId !== templateId) return null
  return (
    <>
      <p className="challenge-index-link">
        <strong>{INDEX_NAME}와 이어지는 점</strong>
        {INDEX_LINK_TEXT[found.category]}
      </p>
      {found.category === 'WATER' && <WaterGoalNote title={title} />}
    </>
  )
}
