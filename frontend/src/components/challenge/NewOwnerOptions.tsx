// frontend/src/components/challenge/NewOwnerOptions.tsx
// 그룹 호스트가 나갈 때 새 호스트 고르기 (8-8 leave). useConfirm 창 안에 넣어서, 고른 값은 onChange로만 밖에 알림
import { useState } from 'react'
import { LEAVE_WARNING } from '../../challenges/manage'
import OptionList from '../survey/OptionList'

export default function NewOwnerOptions({ members, onChange }: { members: { userId: number; nickname: string }[]; onChange: (userId: number) => void }) {
  const [picked, setPicked] = useState(members[0].userId)
  return (
    <>
      <p className="challenge-owner__note">{LEAVE_WARNING}</p>
      <OptionList
        labelledBy="ui-confirm-message"
        className="challenge-owner"
        options={members.map((member) => ({ label: member.nickname, value: member.userId }))}
        value={picked}
        onChange={(value) => {
          setPicked(Number(value))
          onChange(Number(value))
        }}
      />
    </>
  )
}
