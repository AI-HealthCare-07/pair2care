// frontend/src/components/chat/drugName.ts
// 식약처 약 정보 답(ai_worker/chatbot/drug_info.py drug_answer) 첫 줄의 제품 이름만 굵게 보여 주려고 세 토막으로 나눔. 다른 답이면 null
const FIRST_LINE = /^(식약처가 안내하는 )(.+?)( 정보예요\.)/

export function splitDrugName(answer: string): [before: string, name: string, after: string] | null {
  const match = FIRST_LINE.exec(answer)
  if (match === null) return null
  const [, before, name] = match
  return [before, name, answer.slice(before.length + name.length)]
}
