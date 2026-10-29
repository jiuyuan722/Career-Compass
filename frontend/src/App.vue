<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { api, json, canAnalyze, currentVersion, categoryName, statusName } from './api'
import type { User, Resume, Version, Job, Report, Interview, SharedJob } from './api'
import JobExpectationWorkspace from './JobExpectationWorkspace.vue'
import ResumeOnboarding from './ResumeOnboarding.vue'

const user = ref<User | null>(null)
const authMode = ref<'login' | 'register'>('login')
const loginRole = ref<'student' | 'admin'>('student')
const account = ref({ username: '', password: '', name: '' })
const section = ref('resume')
const busy = ref(false)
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
const selectedJob = computed(() => jobs.value.find(j => j.id === jobId.value))
const ready = computed(() => canAnalyze(version.value, selectedJob.value))
const resumeDraft = ref({ name: '', text: '' })
const manualEditing = ref(false)
const expectationRevision = ref(0)
const jobDraft = ref({ title: '', company: '', location: '', description: '', requirements: [] as Job['requirements'] })
const editingJob = ref<Job | null>(null)
const match = ref<Report | null>(null)
const interview = ref<Interview | null>(null)
const answer = ref('')
const mode = ref<'rules' | 'model'>('rules')
const config = ref({ model_configured: false, model: '', shared_jobs_enabled: false, zzu_publication_enabled: false })
const nav = computed(() => user.value?.is_admin ? [{ key: 'admin', label: '岗位审核' }] : [{ key: 'overview', label: '总览' }, { key: 'resume', label: '我的简历' }, { key: 'recommend', label: '岗位推荐' }, { key: 'jobs', label: '目标岗位' }, { key: 'match', label: '匹配分析' }, { key: 'diagnosis', label: '简历诊断' }, { key: 'interview', label: '模拟面试' }, { key: 'history', label: '历史记录' }])

