// 챌린지와 관리 지수의 연결 : 이번 주 설문 안내(S-13, S-15), 이어지는 점(S-15), 그동안 한 챌린지(S-09)
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import type { Challenge } from '../api/challenges'
import type { LatestPrediction } from '../api/predictions'
import { GoalSurveyNoteView } from '../components/challenge/GoalSurveyNote'
import CompareCard from '../components/prediction/CompareCard'
import type { DiseaseCard, PredictionView } from '../prediction/view'
import { challengesForResult, doneChallenges, INDEX_LINK_TEXT } from './indexLink'

describe('이번 주 목표를 채웠을 때 안내', () => {
  const note = (isSurveyDone: boolean | null) =>
    renderToStaticMarkup(
      <MemoryRouter>
        <GoalSurveyNoteView title="이번 주 목표를 채웠어요" isSurveyDone={isSurveyDone} />
      </MemoryRouter>,
    )

  it('이번 주 설문 전이면 설문으로 가는 버튼', () => {
    expect(note(false)).toContain('이번 주 목표를 채웠어요')
    expect(note(false)).toContain('href="/survey/weekly"')
  })

  it('이미 했으면 버튼 없이 안내만', () => {
    expect(note(true)).toContain('이미 마쳤어요')
    expect(note(true)).not.toContain('<a ')
  })

  it('설문에서 다시 묻는 것만 말함 (물, 걷기를 채운 사람이 헷갈리지 않게, #616 리뷰)', () => {
    expect(note(false)).toContain('몸무게, 음주, 흡연이 달라졌다면')
    expect(note(true)).toContain('몸무게, 음주, 흡연이 달라지면')
  })

  it('했는지 못 불러왔으면 목표를 채웠다는 말만', () => {
    expect(note(null)).toContain('이번 주 목표를 채웠어요')
    expect(note(null)).not.toContain('설문')
  })
})

it('이어지는 점은 챌린지로 지수가 좋아진다고 말하지 않음 (REQ-NFR-003)', () => {
  for (const text of Object.values(INDEX_LINK_TEXT)) expect(text).not.toMatch(/덕분|좋아져|낮아져|위험도|진단/)
})

const challenge = (id: number, checked: number, total: number): Challenge => ({
  id,
  title: `챌린지${id}`,
  status: 'ACTIVE',
  my_status: 'JOINED',
  this_week: { checked, target: 3 },
  checked_today: false,
  decision_required: false,
  total_checked: total,
})

describe('그동안 한 챌린지 (S-09)', () => {
  it('한 번도 안 한 것은 빼고, 이번 주에 많이 한 순서로 3개까지', () => {
    const items = [challenge(1, 0, 0), challenge(2, 1, 5), challenge(3, 3, 3), challenge(4, 1, 9), challenge(5, 0, 2)]
    expect(doneChallenges(items).map((item) => item.id)).toEqual([3, 4, 2])
  })

  it('비교할 변화가 없어도 한 챌린지가 있으면 보이고, 둘 다 없으면 카드를 뺌', () => {
    const html = renderToStaticMarkup(<CompareCard groups={[]} isFirst={false} challenges={[challenge(1, 2, 9)]} />)
    expect(html).toContain('그동안 한 챌린지')
    expect(html).toContain('이번 주 2/3회, 지금까지 9번')
    expect(html).toContain('설문 답으로 계산해요')
    expect(html).not.toContain('지난번과 비교')
    expect(renderToStaticMarkup(<CompareCard groups={[]} isFirst={false} challenges={[]} />)).toBe('')
  })

  it('변화가 있으면 지난번과 비교 아래에 같이 보임', () => {
    const html = renderToStaticMarkup(<CompareCard groups={[{ disease: 'HYPERTENSION', change: 'DOWN', changes: [] }]} isFirst={false} challenges={[challenge(1, 2, 9)]} />)
    expect(html.indexOf('지난번과 비교')).toBeGreaterThan(-1)
    expect(html.indexOf('지난번보다')).toBeGreaterThan(-1)
    expect(html.indexOf('그동안 한 챌린지')).toBeGreaterThan(html.indexOf('지난번보다'))
  })

  it('관리 지수 결과가 하나라도 있을 때만 넘김. 두 질환 다 관리 중이면 뺌 (#616 리뷰)', () => {
    const items = [challenge(1, 2, 9)]
    const managed: DiseaseCard = { kind: 'MANAGED', disease: 'DIABETES', lines: [] }
    const result: DiseaseCard = {
      kind: 'RESULT',
      disease: 'HYPERTENSION',
      model: {} as LatestPrediction,
      checkup: null,
      lines: [],
      showAdvice: false,
      prompt: null,
    }
    const view = (cards: DiseaseCard[]): PredictionView => ({ kind: 'RESULT', cards, metabolic: null, checkedOn: null })
    expect(challengesForResult(view([{ ...managed, disease: 'HYPERTENSION' }, managed]), items)).toEqual([])
    expect(challengesForResult(view([result, managed]), items)).toEqual(items)
  })

  it('처음 계산한 결과면 안내만', () => {
    const html = renderToStaticMarkup(<CompareCard groups={[]} isFirst challenges={[challenge(1, 2, 9)]} />)
    expect(html).toContain('처음 계산한 결과')
    expect(html).not.toContain('그동안 한 챌린지')
  })
})
