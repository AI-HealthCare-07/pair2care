import { describe, expect, it } from 'vitest'
import { PRIVACY_POLICY } from './privacyPolicy'
import { DELETION_CONTACT, TERMS_TEXT } from './termsText'

const allText = PRIVACY_POLICY.sections.flatMap(({ paragraphs }) => paragraphs)
const healthSection = (number: number) =>
  TERMS_TEXT.SENSITIVE_HEALTH.sections.find(({ title }) => title.startsWith(`${number}. `))!.paragraphs

describe('개인정보 처리방침', () => {
  it('국외 이전과 국내 위탁 업체가 동의 글과 한 줄도 다르지 않음', () => {
    expect(allText).toEqual(expect.arrayContaining([...healthSection(6), ...healthSection(7)]))
  })

  it('동의 글 네 개의 보유 기간이 모두 들어 있음', () => {
    const retention = (['PRIVACY', 'SENSITIVE_HEALTH', 'MODEL_IMPROVEMENT', 'USAGE_ANALYTICS'] as const).map(
      (agreement) => TERMS_TEXT[agreement].sections.filter(({ title }) => title.includes('(보유 기간)')),
    )
    for (const sections of retention) expect(sections).toHaveLength(1)
    expect(allText).toEqual(expect.arrayContaining(retention.flatMap((sections) => sections.flatMap(({ paragraphs }) => paragraphs))))
  })

  it('챗봇 30일, 백업 30일 보관이 보임', () => {
    expect(allText.some((text) => text.includes('챗봇 질문과 답은 30일'))).toBe(true)
    expect(allText.some((text) => text.includes('백업에는 최대 30일'))).toBe(true)
  })

  it('담당은 팀 이름, 연락처는 팀 메일', () => {
    const contact = PRIVACY_POLICY.sections.find(({ title }) => title.includes('보호 담당'))!.paragraphs.join('\n')
    expect(contact).toContain('Pair 2 Care 팀')
    expect(contact).toContain(DELETION_CONTACT)
  })

  it('동의 글에서만 맞는 줄은 빠지고, 한 절 안에 같은 줄이 두 번 나오지 않음', () => {
    expect(allText.some((text) => text.includes('이 동의가 아니라'))).toBe(false)
    for (const { paragraphs } of PRIVACY_POLICY.sections) expect(new Set(paragraphs).size).toBe(paragraphs.length)
  })
})
