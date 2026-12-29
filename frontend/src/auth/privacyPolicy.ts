// 개인정보 처리방침 (/terms/privacy-policy, 12/29). 동의를 받는 글이 아니라 공개하는 글이라 약관 버전(TERMS_VERSION)과 따로 감
// 목적, 항목, 보유 기간, 맡기는 업체, 국외 이전은 동의 글(termsText.ts)을 그대로 불러와 보여 줌 → 동의 글을 고치면 여기도 같이 바뀜
// 동의 글이나 이 파일의 글이 바뀌면 맨 아래 시행일과 바뀐 내용도 고침
// 법 근거
//  - 개인정보 보호법 30조, 시행령 31조: 처리방침에 넣을 내용과 홈페이지 공개
//  - 표준 개인정보 보호지침 19조(기재사항), 20조("개인정보 처리방침"이라는 이름으로 공개)
// 서비스 사실의 출처: termsText.ts / operations.md 1-2, 2절, 2-3 / app/apis/v1/auth_routers.py(쿠키) / app/core/utils/security.py(비밀번호)

import type { Agreement } from '../api/auth'
import { DELETION_CONTACT, TERMS_TEXT, type TermDocument } from './termsText'

/** 동의 글의 한 절을 번호로 가져옴 ("6." → "6. 국외 이전"). 없는 번호면 빈 절이 조용히 나가지 않게 오류 (privacyPolicy.test.ts가 먼저 잡음) */
function fromAgreement(agreement: Agreement, number: number): readonly string[] {
  const section = TERMS_TEXT[agreement].sections.find(({ title }) => title.startsWith(`${number}. `))
  if (!section) throw new Error(`동의 글에 없는 절: ${agreement} ${number}`)
  return section.paragraphs
}

const MEMBER_RETENTION = fromAgreement('PRIVACY', 3)

