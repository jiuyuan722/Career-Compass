<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { api, currentVersion, json } from './api'
import type { Interview, Job, Resume } from './api'
import InterviewDeviceCheck, { type InterviewDevices } from './InterviewDeviceCheck.vue'
import VoiceInterviewPanel from './VoiceInterviewPanel.vue'
import InterviewReview from './InterviewReview.vue'
import StyledSelect from './StyledSelect.vue'

const props = defineProps<{
  session: Interview | null
  interviews?: Interview[]
  resumes: Resume[]
  jobs: Job[]
  versionId: string
  jobId: string
  modelConfigured: boolean
}>()
const emit = defineEmits<{
  updated: [session: Interview]
  clear: []
  open: [session: Interview]
  removed: [id: string]
  chooseVersion: [id: string]
  chooseJob: [id: string]
}>()

type Screen = 'setup' | 'history' | 'review' | 'preflight' | 'interview'
const screen = ref<Screen>(props.session?.interaction === 'voice' && props.session.status === 'active' ? 'preflight' : props.session ? 'interview' : 'setup')
const targetMinutes = ref(20)
const busy = ref(false)
const error = ref('')
const exitDialog = ref(false)
const reviewSession = ref<Interview | null>(null)
const deleteCandidate = ref<Interview | null>(null)
const devices = ref<InterviewDevices>({ microphoneId: '', cameraId: '', speakerId: '', cameraStream: null, textOnly: false })
const video = ref<HTMLVideoElement | null>(null)
const cameraElement = ref<HTMLElement | null>(null)
const cameraPosition = ref<{ left: number | null; top: number }>({ left: null, top: 90 })
const cameraDefaultLeft = 'clamp(110px, calc(50% + 280px), calc(100vw - 110px))'
const cameraStyle = computed(() => cameraPosition.value.left === null
  ? { top: `${cameraPosition.value.top}px`, left: cameraDefaultLeft, right: 'auto', transform: 'translateX(-50%)' }
  : { top: `${cameraPosition.value.top}px`, left: `${cameraPosition.value.left}px`, right: 'auto', transform: 'none' })
const interviewerAnnouncement = ref('')
const voiceAutoConnect = ref(false)
const selectedVersion = computed(() => currentVersion(props.resumes, props.versionId))
const selectedJob = computed(() => props.jobs.find(job => job.id === props.jobId))
const resumeOptions = computed(() => [
  { value: '', label: '请选择' },
  ...props.resumes.flatMap(resume => resume.versions.map(version => ({ value: version.id, label: `v${version.number} · ${version.name}`, group: resume.name }))),
])
const jobOptions = computed(() => [{ value: '', label: '请选择' }, ...props.jobs.map(job => ({ value: job.id, label: `${job.title} · ${job.company}` }))])
const durationOptions = [15, 20, 30, 45].map(value => ({ value, label: `${value} 分钟` }))
const ready = computed(() => selectedVersion.value?.status === 'confirmed' && !!selectedVersion.value.text?.trim() && !!selectedJob.value?.description?.trim())
const historySessions = computed(() => props.interviews || [])
const targetLabel = computed(() => `${targetMinutes.value} 分钟（仅用于安排提问节奏）`)
const currentModule = computed(() => {
  const session = props.session
  return session?.modules?.[session.question_index] || '未分类'
})
const coveredModuleCount = computed(() => {
  const session = props.session
  if (!session) return 0
  const modules = session.turns.map(turn => turn.module).filter(Boolean)
  if (session.question_index < session.questions.length && session.modules?.[session.question_index]) {
    modules.push(session.modules[session.question_index])
  }
  return new Set(modules).size
})
const inlineReviewGroups = computed(() => {
  const grouped = new Map<string, { module: string; turns: { turn: Interview['turns'][number]; index: number }[] }>()
  props.session?.turns.forEach((turn, index) => {
    const module = turn.module || '未分类'
    if (!grouped.has(module)) grouped.set(module, { module, turns: [] })
    grouped.get(module)!.turns.push({ turn, index })
  })
  return [...grouped.values()]
})
let activeSeconds = 0
let lastTick = 0
let timer: ReturnType<typeof setInterval> | undefined
let createdSessionId = ''
let cameraDragOffset = { x: 0, y: 0 }

