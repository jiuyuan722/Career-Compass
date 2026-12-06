export type JobCardSummary = { version: string; hash: string; status: string; duties: { text: string; source: string }[]; qualifications: { text: string; source: string }[] }
export type PersonalInfo = { age?: number | null; gender?: string; university?: string; education?: string }
export type User = { personal_info?: PersonalInfo; avatar?: string | null; id: string; name: string; username: string; email?: string; is_admin: boolean; must_change_password?: boolean }
export type ParsedProfile = { fields: Partial<ExpectationFilters>; evidence: Record<string, string>; missing_fields: string[]; method: string }
export type ExtractionPage = { page: number; method: string; lines: { text: string; confidence: number }[] }
export type ResumePersonal = { name: string; gender: string; birth_date: string; identity: string; phone: string; wechat: string; email: string; birthplace: string }
export type ResumeEntry = { id: string; title: string; organization: string; role: string; start: string; end: string; degree: string; major: string; description: string }
export type ResumeSection = 'education' | 'work' | 'projects' | 'certificates' | 'organizations' | 'volunteering' | 'skills'
export type ResumeContent = Record<ResumeSection, ResumeEntry[]> & { version: number; personal: ResumePersonal; advantages: string; other: string }
export type ExpectationState = { base: { id: string; revision: number }[]; items: { id: string; filters: ExpectationFilters }[]; dirty: boolean; edited?: boolean; requestId?: string; signature?: string }
export type AIStatus = { status: string; provider?: string; model?: string; code?: string; message: string; rejected_fields?: number }
export type SourceSpans = Record<string, [number, number]>
export type ResumeDraft = { name: string; text: string; content?: ResumeContent; preferences?: ExpectationState; protectedPaths?: string[]; sourceSpans?: SourceSpans; contentEvidence?: Record<string, string>; aiStatus?: AIStatus; suggestedExpectations?: Partial<ExpectationFilters>[] }
export type CareerProfileFinding = { title: string; reason: string; source: string; quote: string }
export type CareerProfile = { strengths: CareerProfileFinding[]; directions: CareerProfileFinding[] }
export type Version = { id: string; created_at?: string; resume_id: string; name: string; number: number; status: string; auto_saved?: boolean; text: string; parse_error: string | null; parsed_profile?: ParsedProfile; extraction_pages?: ExtractionPage[]; content?: ResumeContent; source_text?: string; content_evidence?: Record<string, string>; source_spans?: SourceSpans; source_ignored_spans?: [number, number][]; suggested_expectations?: Partial<ExpectationFilters>[]; ai_status?: AIStatus; protected_paths?: string[]; career_profile?: CareerProfile }
export type Resume = { id: string; name: string; filename?: string; structured_manual?: boolean; versions: Version[] }
export type Requirement = { label: string; category: 'skill' | 'experience' | 'education' | 'other'; source: string; required: boolean }
export type Job = { id: string; title: string; company: string; location: string; description: string; requirements: Requirement[]; revision: number; status: string; source_shared_job_id?: string; source_url?: string; source_snapshot?: SharedJob; description_warning?: string }
export type SharedJob = { card_summary?: JobCardSummary; id: string; title: string; company: string; location: string; salary: string; category: 'full_time' | 'internship' | 'part_time' | 'unspecified' | 'unknown'; description: string; education: string; major: string; industry?: string; job_function?: string; experience?: string; source: string; source_url: string; source_key: string; source_job_id: string; published_at: string; collected_at: string; last_checked_at: string; active: boolean; status: 'needs_review' | 'published' | 'inactive'; description_quality: string; review_method?: string; requirements?: Requirement[]; revision: number }
export type RecommendationFilters = ExpectationFilters & { keyword: string; expectation_id?: string | null; expectation_ids?: string[] }
export type ExpectationFilters = { locations: string[]; positions: string[]; categories: string[]; industries: string[]; job_functions: string[]; majors: string[]; education: string; min_salary: number; published_days: number }
export type JobExpectation = { id: string; filters: ExpectationFilters; revision: number; created_at: string; updated_at: string }
export type FilterOption = { value: string; label?: string; group?: string; aliases?: string[]; count?: number }
export type FilterOptions = Record<'locations' | 'positions' | 'industries' | 'job_functions' | 'majors', FilterOption[]> & { roles?: FilterOption[] }
export type Recommendation = { id: string; criteria: Partial<RecommendationFilters> & { resume_version_id: string }; excluded_count?: number; engine: string; note: string; jobs: { job: SharedJob; priority_score: number; coverage: number; priority: string; items: { requirement: string; status: string; explanation: string; job_evidence: string; resume_evidence: string }[] }[] }
export type Diagnosis = { keyword_gaps: string[]; suggestions: string[]; rewrite_draft: string; note: string; engine: string }
export type ResumeDiagnosisIssue = { priority: '优先处理' | '建议优化' | '可选改进'; category: string; location: string; quote: string; reason: string; suggestion: string; fact_to_confirm: string }
export type ResumeDiagnosis = { id: string; created_at: string; resume_version_id: string; resume_snapshot: Version; mode: 'rules' | 'model'; model: string; issues: ResumeDiagnosisIssue[]; note: string }
export type Report = { id: string; created_at: string; resume_version_id: string; job_id: string; job_snapshot: Job; resume_snapshot: Version; score: number; coverage: number; dimensions: Record<string, number>; engine: string; model: string; scoring_version: string; diagnosis: Diagnosis; items: { requirement: string; category: string; status: string; explanation: string; job_evidence: string; resume_evidence: string }[] }
export type InterviewModule = '自我介绍与求职动机' | '简历经历深挖' | '岗位专业能力' | '行为与通用能力' | '情境与案例分析' | '反向提问'
export type InterviewIndicator = { id: string; label: string; module: string; weight: number; description?: string; raw_score: number | null; points: number | null; status: string; reason: string; evidence: { turn_id: string; quote: string }[] }
export type Interview = { scoring_version?: string; reverse_response?: string; rubric?: InterviewIndicator[]; id: string; job_id: string; job_snapshot: Job; resume_snapshot: Version; engine: string; status: string; question_index: number; questions: string[]; interview_version?: string; interaction?: 'text' | 'voice'; pending_question?: boolean; pending_closing?: boolean; completion_reason?: 'natural' | 'user' | null; resumable?: boolean; voice_error?: string; voice_error_code?: string; voice_error_message?: string; topics?: string[]; modules?: InterviewModule[]; target_minutes?: number; elapsed_seconds?: number; turns: { id?: string; question: string; answer: string; assessment_status?: string; topic?: string; module?: InterviewModule; weight?: number; feedback?: { score?: number; clarity?: number; method?: number; result?: number; evidence?: string; suggestion: string; resume_gap_note?: string; scores?: { indicator_id: string; raw_score: number; reason: string; evidence: { turn_id: string; quote: string }[] }[] } }[]; summary: { average: number | null; grade?: string; strengths?: string[]; improvements?: string[]; suggestions: string[]; early_end?: boolean; professional_note?: string; scoring_note?: string; coverage?: number; indicators?: InterviewIndicator[]; module_scores?: { module: string; weight: number; points: number; complete: boolean; raw_mean: number | null }[]; missing?: string[]; core_gaps?: string[]; core_score?: number | null } | null }
export function errorMessage(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string') return detail.message
  if (Array.isArray(detail)) return detail.map(d => typeof d?.msg === 'string' ? d.msg : '输入格式不正确').join('；')
  return '请求失败，请稍后重试'
}
let unauthorizedHandler: (() => void) | null = null
export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler
}
export function safeExternalUrl(url?: string | null): string | undefined {
  if (!url) return undefined
  try {
    const parsed = new URL(url.trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : undefined
  } catch {
    return undefined
  }
}
async function request(path: string, options: RequestInit = {}) {
  const response = await fetch(`/api/v1${path}`, { credentials: 'same-origin', ...options, headers: options.body instanceof FormData ? options.headers : { 'Content-Type': 'application/json', ...options.headers } })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    if (response.status === 401 && path !== '/auth/login' && path !== '/auth/register' && path !== '/auth/me') {
      unauthorizedHandler?.()
    }
    throw new Error(errorMessage(data.detail))
  }
  return response
}
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await request(path, options)
  if (response.status === 204) return undefined as T
  return response.json()
}