export const PRIVACY_POLICY: TermDocument = {
  title: '개인정보 처리방침',
  sections: [
    {
      title: '이 글은',
      paragraphs: [
        'Pair n Care를 운영하는 Pair 2 Care 팀이 개인정보 보호법 30조에 따라 개인정보를 어떻게 다루는지 알려 드리는 글이에요.',
        '만 14세 이상만 가입할 수 있어요.',
      ],
    },
    {
      title: '1. 왜 쓰나요 (처리 목적)',
      paragraphs: [...fromAgreement('PRIVACY', 1), ...fromAgreement('SENSITIVE_HEALTH', 1)],
    },
    {
      title: '2. 무엇을 모으나요 (회원 정보)',
      // 마지막 줄("건강 정보는 이 동의가 아니라 …")은 동의 글에서만 맞는 말이라 뺌
      paragraphs: fromAgreement('PRIVACY', 2).filter((paragraph) => !paragraph.includes('이 동의가 아니라')),
    },
    {
      title: '3. 무엇을 모으나요 (건강 정보)',
      emphasis: true,
      paragraphs: [
        '건강 정보는 개인정보 보호법 23조의 민감정보라서 다른 개인정보와 따로 동의를 받아요.',
        ...fromAgreement('SENSITIVE_HEALTH', 2),
        ...fromAgreement('SENSITIVE_HEALTH', 3),
      ],
    },
    {
      title: '4. 언제까지 가지고 있나요 (회원 정보)',
      emphasis: true,
      paragraphs: MEMBER_RETENTION,
    },
    {
      title: '5. 언제까지 가지고 있나요 (건강 정보)',
      emphasis: true,
      // 백업과 서비스 종료 안내는 4번과 같은 글이라 되풀이하지 않고 4번을 가리킴
      paragraphs: [
        ...fromAgreement('SENSITIVE_HEALTH', 4).filter((paragraph) => !MEMBER_RETENTION.includes(paragraph)),
        '데이터베이스 백업과 서비스를 종료할 때 지우는 방법은 4번과 같아요.',
      ],
    },
    {
      title: '6. 선택 동의 : 예측 모델과 식단 사진 분류 개선',
      paragraphs: [1, 2, 3, 4].flatMap((number) => fromAgreement('MODEL_IMPROVEMENT', number)),
    },
    {
      title: '7. 선택 동의 : 서비스 개선을 위한 이용 기록',
      paragraphs: [1, 2, 3, 4].flatMap((number) => fromAgreement('USAGE_ANALYTICS', number)),
    },
    {
      title: '8. 어떻게 지우나요 (파기 절차와 방법)',
      paragraphs: [
        ...fromAgreement('PRIVACY', 5),
        '건강 정보와 식단 사진은 데이터베이스와 사진 저장소에서 지워요. 회원 정보는 지우거나 알아볼 수 없는 값으로 바꿔요.',
        '계정을 삭제해도 회원 번호, 가입 시각, 마지막 로그인 시각, 삭제를 요청하고 처리한 시각은 남아요.',
        '관리자 기능을 쓰거나 쓰려고 한 기록(회원 번호, 접속 IP 주소, 시각, 한 일)은 개인정보의 안전성 확보조치 기준에 따라 2년 이상 보관해요. 계정을 삭제해도 이 기록의 회원 번호와 접속 IP 주소는 남아요.',
      ],
    },
    {
      title: '9. 다른 사람이나 회사에 주나요 (제3자 제공)',
      paragraphs: [
        '다른 회사가 자기 목적으로 쓰도록 개인정보를 제공하지 않아요. 서비스 운영에 필요해서 일을 맡기거나 정보를 보내는 곳은 10번과 11번에 있어요.',
        '짝꿍을 맺으면 짝꿍에게 닉네임과 정원의 나무 단계, 나무 옆에 둔 펫과 지은 이름이 보여요. 같은 챌린지에 참여한 사람에게는 닉네임, 챌린지 이름, 날짜별 완료 여부, 주간 목표 횟수, 내가 보낸 응원도 보여요. 비밀 열매에 숨긴 선물이나 벌칙은 열매가 열린 뒤에 보여요.',
        ...fromAgreement('SENSITIVE_HEALTH', 5),
      ],
    },
    {
      title: '10. 국내 업체에 맡기는 일 (처리 위탁)',
      paragraphs: fromAgreement('SENSITIVE_HEALTH', 7),
    },
    {
      title: '11. 나라 밖으로 옮기는 정보 (국외 이전)',
      emphasis: true,
      paragraphs: [
        '개인정보 보호법 28조의8에 따라 알려 드려요. 가입할 때 "건강정보(민감정보) 처리 동의"에서 아래 내용을 알리고 함께 동의를 받아요.',
        ...fromAgreement('SENSITIVE_HEALTH', 6),
      ],
    },
    {
      title: '12. 안전하게 지키는 방법 (안전성 확보 조치)',
      paragraphs: [
        '비밀번호는 원래 글자를 알아볼 수 없게 바꿔서 저장해요.',
        '앱과 서버는 암호화된 연결(HTTPS)로 정보를 주고받아요.',
        '관리자 권한은 필요한 사람에게만 역할을 나눠서 주고, 권한을 바꾼 이력과 관리자 화면을 쓴 기록을 남겨요.',
      ],
    },
    {
      title: '13. 쿠키와 브라우저 저장소',
      paragraphs: [
        '로그인을 유지하는 데 쿠키를 써요. 로그아웃하면 지워지고, 그대로 두면 최대 14일 동안 남아요.',
        '브라우저 설정에서 쿠키를 막을 수 있어요. 막으면 로그인이 유지되지 않아요.',
        '미니게임의 하트와 레벨, 이메일로 초대한 사람의 주소는 내 브라우저에도 저장해요. 브라우저 설정에서 사이트 데이터를 지우면 없어져요.',
      ],
    },
    {
      title: '14. 내 권리와 쓰는 방법',
      paragraphs: [
        '언제든 내 개인정보를 보거나, 고치거나, 지우거나, 처리를 멈춰 달라고 요청할 수 있어요.',
        '설문 답을 보고 고치기, 최근 검진 수치 보기, 선택 동의 끄기, 계정 삭제 요청은 마이 화면에서 할 수 있어요.',
        `저장한 검진 수치를 고치거나 지우는 것처럼 그 밖의 요청은 ${DELETION_CONTACT}으로 가입한 이메일과 함께 보내 주세요. 본인인지 확인한 뒤 처리하고 결과를 알려 드려요.`,
        '대리인도 요청할 수 있어요. 이때는 위임받았는지 확인해요.',
      ],
    },
    {
      title: '15. 개인정보 보호 담당',
      paragraphs: [
        '담당: Pair 2 Care 팀 (개인정보 보호 업무, 문의와 불만 처리, 열람 요청 접수)',
        `연락처: ${DELETION_CONTACT}`,
      ],
    },
    {
      title: '16. 도움을 받을 수 있는 곳 (권익침해 구제)',
      paragraphs: [
        '개인정보 침해로 상담이나 신고가 필요하면 아래 기관에 문의할 수 있어요.',
        '개인정보 분쟁조정위원회: 국번 없이 1833-6972, www.kopico.go.kr',
        '개인정보 침해신고센터: 국번 없이 118, privacy.kisa.or.kr',
        '경찰청 사이버범죄 신고시스템: 국번 없이 182, ecrm.police.go.kr',
      ],
    },
    {
      title: '17. 처리방침이 바뀔 때',
      paragraphs: ['내용이 바뀌면 이 화면에 시행일과 바뀐 내용을 적어요.', '시행일: 2026년 12월 29일 (처음 공개)'],
    },
  ],
}
