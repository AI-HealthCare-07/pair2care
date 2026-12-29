// 테스트 환경이 node라(DOM 없음) window, navigator, document를 필요한 만큼만 가짜로 둠
import { afterEach, describe, expect, it, vi } from 'vitest'
import { copyText, copyWhenReady } from './copyText'

class FakeElement {
  isConnected = true
  focus = vi.fn()
}

function fakeDocument(execResult: boolean, activeElement: unknown = null) {
  vi.stubGlobal('HTMLElement', FakeElement)
  const removed = vi.fn()
  const area = { value: '', style: {}, setAttribute: vi.fn(), select: vi.fn(), setSelectionRange: vi.fn(), remove: removed }
  const execCommand = vi.fn().mockReturnValue(execResult)
  vi.stubGlobal('document', { activeElement, createElement: () => area, body: { appendChild: vi.fn() }, execCommand })
  return { area, execCommand, removed }
}

afterEach(() => vi.unstubAllGlobals())

interface NodeEvents {
  on(event: 'unhandledRejection', listener: (reason: unknown) => void): void
  off(event: 'unhandledRejection', listener: (reason: unknown) => void): void
}

describe('copyText', () => {
  it('https면 navigator.clipboard로 복사', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('window', { isSecureContext: true })
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    expect(await copyText('http://x/invite/a')).toBe(true)
    expect(writeText).toHaveBeenCalledWith('http://x/invite/a')
  })

  it('http(클립보드 없음)면 execCommand로 복사하고 임시 칸을 지움', async () => {
    vi.stubGlobal('window', { isSecureContext: false })
    vi.stubGlobal('navigator', {})
    const { area, execCommand, removed } = fakeDocument(true)
    expect(await copyText('http://x/invite/b')).toBe(true)
    expect(area.value).toBe('http://x/invite/b')
    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(removed).toHaveBeenCalled()
  })

  it('클립보드가 거부되면 execCommand로 한 번 더', async () => {
    vi.stubGlobal('window', { isSecureContext: true })
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } })
    const { execCommand } = fakeDocument(true)
    expect(await copyText('c')).toBe(true)
    expect(execCommand).toHaveBeenCalledWith('copy')
  })

  it('둘 다 안 되면 false, 임시 칸은 그래도 지움', async () => {
    vi.stubGlobal('window', { isSecureContext: false })
    vi.stubGlobal('navigator', {})
    const { removed } = fakeDocument(false)
    expect(await copyText('d')).toBe(false)
    expect(removed).toHaveBeenCalled()
  })

  it('대체 복사 뒤 누른 버튼으로 포커스를 돌려 놓음', async () => {
    vi.stubGlobal('window', { isSecureContext: false })
    vi.stubGlobal('navigator', {})
    const button = new FakeElement()
    fakeDocument(true, button)
    await copyText('e')
    expect(button.focus).toHaveBeenCalledWith({ preventScroll: true })
  })
})

describe('copyWhenReady (초대 링크 만들면 바로 복사)', () => {
  it('https면 링크가 나오기 전에(누른 순간) ClipboardItem으로 복사를 시작', async () => {
    const write = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('window', { isSecureContext: true })
    vi.stubGlobal('navigator', { clipboard: { write } })
    vi.stubGlobal(
      'ClipboardItem',
      class {
        items: Record<string, Promise<Blob>>
        constructor(items: Record<string, Promise<Blob>>) {
          this.items = items
        }
      },
    )
    let resolveUrl: (url: string) => void = () => {}
    const copying = copyWhenReady(new Promise<string>((resolve) => (resolveUrl = resolve)))
    expect(write).toHaveBeenCalledTimes(1) // 아직 링크가 안 나왔는데 이미 불림 (#339 CodeRabbit)
    resolveUrl('http://x/invite/a')
    expect(await copying).toBe(true)
    const [[item]] = write.mock.calls[0]
    expect(await (await item.items['text/plain']).text()).toBe('http://x/invite/a')
  })

  it('https인데 write가 거부되면 링크가 나온 뒤 copyText로 한 번 더 (#339 현지 리뷰)', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('window', { isSecureContext: true })
    vi.stubGlobal('navigator', { clipboard: { write: vi.fn().mockRejectedValue(new Error('denied')), writeText } })
    vi.stubGlobal('ClipboardItem', class {})
    expect(await copyWhenReady(Promise.resolve('http://x/invite/c'))).toBe(true)
    expect(writeText).toHaveBeenCalledWith('http://x/invite/c')
  })

  it('http(클립보드 없음)면 링크가 나온 뒤 execCommand로 복사', async () => {
    vi.stubGlobal('window', { isSecureContext: false })
    vi.stubGlobal('navigator', {})
    const { area } = fakeDocument(true)
    expect(await copyWhenReady(Promise.resolve('http://x/invite/b'))).toBe(true)
    expect(area.value).toBe('http://x/invite/b')
  })

  it('https에서 write가 먼저 거부되고 링크 만들기도 실패하면 false, 처리 안 된 거부 없음 (#339 리뷰)', async () => {
    const unhandled: unknown[] = []
    const onUnhandled = (reason: unknown) => unhandled.push(reason)
    // 테스트는 node에서 돌지만 tsconfig에 node 타입이 없어서 필요한 두 함수만 적음
    const proc = (globalThis as unknown as { process: NodeEvents }).process
    proc.on('unhandledRejection', onUnhandled)
    try {
      vi.stubGlobal('window', { isSecureContext: true })
      // write는 넘겨받은 약속을 기다리지 않고 바로 거부 (창에 포커스가 없을 때처럼)
      vi.stubGlobal('navigator', { clipboard: { write: vi.fn().mockRejectedValue(new Error('denied')), writeText: vi.fn() } })
      vi.stubGlobal('ClipboardItem', class {})
      expect(await copyWhenReady(Promise.reject(new Error('500')))).toBe(false)
      await new Promise((resolve) => setTimeout(resolve, 0)) // 처리 안 된 거부가 보고될 틈
      expect(unhandled).toEqual([])
    } finally {
      proc.off('unhandledRejection', onUnhandled)
    }
  })

  it('링크 만들기가 실패하면 false (에러는 화면이 따로 처리)', async () => {
    vi.stubGlobal('window', { isSecureContext: false })
    vi.stubGlobal('navigator', {})
    fakeDocument(true)
    expect(await copyWhenReady(Promise.reject(new Error('500')))).toBe(false)
  })
})
