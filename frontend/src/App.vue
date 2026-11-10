<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, json, canAnalyze, canStartInterview, currentVersion, categoryName, statusName } from './api'
import type { User, Resume, Version, Job, Report, Interview, SharedJob, ResumeDraft, JobExpectation } from './api'
import { clone, emptyContent, hasExpectationFilters, hasResumeContent } from './resumeContent'
import JobExpectationWorkspace from './JobExpectationWorkspace.vue'
import AiInterviewWorkspace from './AiInterviewWorkspace.vue'
import ResumeOnboarding from './ResumeOnboarding.vue'
import ResumeUploadWait from './ResumeUploadWait.vue'
import ResumeDocument from './ResumeDocument.vue'
import StructuredResumeEditor from './StructuredResumeEditor.vue'
import ResumeVersionHistory from './ResumeVersionHistory.vue'
import MaterialsWorkspace from './MaterialsWorkspace.vue'
import TargetJobList from './TargetJobList.vue'
import JobDetailPage from './JobDetailPage.vue'
import ResumeDiagnosisWorkspace from './ResumeDiagnosisWorkspace.vue'
import GuestWorkspace from './GuestWorkspace.vue'

const user = ref<User | null>(null)
const authMode = ref<'login' | 'register'>('login')
const loginRole = ref<'student' | 'admin'>('student')
const loginAccount = ref({ username: '', password: '', name: '' })
const registrationAccount = ref({ username: '', password: '', name: '' })
const account = computed(() => authMode.value === 'register' ? registrationAccount.value : loginAccount.value)
const destinations = ['overview', 'resume', 'materials', 'recommend', 'jobs', 'diagnosis', 'interview', 'history', 'admin']
const urlSection = new URLSearchParams(location.search).get('section') || ''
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
  const destination = query.get('section') || 'overview'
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
const jobs = ref<Job[]>([])
const reports = ref<Report[]>([])
const interviews = ref<Interview[]>([])
const adminJobs = ref<SharedJob[]>([])
const sharedJobs = ref<SharedJob[]>([])
const adminDraft = ref<SharedJob | null>(null)
const adminSearch = ref('')
const adminStatus = ref('all')
const adminPage = ref(1)
const filteredAdminJobs = computed(() => adminJobs.value.filter(job =>
  (adminStatus.value === 'all' || job.status === adminStatus.value) &&
  `${job.title} ${job.company} ${job.location}`.toLowerCase().includes(adminSearch.value.trim().toLowerCase())))
const adminPages = computed(() => Math.max(1, Math.ceil(filteredAdminJobs.value.length / 25)))
const visibleAdminJobs = computed(() => filteredAdminJobs.value.slice((adminPage.value - 1) * 25, adminPage.value * 25))
watch([adminSearch, adminStatus], () => { adminPage.value = 1 })
watch(adminPages, pages => { adminPage.value = Math.min(adminPage.value, pages) })
const versionId = ref('')
const jobId = ref('')
const version = computed(() => currentVersion(resumes.value, versionId.value))
const overviewResume = computed(() => resumes.value.find(item => item.versions.some(v => v.status === 'confirmed')) || resumes.value[0])
const overviewContent = computed(() => overviewResume.value?.versions.filter(v => v.status === 'confirmed').sort((a, b) => b.number - a.number)[0]?.content)
const overviewSections = computed(() => ([
  { label: '教育经历', entries: overviewContent.value?.education },
  { label: '项目经历', entries: overviewContent.value?.projects },
  { label: '工作 / 实习经历', entries: overviewContent.value?.work },
  { label: '专业技能', entries: overviewContent.value?.skills },
]).map(section => ({ label: section.label, text: section.entries?.map(entry => [entry.title, entry.organization, entry.role, entry.major, entry.description].filter(Boolean).join(' · ')).filter(Boolean).join('；') || '尚未填写' })))
const confirmedResumes = computed(() => resumes.value
  .map(resume => ({ ...resume, versions: resume.versions.filter(item => item.status === 'confirmed' && item.text?.trim()) }))
  .filter(resume => resume.versions.length))