watch(() => props.session?.id, (_id, oldId) => {
  if (_id === oldId) return
  interviewerAnnouncement.value = ''
  if (!_id) voiceAutoConnect.value = false
  if (_id && _id === createdSessionId) { createdSessionId = ''; screen.value = 'interview'; return }
  screen.value = props.session?.interaction === 'voice' && props.session.status === 'active' ? 'preflight' : props.session ? 'interview' : 'setup'
})
watch(() => props.session?.status, status => {
  if (status === 'reviewing' || status === 'completed') releaseCamera()
})
watch(video, element => { if (element) element.srcObject = devices.value.cameraStream })
watch(() => devices.value.cameraStream, stream => { if (video.value) video.value.srcObject = stream })
function releaseCamera() {
  devices.value.cameraStream?.getTracks().forEach(track => track.stop())
  devices.value = { ...devices.value, cameraStream: null }
}
function disableCamera() { releaseCamera() }
function startCameraDrag(event: PointerEvent) {
  const rect = cameraElement.value?.getBoundingClientRect()
  if (!rect) return
  cameraPosition.value = { left: rect.left, top: rect.top }
  cameraDragOffset = { x: event.clientX - rect.left, y: event.clientY - rect.top }
  window.addEventListener('pointermove', moveCamera)
  window.addEventListener('pointerup', stopCameraDrag, { once: true })
}
function moveCamera(event: PointerEvent) {
  if (cameraPosition.value.left === null) return
  const rect = cameraElement.value?.getBoundingClientRect()
  if (!rect) return
  cameraPosition.value = {
    left: Math.max(0, Math.min(window.innerWidth - rect.width, event.clientX - cameraDragOffset.x)),
    top: Math.max(0, Math.min(window.innerHeight - rect.height, event.clientY - cameraDragOffset.y)),
  }
}
function stopCameraDrag() { window.removeEventListener('pointermove', moveCamera) }
async function enableCamera() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: devices.value.cameraId ? { deviceId: { exact: devices.value.cameraId } } : true })
    devices.value = { ...devices.value, cameraStream: stream, cameraId: stream.getVideoTracks()[0]?.getSettings().deviceId || devices.value.cameraId }
  } catch { error.value = '摄像头无法开启；面试可以继续。' }
}
function backFromPreflight() {
  releaseCamera()
  exitDialog.value = false
  voiceAutoConnect.value = false
  emit('clear')
  screen.value = 'setup'
}
async function showHistory() {
  backFromPreflight()
  await nextTick()
  screen.value = 'history'
}
function showReview(saved: Interview) { return busyAction(async () => {
  reviewSession.value = await api<Interview>(`/interviews/${saved.id}/review`)
  screen.value = 'review'
}) }
function deleteRecord() { return busyAction(async () => {
  if (!deleteCandidate.value) return
  const id = deleteCandidate.value.id
  await api(`/interviews/${id}`, { method: 'DELETE' })
  emit('removed', id)
  deleteCandidate.value = null
}) }
async function deviceCheckPassed(selection: InterviewDevices) {
  devices.value = selection
  if (props.session) { voiceAutoConnect.value = true; screen.value = 'interview'; return }
  if (!ready.value || !props.modelConfigured || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const next = await api<Interview>('/interviews', json('POST', {
      resume_version_id: props.versionId, job_id: props.jobId, mode: 'model',
      target_minutes: targetMinutes.value, interaction: 'voice', voice_consent: true,
    }))
    createdSessionId = next.id
    voiceAutoConnect.value = true
    emit('updated', next)
    screen.value = 'interview'
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '创建面试失败，请重试。' }
  finally { busy.value = false }
}
function tick() {
  const now = performance.now()
  if (lastTick && props.session?.interaction === 'text' && props.session.status === 'active' && document.visibilityState === 'visible' && !busy.value) {
    activeSeconds += Math.min(Math.max((now - lastTick) / 1000, 0), 5)
  }
  lastTick = now
}
function formatTime(seconds: number) {
  const value = Math.max(0, Math.floor(seconds))
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
}
const elapsedSeconds = computed(() => props.session?.elapsed_seconds || 0)
function onVoiceElapsed(seconds: number) { activeSeconds = seconds }
async function exitSession(action: 'complete' | 'save' | 'discard') {
  if (!props.session || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const response = await api<Interview | { action: string; id: string }>(`/interviews/${props.session.id}/exit`, json('POST', { action }))
    if (action === 'discard') {
      emit('removed', props.session.id)
      backFromPreflight()
    } else if (action === 'save') {
      emit('updated', response as Interview)
      backFromPreflight()
    } else {
      emit('updated', response as Interview)
      exitDialog.value = false
    }
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '结束面试失败，请重试。' }
  finally { busy.value = false }
}
function download() { return busyAction(async () => {
  if (!props.session) return
  const content = await api<unknown>(`/interviews/${props.session.id}/export`)
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = '职途领航-面试复盘.json'
  link.click()
  URL.revokeObjectURL(url)
}) }
async function busyAction(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try { await task() } catch (cause) { error.value = cause instanceof Error ? cause.message : '操作失败，请重试。' }
  finally { busy.value = false }
}
watch(() => props.session?.id, () => { activeSeconds = 0; lastTick = performance.now() }, { immediate: true })
timer = setInterval(tick, 1000)
onBeforeUnmount(() => { if (timer) clearInterval(timer); stopCameraDrag(); releaseCamera() })
</script>

