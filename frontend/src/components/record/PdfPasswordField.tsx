// frontend/src/components/record/PdfPasswordField.tsx
// 비밀번호가 걸린 결과지 PDF를 올렸을 때 나오는 칸 (S-07, api.md 4-6-1 pdf_password)
//  - 검진 저장 form 안에 있어서 엔터가 검진 저장으로 가지 않게 막고 PDF를 엶
import { useEffect, useRef, useState } from 'react'
import Button from '../common/Button'
import Input from '../common/Input'

const FIELD_ID = 'checkup-pdf-password'
const MAX_LENGTH = 128

interface Props {
  isWrong: boolean
  reading: boolean
  onSubmit: (password: string) => void
}

export default function PdfPasswordField({ isWrong, reading, onSubmit }: Props) {
  const [password, setPassword] = useState('')
  const [isEmpty, setIsEmpty] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => box.current?.querySelector('input')?.focus(), [])

  function submit() {
    if (reading) return
    setIsEmpty(password === '')
    if (password !== '') onSubmit(password)
  }

  return (
    <div className="pdf-password" ref={box}>
      <Input
        id={FIELD_ID}
        label="PDF에 비밀번호가 걸려 있어요"
        type="password"
        autoComplete="off"
        maxLength={MAX_LENGTH}
        placeholder="PDF 비밀번호"
        value={password}
        onChange={(event) => {
          setPassword(event.target.value)
          setIsEmpty(false)
        }}
        onKeyDown={(event) => {
          if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
          event.preventDefault()
          submit()
        }}
        error={isEmpty ? '비밀번호를 넣어 주세요.' : isWrong && !reading ? '비밀번호가 맞지 않아요. 다시 확인해 주세요.' : undefined}
        hint="PDF를 여는 데만 쓰고 저장하지 않아요"
      />
      <Button type="button" variant="secondary" fullWidth loading={reading} onClick={submit}>
        PDF 열기
      </Button>
    </div>
  )
}
