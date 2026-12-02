<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, json, uploadResume, canAnalyze, canStartInterview, currentVersion, categoryName, statusName, savedResumes, setUnauthorizedHandler, safeExternalUrl } from './api'
import type { User, Resume, Version, Job, Report, Interview, SharedJob, ResumeDraft, JobExpectation, CareerProfile } from './api'
import { clone, emptyContent, hasExpectationFilters, hasResumeContent } from './resumeContent'
import JobExpectationWorkspace from './JobExpectationWorkspace.vue'
import AiInterviewWorkspace from './AiInterviewWorkspace.vue'
import ResumeOnboarding from './ResumeOnboarding.vue'
import ProcessingIndicator from './ProcessingIndicator.vue'
import ResumeDocument from './ResumeDocument.vue'
import StructuredResumeEditor from './StructuredResumeEditor.vue'
import ResumeVersionHistory from './ResumeVersionHistory.vue'
import MaterialsWorkspace from './MaterialsWorkspace.vue'
import TargetJobList from './TargetJobList.vue'
import JobDetailPage from './JobDetailPage.vue'
import JobMatchDetailPage from './JobMatchDetailPage.vue'
import type { JobMatchDetail } from './api'
import ResumeDiagnosisWorkspace from './ResumeDiagnosisWorkspace.vue'
import GuestWorkspace from './GuestWorkspace.vue'
import PreparationCards from './PreparationCards.vue'
import ResumePaper from './ResumePaper.vue'
import HomeIntroduction from './HomeIntroduction.vue'
import StyledSelect from './StyledSelect.vue'
import AccountInfoPage from './AccountInfoPage.vue'
import PersonalInfoPage from './PersonalInfoPage.vue'
import AccountMenu from './AccountMenu.vue'
import AdminWorkspace from './AdminWorkspace.vue'

