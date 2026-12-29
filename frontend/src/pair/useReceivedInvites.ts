// frontend/src/pair/useReceivedInvites.ts
// 받은 짝꿍 초대 (홈 카드, S-09 카드)
//  - 메일 링크로 가입하면 이 탭에 저장된 초대(auth/pendingInvite.ts)를 가입 직후 내 계정에 연결(8-4c, SignupPage)
//    → 탭을 닫거나 다시 로그인해도 수락하거나 만료될 때까지 목록(8-5b)에 남음 (12/22, 가입 뒤 다시 들어오면 초대가 사라짐)
//  - 이미 있던 계정으로 로그인한 경우엔 자동으로 연결하지 않음 : 다른 계정으로 로그인하면 그 계정에 묶임 (#568 현지 리뷰)
//  - 공유 링크(/invite/코드)는 누구나 받을 수 있는 초대라 연결하지 않고 전처럼 탭에만 둠
import { useEffect, useState } from 'react'
import { ApiError, getAuthGeneration } from '../api/client'
import { claimInvite, isPairEnabled, listReceivedInvites, type LinkedInvite } from '../api/pairs'
import { clearPendingInvite, inviteTokenFromHash, readPendingInvite, savePendingInvite } from '../auth/pendingInvite'

export interface InviteLink {
  to: string
  nickname: string | null // 탭에만 있는 초대는 열어 보기 전엔 누가 보냈는지 모름
}

export function inviteLinks(linked: LinkedInvite[], pendingPath: string | null): InviteLink[] {
  const links: InviteLink[] = linked.map((invite) => ({ to: `/invite/received/${invite.pair_id}`, nickname: invite.requester_nickname }))
  return pendingPath ? [{ to: pendingPath, nickname: null }, ...links] : links
}

/** 가입 직후 탭에 저장된 메일 초대를 새 계정에 연결. 됐거나 다시 해도 안 되는 초대(404)면 탭에서 지움. 잠깐 실패하면 탭에 남아 카드로 열 수 있음 */
export async function linkPendingInvite(): Promise<void> {
  const path = readPendingInvite()
  const token = path?.startsWith('/invite#') ? inviteTokenFromHash(path.slice('/invite'.length)) : null
  if (!token) return
  try {
    await claimInvite(token)
  } catch (problem) {
    if (!(problem instanceof ApiError && problem.status === 404)) return
  }
  if (readPendingInvite() === path) clearPendingInvite()
}

/** 초대 화면의 "다음에 할게요" : 메일 초대를 내 계정에 연결. 잠깐 실패하면 탭에라도 남겨서 홈 카드로 다시 열 수 있게 */
export async function claimOpenedInvite(token: string): Promise<void> {
  const generation = getAuthGeneration()
  const saved = readPendingInvite()
  try {
    await claimInvite(token)
  } catch (problem) {
    if (problem instanceof ApiError && problem.status === 404) return // 못 쓰는 초대는 남기지 않음
    // 기다리는 동안 로그아웃했거나 다른 초대가 저장됐으면 그대로 둠 : 다음 계정에 앞 사람 초대가 보이지 않게 (#568 CodeRabbit)
    if (generation !== getAuthGeneration() || readPendingInvite() !== saved) return
    savePendingInvite(`/invite#t=${token}`)
  }
}

export function useReceivedInvites(): InviteLink[] {
  const [links, setLinks] = useState(() => (isPairEnabled ? inviteLinks([], readPendingInvite()) : []))
  useEffect(() => {
    if (!isPairEnabled) return
    let ignore = false
    listReceivedInvites().then(
      (linked) => {
        if (!ignore) setLinks(inviteLinks(linked, readPendingInvite()))
      },
      () => undefined, // 보조 카드라 못 불러와도 오류를 띄우지 않음
    )
    return () => {
      ignore = true
    }
  }, [])
  return links
}
