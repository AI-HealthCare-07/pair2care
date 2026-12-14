// 챌린지 상세 아래 "끝내기, 삭제" 버튼을 보일지 (api.md 8-8 end, DELETE 12/14 초안)
//  - 둘 다 호스트이고 나 말고 같이 하는 사람(JOINED, INVITED)이 없을 때만
//  - 삭제는 체크가 0개일 때만 (기록이 있으면 끝내기로 남김)
//  - 이미 끝난 챌린지는 끝내기 없음, 기록이 없으면 삭제만

export interface ManageInput {
  isOwner: boolean
  hasOthers: boolean
  isOver: boolean
  checkCount: number
}

export function manageActions({ isOwner, hasOthers, isOver, checkCount }: ManageInput): { canEnd: boolean; canDelete: boolean } {
  if (!isOwner || hasOthers) return { canEnd: false, canDelete: false }
  return { canEnd: !isOver, canDelete: checkCount === 0 }
}

export const END_CONFIRM = '이 챌린지를 끝낼까요? 그동안 한 기록은 지난 챌린지에 남아요.'
export const DELETE_CONFIRM = '이 챌린지를 지울까요? 지우면 되돌릴 수 없어요.'