const user = ref<User | null>(null)
const authMode = ref<'login' | 'register'>('login')
const loginRole = ref<'student' | 'admin'>('student')
const loginAccount = ref({ username: '', password: '', name: '' })
const registrationAccount = ref({ username: '', password: '', name: '' })
const account = computed(() => authMode.value === 'register' ? registrationAccount.value : loginAccount.value)
const destinations = ['account', 'personal', 'overview', 'resume', 'materials', 'recommend', 'jobs', 'interview', 'history', 'admin']
function readLocationSection() {
  const url = new URL(location.href)
  const destination = url.searchParams.get('section') || ''
  if (destination !== 'diagnosis') return destination
  url.searchParams.set('section', 'resume')
  history.replaceState(history.state, '', url)
  return 'resume'
}
const urlSection = readLocationSection()
const section = ref(destinations.includes(urlSection) ? urlSection : 'overview')
const authVisible = ref(new URLSearchParams(location.search).get('view') === 'login')
const authReason = ref('')
const menuOpen = ref(false)
const pendingDestination = ref(section.value)
function updateLocation(login = false) {
  const url = new URL(location.href)
  url.searchParams.set('section', section.value)
  if (login) url.searchParams.set('view', 'login')
  else url.searchParams.delete('view')
  history.pushState(null, '', url)
}
function requestLogin(reason = '登录后可使用个人功能') {
  if (user.value) return
  pendingDestination.value = section.value
  authReason.value = reason
  authVisible.value = true; menuOpen.value = false
  error.value = ''; notice.value = ''
  updateLocation(true)
  window.scrollTo(0, 0)
}
function backFromLogin() {
  authVisible.value = false; authReason.value = ''
  loginAccount.value.password = ''; registrationAccount.value.password = ''
  error.value = ''; notice.value = ''
  updateLocation()
}
function restoreLocation() {
  const query = new URLSearchParams(location.search)
  const destination = readLocationSection()
  navigate(destinations.includes(destination) ? destination : 'overview', false)
  authVisible.value = !user.value && query.get('view') === 'login'
  pendingDestination.value = section.value
}
window.addEventListener('popstate', restoreLocation)
onBeforeUnmount(() => window.removeEventListener('popstate', restoreLocation))
const busy = ref(false)
const initializing = ref(true)
const busyText = ref<string | null>(null)
const showResumeUploadWait = ref(false)
const error = ref('')
const notice = ref('')
const resumes = ref<Resume[]>([])
const careerProfileRequests = new Map<string, Promise<void>>()
function generateCareerProfile(id: string) {
  const pending = careerProfileRequests.get(id)
  if (pending) return pending
  const request = api<CareerProfile>(`/resume-versions/${id}/career-profile`, json('POST')).then(profile => {
    const saved = currentVersion(resumes.value, id)
    if (saved) saved.career_profile = profile
  }).finally(() => { careerProfileRequests.delete(id) })
  careerProfileRequests.set(id, request)
  return request
}
const jobs = ref<Job[]>([])
const reports = ref<Report[]>([])
const interviews = ref<Interview[]>([])
const sharedJobs = ref<SharedJob[]>([])
const requirementCategoryOptions = [{ value: 'skill', label: '技能与职责' }, { value: 'experience', label: '经验' }, { value: 'education', label: '学历' }, { value: 'other', label: '其他' }]
const interviewResumeOptions = computed(() => [{ value: '', label: '请选择' }, ...confirmedResumes.value.flatMap(resume => resume.versions.map(version => ({ value: version.id, label: `v${version.number} · ${version.name}`, group: resume.name })))])
const interviewJobOptions = computed(() => [{ value: '', label: '请选择' }, ...jobs.value.map(job => ({ value: job.id, label: `${job.title} · ${statusName(job.status)}` }))])
const analysisModeOptions = computed(() => [{ value: 'rules', label: '文本证据匹配' }, { value: 'model', label: `AI 辅助分析${config.value.model_configured ? '' : '（暂不可用）'}`, disabled: !config.value.model_configured }])
const versionId = ref('')
const jobId = ref('')
const version = computed(() => currentVersion(resumes.value, versionId.value))
const overviewResume = computed(() => resumes.value.find(item => item.versions.some(v => v.status === 'confirmed')) || resumes.value[0])
const overviewVersion = computed(() => overviewResume.value?.versions.filter(v => v.status === 'confirmed').sort((a, b) => b.number - a.number)[0])
const confirmedResumes = computed(() => savedResumes(resumes.value))
const selectedJob = computed(() => jobs.value.find(j => j.id === jobId.value))
const ready = computed(() => canAnalyze(version.value, selectedJob.value))
const interviewReady = computed(() => version.value?.status === 'confirmed' && canStartInterview(version.value, selectedJob.value))
const resumeDraft = ref<ResumeDraft>({ name: '', text: '' })
const resumeDrafts = new Map<string, ResumeDraft>()
const manualDrafts = ref(new Map<string, { draft: ResumeDraft; updatedAt: string }>())
const editorVersionId = ref('')
const manualDraftId = ref('')
const editorId = computed(() => manualDraftId.value || editorVersionId.value)
const editorVersion = computed(() => currentVersion(resumes.value, editorVersionId.value))
const editorResume = computed(() => resumes.value.find(item => item.id === editorVersion.value?.resume_id))
const manualEditor = computed(() => !!manualDraftId.value || !!editorResume.value?.structured_manual)
const completionRequests = new Map<string, { signature: string; id: string }>()
const expectationConflictRevision = ref(0)
const resumeScreen = ref<'home' | 'entry' | 'structured' | 'legacy'>('home')
const resumeDeleteCandidate = ref('')
function latestVersion(resume: Resume) {
  return resume.versions.filter(item => item.status !== 'parse_failed').reduce<Version | undefined>((latest, item) => !latest || item.number > latest.number ? item : latest, undefined)
}
const resumeRows = computed(() => {
  const saved = resumes.value.flatMap(item => {
    const version = latestVersion(item)
    return version ? [{ id: item.id, name: version.name, status: statusName(version.status), updatedAt: version.created_at || '', version }] : []
  })
  const drafts = [...manualDrafts.value].map(([id, entry]) => ({ id, name: entry.draft.name.trim() || '我的简历', status: '未保存', updatedAt: entry.updatedAt, version: undefined }))
  return [...drafts, ...saved].sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0))
})
const displayedResumeId = ref('')
const resumeRowOptions = computed(() => resumeRows.value.map(row => ({ value: row.id, label: `${row.name}${row.status === '未保存' ? ' · 未保存' : row.status === '待确认' ? ' · 待确认' : ''}` })))
const displayedRow = computed(() => resumeRows.value.find(row => row.id === displayedResumeId.value) || resumeRows.value[0])
watch([section, resumeScreen, () => displayedRow.value?.id], () => { resumeDeleteCandidate.value = '' })
function updateResumeDraft(draft: ResumeDraft) {
  resumeDraft.value = draft
  if (manualDraftId.value) {
    if (hasResumeContent(draft.content)) manualDrafts.value.set(manualDraftId.value, { draft: clone(draft), updatedAt: new Date().toISOString() })
    else manualDrafts.value.delete(manualDraftId.value)
  } else if (editorVersionId.value) resumeDrafts.set(editorVersionId.value, clone(draft))
}
function updateStructuredDraft(draft: ResumeDraft, sourceId: string) {
  if (sourceId === editorId.value && section.value === 'resume' && resumeScreen.value === 'structured') updateResumeDraft(draft)
}
function backResume() { resumeDeleteCandidate.value = ''; resumeScreen.value = 'home' }
function newResume() { resumeScreen.value = 'entry' }
function navigate(destination: string, push = true) {
  authVisible.value = false; menuOpen.value = false
  targetMatchDetail.value = null; targetMatchSelection.value = null
  loginAccount.value.password = ''; registrationAccount.value.password = ''
  if (destination === 'resume') backResume()
  section.value = destination
  if (push) updateLocation()
}
function openResume(id: string) {
  displayedResumeId.value = id
  const draft = manualDrafts.value.get(id)
  if (draft) {
    chooseEditor(''); manualDraftId.value = id; resumeDraft.value = clone(draft.draft)
    resumeScreen.value = 'structured'
  } else {
    const item = resumes.value.find(resume => resume.id === id)
    const saved = item && latestVersion(item)
    if (saved) void editHistoricalVersion(saved)
  }
}
async function requestResumeDeletion(id: string) {
  if (busy.value) return
  resumeDeleteCandidate.value = id
  await nextTick()
  document.getElementById(`cancel-resume-delete-${id}`)?.focus()
}
async function cancelResumeDeletion() {
  if (busy.value) return
  const id = resumeDeleteCandidate.value
  resumeDeleteCandidate.value = ''
  await nextTick()
  document.getElementById(`resume-delete-${id}`)?.focus()
}
function removeResume(id: string, source: 'list' | 'history' = 'list') {
  const item = resumes.value.find(resume => resume.id === id)
  const saved = item && latestVersion(item)
  if (!saved || busy.value) return
  const confirmed = source === 'history'
    ? window.confirm(`删除「${saved.name}」及其所有版本、诊断记录、相关报告和面试记录？`)
    : resumeDeleteCandidate.value === id
  if (!confirmed) return
  return run(async () => {
    await api(`/resumes/${id}`, json('DELETE'))
    resumeDeleteCandidate.value = ''
    resumes.value = resumes.value.filter(resume => resume.id !== id)
    await load()
    notice.value = '简历及关联记录已删除。'
  })
}
const expectationRevision = ref(0)
const savedExpectationId = ref('')
function expectationSaved(id: string) { savedExpectationId.value = id; expectationRevision.value++ }
const expectationWorkspace = ref<InstanceType<typeof JobExpectationWorkspace> | null>(null)
const jobDraft = ref({ title: '', company: '', location: '', description: '', requirements: [] as Job['requirements'] })
const editingJob = ref<Job | null>(null)
const targetDetails = ref<Job | null>(null)
const targetDetailsJob = computed(() => targetDetails.value ? { ...targetDetails.value.source_snapshot, id: targetDetails.value.id, title: targetDetails.value.title, company: targetDetails.value.company, location: targetDetails.value.location, description: targetDetails.value.description, source_url: targetDetails.value.source_url, description_quality: targetDetails.value.description_warning ? 'needs_review' : 'readable' } : null)
const jobEditorOpen = ref(false)
watch(section, (next, previous) => {
  if (previous === 'jobs' && next !== 'jobs') { jobEditorOpen.value = false; targetDetails.value = null }
  if (previous === 'resume' && next !== 'resume') backResume()
})
const match = ref<Report | null>(null)
const interview = ref<Interview | null>(null)
const answer = ref('')
const mode = ref<'rules' | 'model'>('rules')
const config = ref({ model_configured: false, model: '', shared_jobs_enabled: false, zzu_publication_enabled: false })
const nav = computed(() => user.value?.is_admin ? [] : [{ key: 'overview', label: '首页' }, { key: 'resume', label: '我的简历' }, { key: 'recommend', label: '岗位推荐' }, { key: 'interview', label: '模拟面试' }, { key: 'materials', label: '就业材料' }])