async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try { await task() } catch (e) { error.value = e instanceof Error ? e.message : '操作失败，请重试' } finally { busy.value = false }
}
function chooseVersion(id: string) {
  manualEditing.value = false
  versionId.value = id
  const v = currentVersion(resumes.value, id)
  resumeDraft.value = { name: v?.name || '', text: v?.text || '' }
}
async function load() {
  if (user.value?.is_admin) {
    section.value = 'admin'
    adminJobs.value = await api<SharedJob[]>('/admin/jobs')
    return
  }
  const [r, j, p, i, c, shared] = await Promise.all([api<Resume[]>('/resumes'), api<Job[]>('/jobs'), api<Report[]>('/reports'), api<Interview[]>('/interviews'), api<typeof config.value>('/config'), api<SharedJob[]>('/shared-jobs')])
  resumes.value = r; jobs.value = j; reports.value = p; interviews.value = i; config.value = c
  sharedJobs.value = shared
  const next = currentVersion(r, versionId.value) || r.flatMap(x => x.versions).find(v => v.status === 'confirmed') || r[0]?.versions[0]
  chooseVersion(next?.id || '')
  if (!j.some(x => x.id === jobId.value)) jobId.value = j[0]?.id || ''
  if (!match.value || !p.some(x => x.id === match.value?.id)) match.value = p[0] || null
  interview.value = i.find(x => x.id === interview.value?.id) || i.find(x => x.status === 'active') || i[0] || null
}
function reset() {
  resumes.value = []; jobs.value = []; reports.value = []; interviews.value = []
  adminJobs.value = []; adminDraft.value = null
  sharedJobs.value = []
  chooseVersion(''); jobId.value = ''; match.value = null; interview.value = null
  editingJob.value = null; answer.value = ''; section.value = 'resume'
  jobDraft.value = { title: '', company: '', location: '', description: '', requirements: [] }
}
function authenticate() { return run(async () => {
  user.value = await api<User>(`/auth/${authMode.value}`, json('POST', { ...account.value, role: loginRole.value, name: account.value.name || '同学' }))
  account.value.password = ''; reset(); await load()
}) }
function logout() { return run(async () => { await api('/auth/logout', json('POST')); user.value = null; reset() }) }
function removeAccount() {
  if (!window.confirm('永久删除账号、所有简历原文件、岗位和报告？此操作无法恢复。')) return
  return run(async () => { await api('/auth/account', json('DELETE')); user.value = null; reset() })
}
function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  input.value = ''
  return uploadFile(file)
}
function uploadFile(file: File) {
  return run(async () => {
    if (!/\.(pdf|docx|txt)$/i.test(file.name)) throw new Error('请选择 PDF、DOCX 或 UTF-8 TXT 文件。')
    if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('文件不能为空，且不得超过 5 MB。')
    const form = new FormData(); form.append('file', file); form.append('name', file.name.replace(/\.[^.]+$/, ''))
    const result = await api<Resume>('/resumes', { method: 'POST', body: form })
    await load(); chooseVersion(result.versions[0]?.id || '')
    notice.value = '文件已保存，请核对提取文本后确认。'
  })
}
function reparse(id: string) { return run(async () => {
  const v = await api<Version>(`/resumes/${id}/reparse`, json('POST'))
  await load(); chooseVersion(v.id); notice.value = '已重新提取原文件，请核对新草稿。'
}) }
function manualResume() { chooseVersion(''); manualEditing.value = true; resumeDraft.value = { name: '我的简历', text: '' }; section.value = 'resume' }
function cancelManualResume() { chooseVersion(resumes.value[0]?.versions[0]?.id || '') }
function saveResume() { return run(async () => {
  if (version.value) {
    const v = await api<Version>(`/resume-versions/${version.value.id}`, json('PATCH', resumeDraft.value))
    await load(); chooseVersion(v.id); notice.value = '已保存新的确认版本，旧版本保留。'
  } else {
    const r = await api<Resume>('/resumes/text', json('POST', resumeDraft.value))
    await load(); chooseVersion(r.versions[0]?.id || ''); notice.value = '手动简历已保存，请核对并确认。'
  }
}) }
function removeResume() {
  const r = resumes.value.find(r => r.versions.some(v => v.id === versionId.value))
  if (!r || !window.confirm('删除此简历的全部版本、原文件以及关联报告和面试？')) return
  return run(async () => { await api(`/resumes/${r.id}`, json('DELETE')); await load(); notice.value = '简历及关联数据已删除。' })
}
function newJob() {
  editingJob.value = null
  jobDraft.value = { title: '', company: '', location: '', description: '', requirements: [] }
}
function editJob(job: Job) {
  editingJob.value = job; jobId.value = job.id
  jobDraft.value = { title: job.title, company: job.company, location: job.location, description: job.description, requirements: job.requirements.map(x => ({ ...x })) }
}
function saveJob(confirmed: boolean) { return run(async () => {
  const data = { ...jobDraft.value, requirements: jobDraft.value.requirements.length ? jobDraft.value.requirements : null, confirmed, revision: editingJob.value?.revision }
  const job = await api<Job>(editingJob.value ? `/jobs/${editingJob.value.id}` : '/jobs', json(editingJob.value ? 'PATCH' : 'POST', data))
  await load(); editJob(job); notice.value = confirmed ? '岗位要求已确认。' : '岗位已保存，请核对要求后确认。'
}) }
function removeJob() {
  if (!editingJob.value || !window.confirm('删除岗位及关联报告和面试？')) return
  const id = editingJob.value.id
  return run(async () => { await api(`/jobs/${id}`, json('DELETE')); newJob(); await load(); notice.value = '岗位及关联数据已删除。' })
}
const inputs = () => ({ resume_version_id: versionId.value, job_id: jobId.value, mode: mode.value })
function createMatch() { return run(async () => {
  match.value = await api<Report>('/matches', json('POST', inputs()))
  reports.value.unshift(match.value); section.value = 'match'
}) }
function startInterview() { return run(async () => {
  interview.value = await api<Interview>('/interviews', json('POST', inputs()))
  interviews.value.unshift(interview.value); section.value = 'interview'; answer.value = ''
}) }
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
  if (job) { editJob(job); section.value = 'jobs' }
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
onMounted(() => run(async () => {
  const response = await fetch('/api/v1/auth/me')
  if (response.status === 401) return
  if (!response.ok) throw new Error('服务暂不可用，请确认后端已启动。')
  user.value = await response.json(); await load()
}))
</script>

