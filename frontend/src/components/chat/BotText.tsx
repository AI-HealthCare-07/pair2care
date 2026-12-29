// frontend/src/components/chat/BotText.tsx
import { splitDrugName } from './drugName'

/** 챗봇 답 글. 약 정보 답이면 약 이름만 굵게 */
export default function BotText({ text }: { text: string }) {
  const parts = splitDrugName(text)
  if (parts === null) return <>{text}</>
  const [before, name, after] = parts
  return (
    <>
      {before}
      <strong>{name}</strong>
      {after}
    </>
  )
}