async function run(task: () => Promise<void>, message: string | null = '正在处理，请稍候…', authentication = false) {
  if (busy.value || initializing.value) return
  if (!user.value && !authentication) { requestLogin(); return }
  busyText.value = message; busy.value = true; error.value = ''; notice.value = ''
  try { await task() } catch (e) { error.value = e instanceof Error ? e.message : '操作失败，请重试' } finally { busy.value = false }
}
function chooseVersion(id: string) {
  versionId.value = id
}
function syncSelectedVersion() {
  const next = version.value || resumes.value.flatMap(item => item.versions).find(item => item.status === 'confirmed') || resumes.value[0]?.versions[0]
  chooseVersion(next?.id || '')
}
function chooseEditor(id: string) {
  expectationConflictRevision.value = 0
  manualDraftId.value = ''
  editorVersionId.value = id
  const v = currentVersion(resumes.value, id)
  resumeDraft.value = { name: v?.name || '', text: v?.text || '', ...(v?.content ? { content: JSON.parse(JSON.stringify(v.content)), sourceSpans: v.source_spans, contentEvidence: v.content_evidence, protectedPaths: v.protected_paths, aiStatus: v.ai_status, suggestedExpectations: v.suggested_expectations } : {}) }
}
function editHistoricalVersion(saved: Version) { return run(async () => {
  const cached = resumeDrafts.get(saved.id)
  chooseEditor(saved.id)
  if (cached) resumeDraft.value = clone(cached)
  resumeScreen.value = editorResume.value?.filename || manualEditor.value ? 'structured' : 'legacy'
  section.value = 'resume'
}) }
async function load() {
  if (user.value?.must_change_password) return
  if (user.value?.is_admin) {
    if (!['personal', 'account'].includes(section.value)) section.value = 'admin'
    return
  }
  const [r, j, p, i, c, shared] = await Promise.all([api<Resume[]>('/resumes'), api<Job[]>('/jobs'), api<Report[]>('/reports'), api<Interview[]>('/interviews'), api<typeof config.value>('/config'), api<SharedJob[]>('/shared-jobs')])
  resumes.value = r; jobs.value = j; reports.value = p; interviews.value = i; config.value = c
  sharedJobs.value = shared
  const knownVersions = new Set(r.flatMap(item => item.versions).map(item => item.id))
  const editorRemoved = !!editorVersionId.value && !knownVersions.has(editorVersionId.value)
  for (const id of resumeDrafts.keys()) {
    if (!knownVersions.has(id)) { resumeDrafts.delete(id); completionRequests.delete(id) }
  }
  if (editorRemoved) { chooseEditor(''); backResume() }
  syncSelectedVersion()
  if (!j.some(x => x.id === jobId.value)) jobId.value = j.find(x => x.status === 'confirmed')?.id || j[0]?.id || ''
  if (!match.value || !p.some(x => x.id === match.value?.id)) match.value = p[0] || null
  interview.value = i.find(x => x.id === interview.value?.id) || null
}
function reset() {
  resumeDrafts.clear()
  manualDrafts.value.clear(); completionRequests.clear()
  resumes.value = []; jobs.value = []; reports.value = []; interviews.value = []

  sharedJobs.value = []
  displayedResumeId.value = ''
  chooseVersion(''); chooseEditor(''); jobId.value = ''; match.value = null; interview.value = null
  editingJob.value = null; targetDetails.value = null; targetMatchDetail.value = null; targetMatchSelection.value = null; jobEditorOpen.value = false; answer.value = ''; section.value = 'overview'
  backResume()
  savedExpectationId.value = ''
  jobDraft.value = { title: '', company: '', location: '', description: '', requirements: [] }
}
function switchAuthMode(next: 'login' | 'register') {
  if (busy.value || initializing.value || next === authMode.value) return
  loginAccount.value.password = ''
  registrationAccount.value = { username: '', password: '', name: '' }
  authMode.value = next
  error.value = ''; notice.value = ''
}
function switchLoginRole(role: 'student' | 'admin') {
  if (busy.value || initializing.value) return
  if (role === loginRole.value) { switchAuthMode('login'); return }
  loginAccount.value = { username: '', password: '', name: '' }
  registrationAccount.value = { username: '', password: '', name: '' }
  loginRole.value = role; authMode.value = 'login'
  error.value = ''; notice.value = ''
}
function authenticate() { return run(async () => {
  user.value = await api<User>(`/auth/${authMode.value}`, json('POST', { ...account.value, role: loginRole.value, name: account.value.name || '同学' }))
  account.value.password = ''; reset(); await load()
  authVisible.value = false; authReason.value = ''
  section.value = user.value?.is_admin ? 'admin' : pendingDestination.value === 'admin' ? 'overview' : pendingDestination.value
  updateLocation()
}, '正在登录…', true) }
function logout() { return run(async () => { await api('/auth/logout', json('POST')); user.value = null; reset(); authVisible.value = false; updateLocation() }) }
function switchAccount() { return run(async () => {
  await api('/auth/logout', json('POST')); user.value = null; reset(); loginAccount.value = { username: '', password: '', name: '' }; authMode.value = 'login'; loginRole.value = 'student'; requestLogin('登录其他账号')
}) }
function removeAccount() {
  if (!window.confirm('永久删除账号、所有简历原文件、岗位和报告？此操作无法恢复。')) return
  return run(async () => { await api('/auth/account', json('DELETE')); user.value = null; reset(); authVisible.value = false; updateLocation() })
}
function uploadFile(file: File) {
  return run(async () => {
    const format = /\.(pdf|docx?|txt|png|jpe?g)$/i.exec(file.name)?.[1]
    if (!format) throw new Error('请选择 DOC、DOCX、PDF、TXT、PNG 或 JPEG 文件。')
    if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('文件不能为空，且不得超过 5 MB。')
    const form = new FormData(); form.append('file', file); form.append('name', file.name.replace(/\.[^.]+$/, ''))
    let waitTimer: number | undefined
    try {
      const result = await uploadResume(form, () => {
        waitTimer ??= window.setTimeout(() => { showResumeUploadWait.value = true }, 300)
      })
      resumes.value = [result, ...resumes.value]
      displayedResumeId.value = result.id
      syncSelectedVersion()
      if (section.value === 'resume') backResume()
      notice.value = '简历已自动保存。'
    } finally {
      window.clearTimeout(waitTimer)
      showResumeUploadWait.value = false
    }
  }, null)
}
function manualResume() {
  chooseEditor('')
  manualDraftId.value = crypto.randomUUID()
  resumeDraft.value = { name: '我的简历', text: '', content: emptyContent() }
  resumeScreen.value = 'structured'
}
function finishStructuredResume(sourceId: string) {
  if (sourceId !== editorId.value || resumeScreen.value !== 'structured' || section.value !== 'resume') return
  return run(async () => {
    const targetId = editorVersionId.value
    const current = clone(resumeDraft.value)
    const preferences = current.preferences
    const baseIds = new Set(preferences?.base.map(item => item.id))
    const items = preferences?.items.filter(item => !manualEditor.value || baseIds.has(item.id) || hasExpectationFilters(item.filters)) || []
    const expectations = preferences?.dirty && (preferences.base.length || items.length)
      ? { base: preferences.base, items } : undefined
    const resume = {
      name: current.name, content: current.content, source_spans: current.sourceSpans,
      content_evidence: current.contentEvidence, protected_paths: current.protectedPaths,
    }
    const signature = JSON.stringify({ targetId, resume, expectations })
    const previous = completionRequests.get(sourceId)
    const id = previous?.signature === signature ? previous.id : crypto.randomUUID()
    completionRequests.set(sourceId, { signature, id })
    const path = targetId ? `/resume-versions/${targetId}/complete` : '/resumes/structured'
    let result: { version: Version; expectations: JobExpectation[] }
    try {
      result = await api<typeof result>(path, json('POST', {
        request_id: id, resume, expectations: expectations && { ...expectations, request_id: id },
      }))
    } catch (e) {
      if (editorId.value === sourceId && e instanceof Error && e.message.includes('求职期望已更新')) expectationConflictRevision.value++
      throw e
    }
    await load()
    if (editorId.value !== sourceId) return
    resumeDrafts.delete(targetId); manualDrafts.value.delete(sourceId); completionRequests.delete(sourceId)
    displayedResumeId.value = result.version.resume_id
    chooseEditor(''); chooseVersion(result.version.id); backResume()
    expectationSaved('all')
    notice.value = '简历已保存。'
  })
}
async function inlineResumeSaved(saved: Version) {
  await run(async () => { await load(); displayedResumeId.value = saved.resume_id; chooseVersion(saved.id) })
}
function saveResume() { return run(async () => {
  const previousId = editorVersionId.value
  if (!previousId) return
  const payload = { name: resumeDraft.value.name, text: resumeDraft.value.text }
  const saved = await api<Version>(`/resume-versions/${previousId}`, json('PATCH', payload))
  await load()
  if (editorVersionId.value !== previousId) return
  resumeDrafts.delete(previousId)
  displayedResumeId.value = saved.resume_id
  chooseEditor(''); chooseVersion(saved.id); backResume()
  notice.value = '简历已保存。'
}) }
function browseRecommendedTargets() { return run(async () => {
  section.value = 'recommend'
  await nextTick()
  await expectationWorkspace.value?.openLatestExpectation()
}) }
function editJob(job: Job) {
  targetDetails.value = null
  jobEditorOpen.value = true
  editingJob.value = job; jobId.value = job.id
  jobDraft.value = { title: job.title, company: job.company, location: job.location, description: job.description, requirements: job.requirements.map(x => ({ ...x })) }
}
function saveJob(confirmed: boolean) { return run(async () => {
  if (!editingJob.value) return
  const data = { ...jobDraft.value, requirements: jobDraft.value.requirements.length ? jobDraft.value.requirements : null, confirmed, revision: editingJob.value?.revision }
  const job = await api<Job>(`/jobs/${editingJob.value.id}`, json('PATCH', data))
  await load(); editJob(job); notice.value = confirmed ? '岗位要求已确认。' : '岗位已保存，请核对要求后确认。'
}) }
function removeJob() {
  if (!editingJob.value || !window.confirm('删除岗位及关联报告和面试？')) return
  const id = editingJob.value.id
  return run(async () => { await api(`/jobs/${id}`, json('DELETE')); editingJob.value = null; targetDetails.value = null; jobEditorOpen.value = false; jobDraft.value = { title: '', company: '', location: '', description: '', requirements: [] }; await load(); notice.value = '岗位及关联数据已删除。' })
}
function removeTarget(job: Job) { editingJob.value = job; return removeJob() }
const targetMatchSelection = ref<Job | null>(null)
const targetMatchDetail = ref<JobMatchDetail | null>(null)
async function showTargetMatch(job?: Job) {
  targetMatchSelection.value = job || targetDetails.value || null
}
async function calculateTargetMatch() {
  if (!targetMatchSelection.value || !versionId.value) return
  return run(async () => {
    targetMatchDetail.value = await api<JobMatchDetail>('/job-matching/targets', json('POST', {resume_version_id: versionId.value, job_id: targetMatchSelection.value!.id}))
    targetMatchSelection.value = null
  })
}
const inputs = () => ({ resume_version_id: versionId.value, job_id: jobId.value, mode: mode.value })
function createMatch() { return run(async () => {
  match.value = await api<Report>('/matches', json('POST', inputs()))
  reports.value.unshift(match.value); section.value = 'match'
}) }
function startInterview() { return run(async () => {
  interview.value = await api<Interview>('/interviews', json('POST', { ...inputs(), mode: 'model', target_minutes: 20 }))
  interviews.value.unshift(interview.value); section.value = 'interview'; answer.value = ''
}) }
function interviewUpdated(next: Interview) {
  interview.value = next
  interviews.value = interviews.value.some(item => item.id === next.id)
    ? interviews.value.map(item => item.id === next.id ? next : item) : [next, ...interviews.value]
}
function removeInterview(id: string) {
  interviews.value = interviews.value.filter(item => item.id !== id)
  if (interview.value?.id === id) interview.value = null
}
function submitAnswer() { return run(async () => {
  if (!interview.value) return
  interview.value = await api<Interview>(`/interviews/${interview.value.id}/answers`, json('POST', { answer: answer.value, question_index: interview.value.question_index }))
  interviews.value = interviews.value.map(i => i.id === interview.value?.id ? interview.value : i) as Interview[]
  answer.value = ''; notice.value = '回答和反馈已保存。'
}) }
function download(path: string, filename: string) { return run(async () => {
  const content = await api<unknown>(path)
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a'); a.href = url; a.download = filename; a.click(); URL.revokeObjectURL(url)
}) }
function viewReport(r: Report) { match.value = r; section.value = 'match' }
function targetAdded(job: Job) {
  jobs.value = jobs.value.some(item => item.id === job.id) ? jobs.value.map(item => item.id === job.id ? job : item) : [job, ...jobs.value]
}
function viewTarget(id: string) {
  const job = jobs.value.find(item => item.id === id)
  if (job) { jobEditorOpen.value = false; targetDetails.value = job; section.value = 'jobs' }
}
const newPassword = ref('')
function changeTemporaryPassword() { return run(async () => {
  user.value = await api<User>('/auth/password', json('POST', {username: user.value!.username, password: newPassword.value}))
  newPassword.value = ''; await load()
}, '正在修改密码…') }
onMounted(async () => {
  setUnauthorizedHandler(() => {
    if (!user.value) return
    user.value = null
    reset()
    requestLogin('登录已过期，请重新登录')
  })
  try {
    const response = await fetch('/api/v1/auth/me')
    if (response.status === 401) return
    if (!response.ok) throw new Error('服务暂不可用，请确认后端已启动。')
    user.value = await response.json(); await load()
    authVisible.value = false
    if (!urlSection && !user.value?.is_admin) section.value = 'resume'
  } catch (e) { error.value = e instanceof Error ? e.message : '工作台加载失败，请刷新重试。' }
  finally {
    initializing.value = false
  }
})
onBeforeUnmount(() => setUnauthorizedHandler(null))
</script>