const confirmedResumeCount = computed(() => confirmedResumes.value.reduce((count, resume) => count + resume.versions.length, 0))
const overviewSteps = computed(() => {
  const complete = [confirmedResumeCount.value > 0, jobs.value.length > 0, interviews.value.some(interview => interview.status === 'completed')]
  const current = complete.indexOf(false)
  return [
    { id: 'resume', title: '完善简历', detail: confirmedResumeCount.value ? `${confirmedResumeCount.value} 个已保存版本` : '上传或录入一份简历', action: confirmedResumeCount.value ? '查看简历诊断' : '添加简历', section: confirmedResumeCount.value ? 'diagnosis' : 'resume' },
    { id: 'jobs', title: '查找岗位', detail: jobs.value.length ? `${jobs.value.length} 个目标岗位` : '设置求职期望，浏览并筛选岗位', action: jobs.value.length ? '查看目标岗位' : '浏览岗位推荐', section: jobs.value.length ? 'jobs' : 'recommend' },
    { id: 'interview', title: '模拟面试', detail: interviews.value.length ? `${interviews.value.length} 场练习记录` : '用已保存的简历和目标岗位开始练习', action: '进入模拟面试', section: 'interview' },
  ].map((step, index) => ({ ...step, complete: complete[index], current: current === index }))
})
const overviewCompleteCount = computed(() => overviewSteps.value.filter(step => step.complete).length)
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
watch([section, resumeScreen], () => { resumeDeleteCandidate.value = '' })
function latestVersion(resume: Resume) {
  return resume.versions.filter(item => item.status !== 'parse_failed').reduce<Version | undefined>((latest, item) => !latest || item.number > latest.number ? item : latest, undefined)
}
const resumeRows = computed(() => {
  const saved = resumes.value.flatMap(item => {
    const version = latestVersion(item)
    return version ? [{ id: item.id, name: version.name, status: statusName(version.status), updatedAt: version.created_at || '' }] : []
  })
  const drafts = [...manualDrafts.value].map(([id, entry]) => ({ id, name: entry.draft.name.trim() || '我的简历', status: '未保存', updatedAt: entry.updatedAt }))
  return [...drafts, ...saved].sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0))
})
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
  loginAccount.value.password = ''; registrationAccount.value.password = ''
  if (destination === 'resume') backResume()
  section.value = destination
  if (push) updateLocation()
}
function openResume(id: string) {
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
function openResumeDiagnosis(id: string) {
  const item = resumes.value.find(resume => resume.id === id)
  const saved = item && latestVersion(item)
  if (!saved?.text?.trim()) return
  chooseVersion(saved.id)
  section.value = 'diagnosis'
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
const nav = computed(() => user.value?.is_admin ? [{ key: 'admin', label: '岗位审核' }] : [{ key: 'overview', label: '总览' }, { key: 'resume', label: '我的简历' }, { key: 'materials', label: '就业材料' }, { key: 'recommend', label: '岗位推荐' }, { key: 'jobs', label: '目标岗位' }, { key: 'diagnosis', label: '简历诊断' }, { key: 'interview', label: '模拟面试' }])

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
  if (user.value?.is_admin) {
    section.value = 'admin'
    adminJobs.value = await api<SharedJob[]>('/admin/jobs')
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
  adminJobs.value = []; adminDraft.value = null
  sharedJobs.value = []
  chooseVersion(''); chooseEditor(''); jobId.value = ''; match.value = null; interview.value = null
  editingJob.value = null; targetDetails.value = null; jobEditorOpen.value = false; answer.value = ''; section.value = 'overview'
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
function removeAccount() {
  if (!window.confirm('永久删除账号、所有简历原文件、岗位和报告？此操作无法恢复。')) return
  return run(async () => { await api('/auth/account', json('DELETE')); user.value = null; reset(); authVisible.value = false; updateLocation() })
}
function uploadFile(file: File) {
  return run(async () => {
    if (!/\.(pdf|docx?|txt|png|jpe?g)$/i.test(file.name)) throw new Error('请选择 DOC、DOCX、PDF、TXT、PNG 或 JPEG 文件。')
    if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('文件不能为空，且不得超过 5 MB。')
    const origin = resumeScreen.value
    const form = new FormData(); form.append('file', file); form.append('name', file.name.replace(/\.[^.]+$/, ''))
    const waitTimer = window.setTimeout(() => { showResumeUploadWait.value = true }, 300)
    try {
      const result = await api<Resume>('/resumes', { method: 'POST', body: form })
      const initialVersion = result.versions[0]
      resumes.value = [result, ...resumes.value]
      syncSelectedVersion()
      if (section.value === 'resume' && resumeScreen.value === origin) {
        chooseEditor(initialVersion?.id || '')
        resumeScreen.value = 'structured'
      }
      notice.value = initialVersion?.auto_saved ? '简历已自动保存，可继续核对和修改。' : '简历已解析，请核对内容并补充求职期望。'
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
    chooseEditor(''); chooseVersion(result.version.id); backResume()
    expectationSaved('all')
    notice.value = '简历已保存。'
  })
}
function saveResume() { return run(async () => {
  const previousId = editorVersionId.value
  if (!previousId) return
  const payload = { name: resumeDraft.value.name, text: resumeDraft.value.text }
  const saved = await api<Version>(`/resume-versions/${previousId}`, json('PATCH', payload))
  await load()
  if (editorVersionId.value !== previousId) return
  resumeDrafts.delete(previousId)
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
function showTargetMatch() { notice.value = '匹配度功能开发中，暂未计算简历匹配度。' }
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
function refreshAdmin() { return run(async () => {
  adminJobs.value = await api<SharedJob[]>('/admin/jobs')
}) }
async function editSharedJob(job: SharedJob) {
  adminDraft.value = { ...job }
  await nextTick()
  if (window.matchMedia('(max-width: 760px)').matches) document.getElementById('admin-review-form')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
function updateSharedStatus(job: SharedJob, status: SharedJob['status']) { return run(async () => {
  const updated = await api<SharedJob>(`/admin/jobs/${job.id}`, json('PATCH', { ...job, status }))
  adminJobs.value = adminJobs.value.map(item => item.id === job.id ? updated : item)
  if (adminDraft.value?.id === job.id) adminDraft.value = updated
}) }
function saveSharedJob() { return run(async () => {
  if (!adminDraft.value) return
  const updated = await api<SharedJob>(`/admin/jobs/${adminDraft.value.id}`, json('PATCH', adminDraft.value))
  adminJobs.value = adminJobs.value.map(item => item.id === updated.id ? updated : item)
  adminDraft.value = updated; notice.value = '岗位修改已保存。'
}) }
onMounted(async () => {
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
</script>

<template>
  <header class="topbar">
    <button class="brand" type="button" @click="navigate(user?.is_admin ? 'admin' : 'overview')"><span class="brand-mark">↗</span>职途领航</button>
    <nav class="top-navigation" :class="{ expanded: menuOpen }" aria-label="主导航"><button v-for="item in nav" :key="item.key" type="button" :disabled="initializing || busy" :class="{ active: section === item.key && !authVisible }" :aria-current="section === item.key && !authVisible ? 'page' : undefined" @click="navigate(item.key)">{{ item.label }}</button></nav>
    <div class="user"><template v-if="user"><span class="user-avatar" aria-hidden="true">{{ user.name.slice(0, 1) }}</span><span class="user-name">{{ user.name }}</span><button class="link logout-link" :disabled="busy || initializing" @click="logout">退出登录</button></template><button v-else type="button" class="avatar-login" aria-label="头像，登录账号" :disabled="initializing || busy" @click="requestLogin('登录你的职途领航账号')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/></svg></button><button type="button" class="mobile-menu" aria-label="展开主导航" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">☰</button></div>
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
  <div v-else class="layout">
    <main class="main">
      <div v-if="!user.is_admin" v-show="section === 'resume'">
        <div class="resume-workspace">
          <ResumeUploadWait v-if="showResumeUploadWait" />
          <section v-else-if="resumeScreen === 'home' && resumeRows.length" class="card resume-list" aria-label="简历列表">
            <div class="resume-list-heading"><div><span class="section-kicker">我的经历</span><h1>我的简历</h1></div><button class="primary" type="button" :disabled="busy" @click="newResume">新增</button></div>
            <ul class="resume-list-items">
              <li v-for="item in resumeRows" :key="item.id" class="resume-list-item">
                <span class="resume-sheet-icon" aria-hidden="true">▤</span>
                <button class="resume-list-open" type="button" :aria-label="`打开 ${item.name}`" :disabled="busy" @click="openResume(item.id)">
                  <strong>{{ item.name }}</strong><time v-if="item.updatedAt" :datetime="item.updatedAt">{{ new Date(item.updatedAt).toLocaleString('zh-CN') }}</time>
                </button>
                <div v-if="item.status === '已确认' && resumeDeleteCandidate !== item.id" class="resume-list-actions">
                  <button class="secondary" type="button" :aria-label="`修改 ${item.name}`" :disabled="busy" @click="openResume(item.id)">修改</button>
                  <button :id="`resume-delete-${item.id}`" class="danger" type="button" :aria-label="`删除 ${item.name}`" :disabled="busy" @click="requestResumeDeletion(item.id)">删除</button>
                  <button class="secondary" type="button" :aria-label="`简历诊断 ${item.name}`" :disabled="busy" @click="openResumeDiagnosis(item.id)">简历诊断</button>
                </div>
                <span v-else-if="item.status !== '已确认'" class="pill">{{ item.status }}</span>
                <div v-if="resumeDeleteCandidate === item.id" class="resume-delete-confirm" role="group" :aria-label="`删除 ${item.name}确认`" @keydown.esc.prevent="cancelResumeDeletion">
                  <strong>确认删除这份简历？</strong>
                  <p>将删除原文件、全部版本及关联的诊断、报告和面试记录，删除后无法恢复。</p>
                  <div class="resume-list-actions">
                    <button :id="`cancel-resume-delete-${item.id}`" class="secondary" type="button" :disabled="busy" @click="cancelResumeDeletion">取消</button>
                    <button class="danger" type="button" :disabled="busy" @click="removeResume(item.id)">{{ busy ? '正在删除…' : '确认删除' }}</button>
                  </div>
                </div>
              </li>
            </ul>
          </section>
          <ResumeOnboarding v-else-if="resumeScreen === 'entry' || (resumeScreen === 'home' && !resumeRows.length)" :busy="busy" :show-back="!!resumeRows.length" @upload="uploadFile" @manual="manualResume" @back="backResume" />
          <StructuredResumeEditor v-if="editorId && (manualEditor || editorResume?.filename)" v-show="resumeScreen === 'structured'" :key="editorId"
            :editor-id="editorId" :version="editorVersion" :manual="manualEditor" :back-label="resumeRows.length ? '返回列表' : '返回选择'"
            :expectation-conflict-revision="expectationConflictRevision" :active="section === 'resume' && resumeScreen === 'structured'" :busy="busy" :draft="resumeDraft"
            @update:draft="updateStructuredDraft" @complete="finishStructuredResume" @saved="expectationSaved" @back="backResume" />
          <ResumeDocument v-else-if="editorVersion" v-show="resumeScreen === 'legacy'" :key="editorVersion.id" :busy="busy" :version="editorVersion" :draft="resumeDraft"
            @update:draft="updateResumeDraft" @back="backResume" @save="saveResume" />
        </div>
      </div>
      <MaterialsWorkspace v-if="!user.is_admin && section === 'materials'" />
      <JobExpectationWorkspace v-if="!user.is_admin" ref="expectationWorkspace" :key="expectationRevision" v-show="section === 'recommend'" :initial-expectation-id="savedExpectationId" :resumes="resumes" :version-id="versionId" :enabled="config.shared_jobs_enabled" :jobs="sharedJobs" :targets="jobs" @choose-version="chooseVersion" @target-added="targetAdded" @view-target="viewTarget" />
      <template v-if="section === 'overview'">
        <section class="overview-workflow" aria-label="求职准备">
          <header class="overview-heading"><div><span class="overview-eyebrow">职途领航 · 求职成长平台</span><h1>{{ user.name }}，<br>从这里继续</h1><p>整理简历，发现机会，为下一次面试做好准备。</p><div class="actions"><button class="primary" @click="navigate('recommend')">发现适合的岗位 →</button><button class="link" @click="navigate('resume')">管理我的简历</button></div></div><div class="dashboard-resume"><div class="dashboard-resume-header"><div><strong>{{ overviewResume?.name || '我的简历' }}</strong><small>简历内容概览</small></div><span class="pill">{{ overviewResume ? '已保存' : '待添加' }}</span></div><div v-for="item in overviewSections" :key="item.label" class="dashboard-resume-section"><b>{{ item.label }}</b><p>{{ item.text }}</p></div><button class="link" @click="navigate('resume')">{{ overviewResume ? '查看我的简历' : '添加我的简历' }} →</button></div></header>
          <div class="dashboard-strip"><span>简历准备</span><span>岗位探索</span><span>面试练习</span></div>
          <div class="dashboard-section-heading"><div><span class="section-kicker">求职准备</span><h2>每一步，都有方向。</h2></div><div class="overview-progress"><strong>{{ overviewCompleteCount }} / 3</strong><span>已完成</span><button class="secondary" type="button" @click="navigate('history')">历史记录</button></div></div>
          <ol class="overview-steps">
            <li v-for="(step, index) in overviewSteps" :key="step.id" class="overview-step" :class="{ complete: step.complete, current: step.current }">
              <span class="overview-step-number" aria-hidden="true">{{ step.complete ? '✓' : `0${index + 1}` }}</span>
              <div class="overview-step-copy"><div class="overview-step-title"><h2>{{ step.title }}</h2><span>{{ step.complete ? '已完成' : step.current ? '下一步' : '待开始' }}</span></div><p>{{ step.detail }}</p></div>
              <button class="secondary" type="button" @click="section = step.section">{{ step.action }}<span aria-hidden="true"> →</span></button>
            </li>
          </ol>
          <section class="dashboard-interview"><div><span class="section-kicker">模拟面试</span><h2>先练习，<br>再从容开口。</h2><p>围绕项目、实习与岗位专业能力，练习表达。</p><button class="link" @click="navigate('interview')">进入模拟面试 →</button></div><div class="dashboard-question"><div class="dashboard-question-title"><span class="journey-symbol">AI</span><strong>AI 面试官</strong></div><blockquote>请介绍一个你在项目中解决的关键问题。</blockquote><span class="dashboard-wave" aria-hidden="true">▁ ▃ ▅ ▂ ▆ ▃ ▁ ▄ ▂ ▅</span></div></section>
          <section v-if="reports.length" class="overview-reports" aria-label="最近匹配报告"><h2>最近匹配报告</h2><button v-for="report in reports.slice(0, 3)" :key="report.id" class="overview-report" type="button" @click="viewReport(report)"><span><strong>{{ report.job_snapshot.title }}</strong><small>{{ new Date(report.created_at).toLocaleString('zh-CN') }}</small></span><strong>{{ report.score }} 分</strong></button></section>
        </section>
      </template>
      <template v-else-if="section === 'admin' && user.is_admin">
        <div class="heading"><div><h1>岗位审核</h1><p>核对岗位内容，审核通过、退回或停用。</p></div><button class="secondary" :disabled="busy" @click="refreshAdmin">刷新</button></div>
        <div class="admin-layout"><div class="card"><h2>共享岗位（{{ adminJobs.length }}）</h2><label>搜索岗位<input v-model="adminSearch" placeholder="岗位、单位或城市"></label><label>审核状态<select v-model="adminStatus"><option value="all">全部</option><option value="published">审核通过</option><option value="needs_review">待审核</option><option value="inactive">已停用</option></select></label><p class="muted">符合条件 {{ filteredAdminJobs.length }} 条</p><div v-if="!filteredAdminJobs.length" class="empty">没有符合条件的岗位。</div><div class="admin-job-list"><button v-for="job in visibleAdminJobs" :key="job.id" class="job admin-job" :class="{ selected: adminDraft?.id === job.id }" @click="editSharedJob(job)"><span><strong>{{ job.title }}</strong><small>{{ job.company }} · {{ job.location || '地点待确认' }} · {{ job.source }}</small></span><span class="pill" :class="job.status === 'published' ? 'green' : 'amber'">{{ job.status === 'published' ? '审核通过' : job.status === 'inactive' ? '已停用' : '待审核' }}</span></button></div>
          <div class="actions"><button class="secondary" :disabled="adminPage <= 1" @click="adminPage--">上一页</button><span>{{ adminPage }} / {{ adminPages }}</span><button class="secondary" :disabled="adminPage >= adminPages" @click="adminPage++">下一页</button></div></div>
          <form v-if="adminDraft" id="admin-review-form" class="card" @submit.prevent="saveSharedJob"><h2>核对与审核</h2><label>岗位名称<input v-model="adminDraft.title" required maxlength="120"></label><label>单位<input v-model="adminDraft.company" maxlength="120"></label><div class="form-row"><label>地点<input v-model="adminDraft.location" maxlength="120"></label><label>薪资<input v-model="adminDraft.salary" maxlength="120"></label></div><label>岗位类型<select v-model="adminDraft.category"><option value="full_time">全职</option><option value="internship">实习</option><option value="part_time">兼职</option><option value="unspecified">不限</option><option value="unknown">未提供</option></select></label><label>学历要求<input v-model="adminDraft.education" maxlength="300"></label><label>专业要求<input v-model="adminDraft.major" maxlength="500"></label><label>JD<textarea v-model="adminDraft.description" required maxlength="20000" rows="12"></textarea></label><div class="form-row"><label>行业类别<input v-model="adminDraft.industry" maxlength="200"></label><label>职能类别<input v-model="adminDraft.job_function" maxlength="200"></label></div><label>经验要求<input v-model="adminDraft.experience" maxlength="200"></label><label>原始来源<input v-model="adminDraft.source_url" required type="url"></label><p class="muted">审核方式：{{ adminDraft.review_method === 'initial_batch_default' ? '首次导入默认通过' : adminDraft.review_method === 'manual' ? '人工审核' : '待核对' }} · 解析质量：{{ adminDraft.description_quality }} · 最近核验：{{ adminDraft.last_checked_at || '未知' }}</p><div class="actions"><button class="secondary" :disabled="busy">保存修改</button><button type="button" class="primary" :disabled="busy" @click="updateSharedStatus(adminDraft, 'published')">审核通过</button><button type="button" class="secondary" :disabled="busy" @click="updateSharedStatus(adminDraft, 'needs_review')">退回待审核</button><button type="button" class="danger" :disabled="busy" @click="updateSharedStatus(adminDraft, 'inactive')">停用</button></div></form></div>
      </template>
      <template v-else-if="section === 'jobs'">
        <JobDetailPage v-if="targetDetails && targetDetailsJob" :job="targetDetailsJob" @back="targetDetails = null"><template #actions><button type="button" class="secondary" :disabled="busy" @click="showTargetMatch">查看匹配度</button><button type="button" class="danger" :disabled="busy" @click="removeTarget(targetDetails)">删除岗位</button></template></JobDetailPage>
        <template v-else>
        <div class="heading"><div><h1>目标岗位</h1><p>{{ jobEditorOpen ? '核对岗位描述与要求，确认后用于匹配分析和面试。' : '管理已添加的目标岗位，查看详情与匹配度。' }}</p></div><button v-if="jobEditorOpen" type="button" class="secondary" :disabled="busy" @click="jobEditorOpen = false">返回目标岗位</button><button v-else type="button" class="primary" :disabled="busy" @click="browseRecommendedTargets">新增岗位</button></div>
        <TargetJobList v-if="!jobEditorOpen" :jobs="jobs" :disabled="busy" @details="targetDetails = $event" @match="showTargetMatch" @browse="browseRecommendedTargets" />
        <form v-if="jobEditorOpen && editingJob" class="card" @submit.prevent="saveJob(false)"><h2>编辑岗位</h2><p v-if="editingJob?.source_url" class="muted">岗位来源：<a :href="editingJob.source_url" target="_blank" rel="noopener noreferrer">查看原始岗位</a></p><p v-if="editingJob?.description_warning" class="note">{{ editingJob.description_warning }}</p><label>岗位名称<input v-model="jobDraft.title" required maxlength="120"></label><div class="form-row"><label>公司<input v-model="jobDraft.company" maxlength="120"></label><label>地点<input v-model="jobDraft.location" maxlength="120"></label></div><label>岗位描述 JD<textarea v-model="jobDraft.description" required maxlength="20000" rows="7" @input="jobDraft.requirements=[]" /></label>
          <h3 v-if="jobDraft.requirements.length">逐项核对要求</h3><div v-for="(req, index) in jobDraft.requirements" :key="index" class="requirement"><label>要求 {{ index+1 }}<input v-model="req.label" required maxlength="2000"></label><label>原文引用<textarea v-model="req.source" required maxlength="4000" rows="2" /></label><div class="actions"><label>分类<select v-model="req.category"><option value="skill">技能与职责</option><option value="experience">经验</option><option value="education">学历</option><option value="other">其他</option></select></label><label class="check"><input v-model="req.required" type="checkbox">必须满足</label><button type="button" class="link danger-text" @click="jobDraft.requirements.splice(index,1)">移除此要求</button></div></div>
          <div class="actions"><button class="secondary" :disabled="busy">{{ jobDraft.requirements.length ? '保存为待确认' : '提取岗位要求' }}</button><button v-if="jobDraft.requirements.length" type="button" class="primary" :disabled="busy" @click="saveJob(true)">确认岗位要求</button><button v-if="editingJob" type="button" class="danger" :disabled="busy" @click="removeJob">删除岗位</button></div>
        </form>
        </template>
      </template>
      <AiInterviewWorkspace v-else-if="section === 'interview' && (!interview || interview.interview_version === 'adaptive-v1')"
        :session="interview" :interviews="interviews" :resumes="confirmedResumes" :jobs="jobs" :version-id="versionId" :job-id="jobId"
        :model-configured="config.model_configured" @choose-version="chooseVersion" @choose-job="jobId = $event"
        @updated="interviewUpdated" @clear="interview = null" @open="interviewUpdated" @removed="removeInterview" />
      <template v-else-if="section === 'match' || section === 'interview'">
        <div class="heading"><div><h1>{{ section === 'match' ? '匹配分析' : '模拟面试' }}</h1><p>{{ section === 'match' ? '了解岗位要求与你的经历是否匹配。' : '根据岗位练习，最多 4 轮，自动保存进度。' }}</p></div></div>
        <div v-if="section === 'interview'" class="card input-panel"><label>简历版本<select v-model="versionId" @change="chooseVersion(versionId)"><option value="">请选择</option><optgroup v-for="r in confirmedResumes" :key="r.id" :label="r.name"><option v-for="v in r.versions" :key="v.id" :value="v.id">v{{ v.number }} · {{ v.name }}</option></optgroup></select></label><label>目标岗位<select v-model="jobId"><option value="">请选择</option><option v-for="j in jobs" :key="j.id" :value="j.id">{{ j.title }} · {{ statusName(j.status) }}</option></select></label><label>分析方式<select v-model="mode"><option value="rules">文本证据匹配</option><option value="model" :disabled="!config.model_configured">AI 辅助分析{{ !config.model_configured ? '（暂不可用）' : '' }}</option></select></label><button class="primary" :disabled="busy || !interviewReady" @click="startInterview()">开始新面试</button><p v-if="!interviewReady" class="muted panel-hint">请选择一份已确认的简历和岗位 JD。</p></div>
        <template v-if="section === 'match'">
          <div v-if="match" class="report"><div class="card report-heading"><div><span class="pill">历史匹配报告</span><h2>{{ match.job_snapshot.title }} · {{ match.job_snapshot.company }}</h2><p>{{ match.resume_snapshot.name }} · v{{ match.resume_snapshot.number }} / 岗位 v{{ match.job_snapshot.revision }}</p><small>{{ new Date(match.created_at).toLocaleString() }}</small></div><div class="big-score">{{ match.score }}<small>/100 证据覆盖分</small></div></div><div class="split"><div class="card"><h2>维度得分</h2><div v-for="(score,key) in match.dimensions" :key="key" class="dimension"><span>{{ categoryName(String(key)) }}</span><strong>{{ score }}%</strong><div class="progress"><i :style="{ width: `${score}%` }" /></div></div><p>已明确判断的要求占 {{ match.coverage }}%。信息不足不计分，也不代表能力缺失。</p><h3>岗位差距建议</h3><p v-for="suggestion in match.diagnosis.suggestions" :key="suggestion">{{ suggestion }}</p><div class="actions"><button class="secondary" :disabled="busy" @click="download(`/reports/${match.id}/export`, '职途领航-匹配报告.json')">导出匹配报告</button></div></div><div class="card"><h2>逐项判断</h2><div v-for="(item,index) in match.items" :key="index" class="item"><div><strong>{{ item.requirement }}</strong><p>{{ item.explanation }}</p><blockquote>岗位：{{ item.job_evidence }}</blockquote><blockquote>简历：{{ item.resume_evidence || '未找到可引用证据' }}</blockquote></div><span class="pill" :class="item.status === '满足' ? 'green' : 'amber'">{{ item.status }}</span></div></div></div></div><div v-else class="card empty">暂无历史匹配报告。</div>
        </template>
        <template v-else>
          <div v-if="interview" class="split"><div class="card"><span class="pill">{{ statusName(interview.status) }} · {{ interview.engine === 'rules' ? '面试练习' : '模型面试' }}</span><h2 class="question">{{ interview.job_snapshot.title }}</h2><p>简历：{{ interview.resume_snapshot.name }} · v{{ interview.resume_snapshot.number }}</p><form v-if="interview.status === 'active'" @submit.prevent="submitAnswer"><p>第 {{ interview.question_index+1 }} / {{ interview.questions.length }} 题</p><h3>{{ interview.questions[interview.question_index] }}</h3><label>你的回答<textarea v-model="answer" rows="8" required maxlength="10000" /></label><button class="primary" :disabled="busy || !answer.trim()">提交回答</button></form><template v-else><h3>本轮已完成</h3><p>表达线索得分均值：{{ interview.summary?.average }} / 100</p><p>请结合实际能力和人工反馈复盘，这不是招聘评价。</p><p v-for="s in interview.summary?.suggestions" :key="s">{{ s }}</p></template><button class="secondary export-interview" :disabled="busy" @click="download(`/interviews/${interview.id}/export`, '职途领航-面试复盘.json')">导出面试复盘</button></div><div class="card"><h2>回答与反馈</h2><p v-if="!interview.turns.length" class="muted">提交回答后查看反馈，刷新后可继续练习。</p><div v-for="(t,index) in interview.turns" :key="index" class="feedback"><h3>{{ index+1 }}. {{ t.question }}</h3><p class="answer-text">{{ t.answer }}</p><strong>表达线索 {{ t.feedback?.score }} / 100</strong><small>结构 {{ t.feedback?.clarity }}/4 · 方法 {{ t.feedback?.method }}/4 · 结果 {{ t.feedback?.result }}/4</small><blockquote>回答依据：{{ t.feedback?.evidence }}</blockquote><p>{{ t.feedback?.suggestion }}</p></div></div></div><div v-else class="card empty">选择已确认的简历和岗位，开始一轮练习。</div>
        </template>
      </template>
      <ResumeDiagnosisWorkspace v-else-if="section === 'diagnosis'" :resumes="resumes" :initial-version-id="versionId" :model-configured="config.model_configured" />
      <template v-else-if="section === 'history'">
        <div class="heading"><div><h1>历史记录</h1><p>查看简历版本、匹配报告和面试记录。</p></div><button class="secondary" :disabled="busy" @click="run(load)">刷新记录</button></div>
        <ResumeVersionHistory :resumes="resumes" :busy="busy" @edit="editHistoricalVersion" @remove="removeResume($event.id, 'history')" />
        <div class="split"><div class="card"><h2>匹配报告</h2><p v-if="!reports.length" class="empty">暂无报告</p><button v-for="r in reports" :key="r.id" class="job" @click="viewReport(r)"><span><strong>{{ r.job_snapshot.title }} · {{ r.score }} 分</strong><small>{{ new Date(r.created_at).toLocaleString() }} · {{ r.engine === 'rules' ? '文本证据匹配' : 'AI 辅助分析' }}</small></span><span>查看 →</span></button></div><div class="card"><h2>面试练习</h2><p v-if="!interviews.length" class="empty">暂无面试</p><button v-for="i in interviews" :key="i.id" class="job" @click="interview=i; section='interview'; answer=''"><span><strong>{{ i.job_snapshot.title }}</strong><small>{{ i.turns.length }} 轮已保存 · {{ statusName(i.status) }}</small></span><span>继续 / 复盘 →</span></button></div></div>
        <div class="account-settings"><span class="muted">{{ user.username }} · 数据会保留至你主动删除。</span><button class="link danger-text" :disabled="busy" @click="removeAccount">删除账号及全部数据</button></div>
      </template>
    </main>
  </div>
  <footer class="site-footer"><div><strong>职途领航</strong><span>为下一步做好准备。</span></div><span>简历 · 岗位 · 模拟面试</span></footer>
</template>

<style scoped>
.resume-list { max-width: none; margin: 0; padding: 0; border: 0; background: transparent; }
.resume-list-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 32px; padding: 32px; background: var(--mint-wash); border-radius: 16px 32px 32px 32px; }
.resume-list-heading h1 { margin: 0; font-size: 36px; }
.resume-list-items { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 24px; margin: 0; padding: 0; list-style: none; }
.resume-list-item { display: flex; flex-wrap: wrap; align-items: center; gap: 20px; padding: 28px; border: 1px solid var(--line); border-radius: 16px 32px 32px 8px; background: white; }
.resume-sheet-icon { display: grid; place-items: center; width: 56px; height: 64px; background: var(--mint-wash); border-radius: 8px 16px 16px 4px; font-size: 28px; color: var(--accent-ink); }
.resume-list-item:hover, .resume-list-item:focus-within { border-color: var(--focus); }
.resume-list-open { flex: 1; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; text-align: left; }
.resume-list-actions { display: flex; flex-wrap: wrap; gap: 8px; width: 100%; padding-top: 20px; border-top: 1px solid var(--line); }
.resume-list-actions button { padding: 8px 12px; white-space: nowrap; }
.resume-list-item strong { display: block; overflow-wrap: anywhere; font-size: 22px; }
.resume-list-item time { display: block; margin-top: 6px; color: var(--muted); font-size: 13px; }
.resume-list-item .pill { flex-shrink: 0; }
.resume-delete-confirm { flex-basis: 100%; min-width: 0; padding: 16px; border: 1px solid #f1d4d7; border-radius: 10px; background: #fff6f6; }
.resume-delete-confirm strong { color: #a82c36; }
.resume-delete-confirm p { margin: 8px 0 16px; font-size: 13px; line-height: 1.7; }
.resume-delete-confirm .resume-list-actions { justify-content: flex-end; }
@media (max-width: 760px) { .resume-list-items { grid-template-columns: 1fr; }.resume-list-heading { padding: 24px; }.resume-list-heading h1 { font-size: 28px; }.resume-list-item { padding: 24px; } }
@media (max-width: 480px) { .resume-list-item { flex-wrap: wrap; }.resume-list-open { flex-basis: 130px; }.resume-list-actions { margin-left: auto; } }

</style>
