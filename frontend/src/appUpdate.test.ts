import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reloadOnUpdate } from './appUpdate'

function setup(controller: object | null) {
  const worker = Object.assign(new EventTarget(), { controller, getRegistration: vi.fn(async () => ({ update })) })
  const update = vi.fn(async () => {})
  const page = Object.assign(new EventTarget(), { location: { reload: vi.fn() } })
  const doc = Object.assign(new EventTarget(), { visibilityState: 'visible' })
  vi.stubGlobal('navigator', { serviceWorker: worker })
  vi.stubGlobal('window', page)
  vi.stubGlobal('document', doc)
  let listener: (state: { location: { pathname: string } }) => void = () => {}
  reloadOnUpdate({
    state: { location: { pathname: '/home' } },
    subscribe: (next) => {
      listener = next
    },
  })
  return {
    update,
    doc,
    reload: page.location.reload,
    newVersion: () => worker.dispatchEvent(new Event('controllerchange')),
    tap: () => page.dispatchEvent(new Event('pointerdown')),
    go: (pathname: string) => listener({ location: { pathname } }),
  }
}

describe('reloadOnUpdate', () => {
  beforeEach(() => vi.unstubAllGlobals())
  afterEach(() => vi.unstubAllGlobals())

  it('아직 아무것도 안 눌렀으면 바로 새로고침', () => {
    const app = setup({})
    app.newVersion()
    expect(app.reload).toHaveBeenCalledOnce()
  })

  it('쓰는 중이면 다른 화면으로 갈 때 새로고침', () => {
    const app = setup({})
    app.tap()
    app.newVersion()
    app.go('/home') // 같은 화면에서 탭이나 주소 뒤 값만 바뀜
    expect(app.reload).not.toHaveBeenCalled()
    app.go('/records')
    expect(app.reload).toHaveBeenCalledOnce()
  })

  it('처음 설치될 때와 새 버전이 없을 때는 새로고침하지 않음', () => {
    const app = setup(null)
    app.newVersion()
    app.tap()
    app.go('/records')
    expect(app.reload).not.toHaveBeenCalled()
    app.newVersion() // 설치된 뒤에 나온 새 버전
    app.go('/home')
    expect(app.reload).toHaveBeenCalledOnce()
  })

  it('앱을 다시 볼 때 새 버전이 있는지 확인', async () => {
    const app = setup({})
    app.doc.dispatchEvent(new Event('visibilitychange'))
    await vi.waitFor(() => expect(app.update).toHaveBeenCalledOnce())
  })

  it('서비스 워커가 없는 브라우저에서도 오류가 없음', () => {
    vi.stubGlobal('navigator', {})
    expect(() => reloadOnUpdate({ state: { location: { pathname: '/' } }, subscribe: () => {} })).not.toThrow()
  })
})
