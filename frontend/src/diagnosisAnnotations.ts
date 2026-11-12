import type { ResumeDiagnosisIssue } from './api'

export type DiagnosisSegment = { text: string; issues: number[] }

// Ignore formatting whitespace while retaining offsets into the original text.
export function annotationSegments(text: string, issues: ResumeDiagnosisIssue[]): DiagnosisSegment[] {
  const offsets: number[] = []
  let normalized = ''
  for (let i = 0; i < text.length; i++) {
    if (!/\s/u.test(text[i]!)) { normalized += text[i]; offsets.push(i) }
  }
  const ranges: { start: number; end: number; issue: number }[] = []
  issues.forEach((issue, index) => {
    const quote = issue.quote.replace(/\s/gu, '')
    if (!quote) return
    let from = 0
    while (from < normalized.length) {
      const match = normalized.indexOf(quote, from)
      if (match < 0) break
      ranges.push({ start: offsets[match]!, end: offsets[match + quote.length - 1]! + 1, issue: index })
      from = match + quote.length
    }
  })
  const boundaries = [...new Set([0, text.length, ...ranges.flatMap(range => [range.start, range.end])])].sort((a, b) => a - b)
  return boundaries.slice(0, -1).map((start, i) => ({
    text: text.slice(start, boundaries[i + 1]),
    issues: ranges.filter(range => range.start <= start && range.end >= boundaries[i + 1]!).map(range => range.issue),
  }))
}
