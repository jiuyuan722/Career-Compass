import { describe, expect, it } from 'vitest'
import { formatJobDescription } from './jobDescription'

describe('job description display', () => {
  it('groups existing numbered duties and requirements without rewriting their text', () => {
    expect(formatJobDescription('岗位职责 1.开发服务 2.维护系统 任职要求 1、熟悉 Java 2、熟悉 SQL')).toEqual([
      { heading: '岗位职责', text: '', items: ['开发服务', '维护系统'] },
      { heading: '任职要求', text: '', items: ['熟悉 Java', '熟悉 SQL'] },
    ])
  })

  it('keeps short text and decimal numbers intact', () => {
    expect(formatJobDescription('Java；SQL')).toEqual([{ heading: '', text: 'Java；SQL', items: [] }])
    expect(formatJobDescription('版本 3.1 维护；负责测试。')).toEqual([{ heading: '', text: '版本 3.1 维护；负责测试。', items: [] }])
  })

  it('numbers long sentence-separated text only when there is no source list', () => {
    const first = '负责服务端功能开发、接口设计和上线后的性能监控，并与产品和测试团队协调需求。'
    const second = '熟悉 Java、数据库和常见开发工具，能够独立完成问题分析与修复。'
    expect(formatJobDescription(first + second)).toEqual([{ heading: '', text: '', items: [first, second] }])
  })
})
