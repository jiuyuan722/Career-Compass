import type { ResumeContent, ResumeEntry, ResumeSection, ExpectationFilters, ResumeAutofill, ResumeDraft } from './api'

export const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value))
export const emptyFilters = (): ExpectationFilters => ({ positions: [], locations: [], categories: [], education: '', min_salary: 0, industries: [], majors: [], job_functions: [], published_days: 0 })
export const newEntry = (): ResumeEntry => ({ id: crypto.randomUUID(), title: '', organization: '', role: '', start: '', end: '', degree: '', major: '', description: '' })
export const sectionNames: Record<ResumeSection, string> = { work: '工作/实习经历', projects: '项目经历', education: '教育经历', certificates: '资格证书', organizations: '社团/组织经历', volunteering: '志愿者经历', skills: '专业技能' }
export const emptyContent = (other = ''): ResumeContent => ({ version: 1, personal: { name: '', gender: '', birth_date: '', identity: '', phone: '', wechat: '', email: '', birthplace: '' }, advantages: '', work: [], projects: [], education: [], certificates: [], organizations: [], volunteering: [], skills: [], other })

export function mergeAutofill(draft: ResumeDraft, result: ResumeAutofill, source: string) {
  const content = draft.content!
  const protectedPath = (path: string) => (draft.protectedPaths || []).some(key => path === key || path.startsWith(key + '.'))
  const accepted = new Set<string>()
  for (const key of Object.keys(content.personal) as (keyof typeof content.personal)[]) {
    const path = 'personal.' + key
    if (!content.personal[key] && !protectedPath(path)) content.personal[key] = result.content.personal[key]
    // A manual replacement or clearing owns the original field's source too.
    if (protectedPath(path) || content.personal[key] === result.content.personal[key]) accepted.add(path)
  }
  if (!content.advantages && !protectedPath('advantages')) content.advantages = result.content.advantages
  if (protectedPath('advantages') || content.advantages === result.content.advantages) accepted.add('advantages')
  for (const section of Object.keys(sectionNames) as ResumeSection[]) {
    if (!content[section].length && !protectedPath(section)) {
      content[section] = clone(result.content[section])
      for (const path of Object.keys(result.source_spans)) if (path.startsWith(section + '.')) accepted.add(path)
    } else if (protectedPath(section)) {
      for (const path of Object.keys(result.source_spans)) if (path.startsWith(section + '.')) accepted.add(path)
    }
  }
  const coverage = { ...draft.sourceSpans }
  const evidence = { ...draft.contentEvidence }
  for (const [path, span] of Object.entries(result.source_spans)) {
    if (accepted.has(path) || path.startsWith('expectations.')) { coverage[path] = span; if (result.content_evidence[path]) evidence[path] = result.content_evidence[path]! }
  }
  if (!protectedPath('other')) {
    // Python offsets count Unicode code points, so use Array.from rather than UTF-16 slicing.
    const remaining = Array.from(source)
    for (const [start, end] of [...Object.values(coverage), ...result.source_ignored_spans]) {
      if (start >= 0 && end <= remaining.length && start < end) remaining.fill(' ', start, end)
    }
    content.other = remaining.join('').split(/\r?\n/).map(line => line.replace(/^[\s:：|，,；;—–\-~/·]+|[\s:：|，,；;—–\-~/·]+$/g, '')).filter(Boolean).join('\n')
  }
  draft.sourceSpans = coverage; draft.contentEvidence = evidence; draft.aiStatus = { ...result.ai_status, message: '已补充未填写内容，已保留你的人工修改，请继续核对。' }
  if (!draft.preferences?.edited) draft.suggestedExpectations = clone(result.suggested_expectations)
}
