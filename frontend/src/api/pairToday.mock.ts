// 가짜 모드의 홈 짝꿍 카드와 응원 (api.md 8-5c, 8-12). 새로고침하면 처음으로 돌아감
// 홈 주소에 ?mock=이름을 붙이면 상황을 골라 볼 수 있음 (/home?mock=NO_PAIR). 기본은 짝꿍만 오늘 함
import type { Cheers, CheerResult, PairToday } from './pairToday'
import { readChallenge } from './challenges.mock'

const partner = { user_id: 7, nickname: '현영' }
const challenge = { id: 4, title: '저녁 먹고 같이 걷기' }
const none: PairToday = { state: 'NO_PAIR', partner: null, challenge: null, i_checked_today: null, partner_checked_today: null, cheer_options: [], sent_cheer: null, received_cheer: null, is_received_yesterday: false }
const waiting = { ...none, partner, challenge: { ...challenge, filled: null, total: null } }
const NOT_YET = ['오늘 같이 해 봐요', '천천히 해도 괜찮아요', '생각나서 응원 보내요']
const PARTNER_DONE = ['오늘도 해냈네요!', '꾸준함이 멋져요', '저도 곧 할게요']
const BOTH_DONE = ['우리 둘 다 해냈어요!', '내일도 같이 해요', '함께라서 든든해요']

let sent: string | null = null

function together(partnerDone: boolean): PairToday {
  const mine = readChallenge(challenge.id).checkedToday
  return {
    ...none,
    state: 'TOGETHER',
    partner,
    challenge: { ...challenge, filled: 2 + Number(mine), total: 5 },
    i_checked_today: mine,
    partner_checked_today: partnerDone,
    cheer_options: !partnerDone ? NOT_YET : mine ? BOTH_DONE : PARTNER_DONE,
    sent_cheer: sent,
    received_cheer: '같이 하니까 든든해요',
    is_received_yesterday: new URLSearchParams(window.location.search).get('mock') === 'YESTERDAY',
  }
}

export function readPairToday(): PairToday {
  switch (new URLSearchParams(window.location.search).get('mock')) {
    case 'NO_PAIR':
      return none
    case 'NO_CHALLENGE':
      return { ...none, state: 'NO_CHALLENGE', partner }
    case 'WAITING':
      return { ...waiting, state: 'WAITING' }
    case 'INVITED':
      return { ...waiting, state: 'INVITED', challenge: { id: 8, title: '저녁 스트레칭 같이 해요', filled: null, total: null } }
    case 'NOT_YET':
      return { ...together(false), received_cheer: null }
    default:
      return together(true)
  }
}

export function readCheers(challengeId: number): Cheers {
  return challengeId === challenge.id ? together(true) : none
}

export function sendCheer(_challengeId: number, message: string): CheerResult {
  // 가짜 모드에서 109 안내를 볼 수 있게 한 단어만 (진짜 검사는 서버 crisis_notice.py)
  if (message.includes('자해'))
    return {
      kind: 'crisis',
      message: '이 글은 짝꿍에게 보내지 않았어요.',
      notice: { title: '혹시 마음이 힘드신가요?', message: '혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.', phone: '109' },
    }
  if (sent !== null) return { kind: 'failed', message: '오늘은 이미 응원을 보냈어요.', closed: true }
  sent = message.trim().replace(/\s+/g, ' ')
  return { kind: 'sent', message: sent }
}