<template>
  <header class="topbar">
    <div class="brand"><span class="brand-mark">↗</span>职途领航</div>
    <div v-if="user" class="user"><span>{{ user.name }}</span><button class="secondary" :disabled="busy" @click="logout">退出登录</button></div>
    <span v-else class="muted">让每一次求职准备有据可循</span>
  </header>
  <div v-if="error" class="banner error" role="alert">{{ error }}<button aria-label="关闭错误" @click="error=''">×</button></div>
  <div v-if="notice" class="banner success" role="status">{{ notice }}<button aria-label="关闭提示" @click="notice=''">×</button></div>
  <div v-if="busy" class="busy" role="status">正在处理，请稍候…</div>
  <main v-if="!user" class="auth-shell">
    <div class="auth-intro"><span class="pill">求职准备工作台</span><h1>从你的经历出发，<br>找到前进的方向。</h1><p>整理简历、核对岗位要求、查看证据匹配，<br>再通过模拟面试检验自己的表达。</p><ol><li>上传并确认简历</li><li>保存目标岗位</li><li>分析、修改与练习</li></ol></div>
    <form class="card auth-card" @submit.prevent="authenticate">
      <div class="actions" role="group" aria-label="登录身份"><button type="button" :class="loginRole === 'student' ? 'primary' : 'secondary'" :aria-pressed="loginRole === 'student'" @click="loginRole='student'; authMode='login'; error=''">用户登录</button><button type="button" :class="loginRole === 'admin' ? 'primary' : 'secondary'" :aria-pressed="loginRole === 'admin'" @click="loginRole='admin'; authMode='login'; error=''">管理员登录</button></div>
      <h2>{{ loginRole === 'admin' ? '管理员登录' : authMode === 'register' ? '创建你的工作台' : '用户登录' }}</h2>
      <p>{{ loginRole === 'admin' ? '请使用管理员账号登录。' : '使用账号和密码，无需填写邮箱。' }}</p>
      <label v-if="authMode === 'register'">姓名<input v-model="account.name" autocomplete="name" required maxlength="80"></label>
      <label>账号<input v-model="account.username" type="text" autocomplete="username" required minlength="3" maxlength="254" placeholder="请输入账号"></label>
      <label>密码<input v-model="account.password" type="password" :autocomplete="authMode === 'register' ? 'new-password' : 'current-password'" minlength="10" maxlength="128" required></label>
      <small>密码至少 10 位。</small>
      <button class="primary full" :disabled="busy">{{ authMode === 'register' ? '注册并进入' : '登录' }}</button>
      <button v-if="loginRole === 'student'" type="button" class="link full" :disabled="busy" @click="authMode = authMode === 'register' ? 'login' : 'register'">{{ authMode === 'register' ? '已有账号，去登录' : '没有账号，去注册' }}</button>
    </form>
  </main>
  <div v-else class="layout">
    <aside class="sidebar">
      <p class="eyebrow">职途领航</p><p class="side-title">{{ user.is_admin ? '岗位审核工作台' : '求职准备工作台' }}</p>
      <nav aria-label="主导航"><button v-for="item in nav" :key="item.key" :class="{ active: section === item.key }" @click="section=item.key">{{ item.label }}</button></nav>
      <div v-if="!user.is_admin" class="planned-group"><p class="eyebrow">后续规划</p><div>用户能力画像 <small>规划中</small></div><div>就业材料 AI 核验 <small>规划中</small></div><div>研究生精准育人与就业 <small>规划中</small></div></div>
    </aside>
    <main class="main">
      <JobExpectationWorkspace v-if="!user.is_admin" :key="expectationRevision" v-show="section === 'recommend'" :resumes="resumes" :version-id="versionId" :enabled="config.shared_jobs_enabled" :jobs="sharedJobs" :targets="jobs" @choose-version="chooseVersion" @target-added="targetAdded" @view-target="viewTarget" />
      <template v-if="section === 'overview'">
        <div class="heading"><div><h1>{{ user.name }}，继续你的求职准备</h1><p>先确认简历和岗位，再开始分析与练习。</p></div><button class="primary" @click="section='resume'">管理我的简历 →</button></div>
        <div class="metrics"><div class="card"><b>{{ resumes.length }}</b><small>已保存简历</small><p>{{ resumes.flatMap(r => r.versions).filter(v => v.status === 'confirmed').length }} 个已确认版本</p></div><div class="card"><b>{{ jobs.length }}</b><small>目标岗位</small><p>{{ jobs.filter(j => j.status === 'confirmed').length }} 个已确认岗位</p></div><div class="card"><b>{{ interviews.filter(i => i.status === 'completed').length }}</b><small>已完成面试</small><p>{{ reports.length }} 份历史匹配报告</p></div></div>
        <div class="split"><div class="card"><h2>开始前的准备</h2><ol class="steps"><li><button class="link" @click="section='resume'">上传或录入简历，并保存确认版本</button></li><li><button class="link" @click="section='jobs'">粘贴 JD，逐项核对岗位要求</button></li><li><button class="link" @click="section='match'">选择版本和岗位，生成证据报告</button></li></ol></div><div class="card"><h2>最近报告</h2><div v-if="!reports.length" class="empty">还没有报告，完成准备后开始第一次分析。</div><button v-for="r in reports.slice(0,3)" :key="r.id" class="job" @click="viewReport(r)"><span><strong>{{ r.job_snapshot.title }}</strong><small>{{ new Date(r.created_at).toLocaleString() }}</small></span><span>{{ r.score }} 分</span></button></div></div>
      </template>
      <template v-else-if="section === 'admin' && user.is_admin">
        <div class="heading"><div><h1>岗位审核</h1><p>核对岗位内容，审核通过、退回或停用。</p></div><button class="secondary" :disabled="busy" @click="refreshAdmin">刷新</button></div>
        <div class="admin-layout"><div class="card"><h2>共享岗位（{{ adminJobs.length }}）</h2><label>搜索岗位<input v-model="adminSearch" placeholder="岗位、单位或城市"></label><label>审核状态<select v-model="adminStatus"><option value="all">全部</option><option value="published">审核通过</option><option value="needs_review">待审核</option><option value="inactive">已停用</option></select></label><p class="muted">符合条件 {{ filteredAdminJobs.length }} 条</p><div v-if="!filteredAdminJobs.length" class="empty">没有符合条件的岗位。</div><div class="admin-job-list"><button v-for="job in visibleAdminJobs" :key="job.id" class="job admin-job" :class="{ selected: adminDraft?.id === job.id }" @click="editSharedJob(job)"><span><strong>{{ job.title }}</strong><small>{{ job.company }} · {{ job.location || '地点待确认' }} · {{ job.source }}</small></span><span class="pill" :class="job.status === 'published' ? 'green' : 'amber'">{{ job.status === 'published' ? '审核通过' : job.status === 'inactive' ? '已停用' : '待审核' }}</span></button></div>
          <div class="actions"><button class="secondary" :disabled="adminPage <= 1" @click="adminPage--">上一页</button><span>{{ adminPage }} / {{ adminPages }}</span><button class="secondary" :disabled="adminPage >= adminPages" @click="adminPage++">下一页</button></div></div>
          <form v-if="adminDraft" id="admin-review-form" class="card" @submit.prevent="saveSharedJob"><h2>核对与审核</h2><label>岗位名称<input v-model="adminDraft.title" required maxlength="120"></label><label>单位<input v-model="adminDraft.company" maxlength="120"></label><div class="form-row"><label>地点<input v-model="adminDraft.location" maxlength="120"></label><label>薪资<input v-model="adminDraft.salary" maxlength="120"></label></div><label>岗位类型<select v-model="adminDraft.category"><option value="full_time">全职</option><option value="internship">实习</option><option value="part_time">兼职</option><option value="unspecified">不限</option><option value="unknown">未提供</option></select></label><label>学历要求<input v-model="adminDraft.education" maxlength="300"></label><label>专业要求<input v-model="adminDraft.major" maxlength="500"></label><label>JD<textarea v-model="adminDraft.description" required maxlength="20000" rows="12"></textarea></label><div class="form-row"><label>行业类别<input v-model="adminDraft.industry" maxlength="200"></label><label>职能类别<input v-model="adminDraft.job_function" maxlength="200"></label></div><label>经验要求<input v-model="adminDraft.experience" maxlength="200"></label><label>原始来源<input v-model="adminDraft.source_url" required type="url"></label><p class="muted">审核方式：{{ adminDraft.review_method === 'initial_batch_default' ? '首次导入默认通过' : adminDraft.review_method === 'manual' ? '人工审核' : '待核对' }} · 解析质量：{{ adminDraft.description_quality }} · 最近核验：{{ adminDraft.last_checked_at || '未知' }}</p><div class="actions"><button class="secondary" :disabled="busy">保存修改</button><button type="button" class="primary" :disabled="busy" @click="updateSharedStatus(adminDraft, 'published')">审核通过</button><button type="button" class="secondary" :disabled="busy" @click="updateSharedStatus(adminDraft, 'needs_review')">退回待审核</button><button type="button" class="danger" :disabled="busy" @click="updateSharedStatus(adminDraft, 'inactive')">停用</button></div></form></div>
      </template>
      <template v-else-if="section === 'resume'">
        <ResumeOnboarding v-if="!resumes.length && !manualEditing" :busy="busy" @upload="uploadFile" @manual="manualResume" @saved="expectationRevision++" />
        <template v-else>
        <div class="heading"><div><h1>我的简历</h1><p>支持 PDF、DOCX、UTF-8 TXT，最多 5 MB；扫描件可手动录入。</p></div><div class="actions"><button class="secondary" :disabled="busy" @click="manualResume">手动录入</button><label class="primary upload-label" :class="{ disabled: busy }">上传简历<input type="file" accept=".pdf,.docx,.txt" :disabled="busy" @change="upload"></label></div></div>
        <div class="split"><div class="card"><h2>简历与版本</h2><p v-if="!resumes.length" class="muted">尚未上传简历，可以先手动录入。</p><div v-for="r in resumes" :key="r.id" class="resume-group"><h3>{{ r.name }}</h3><button v-for="v in r.versions" :key="v.id" class="job" :class="{ selected: versionId === v.id }" @click="chooseVersion(v.id)"><span>{{ v.name }} · v{{ v.number }}</span><span class="pill" :class="{ green: v.status === 'confirmed' }">{{ statusName(v.status) }}</span></button><a v-if="r.filename" class="link" :href="`/api/v1/resumes/${r.id}/file`">下载原文件</a><button v-if="r.filename" class="link reparse" :disabled="busy" @click="reparse(r.id)">重新解析原文件</button></div></div>
        <form class="card" @submit.prevent="saveResume"><h2>{{ version ? '核对与编辑' : '手动录入简历' }}</h2><p v-if="version?.parse_error" class="error-text">{{ version.parse_error }}</p><label>简历名称<input v-model="resumeDraft.name" required maxlength="120"></label><label>简历文本<textarea v-model="resumeDraft.text" required maxlength="40000" rows="15" placeholder="粘贴真实的教育、技能和项目经历…" /></label><p class="muted">确认后另存为新版本，旧版本和历史报告均保留。请勿加入不存在的经历或成果。</p><div class="actions"><button class="primary" :disabled="busy || !resumeDraft.text.trim()">{{ version ? '确认并保存新版本' : '保存待确认简历' }}</button><button v-if="manualEditing" type="button" class="secondary" :disabled="busy" @click="cancelManualResume">取消填写</button><button v-if="version" type="button" class="danger" :disabled="busy" @click="removeResume">删除整份简历</button></div></form></div>
        </template>
      </template>
      <template v-else-if="section === 'jobs'">
        <div class="heading"><div><h1>目标岗位</h1><p>粘贴招聘描述，核对每一项要求和原文依据。</p></div><button class="primary" :disabled="busy" @click="newJob">新增岗位</button></div>
        <div class="split"><div class="card"><h2>已保存岗位</h2><p v-if="!jobs.length" class="empty">还没有岗位，在右侧添加第一个目标。</p><button v-for="j in jobs" :key="j.id" class="job" :class="{ selected: editingJob?.id === j.id }" @click="editJob(j)"><span><strong>{{ j.title }}</strong><small>{{ j.company }} · {{ j.location }}</small></span><span class="pill">{{ statusName(j.status) }}</span></button></div>
        <form class="card" @submit.prevent="saveJob(false)"><h2>{{ editingJob ? '编辑岗位' : '新增目标岗位' }}</h2><p v-if="editingJob?.source_url" class="muted">岗位来源：<a :href="editingJob.source_url" target="_blank" rel="noopener noreferrer">查看原始岗位</a></p><p v-if="editingJob?.description_warning" class="note">{{ editingJob.description_warning }}</p><label>岗位名称<input v-model="jobDraft.title" required maxlength="120"></label><div class="form-row"><label>公司<input v-model="jobDraft.company" maxlength="120"></label><label>地点<input v-model="jobDraft.location" maxlength="120"></label></div><label>岗位描述 JD<textarea v-model="jobDraft.description" required maxlength="20000" rows="7" @input="jobDraft.requirements=[]" /></label>
          <h3 v-if="jobDraft.requirements.length">逐项核对要求</h3><div v-for="(req, index) in jobDraft.requirements" :key="index" class="requirement"><label>要求 {{ index+1 }}<input v-model="req.label" required maxlength="2000"></label><label>原文引用<textarea v-model="req.source" required maxlength="4000" rows="2" /></label><div class="actions"><label>分类<select v-model="req.category"><option value="skill">技能与职责</option><option value="experience">经验</option><option value="education">学历</option><option value="other">其他</option></select></label><label class="check"><input v-model="req.required" type="checkbox">必须满足</label><button type="button" class="link danger-text" @click="jobDraft.requirements.splice(index,1)">移除此要求</button></div></div>
          <div class="actions"><button class="secondary" :disabled="busy">{{ jobDraft.requirements.length ? '保存为待确认' : '提取岗位要求' }}</button><button v-if="jobDraft.requirements.length" type="button" class="primary" :disabled="busy" @click="saveJob(true)">确认岗位要求</button><button v-if="editingJob" type="button" class="danger" :disabled="busy" @click="removeJob">删除岗位</button></div>
        </form></div>
      </template>
      <template v-else-if="section === 'match' || section === 'interview'">
        <div class="heading"><div><h1>{{ section === 'match' ? '匹配分析' : '模拟面试' }}</h1><p>{{ section === 'match' ? '了解岗位要求与你的经历是否匹配。' : '根据岗位练习，最多 4 轮，自动保存进度。' }}</p></div></div>
        <div class="card input-panel"><label>简历版本<select v-model="versionId" @change="chooseVersion(versionId)"><option value="">请选择</option><optgroup v-for="r in resumes" :key="r.id" :label="r.name"><option v-for="v in r.versions" :key="v.id" :value="v.id">v{{ v.number }} · {{ statusName(v.status) }} · {{ v.name }}</option></optgroup></select></label><label>目标岗位<select v-model="jobId"><option value="">请选择</option><option v-for="j in jobs" :key="j.id" :value="j.id">{{ j.title }} · {{ statusName(j.status) }}</option></select></label><label>分析方式<select v-model="mode"><option value="rules">文本证据匹配</option><option value="model" :disabled="!config.model_configured">AI 辅助分析{{ !config.model_configured ? '（暂不可用）' : '' }}</option></select></label><button class="primary" :disabled="busy || !ready" @click="section === 'match' ? createMatch() : startInterview()">{{ section === 'match' ? '生成匹配报告' : '开始新面试' }}</button><p v-if="!ready" class="muted panel-hint">请先选择已确认的简历版本和岗位要求。</p></div>
        <template v-if="section === 'match'">
          <div v-if="match" class="report"><div class="card report-heading"><div><span class="pill">{{ match.engine === 'model' ? '模型辅助分析' : '文本证据报告' }}</span><h2>{{ match.job_snapshot.title }} · {{ match.job_snapshot.company }}</h2><p>{{ match.resume_snapshot.name }} · v{{ match.resume_snapshot.number }} / 岗位 v{{ match.job_snapshot.revision }}</p><small>{{ new Date(match.created_at).toLocaleString() }}</small></div><div class="big-score">{{ match.score }}<small>/100 证据覆盖分</small></div></div><div class="split"><div class="card"><h2>维度得分</h2><div v-for="(score,key) in match.dimensions" :key="key" class="dimension"><span>{{ categoryName(String(key)) }}</span><strong>{{ score }}%</strong><div class="progress"><i :style="{ width: `${score}%` }" /></div></div><p>已明确判断的要求占 {{ match.coverage }}%。信息不足不计分，也不代表能力缺失。</p><div class="actions"><button class="primary" @click="section='diagnosis'">查看诊断</button><button class="secondary" :disabled="busy" @click="download(`/reports/${match.id}/export`, '职途领航-匹配报告.json')">导出匹配报告</button></div></div><div class="card"><h2>逐项判断</h2><div v-for="(item,index) in match.items" :key="index" class="item"><div><strong>{{ item.requirement }}</strong><p>{{ item.explanation }}</p><blockquote>岗位：{{ item.job_evidence }}</blockquote><blockquote>简历：{{ item.resume_evidence || '未找到可引用证据' }}</blockquote></div><span class="pill" :class="item.status === '满足' ? 'green' : 'amber'">{{ item.status }}</span></div></div></div></div><div v-else class="card empty">选择已确认的简历与岗位，开始第一次分析。</div>
        </template>
        <template v-else>
          <div v-if="interview" class="split"><div class="card"><span class="pill">{{ statusName(interview.status) }} · {{ interview.engine === 'rules' ? '面试练习' : '模型面试' }}</span><h2 class="question">{{ interview.job_snapshot.title }}</h2><p>简历：{{ interview.resume_snapshot.name }} · v{{ interview.resume_snapshot.number }}</p><form v-if="interview.status === 'active'" @submit.prevent="submitAnswer"><p>第 {{ interview.question_index+1 }} / {{ interview.questions.length }} 题</p><h3>{{ interview.questions[interview.question_index] }}</h3><label>你的回答<textarea v-model="answer" rows="8" required maxlength="10000" /></label><button class="primary" :disabled="busy || !answer.trim()">提交回答</button></form><template v-else><h3>本轮已完成</h3><p>表达线索得分均值：{{ interview.summary?.average }} / 100</p><p>请结合实际能力和人工反馈复盘，这不是招聘评价。</p><p v-for="s in interview.summary?.suggestions" :key="s">{{ s }}</p></template><button class="secondary export-interview" :disabled="busy" @click="download(`/interviews/${interview.id}/export`, '职途领航-面试复盘.json')">导出面试复盘</button></div><div class="card"><h2>回答与反馈</h2><p v-if="!interview.turns.length" class="muted">提交回答后查看反馈，刷新后可继续练习。</p><div v-for="(t,index) in interview.turns" :key="index" class="feedback"><h3>{{ index+1 }}. {{ t.question }}</h3><p class="answer-text">{{ t.answer }}</p><strong>表达线索 {{ t.feedback.score }} / 100</strong><small>结构 {{ t.feedback.clarity }}/4 · 方法 {{ t.feedback.method }}/4 · 结果 {{ t.feedback.result }}/4</small><blockquote>回答依据：{{ t.feedback.evidence }}</blockquote><p>{{ t.feedback.suggestion }}</p></div></div></div><div v-else class="card empty">选择已确认的简历和岗位，开始一轮练习。</div>
        </template>
      </template>
      <template v-else-if="section === 'diagnosis'">
        <div class="heading"><div><h1>简历诊断</h1><p>围绕报告中的证据缺口，整理下一步修改方向。</p></div><button class="secondary" @click="section='match'">返回匹配分析</button></div>
        <div v-if="match" class="split"><div class="card"><h2>{{ match.job_snapshot.title }} · 待核对事项</h2><p v-if="!match.diagnosis.keyword_gaps.length">当前要求均有字面证据，建议继续核对经历细节。</p><div v-for="suggestion in match.diagnosis.suggestions" :key="suggestion" class="item">{{ suggestion }}</div></div><div class="card"><h2>事实摘录草稿</h2><p class="answer-text">{{ match.diagnosis.rewrite_draft || '暂无可引用证据，不生成草稿。' }}</p><div class="note">{{ match.diagnosis.note }}</div><button class="primary" @click="section='resume'">返回简历编辑</button></div></div><div v-else class="card empty">请先生成或在历史记录中打开一份报告。</div>
      </template>
      <template v-else-if="section === 'history'">
        <div class="heading"><div><h1>历史记录</h1><p>查看以往报告和面试记录。</p></div><button class="secondary" :disabled="busy" @click="run(load)">刷新记录</button></div>
        <div class="split"><div class="card"><h2>匹配报告</h2><p v-if="!reports.length" class="empty">暂无报告</p><button v-for="r in reports" :key="r.id" class="job" @click="viewReport(r)"><span><strong>{{ r.job_snapshot.title }} · {{ r.score }} 分</strong><small>{{ new Date(r.created_at).toLocaleString() }} · {{ r.engine === 'rules' ? '文本证据匹配' : 'AI 辅助分析' }}</small></span><span>查看 →</span></button></div><div class="card"><h2>面试练习</h2><p v-if="!interviews.length" class="empty">暂无面试</p><button v-for="i in interviews" :key="i.id" class="job" @click="interview=i; section='interview'; answer=''"><span><strong>{{ i.job_snapshot.title }}</strong><small>{{ i.turns.length }} 轮已保存 · {{ statusName(i.status) }}</small></span><span>继续 / 复盘 →</span></button></div></div>
        <div class="account-settings"><span class="muted">{{ user.username }} · 数据会保留至你主动删除。</span><button class="link danger-text" :disabled="busy" @click="removeAccount">删除账号及全部数据</button></div>
      </template>
    </main>
  </div>
</template>
