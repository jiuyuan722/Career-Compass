import { describe, expect, it } from 'vitest'
import { mergeTranscript } from './transcript'

describe('live transcript editing', () => {
  it('keeps manual corrections while new speech arrives', () => {
    expect(mergeTranscript('我是张山。', '我是张三。', '我是张山。我做过项目。')).toBe('我是张三。我做过项目。')
  })
  it('keeps deletions and applies corrections outside the edited words', () => {
    expect(mergeTranscript('我是张山。', '张三。', '我是张山。负责开发。')).toBe('张三。负责开发。')
    expect(mergeTranscript('甲乙丙', '甲乙丁', '甲二丙')).toBe('甲二丁')
  })
  it('does not overwrite edits on duplicate or overlapping ASR events', () => {
    expect(mergeTranscript('张山', '张三', '张善')).toBe('张三')
    expect(mergeTranscript('张山', '张三', '张善继续回答')).toBe('张三继续回答')
    expect(mergeTranscript('张山', '张三', '张山')).toBe('张三')
    expect(mergeTranscript('', '手动回答', '新增语音')).toBe('手动回答新增语音')
  })
})
