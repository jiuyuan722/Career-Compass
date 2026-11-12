import { describe, expect, it } from 'vitest'
import { annotationSegments } from './diagnosisAnnotations'
import type { ResumeDiagnosisIssue } from './api'

const issue = (quote: string): ResumeDiagnosisIssue => ({ quote, priority: '建议优化', category: '表达', location: '项目经历', reason: '', suggestion: '', fact_to_confirm: '' })

describe('diagnosis original text annotations', () => {
  it('locates quotes across formatting whitespace without rewriting the resume', () => {
    const text = '项目：开发 Java\n API，完成测试。'
    const segments = annotationSegments(text, [issue('Java API')])
    expect(segments.map(segment => segment.text).join('')).toBe(text)
    expect(segments.filter(segment => segment.issues.length)).toEqual([{ text: 'Java\n API', issues: [0] }])
  })
  it('retains overlapping and repeated evidence for every related suggestion', () => {
    const segments = annotationSegments('开发接口，开发接口', [issue('开发接口'), issue('接口')])
    expect(segments.filter(segment => segment.issues.includes(1))).toEqual([
      { text: '接口', issues: [0, 1] }, { text: '接口', issues: [0, 1] },
    ])
    expect(segments.map(segment => segment.text).join('')).toBe('开发接口，开发接口')
  })
  it('does not fabricate a highlight for missing evidence or empty quotes', () => {
    expect(annotationSegments('实际经历', [issue('不存在的经历'), issue('  ')])).toEqual([{ text: '实际经历', issues: [] }])
    expect(annotationSegments('', [issue('经历')])).toEqual([])
  })
})
