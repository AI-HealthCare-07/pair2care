import { describe, expect, it, vi } from 'vitest'
import { canInstall, listenForInstallPrompt, promptInstall, subscribeInstall } from './install'

describe('앱 설치 이벤트', () => {
  it('이벤트를 받아 두었다가 한 번만 설치 창을 띄움', async () => {
    const target = new EventTarget()
    vi.stubGlobal('window', target)
    listenForInstallPrompt()
    const changed = vi.fn()
    subscribeInstall(changed)
    expect(canInstall()).toBe(false)

    const prompt = vi.fn().mockResolvedValue(undefined)
    const event = Object.assign(new Event('beforeinstallprompt', { cancelable: true }), {
      prompt,
      userChoice: Promise.resolve({ outcome: 'accepted' as const }),
    })
    target.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true) // 크롬 기본 띠 대신 우리 버튼
    expect(canInstall()).toBe(true)

    await promptInstall()
    expect(prompt).toHaveBeenCalledOnce()
    expect(canInstall()).toBe(false) // 한 번 쓴 이벤트는 비움
    await promptInstall()
    expect(prompt).toHaveBeenCalledOnce()
    expect(changed).toHaveBeenCalledTimes(2)
    vi.unstubAllGlobals()
  })
})