<template>
  <div class="ai-workspace">
    <div class="heading">
      <div><h1>{{ screen === 'history' ? '面试历史记录' : screen === 'review' ? '面试复盘' : 'AI 模拟面试' }}</h1></div>
      <button v-if="screen === 'setup'" class="secondary" type="button" @click="showHistory">历史记录</button>
      <button v-else-if="screen === 'history'" class="secondary" type="button" @click="backFromPreflight">返回面试首页</button>
      <button v-else-if="screen === 'review'" class="secondary" type="button" @click="showHistory">返回历史记录</button>
      <button v-else class="secondary" type="button" @click="screen === 'preflight' || session?.status !== 'active' ? backFromPreflight() : exitDialog = true">{{ screen === 'preflight' ? '退出检测' : session?.status !== 'active' ? '返回面试首页' : '结束面试' }}</button>
    </div>
    <div v-if="error" class="banner error" role="alert">{{ error }}</div>

    <section v-if="screen === 'setup'" class="setup-layout">
      <aside class="interview-introduction"><span class="section-kicker">AI 模拟面试</span><h2>把经历讲清楚，<br>让实力被看见。</h2><div class="setup-avatar" aria-hidden="true">AI</div><p>从简历和目标岗位出发。</p><ul><li><span>01</span>自我介绍</li><li><span>02</span>简历与项目深挖</li><li><span>03</span>岗位专业能力</li></ul></aside>
      <div class="card setup">
      <span class="section-kicker">设置本场练习</span>
      <h2>面试准备</h2>
      <div class="setup-fields">
        <label>简历版本<StyledSelect label="简历版本" :model-value="versionId" :options="resumeOptions" @update:model-value="emit('chooseVersion', String($event))" /></label>
        <label>目标岗位<StyledSelect label="目标岗位" :model-value="jobId" :options="jobOptions" @update:model-value="emit('chooseJob', String($event))" /></label>
        <label>预计练习时长<StyledSelect v-model="targetMinutes" label="预计练习时长" :options="durationOptions" /></label>
      </div>
      <div v-if="!ready" class="setup-guidance">
        <p v-if="!selectedVersion">请选择简历版本。</p>
        <p v-else-if="!selectedVersion.text?.trim()">当前简历没有可用文字。</p>
        <p v-if="!selectedJob">请选择目标岗位。</p>
        <p v-else-if="!selectedJob.description?.trim()">当前岗位没有 JD 内容。</p>
      </div>
      <p v-if="!modelConfigured" class="note">AI 模型尚未在当前后端配置，请联系管理员。</p>
      <button class="primary" type="button" :disabled="!ready || !modelConfigured" @click="screen = 'preflight'">开始面试</button>
      </div>
    </section>

    <section v-if="screen === 'history'" class="card interview-history" aria-label="面试历史记录">
      <p v-if="!historySessions.length" class="empty">暂无面试记录</p>
      <article v-for="saved in historySessions" :key="saved.id" class="saved-session">
        <div><strong>{{ saved.job_snapshot.title }}</strong><small>{{ saved.job_snapshot.company }} · {{ saved.resume_snapshot.name }}</small><small>{{ saved.turns.length }} 道已提交问题 · {{ saved.status === 'active' ? '未完成' : saved.status === 'reviewing' ? '正在生成复盘' : '已完成' }}</small></div>
        <div class="history-actions">
          <button v-if="saved.status === 'active'" class="primary" type="button" :disabled="busy" @click="emit('open', saved)">继续面试</button>
          <button class="secondary" type="button" :disabled="busy" @click="showReview(saved)">查看复盘</button>
          <button class="danger" type="button" :disabled="busy" @click="deleteCandidate = saved">删除</button>
        </div>
      </article>
    </section>

    <InterviewReview v-else-if="screen === 'review' && reviewSession" :session="reviewSession" />
    <InterviewDeviceCheck v-else-if="screen === 'preflight' && !props.session" @ready="deviceCheckPassed" @back="backFromPreflight" />
    <div v-else-if="screen === 'preflight' && props.session" class="resume-check">
      <p>恢复面试：{{ props.session.job_snapshot.title }} · {{ props.session.turns.length }} 道已提交问题</p>
      <p class="muted">简历与岗位沿用原场次快照；未提交的上一题转写不保留。</p>
      <InterviewDeviceCheck @ready="deviceCheckPassed" @back="backFromPreflight" />
    </div>

    <template v-else-if="screen === 'interview' && session">
      <div v-if="session.status === 'active'" class="time-row"><span>有效面试时间 <strong>{{ formatTime(elapsedSeconds) }}</strong></span><span>{{ targetLabel }}</span></div>
      <div class="interview-columns" :class="{ review: session.status === 'completed' || session.status === 'reviewing' }">
        <section class="card interviewer-stage">
          <span v-if="session.status !== 'active'" class="pill">{{ session.status === 'reviewing' ? '正在生成复盘' : session.completion_reason === 'user' ? '用户主动结束' : '面试已完成' }}</span>
          <div class="interviewer-avatar" aria-label="AI 虚拟面试官"><span class="avatar-face">职</span><strong>职途面试官</strong><small>AI 面试官</small></div>
          <p v-if="interviewerAnnouncement && session.status === 'active'" class="opening-announcement">{{ interviewerAnnouncement }}</p>
          <p v-if="session.status === 'active' && session.question_index < session.questions.length" class="module-progress">{{ currentModule }} · 已覆盖 {{ coveredModuleCount }} 个模块</p>
          <h2 v-if="session.status === 'active' && !interviewerAnnouncement && session.questions[session.question_index]" class="current-question">{{ session.questions[session.question_index] }}</h2>
          <template v-else-if="session.status !== 'active'">
            <h2>{{ session.job_snapshot.title }}</h2>
            <p class="muted">简历：{{ session.resume_snapshot.name }} · 已回答 {{ session.turns.length }} 题</p>
            <p class="eyebrow">面试复盘</p>
          </template>
          <p v-if="devices.textOnly && session.status === 'active'" class="note">扬声器检测未通过；面试官提示以文字显示。</p>
          <p v-if="session.status === 'reviewing'" class="muted">正在整理已提交回答，请稍候。</p>
          <div v-if="session.status === 'completed'" class="review-summary">
            <h3>面试复盘</h3><p v-if="session.summary?.average != null" class="review-score">{{ session.summary.average }} <small>/ 100 · {{ session.summary.grade }}</small></p>
            <p v-else>暂无可评价的回答。</p><p class="muted">{{ session.summary?.professional_note }}</p>
            <h4 v-if="session.summary?.strengths?.length">表现较好的方面</h4><p v-for="item in session.summary?.strengths" :key="item">{{ item }}</p>
            <h4 v-if="session.summary?.improvements?.length">需要改进的方面</h4><p v-for="item in session.summary?.improvements" :key="item">{{ item }}</p>
            <h4 v-if="session.summary?.suggestions?.length">下次练习建议</h4><p v-for="item in session.summary?.suggestions" :key="item">{{ item }}</p>
            <div class="actions"><button class="secondary" type="button" :disabled="busy" @click="download">导出复盘</button><button class="primary" type="button" @click="emit('clear')">开始新面试</button></div>
          </div>
        </section>
        <section v-if="session.status === 'active'" class="card response-stage">
          <VoiceInterviewPanel :key="session.id" :session="session" :auto-connect="voiceAutoConnect" :microphone-device-id="devices.microphoneId" :speaker-device-id="devices.speakerId" :text-only="devices.textOnly" @updated="emit('updated', $event)" @elapsed="onVoiceElapsed" @exit-request="exitDialog = true" @announcement="interviewerAnnouncement = $event" />
        </section>
        <aside v-else class="card transcript-history">
          <h2>回答与复盘</h2>
          <section v-for="group in inlineReviewGroups" :key="group.module" class="review-module">
            <h3>{{ group.module }}</h3>
            <article v-for="item in group.turns" :key="item.turn.id || item.index" class="turn">
              <h4>{{ item.index + 1 }}. {{ item.turn.question }}</h4><p class="answer-text">{{ item.turn.answer }}</p>
              <template v-if="session.status === 'completed' && item.turn.feedback">
                <strong>表达线索 {{ item.turn.feedback.score }} / 100<span v-if="item.turn.weight === 1.5"> · 权重 1.5</span></strong>
                <p>结构 {{ item.turn.feedback.clarity }}/4 · 方法 {{ item.turn.feedback.method }}/4 · 结果 {{ item.turn.feedback.result }}/4</p>
                <blockquote>回答依据：{{ item.turn.feedback.evidence }}</blockquote><p>{{ item.turn.feedback.suggestion }}</p>
              </template>
            </article>
          </section>
        </aside>
      </div>
      <div v-if="session.status === 'active' && devices.cameraStream" ref="cameraElement" class="camera-preview" :style="cameraStyle"><div class="camera-drag-bar" @pointerdown.prevent="startCameraDrag"><span>本地预览</span><button type="button" aria-label="拖动摄像头预览" title="拖动摄像头预览">移动</button></div><video ref="video" autoplay muted playsinline aria-label="本地摄像头预览" /><button class="camera-toggle" type="button" title="关闭摄像头" aria-label="关闭摄像头" @click="disableCamera">×</button></div>
      <button v-else-if="session.status === 'active'" class="camera-off" type="button" @click="enableCamera">开启摄像头</button>
    </template>

    <div v-if="deleteCandidate" class="dialog-backdrop" @click.self="!busy && (deleteCandidate = null)">
      <section class="dialog card" role="dialog" aria-modal="true" aria-labelledby="delete-title">
        <h2 id="delete-title">删除面试记录</h2><p>确认删除「{{ deleteCandidate.job_snapshot.title }}」？删除后无法恢复。</p>
        <div class="actions"><button class="secondary" type="button" :disabled="busy" @click="deleteCandidate = null">取消</button><button class="danger" type="button" :disabled="busy" @click="deleteRecord">确认删除</button></div>
      </section>
    </div>
    <div v-if="exitDialog" class="dialog-backdrop" @click.self="exitDialog = false">
      <section class="dialog card" role="dialog" aria-modal="true" aria-labelledby="exit-title">
        <h2 id="exit-title">结束面试</h2><p>当前题尚未提交的转写会丢弃，只保留之前已提交的回答。</p>
        <div class="exit-actions">
          <button class="primary" type="button" :disabled="busy" @click="exitSession('complete')">完成并查看复盘</button>
          <button class="secondary" type="button" :disabled="busy" @click="exitSession('save')">保存未完成记录并退出</button>
          <button class="danger" type="button" :disabled="busy" @click="exitSession('discard')">放弃并删除记录</button>
        </div>
        <button class="link" type="button" :disabled="busy" @click="exitDialog = false">返回面试</button>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ai-workspace { position:relative; display:grid; gap:18px; padding-top:4px; }
