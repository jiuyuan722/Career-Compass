import { afterEach, describe, expect, it, vi } from 'vitest'
import { jobSourceUrl, openJobSource } from './jobSource'

afterEach(() => vi.unstubAllGlobals())
describe('original job navigation', () => {
  it('opens original URLs safely and supports target snapshots', () => {
    const open = vi.fn()
    vi.stubGlobal('window', { open })
    openJobSource({ source_snapshot: { source_url: 'https://example.com/job/1' } })
    expect(open).toHaveBeenCalledWith('https://example.com/job/1', '_blank', 'noopener,noreferrer')
  })
  it('does not navigate missing, malformed or executable URLs', () => {
    const open = vi.fn()
    vi.stubGlobal('window', { open })
    for (const source_url of ['', 'broken', 'javascript:alert(1)', 'data:text/html,hello']) {
      expect(jobSourceUrl({ source_url })).toBeNull()
      openJobSource({ source_url })
    }
    expect(open).not.toHaveBeenCalled()
  })
})