export async function streamRecommendations(options: RequestInit, onProgress: (result: Recommendation) => void): Promise<Recommendation> {
  const response = await request('/job-matching/recommendations', { ...options, headers: { ...options.headers, Accept: 'application/x-ndjson' } })
  if (!response.headers.get('content-type')?.startsWith('application/x-ndjson')) return response.json()
  const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader()
  if (!reader) throw new Error('匹配连接中断，请重试')
  let pending = ''
  const consume = (line: string): Recommendation | undefined => {
    if (!line.trim()) return
    const event = JSON.parse(line)
    if ('detail' in event) throw new Error(errorMessage(event.detail))
    if (event.type === 'complete') return event.result
    if (event.type === 'progress') onProgress(event.result)
  }
  try {
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) {
        const result = consume(pending)
        if (result) return result
        throw new Error('匹配连接中断，请重试')
      }
      const lines = (pending + chunk.value).split('\n')
      pending = lines.pop() ?? ''
      for (const line of lines) {
        const result = consume(line)
        if (result) return result
      }
    }
  } finally { void reader.cancel().catch(() => {}) }
}

type ResumeUploadEvent = { progress: 25 | 50 | 75 } | { progress: 100; resume: Resume } | { detail: unknown }
export async function uploadResume(form: FormData, onParsingStart: () => void): Promise<Resume> {
  const mediaType = 'application/x-ndjson'
  const response = await request('/resumes', { method: 'POST', body: form, headers: { Accept: mediaType } })
  if (!response.headers.get('content-type')?.startsWith(mediaType)) return response.json()

  const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader()
  if (!reader) throw new Error('未收到简历解析结果，请检查简历列表后重试。')
  let pending = ''
  const consume = (line: string): Resume | undefined => {
    if (!line.trim()) return undefined
    const event: ResumeUploadEvent = JSON.parse(line)
    if ('detail' in event) throw new Error(errorMessage(event.detail))
    if ('resume' in event) return event.resume
    if (event.progress === 25) onParsingStart()
    return undefined
  }
  try {
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) {
        const result = consume(pending)
        if (result) return result
        throw new Error('未收到简历解析结果，请检查简历列表后重试。')
      }
      const lines = (pending + chunk.value).split('\n')
      pending = lines.pop() ?? ''
      for (const line of lines) {
        const result = consume(line)
        if (result) return result
      }
    }
  } finally {
    void reader.cancel().catch(() => {})
  }
}
export const json = (method: string, body?: unknown): RequestInit => ({ method, ...(body !== undefined ? { body: JSON.stringify(body) } : {}) })
export type TailorResult = {
  rewrites: { requirement: string; original_quote: string; suggested_rewrite: string; reason: string }[]
  gap_tips: string[]
}
export type JobMatchDetail = {
  job: SharedJob; priority_score: number; base_score: number; coverage: number | null;
  dimensions: Record<string, number>; resume_name: string; resume_version_id: string;
  scorable: boolean; conflict: boolean; bonus: number;
  achievements: {label: string; evidence: string; reason: string}[];
  items: {requirement: string; category: string; hard?: boolean; objective?: boolean; kind?: 'identity' | 'objective' | 'ability'; importance: string; score: number; status: string; explanation: string; job_evidence: string; resume_evidence: string}[];
}
export function currentVersion(resumes: Resume[], id: string): Version | undefined {
  return resumes.flatMap(r => r.versions).find(v => v.id === id)
}
export function savedResumes(resumes: Resume[]): Resume[] {
  return resumes.flatMap(resume => {
    const latest = resume.versions.filter(version => version.status !== 'parse_failed')
      .reduce<Version | undefined>((result, version) => !result || version.number > result.number ? version : result, undefined)
    return latest?.status === 'confirmed' && latest.text?.trim()
      ? [{ ...resume, name: latest.name, versions: [latest] }] : []
  })
}
export function canAnalyze(version?: Version, job?: Job): boolean {
  return version?.status === 'confirmed' && job?.status === 'confirmed'
}
export function canStartInterview(version?: Version, job?: Job): boolean {
  return !!version?.text?.trim() && !!job?.description?.trim()
}
export const categoryName = (value: string) => ({ skill: '技能与职责', experience: '经验', education: '学历', other: '其他' }[value] || value)
export const statusName = (value: string) => ({ confirmed: '已确认', needs_confirmation: '待确认', parse_failed: '解析失败', active: '进行中', completed: '已完成' }[value] || value)
export const resumeVersionStatus = (version: Version) => version.auto_saved ? '已保存' : statusName(version.status)

export const jobCategoryName = (value: string) => ({ full_time: '全职', internship: '实习', part_time: '兼职', unspecified: '不限', unknown: '工作性质未提供' }[value] || '工作性质未提供')