.setup-layout { display:grid; grid-template-columns:minmax(0, .9fr) minmax(0, 1.1fr); gap:32px; align-items:stretch; }
.interview-introduction { padding:40px; background:var(--mint-wash); border-radius:16px 40px 40px 40px; }
.interview-introduction h2 { font-size:38px; line-height:1.25; }
.interview-introduction p { color:var(--body); }
.interview-introduction ul { list-style:none; padding:0; margin:24px 0 0; display:grid; gap:14px; }
.interview-introduction li { display:flex; align-items:center; gap:16px; font-weight:600; }
.interview-introduction li span { font-size:12px; color:var(--accent-ink); }
.setup-avatar { display:grid; place-items:center; width:76px; height:76px; border-radius:50% 50% 50% 12px; background:var(--mint); font-size:28px; font-weight:700; margin:32px 0 24px; }
.setup { max-width:none; display:flex; flex-direction:column; padding:36px; border-radius:24px 24px 24px 8px; }
.setup > .primary { align-self:start; margin-top:auto; }
.setup-fields { display:grid; grid-template-columns:1fr; gap:22px; margin:28px 0; }
.setup-fields label:last-child { max-width:none; }
.setup-guidance { color:#667085; }
.interview-history { background:transparent; border:0; padding:0; display:grid; gap:18px; }
.saved-session { display:flex; justify-content:space-between; align-items:center; width:100%; text-align:left; border:1px solid var(--line); background:#fff; border-radius:16px 28px 28px 8px; padding:28px; }
.saved-session > div { display:grid; gap:4px; min-width:0; overflow-wrap:anywhere; }
.saved-session { gap:16px; }
.saved-session button { flex-shrink:0; }
.saved-session > .history-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:8px; }
.saved-session small { color:#687386; }
@media(max-width:700px) { .saved-session { flex-direction:column; align-items:stretch; } }
.interview-columns { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:24px; align-items:stretch; }
.interviewer-stage,.response-stage,.transcript-history { min-width:0; min-height:500px; }
.interviewer-stage { display:flex; flex-direction:column; background:var(--mint-wash); padding:32px; border-radius:16px 32px 32px 32px; }
.interviewer-avatar { display:grid; justify-items:center; gap:5px; margin:24px auto 18px; color:#39465a; }
.avatar-face { display:grid; place-items:center; width:100px; aspect-ratio:1; border-radius:50% 50% 50% 16px; border:1px solid var(--mint-line); background:var(--mint); color:var(--ink); font-size:34px; font-weight:700; }
.interviewer-avatar small { color:#778194; }
.interviewer-stage h2 { margin-bottom:4px; }
.module-progress { color:var(--body); font-size:14px; font-weight:650; margin:18px 0 0; }
.current-question { font-size:20px; line-height:1.5; margin:8px 0 20px; overflow-wrap:anywhere; }
.eyebrow { color:var(--body); font-size:13px; font-weight:650; margin:18px 0 0; }
.review-module + .review-module { border-top:1px solid var(--line); margin-top:18px; padding-top:12px; }
.review-module > h3 { margin:0; }
.time-row { display:flex; flex-wrap:wrap; justify-content:space-between; gap:10px; border-block:1px solid var(--line); padding:10px 0; }
.response-stage { display:flex; flex-direction:column; }
.camera-preview,.camera-off { position:fixed; z-index:5; width:190px; overflow:hidden; border-radius:6px; background:#252d3a; color:#f5f7fa; box-shadow:0 2px 12px #0002; }
.camera-preview video { display:block; width:100%; aspect-ratio:4/3; object-fit:cover; transform:scaleX(-1); }
.camera-drag-bar { display:flex; align-items:center; justify-content:space-between; height:28px; padding:0 6px 0 9px; color:#f5f7fa; font-size:11px; cursor:move; touch-action:none; }
.camera-drag-bar button { padding:2px 7px; border:1px solid #ffffff66; border-radius:3px; background:#ffffff1a; color:inherit; font-size:11px; cursor:move; touch-action:none; }
.camera-toggle { position:absolute; top:34px; right:5px; width:28px; height:28px; border:0; border-radius:50%; background:#111b; color:white; cursor:pointer; }
.camera-off { display:grid; place-items:center; background:#eef1f5; color:#667085; box-shadow:none; }
.opening-announcement { margin:0 0 12px; color:var(--body); line-height:1.6; }
.review { align-items:stretch; }
.review-summary { margin-top:20px; }
.review-score { font-size:32px; font-weight:700; margin:6px 0; }
.review-score small { font-size:14px; font-weight:500; }
.actions { display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }
.turn { border-top:1px solid var(--line); padding-top:14px; margin-top:14px; }
.turn h3 { font-size:15px; line-height:1.5; }
.turn blockquote { margin-inline:0; border-left:3px solid var(--mint-line); padding-left:10px; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.dialog-backdrop { position:fixed; inset:0; z-index:20; display:grid; place-items:center; padding:20px; background:#17202e80; }
.dialog { width:min(440px,100%); box-shadow:0 16px 48px #17202e33; }
.exit-actions { display:grid; gap:9px; margin:18px 0 12px; }
.resume-check { max-width:1080px; }
@media(max-width:920px) { .interview-columns { padding-right:0; } .camera-off { position:relative; inset:auto; width:132px; margin-left:auto; grid-row:1; } }
@media(max-width:760px) { .setup-layout { grid-template-columns:1fr; gap:20px; }.interview-introduction { padding:28px; }.interview-introduction h2 { font-size:30px; }.setup-avatar { width:56px; height:56px; margin:20px 0; }.interview-introduction ul { gap:8px; }.setup { padding:24px; } }
@media(max-width:700px) { .setup-fields { grid-template-columns:1fr; } .setup-fields label:last-child { grid-column:auto; max-width:none; } .interview-columns { grid-template-columns:1fr; } .interviewer-stage,.response-stage,.transcript-history { min-height:0; } .camera-preview { width:132px; } .camera-off { position:fixed; top:auto; right:10px; bottom:12px; width:108px; } }
</style>
