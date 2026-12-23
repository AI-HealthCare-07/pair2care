// 새 버전이 배포되면 앱을 새 화면으로 바꿈 (12/22 QA : 홈 화면 앱은 배포 뒤 처음 열 때 저장해 둔 옛 화면이 나옴)
// 새 서비스 워커가 켜지면(sw.ts의 skipWaiting, claim) controllerchange가 옴
//  - 아직 아무것도 안 눌렀으면 바로 새로고침
//  - 쓰는 중이면 다른 화면으로 넘어간 직후에 새로고침 (설문, 채팅에 쓰던 글이 사라지지 않게)

interface Router {
  state: { location: { pathname: string } }
  subscribe: (listener: (state: { location: { pathname: string } }) => void) => unknown
}

export function reloadOnUpdate(router: Router) {
  if (!('serviceWorker' in navigator)) return
  const worker = navigator.serviceWorker
  let controlled = worker.controller !== null
  let touched = false
  let stale = false
  let path = router.state.location.pathname

  const touch = () => {
    touched = true
  }
  window.addEventListener('pointerdown', touch, { capture: true, once: true })
  window.addEventListener('keydown', touch, { capture: true, once: true })

  worker.addEventListener('controllerchange', () => {
    if (!controlled) controlled = true // 처음 설치된 것이라 이미 새 화면
    else if (touched) stale = true
    else window.location.reload()
  })

  router.subscribe(({ location }) => {
    const moved = location.pathname !== path
    path = location.pathname
    if (moved && stale) window.location.reload()
  })

  // 홈 화면 앱은 며칠씩 켜져 있기도 해서, 다시 볼 때마다 새 버전이 있는지 확인함
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') return
    worker
      .getRegistration()
      .then((registration) => registration?.update())
      .catch(() => {}) // 오프라인이면 다음에 다시
  })
}
