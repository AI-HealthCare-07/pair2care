/** 태블릿부터 카드를 두 줄로 넓게 쓰는 탭 화면. 챌린지 상세와 지난 챌린지는 읽는 화면이라 폰 폭 그대로 */
export const isTwoColumn = (pathname: string) => /^\/(home|challenges|pairs|my|records(\/[\w-]+)?)\/?$/.test(pathname)
