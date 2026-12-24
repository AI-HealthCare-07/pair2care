// 챌린지 상세 아래 "나가기, 끝내기, 삭제" 버튼을 보일지 (api.md 8-8 leave, end, DELETE 12/14 초안)
//  - 나가기는 함께 참여 중인(JOINED) 사람이 있을 때, 끝내기는 호스트이고 없을 때 (수락을 기다리는 초대만 있으면 끝내기)
//  - 삭제는 호스트이고 초대 중인 사람도 없고 체크가 0개일 때만 (기록이 있으면 끝내기로 남김)
//  - 이미 끝난 챌린지는 끝내기 없음, 기록이 없으면 삭제만

export interface ManageInput {
  isOwner: boolean
  memberCount: number // 나 말고 JOINED
  hasOthers: boolean // 나 말고 JOINED, INVITED
  isOver: boolean
  checkCount: number
}

// shortcut: 백엔드 DELETE /challenges/{id}가 아직 없어서 삭제 버튼은 숨김 (12/15, 끝내기만 먼저 배포). 지희 님 삭제 API가 머지되면 true로
export const DELETE_API_READY = false

export function manageActions(
  { isOwner, memberCount, hasOthers, isOver, checkCount }: ManageInput,
  isDeleteReady = DELETE_API_READY,
): { canLeave: boolean; canEnd: boolean; canDelete: boolean } {
  return {
    canLeave: !isOver && memberCount > 0,
    canEnd: !isOver && isOwner && memberCount === 0,
    canDelete: isOwner && !hasOthers && isDeleteReady && checkCount === 0,
  }
}

export const END_CONFIRM = '이 챌린지를 끝낼까요? 그동안 한 기록은 지난 챌린지에 남아요.'
export const LEAVE_WARNING = '나가면 내 목록에서 사라지고 다시 들어올 수 없어요.'

/** 나가기 확인 문구. 그룹 호스트인데 넘길 사람이 한 명이면 그 이름을 알려 줌 (여럿이면 고르는 창을 씀) */
export function leaveConfirm(mode: string, newOwnerNickname?: string): string {
  const after =
    mode === 'PAIR' ? ' 짝꿍은 혼자 계속할지 끝낼지 고르게 돼요.' : newOwnerNickname ? ` ${newOwnerNickname}님이 새 호스트가 돼요.` : ''
  return `이 챌린지에서 나갈까요? ${LEAVE_WARNING}${after}`
}
export const DELETE_CONFIRM = '이 챌린지를 지울까요? 지우면 되돌릴 수 없어요.'
