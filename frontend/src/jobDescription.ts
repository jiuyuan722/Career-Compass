export type DescriptionBlock = { heading: string; items: string[]; text: string }

const headings = /(?:任职要求说明|职位职责说明|岗位职责|工作职责|岗位要求|任职要求|任职资格|职位描述|工作内容|职位职责|职位要求)(?:[：:])?/g
const marker = /(?:^|[\s。；;])([1-9]\d?[、.．](?!\d)|[（(][1-9]\d?[）)]|[一二三四五六七八九十]{1,3}[、.．])/g

function numberedItems(text: string): { text: string; items: string[] } {
  const matches = [...text.matchAll(marker)].map(match => ({
    start: match.index! + match[0].lastIndexOf(match[1]!),
    end: match.index! + match[0].length,
  }))
  if (matches.length < 2) return { text, items: [] }
  return {
    text: text.slice(0, matches[0]!.start).trim(),
    items: matches.map((match, index) => text.slice(match.end, matches[index + 1]?.start ?? text.length).trim()).filter(Boolean),
  }
}

function sentenceItems(text: string): string[] {
  const items = text.split(/(?<=[。；;])\s*/).map(item => item.trim()).filter(Boolean)
  return text.length >= 50 && items.length >= 2 ? items : []
}

export function formatJobDescription(description: string): DescriptionBlock[] {
  const text = description.replace(/\r\n?/g, '\n').trim()
  if (!text) return []
  const sections: { heading: string; text: string }[] = []
  let heading = ''
  let start = 0
  for (const match of text.matchAll(headings)) {
    const position = match.index!
    if (position > 0 && !/[\s。；;]$/.test(text.slice(0, position))) continue
    if (!/^\s*(?:[1-9]|[（(]|[一二三四五六七八九十])/.test(text.slice(position + match[0].length))) continue
    const before = text.slice(start, position).trim()
    if (before) sections.push({ heading, text: before })
    heading = match[0].replace(/[：:]$/, '')
    start = position + match[0].length
  }
  const rest = text.slice(start).trim()
  if (rest) sections.push({ heading, text: rest })
  return sections.map(section => {
    const numbered = numberedItems(section.text)
    if (numbered.items.length) return { heading: section.heading, ...numbered }
    const items = sentenceItems(section.text)
    return { heading: section.heading, text: items.length ? '' : section.text, items }
  })
}

export function summarizeJobWork(description: string, limit = 3): string[] {
  const blocks = formatJobDescription(description)
  const duties = blocks.filter(block => /岗位职责|工作职责|工作内容|职位描述|职位职责/.test(block.heading))
  const source = duties.length ? duties : blocks.slice(0, 1)
  return source.flatMap(block => block.items.length ? block.items : block.text ? [block.text] : [])
    .map(item => item.trim())
    .filter(Boolean)
    .slice(0, limit)
}