<template>
  <header class="topbar">
    <button class="brand" type="button" @click="navigate(user?.is_admin ? 'admin' : 'overview')"><img class="brand-owl" src="/owl-logo.svg" alt="智慧猫头鹰" width="32" height="38" />职途领航</button>
    <nav v-if="!user?.is_admin" class="top-navigation" :class="{ expanded: menuOpen }" aria-label="主导航"><button v-for="item in nav" :key="item.key" type="button" :disabled="initializing || busy" :class="{ active: section === item.key && !authVisible }" :aria-current="section === item.key && !authVisible ? 'page' : undefined" @click="navigate(item.key)">{{ item.label }}</button></nav>
    <div class="user"><AccountMenu v-if="user" :user="user" :disabled="busy || initializing" @logout="logout" @switch="switchAccount" @personal="navigate('personal')" @account="navigate('account')" /><button v-else type="button" class="avatar-login" aria-label="头像，登录账号" :disabled="initializing || busy" @click="requestLogin('登录你的职途领航账号')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/></svg></button><button v-if="!user?.is_admin" type="button" class="mobile-menu" aria-label="展开主导航" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">☰</button></div>
  </header>
  <div v-if="error" class="banner error" role="alert">{{ error }}<button aria-label="关闭错误" @click="error=''">×</button></div>
  <div v-if="notice" class="banner success" role="status">{{ notice }}<button aria-label="关闭提示" @click="notice=''">×</button></div>
  <div v-if="busy && busyText" class="busy" role="status">{{ busyText }}</div>
  <main v-if="initializing" class="main"><p class="muted" role="status">正在加载工作台…</p></main>
  <main v-else-if="authVisible && !user" class="auth-shell">
    <div class="auth-intro"><button type="button" class="link" @click="backFromLogin">← 返回浏览</button><span class="pill">求职准备工作台</span><h1>从你的经历出发，<br>找到前进的方向。</h1><p>整理简历、核对岗位要求、查看证据匹配，<br>再通过模拟面试检验自己的表达。</p><ol><li>上传并确认简历</li><li>保存目标岗位</li><li>分析、修改与练习</li></ol></div>
    <form :key="`${loginRole}-${authMode}`" class="card auth-card" @submit.prevent="authenticate">
      <div class="actions" role="group" aria-label="登录身份"><button type="button" :class="loginRole === 'student' ? 'primary' : 'secondary'" :aria-pressed="loginRole === 'student'" :disabled="busy" @click="switchLoginRole('student')">用户登录</button><button type="button" :class="loginRole === 'admin' ? 'primary' : 'secondary'" :aria-pressed="loginRole === 'admin'" :disabled="busy" @click="switchLoginRole('admin')">管理员登录</button></div>
      <h2>{{ loginRole === 'admin' ? '管理员登录' : authMode === 'register' ? '创建你的工作台' : '用户登录' }}</h2>
      <p v-if="authReason" class="auth-reason" role="status">{{ authReason }}</p>
      <p>{{ loginRole === 'admin' ? '请使用管理员账号登录。' : '使用账号和密码，无需填写邮箱。' }}</p>
      <label v-if="authMode === 'register'">姓名<input v-model="account.name" autocomplete="name" required maxlength="80"></label>
      <label>账号<input v-model="account.username" type="text" autocomplete="username" required minlength="3" maxlength="254"></label>
      <label>密码<input v-model="account.password" type="password" :autocomplete="authMode === 'register' ? 'new-password' : 'current-password'" minlength="10" maxlength="128" required></label>
      <small>密码至少 10 位。</small>
      <button class="primary full" :disabled="busy">{{ authMode === 'register' ? '注册并进入' : '登录' }}</button>
      <button v-if="loginRole === 'student'" type="button" class="link full" :disabled="busy" @click="switchAuthMode(authMode === 'register' ? 'login' : 'register')">{{ authMode === 'register' ? '已有账号，去登录' : '没有账号，去注册' }}</button>
    </form>
  </main>
  <main v-else-if="!user" class="main guest-main"><GuestWorkspace :section="section" @navigate="navigate" @login="requestLogin" /></main>
  <main v-else-if="user.must_change_password" class="main"><form class="card" style="max-width:480px;margin:60px auto" @submit.prevent="changeTemporaryPassword"><h1>设置新密码</h1><p>临时密码需修改后才能使用工作台。</p><label>新密码<input v-model="newPassword" type="password" autocomplete="new-password" required minlength="10" maxlength="128" /></label><button class="primary" :disabled="busy">保存并继续</button></form></main>
  <div v-else class="layout">
    <main class="main">
      <JobMatchDetailPage v-if="targetMatchDetail" :detail="targetMatchDetail" @back="targetMatchDetail = null" />
      <div v-show="!targetMatchDetail">
      <AccountInfoPage v-if="section === 'account'" :user="user" @updated="user = $event" @back="navigate(user.is_admin ? 'admin' : 'overview')" />
      <PersonalInfoPage v-if="section === 'personal'" :user="user" @updated="user = $event" @back="navigate(user.is_admin ? 'admin' : 'overview')" />
      <div v-if="!user.is_admin" v-show="section === 'resume'">
        <div class="resume-workspace">
          <ProcessingIndicator v-if="showResumeUploadWait" card aria-label="简历解析等待" />
          <ResumeDiagnosisWorkspace v-if="section === 'resume' && resumeScreen === 'home' && displayedRow"
            :resume-id="displayedRow.id" :resume-options="resumeRowOptions" :version="displayedRow.version"
            :draft="manualDrafts.get(displayedRow.id)?.draft" :busy="busy" :model-configured="config.model_configured" :generate-profile="generateCareerProfile"
            @select-resume="displayedResumeId = $event" @saved="inlineResumeSaved" @match-resume="chooseVersion($event); navigate('recommend')" @target-added="targetAdded">
            <template #heading-actions="{ disabled }">
              <button class="secondary" type="button" :disabled="disabled" @click="newResume">上传简历</button>
            </template>
            <template #resume-actions="{ disabled }">
              <div v-if="resumeDeleteCandidate !== displayedRow.id" class="resume-actions">
                <button class="secondary" :aria-label="`完整编辑 ${displayedRow.name}`" :disabled="disabled" @click="openResume(displayedRow.id)">完整编辑</button>

                <button v-if="displayedRow.status === '已确认'" :id="`resume-delete-${displayedRow.id}`" class="danger" type="button"
                  :aria-label="`删除 ${displayedRow.name}`" :disabled="disabled" @click="requestResumeDeletion(displayedRow.id)">删除</button>
              </div>
            </template>
            <template #after-resume-header>
              <div v-if="resumeDeleteCandidate === displayedRow.id" class="resume-delete-confirm" role="group" :aria-label="`删除 ${displayedRow.name}确认`" @keydown.esc.prevent="cancelResumeDeletion">
                <strong>确认删除这份简历？</strong>
                <p>将删除原文件、全部版本及关联的画像、诊断、报告和面试记录，删除后无法恢复。</p>
                <div class="resume-actions">
                  <button :id="`cancel-resume-delete-${displayedRow.id}`" class="secondary" type="button" :disabled="busy" @click="cancelResumeDeletion">取消</button>
                  <button class="danger" type="button" :disabled="busy" @click="removeResume(displayedRow.id)">{{ busy ? '正在删除…' : '确认删除' }}</button>
                </div>
              </div>
            </template>
          </ResumeDiagnosisWorkspace>
          <ResumeOnboarding v-else-if="resumeScreen === 'entry' || (resumeScreen === 'home' && !resumeRows.length)" :busy="busy" :show-back="!!resumeRows.length" @upload="uploadFile" @manual="manualResume" @back="backResume" />
          <StructuredResumeEditor v-if="editorId && (manualEditor || editorResume?.filename)" v-show="resumeScreen === 'structured'" :key="editorId"
            :editor-id="editorId" :version="editorVersion" :manual="manualEditor" :back-label="resumeRows.length ? '返回列表' : '返回选择'"
            :expectation-conflict-revision="expectationConflictRevision" :active="section === 'resume' && resumeScreen === 'structured'" :busy="busy" :draft="resumeDraft"
            @update:draft="updateStructuredDraft" @complete="finishStructuredResume" @saved="expectationSaved" @back="backResume" />
          <ResumeDocument v-else-if="editorVersion" v-show="resumeScreen === 'legacy'" :key="editorVersion.id" :busy="busy" :version="editorVersion" :draft="resumeDraft"
            @update:draft="updateResumeDraft" @back="backResume" @save="saveResume" />
        </div>
      </div>
      <MaterialsWorkspace v-if="!user.is_admin && section === 'materials'" :resumes="resumes" />
      <JobExpectationWorkspace v-if="!user.is_admin" ref="expectationWorkspace" :key="expectationRevision" v-show="section === 'recommend'" :initial-expectation-id="savedExpectationId" :resumes="confirmedResumes" :version-id="versionId" :enabled="config.shared_jobs_enabled" :jobs="sharedJobs" :targets="jobs" @choose-version="chooseVersion" @target-added="targetAdded" @view-target="viewTarget" @match-target="showTargetMatch" @remove-target="removeTarget" />
      <template v-if="section === 'overview'">
        <section class="overview-workflow" aria-label="求职准备">
          <header class="overview-heading"><HomeIntroduction :name="user.name" @navigate="navigate" /><div class="dashboard-resume-stack"><div class="dashboard-resume"><ResumePaper :version="overviewVersion" :name="user.name" /><footer class="resume-stack-footer"><span>{{ overviewResume ? '我的简历 · 已保存' : '我的简历 · 待添加' }}</span><button class="link" @click="navigate('resume')">准备好，向前一步 ↗</button></footer></div></div></header>
          <div class="dashboard-strip"><span>简历准备</span><span>岗位探索</span><span>面试练习</span></div>
          <PreparationCards :target-count="jobs.length" @navigate="navigate" />
          <div class="overview-history-action"><button class="link" type="button" aria-label="历史记录" @click="navigate('history')">历史记录 →</button></div>
          <section class="dashboard-interview"><div><span class="section-kicker">模拟面试</span><h2>先练习，<br>再从容开口。</h2><p>围绕项目、实习与岗位专业能力，练习表达。</p><button class="link" @click="navigate('interview')">进入模拟面试 →</button></div><div class="dashboard-question"><div class="dashboard-question-title"><span class="journey-symbol">AI</span><strong>AI 面试官</strong></div><blockquote>请介绍一个你在项目中解决的关键问题。</blockquote><span class="dashboard-wave" aria-hidden="true">▁ ▃ ▅ ▂ ▆ ▃ ▁ ▄ ▂ ▅</span></div></section>
          <section v-if="reports.length" class="overview-reports" aria-label="最近匹配报告"><h2>最近匹配报告</h2><button v-for="report in reports.slice(0, 3)" :key="report.id" class="overview-report" type="button" @click="viewReport(report)"><span><strong>{{ report.job_snapshot.title }}</strong><small>{{ new Date(report.created_at).toLocaleString('zh-CN') }}</small></span><strong>{{ report.score }} 分</strong></button></section>
        </section>
      </template>
      <AdminWorkspace v-else-if="section === 'admin' && user.is_admin" />
      <template v-else-if="section === 'jobs'">
        <JobDetailPage v-if="targetDetails && targetDetailsJob" :job="targetDetailsJob" @back="targetDetails = null"><template #actions><button type="button" class="secondary" :disabled="busy" @click="showTargetMatch(targetDetails || undefined)">查看匹配度</button><button type="button" class="danger" :disabled="busy" @click="removeTarget(targetDetails)">删除岗位</button></template></JobDetailPage>
        <template v-else>
        <div class="heading"><div><h1>目标岗位</h1><p>{{ jobEditorOpen ? '核对岗位描述与要求，确认后用于匹配分析和面试。' : '管理已添加的目标岗位，查看详情与匹配度。' }}</p></div><button v-if="jobEditorOpen" type="button" class="secondary" :disabled="busy" @click="jobEditorOpen = false">返回目标岗位</button><button v-else type="button" class="primary" :disabled="busy" @click="browseRecommendedTargets">新增岗位</button></div>
        <TargetJobList v-if="!jobEditorOpen" :jobs="jobs" :disabled="busy" @details="targetDetails = $event" @match="showTargetMatch" @browse="browseRecommendedTargets" @remove="removeTarget" />
        <form v-if="jobEditorOpen && editingJob" class="card" @submit.prevent="saveJob(false)"><h2>编辑岗位</h2><p v-if="safeExternalUrl(editingJob?.source_url)" class="muted">岗位来源：<a :href="safeExternalUrl(editingJob.source_url)" target="_blank" rel="noopener noreferrer">查看原始岗位</a></p><p v-if="editingJob?.description_warning" class="note">{{ editingJob.description_warning }}</p><label>岗位名称<input v-model="jobDraft.title" required maxlength="120"></label><div class="form-row"><label>公司<input v-model="jobDraft.company" maxlength="120"></label><label>地点<input v-model="jobDraft.location" maxlength="120"></label></div><label>岗位描述 JD<textarea v-model="jobDraft.description" required maxlength="20000" rows="7" @input="jobDraft.requirements=[]" /></label>
          <h3 v-if="jobDraft.requirements.length">逐项核对要求</h3><div v-for="(req, index) in jobDraft.requirements" :key="index" class="requirement"><label>要求 {{ index+1 }}<input v-model="req.label" required maxlength="2000"></label><label>原文引用<textarea v-model="req.source" required maxlength="4000" rows="2" /></label><div class="actions"><label>分类<StyledSelect v-model="req.category" :label="`要求 ${index + 1} 分类`" :options="requirementCategoryOptions" /></label><label class="check"><input v-model="req.required" type="checkbox">必须满足</label><button type="button" class="link danger-text" @click="jobDraft.requirements.splice(index,1)">移除此要求</button></div></div>
          <div class="actions"><button class="secondary" :disabled="busy">{{ jobDraft.requirements.length ? '保存为待确认' : '提取岗位要求' }}</button><button v-if="jobDraft.requirements.length" type="button" class="primary" :disabled="busy" @click="saveJob(true)">确认岗位要求</button><button v-if="editingJob" type="button" class="danger" :disabled="busy" @click="removeJob">删除岗位</button></div>
        </form>
        </template>
      </template>
      <AiInterviewWorkspace :user-avatar="user?.avatar" :user-name="user?.name" v-else-if="section === 'interview' && (!interview || interview.interview_version === 'adaptive-v1')"
        :session="interview" :interviews="interviews" :resumes="confirmedResumes" :jobs="jobs" :version-id="versionId" :job-id="jobId"
        :model-configured="config.model_configured" @choose-version="chooseVersion" @choose-job="jobId = $event"
        @updated="interviewUpdated" @clear="interview = null" @open="interviewUpdated" @removed="removeInterview" />
      <template v-else-if="section === 'match' || section === 'interview'">
        <div class="heading"><div><h1>{{ section === 'match' ? '匹配分析' : '模拟面试' }}</h1><p>{{ section === 'match' ? '了解岗位要求与你的经历是否匹配。' : '根据岗位练习，最多 4 轮，自动保存进度。' }}</p></div></div>
        <div v-if="section === 'interview'" class="card input-panel"><label>简历版本<StyledSelect label="简历版本" v-model="versionId" :options="interviewResumeOptions" @change="chooseVersion(String($event))" /></label><label>目标岗位<StyledSelect label="目标岗位" v-model="jobId" :options="interviewJobOptions" /></label><label>分析方式<StyledSelect label="分析方式" v-model="mode" :options="analysisModeOptions" /></label><button class="primary" :disabled="busy || !interviewReady" @click="startInterview()">开始新面试</button><p v-if="!interviewReady" class="muted panel-hint">请选择一份已确认的简历和岗位 JD。</p></div>
        <template v-if="section === 'match'">
          <div v-if="match" class="report"><div class="card report-heading"><div><span class="pill">历史匹配报告</span><h2>{{ match.job_snapshot.title }} · {{ match.job_snapshot.company }}</h2><p>{{ match.resume_snapshot.name }} · v{{ match.resume_snapshot.number }} / 岗位 v{{ match.job_snapshot.revision }}</p><small>{{ new Date(match.created_at).toLocaleString() }}</small></div><div class="big-score">{{ match.score }}<small>/100 证据覆盖分</small></div></div><div class="split"><div class="card"><h2>维度得分</h2><div v-for="(score,key) in match.dimensions" :key="key" class="dimension"><span>{{ categoryName(String(key)) }}</span><strong>{{ score }}%</strong><div class="progress"><i :style="{ width: `${score}%` }" /></div></div><p>已明确判断的要求占 {{ match.coverage }}%。信息不足不计分，也不代表能力缺失。</p><h3>岗位差距建议</h3><p v-for="suggestion in match.diagnosis.suggestions" :key="suggestion">{{ suggestion }}</p><div class="actions"><button class="secondary" :disabled="busy" @click="download(`/reports/${match.id}/export`, '职途领航-匹配报告.json')">导出匹配报告</button></div></div><div class="card"><h2>逐项判断</h2><div v-for="(item,index) in match.items" :key="index" class="item"><div><strong>{{ item.requirement }}</strong><p>{{ item.explanation }}</p><blockquote>岗位：{{ item.job_evidence }}</blockquote><blockquote>简历：{{ item.resume_evidence || '未找到可引用证据' }}</blockquote></div><span class="pill" :class="item.status === '满足' ? 'green' : 'amber'">{{ item.status }}</span></div></div></div></div><div v-else class="card empty">暂无历史匹配报告。</div>
        </template>
        <template v-else>
          <div v-if="interview" class="split"><div class="card"><span class="pill">{{ statusName(interview.status) }} · {{ interview.engine === 'rules' ? '面试练习' : '模型面试' }}</span><h2 class="question">{{ interview.job_snapshot.title }}</h2><p>简历：{{ interview.resume_snapshot.name }} · v{{ interview.resume_snapshot.number }}</p><form v-if="interview.status === 'active'" @submit.prevent="submitAnswer"><p>第 {{ interview.question_index+1 }} / {{ interview.questions.length }} 题</p><h3>{{ interview.questions[interview.question_index] }}</h3><label>你的回答<textarea v-model="answer" rows="8" required maxlength="10000" /></label><button class="primary" :disabled="busy || !answer.trim()">提交回答</button></form><template v-else><h3>本轮已完成</h3><p>表达线索得分均值：{{ interview.summary?.average }} / 100</p><p>请结合实际能力和人工反馈复盘，这不是招聘评价。</p><p v-for="s in interview.summary?.suggestions" :key="s">{{ s }}</p></template><button class="secondary export-interview" :disabled="busy" @click="download(`/interviews/${interview.id}/export`, '职途领航-面试复盘.json')">导出面试复盘</button></div><div class="card"><h2>回答与反馈</h2><p v-if="!interview.turns.length" class="muted">提交回答后查看反馈，刷新后可继续练习。</p><div v-for="(t,index) in interview.turns" :key="index" class="feedback"><h3>{{ index+1 }}. {{ t.question }}</h3><p class="answer-text">{{ t.answer }}</p><strong>表达线索 {{ t.feedback?.score }} / 100</strong><small>结构 {{ t.feedback?.clarity }}/4 · 方法 {{ t.feedback?.method }}/4 · 结果 {{ t.feedback?.result }}/4</small><blockquote>回答依据：{{ t.feedback?.evidence }}</blockquote><p>{{ t.feedback?.suggestion }}</p></div></div></div><div v-else class="card empty">选择已确认的简历和岗位，开始一轮练习。</div>
        </template>
      </template>
      <template v-else-if="section === 'history'">
        <div class="heading"><div><h1>历史记录</h1><p>查看简历版本、匹配报告和面试记录。</p></div><button class="secondary" :disabled="busy" @click="run(load)">刷新记录</button></div>
        <ResumeVersionHistory :resumes="resumes" :busy="busy" @edit="editHistoricalVersion" @remove="removeResume($event.id, 'history')" />
        <div class="split"><div class="card"><h2>匹配报告</h2><p v-if="!reports.length" class="empty">暂无报告</p><button v-for="r in reports" :key="r.id" class="job" @click="viewReport(r)"><span><strong>{{ r.job_snapshot.title }} · {{ r.score }} 分</strong><small>{{ new Date(r.created_at).toLocaleString() }} · {{ r.engine === 'rules' ? '文本证据匹配' : 'AI 辅助分析' }}</small></span><span>查看 →</span></button></div><div class="card"><h2>面试练习</h2><p v-if="!interviews.length" class="empty">暂无面试</p><button v-for="i in interviews" :key="i.id" class="job" @click="interview=i; section='interview'; answer=''"><span><strong>{{ i.job_snapshot.title }}</strong><small>{{ i.turns.length }} 轮已保存 · {{ statusName(i.status) }}</small></span><span>继续 / 复盘 →</span></button></div></div>
        <div class="account-settings"><span class="muted">{{ user.username }} · 数据会保留至你主动删除。</span><button class="link danger-text" :disabled="busy" @click="removeAccount">删除账号及全部数据</button></div>
      </template>
      </div>
      <dialog :open="!!targetMatchSelection" aria-label="选择匹配简历"><form @submit.prevent="calculateTargetMatch"><h2>选择简历</h2><StyledSelect label="已保存简历" v-model="versionId" :options="confirmedResumes.flatMap(r => r.versions.map(v => ({value:v.id,label:v.name})))" /><div class="actions"><button type="button" class="secondary" :disabled="busy" @click="targetMatchSelection=null">返回</button><button class="primary" :disabled="busy || !versionId">{{ busy ? '匹配中…' : '开始匹配' }}</button></div></form></dialog>
    </main>
  </div>
  <footer class="site-footer"><div><strong>职途领航</strong><span>为下一步做好准备。</span></div><span>简历 · 岗位 · 模拟面试</span></footer>
</template>

<style scoped>
.resume-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.resume-actions button { white-space: nowrap; }
.resume-delete-confirm { margin-top: 20px; padding: 16px; border: 1px solid #f1d4d7; border-radius: 10px; background: #fff6f6; }
.resume-delete-confirm strong { color: #a82c36; }
.resume-delete-confirm p { margin: 8px 0 16px; font-size: 15px; line-height: 1.7; }
.resume-delete-confirm .resume-actions { justify-content: flex-end; }

</style>

<style scoped>
.brand-owl{object-fit:contain;flex-shrink:0}
</style>
