import { describe, expect, it } from 'vitest'
import { annotationSegments, orderDiagnosisIssues } from './diagnosisAnnotations'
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


describe('diagnosis reading order', () => {
  it('sorts across rendered sections and keeps unlocated evidence last without mutating history', () => {
    const original = [issue('技能'), issue('缺失'), issue('项目'), issue('教育')]
    expect(orderDiagnosisIssues(['教育经历', '项目经历', '专业技能'], original).map(item => item.quote)).toEqual(['教育', '项目', '技能', '缺失'])
    expect(original.map(item => item.quote)).toEqual(['技能', '缺失', '项目', '教育'])
  })
  it('uses the first repeated position and keeps overlapping ties stable', () => {
    const original = [issue('接口'), issue('开发接口'), issue('开发接口')]
    expect(orderDiagnosisIssues(['开发接口，开发接口'], original)).toEqual([original[1], original[2], original[0]])
  })
})
