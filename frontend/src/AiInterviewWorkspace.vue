<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { api, currentVersion, json } from './api'
import type { Interview, Job, Resume } from './api'
import InterviewDeviceCheck, { type InterviewDevices } from './InterviewDeviceCheck.vue'
import VoiceInterviewPanel from './VoiceInterviewPanel.vue'
import InterviewReview from './InterviewReview.vue'
import InterviewAvatar from './InterviewAvatar.vue'
import ProcessingIndicator from './ProcessingIndicator.vue'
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
const busy = ref(false)
const creatingInterview = ref(false)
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
const ready = computed(() => selectedVersion.value?.status === 'confirmed' && !!selectedVersion.value.text?.trim() && !!selectedJob.value?.description?.trim())
const refreshedSessions = ref<Record<string, Interview>>({})
const historySessions = computed(() => (props.interviews || []).map(saved => refreshedSessions.value[saved.id] || saved))
const currentModule = computed(() => {
  const session = props.session
  return session?.modules?.[session.question_index] || '未分类'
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
const activeSeconds = ref(0)
const clockRunning = ref(false)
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
function retryProcessing(saved: Interview) { return busyAction(async () => {
  const next = await api<Interview>(`/interviews/${saved.id}/retry`, json('POST', {}))
  refreshedSessions.value[next.id] = next
  if (props.session?.id === next.id) emit('updated', next)
  if (reviewSession.value?.id === saved.id) reviewSession.value = await api<Interview>(`/interviews/${saved.id}/review`)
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
  if (!ready.value || !props.modelConfigured || busy.value || creatingInterview.value) return
  creatingInterview.value = true
  error.value = ''
  try {
    const next = await api<Interview>('/interviews', json('POST', {
      resume_version_id: props.versionId, job_id: props.jobId, mode: 'model',
      interaction: 'voice', voice_consent: true,
    }))
    createdSessionId = next.id
    voiceAutoConnect.value = true
    emit('updated', next)
    screen.value = 'interview'
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '创建面试失败，请重试。' }
  finally { creatingInterview.value = false }
}
let refreshing = false
let disposed = false
async function refreshReviews() {
  if (refreshing || disposed || document.visibilityState !== 'visible') return
  const candidates = [props.session, reviewSession.value, ...(screen.value === 'history' ? historySessions.value : [])]
    .filter((saved): saved is Interview => !!saved && saved.status === 'reviewing' && !saved.voice_error)
  if (!candidates.length) return
  refreshing = true
  try {
    for (const saved of new Map(candidates.map(saved => [saved.id, saved])).values()) {
      const next = await api<Interview>(`/interviews/${saved.id}`)
      if (disposed) return
      refreshedSessions.value[next.id] = next
      if (props.session?.id === next.id) emit('updated', next)
      if (reviewSession.value?.id === next.id) reviewSession.value = await api<Interview>(`/interviews/${next.id}/review`)
    }
  } catch { /* Keep the durable view while offline; the next tick retries the read. */ }
  finally { refreshing = false }
}
function tick() {
  void refreshReviews()
  const now = performance.now()
  if (lastTick && props.session?.status === 'active' && clockRunning.value) {
    activeSeconds.value += Math.max((now - lastTick) / 1000, 0)
  }
  lastTick = now
}
function formatTime(seconds: number) {
  const value = Math.max(0, Math.floor(seconds))
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
}
const elapsedSeconds = computed(() => activeSeconds.value)
function onVoiceElapsed(seconds: number) { activeSeconds.value = seconds; lastTick = performance.now() }
function onClockRunning(running: boolean) { tick(); clockRunning.value = running }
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
watch(() => props.session?.id, () => { activeSeconds.value = props.session?.elapsed_seconds || 0; clockRunning.value = false; lastTick = performance.now() }, { immediate: true })
timer = setInterval(tick, 1000)
onBeforeUnmount(() => { disposed = true; if (timer) clearInterval(timer); stopCameraDrag(); releaseCamera() })
</script>

<template>
  <div class="ai-workspace interview-studio-a">
    <div v-if="screen !== 'preflight'" class="studio-heading">
      <div><span class="studio-kicker">INTERVIEW STUDIO</span><h1>{{ screen === 'history' ? '面试历史记录' : screen === 'review' ? '面试复盘' : 'AI 模拟面试' }}</h1></div>
      <button v-if="screen === 'setup'" class="secondary" type="button" @click="showHistory">历史记录</button>
      <button v-else-if="screen === 'history'" class="secondary" type="button" @click="backFromPreflight">返回面试首页</button>
      <button v-else-if="screen === 'review'" class="secondary" type="button" @click="showHistory">返回历史记录</button>
      <button v-else class="secondary" type="button" @click="session?.status !== 'active' ? backFromPreflight() : exitDialog = true">{{ session?.status !== 'active' ? '返回面试首页' : '结束面试' }}</button>
    </div>
    <div v-if="error" class="banner error" role="alert">{{ error }}</div>
    <ProcessingIndicator v-if="creatingInterview" card label="正在准备面试" />

    <section v-if="screen === 'setup'" class="setup-layout">
      <aside class="interview-introduction">
        <h2>把经历讲清楚，<br>让实力被看见。</h2><p>一场围绕你的经历展开的面试。</p>
        <div class="story-bottom"><ul><li><span>01</span>自我介绍</li><li><span>02</span>简历与项目深挖</li><li><span>03</span>岗位专业能力</li><li><span>04</span>行为与通用能力</li><li><span>05</span>情境与案例分析</li></ul><InterviewAvatar /></div>
      </aside>
      <div class="card setup">
      <h2>准备好，开始对话。</h2>
      <div class="setup-fields">
        <label>简历版本<StyledSelect label="简历版本" :model-value="versionId" :options="resumeOptions" @update:model-value="emit('chooseVersion', String($event))" /></label>
        <label>目标岗位<StyledSelect label="目标岗位" :model-value="jobId" :options="jobOptions" @update:model-value="emit('chooseJob', String($event))" /></label>

      </div>
      <div v-if="!ready" class="setup-guidance">
        <p v-if="!selectedVersion">请选择简历版本。</p>
        <p v-else-if="!selectedVersion.text?.trim()">当前简历没有可用文字。</p>
        <p v-if="!selectedJob">请选择目标岗位。</p>
        <p v-else-if="!selectedJob.description?.trim()">当前岗位没有 JD 内容。</p>
      </div>
      <p v-if="!modelConfigured" class="note">AI 模型尚未在当前后端配置，请联系管理员。</p>
      <div class="setup-foot"><button class="primary" type="button" :disabled="!ready || !modelConfigured" @click="screen = 'preflight'">开始面试<span aria-hidden="true"> →</span></button><p>下一步：检查麦克风、语音与网络</p></div>
      </div>
    </section>

    <section v-if="screen === 'history'" class="card interview-history" aria-label="面试历史记录">
      <p v-if="!historySessions.length" class="empty">暂无面试记录</p>
      <article v-for="saved in historySessions" :key="saved.id" class="saved-session">
        <div>
          <span class="session-badge" :class="{ pending: saved.status !== 'completed' }">{{ saved.voice_error && saved.status === 'reviewing' ? '评估失败' : saved.status === 'completed' ? '已完成' : saved.status === 'reviewing' ? '评估中' : '未完成' }}</span>
          <strong>{{ saved.job_snapshot.title }}</strong>
          <small>{{ saved.job_snapshot.company }} · {{ saved.resume_snapshot.name }}</small>
          <small>{{ saved.turns.length }} 道已提交问题</small>
          <ProcessingIndicator v-if="saved.status === 'reviewing' && !saved.voice_error" label="正在生成复盘" />
        </div>
        <div class="history-actions">
          <button v-if="saved.status === 'active'" class="primary" type="button" :disabled="busy" @click="emit('open', saved)">继续面试</button>
          <button class="secondary" type="button" :disabled="busy" @click="showReview(saved)">查看复盘</button><button v-if="saved.voice_error" class="secondary" type="button" :disabled="busy" @click="retryProcessing(saved)">重试 AI 处理</button>
          <button class="danger" type="button" :disabled="busy" @click="deleteCandidate = saved">删除</button>
        </div>
      </article>
    </section>

    <section v-else-if="screen === 'review' && reviewSession">
      <button v-if="reviewSession.voice_error" class="secondary" type="button" :disabled="busy" @click="retryProcessing(reviewSession)">重试 AI 处理</button>
      <InterviewReview :session="reviewSession" />
    </section>
    <InterviewDeviceCheck v-else-if="screen === 'preflight' && !props.session" :entering="creatingInterview" @ready="deviceCheckPassed" @back="backFromPreflight" />
    <div v-else-if="screen === 'preflight' && props.session" class="resume-check">
      <p>恢复面试：{{ props.session.job_snapshot.title }} · {{ props.session.turns.length }} 道已提交问题</p>
      <p class="muted">简历与岗位沿用原场次快照；未提交的上一题转写不保留。</p>
      <InterviewDeviceCheck @ready="deviceCheckPassed" @back="backFromPreflight" />
    </div>

    <section v-else-if="screen === 'interview' && session?.status === 'completed' && session.scoring_version === 'evidence-v2'">
      <InterviewReview :session="session" />
      <div class="actions"><button class="secondary" type="button" :disabled="busy" @click="download">导出复盘</button><button class="primary" type="button" @click="emit('clear')">开始新面试</button></div>
    </section>
    <template v-else-if="screen === 'interview' && session">
      <div v-if="session.status === 'active'" class="time-row"><span class="session-live"><i />{{ currentModule }}</span><span class="session-clock" aria-label="面试用时">{{ formatTime(elapsedSeconds) }}</span></div>
      <div class="interview-columns" :class="{ review: session.status === 'completed' || session.status === 'reviewing' }">
        <section class="card interviewer-stage">
          <span v-if="session.status === 'completed'" class="pill">{{ session.completion_reason === 'user' ? '用户主动结束' : '面试已完成' }}</span>
          <div class="interviewer-avatar" aria-label="AI 虚拟面试官"><InterviewAvatar /><small>职途面试官</small></div>
          <p v-if="interviewerAnnouncement && session.status === 'active'" class="opening-announcement">{{ interviewerAnnouncement }}</p>
          <p v-if="session.status === 'active' && session.question_index < session.questions.length" class="module-progress">问题 {{ String(session.question_index + 1).padStart(2, '0') }} · {{ currentModule }}</p>
          <h2 v-if="session.status === 'active' && !interviewerAnnouncement && session.questions[session.question_index]" class="current-question">{{ session.questions[session.question_index] }}</h2>
          <template v-else-if="session.status !== 'active'">
            <h2>{{ session.job_snapshot.title }}</h2>
            <p class="muted">简历：{{ session.resume_snapshot.name }} · 已回答 {{ session.turns.length }} 题</p>
            <p class="eyebrow">面试复盘</p>
          </template>
          <p v-if="devices.textOnly && session.status === 'active'" class="note">扬声器检测未通过；面试官提示以文字显示。</p>
          <ProcessingIndicator v-if="session.status === 'reviewing' && !session.voice_error" label="正在生成复盘" />
          <button v-if="session.voice_error" class="secondary" type="button" :disabled="busy" @click="retryProcessing(session)">重试 AI 处理</button>
          <div v-if="session.status === 'completed' && session.scoring_version !== 'evidence-v2'" class="review-summary">
            <h3>面试复盘</h3><p v-if="session.summary?.average != null" class="review-score">{{ session.summary.average }} <small>/ 100 · {{ session.summary.grade }}</small></p>
            <p v-else>暂无可评价的回答。</p><p class="muted">{{ session.summary?.professional_note }}</p>
            <h4 v-if="session.summary?.strengths?.length">表现较好的方面</h4><p v-for="item in session.summary?.strengths" :key="item">{{ item }}</p>
            <h4 v-if="session.summary?.improvements?.length">需要改进的方面</h4><p v-for="item in session.summary?.improvements" :key="item">{{ item }}</p>
            <h4 v-if="session.summary?.suggestions?.length">下次练习建议</h4><p v-for="item in session.summary?.suggestions" :key="item">{{ item }}</p>
            <div class="actions"><button class="secondary" type="button" :disabled="busy" @click="download">导出复盘</button><button class="primary" type="button" @click="emit('clear')">开始新面试</button></div>
          </div>
        </section>
        <section v-if="session.status === 'active'" class="card response-stage">
          <VoiceInterviewPanel :key="session.id" :session="session" :auto-connect="voiceAutoConnect" :microphone-device-id="devices.microphoneId" :speaker-device-id="devices.speakerId" :text-only="devices.textOnly" @updated="emit('updated', $event)" @elapsed="onVoiceElapsed" @clock-running="onClockRunning" @exit-request="exitDialog = true" @announcement="interviewerAnnouncement = $event" />
        </section>
        <aside v-else class="card transcript-history">
          <h2>回答与复盘</h2>
          <section v-for="group in inlineReviewGroups" :key="group.module" class="review-module">
            <h3>{{ group.module }}</h3>
            <article v-for="item in group.turns" :key="item.turn.id || item.index" class="turn">
              <h4>{{ item.index + 1 }}. {{ item.turn.question }}</h4><p class="answer-text">{{ item.turn.answer }}</p>
              <template v-if="session.status === 'completed' && session.scoring_version !== 'evidence-v2' && item.turn.feedback">
                <strong>表达线索 {{ item.turn.feedback.score }} / 100<span v-if="item.turn.weight === 1.5"> · 权重 1.5</span></strong>
                <p>结构 {{ item.turn.feedback.clarity }}/4 · 方法 {{ item.turn.feedback.method }}/4 · 结果 {{ item.turn.feedback.result }}/4</p>
                <blockquote>回答依据：{{ item.turn.feedback.evidence }}</blockquote><p>{{ item.turn.feedback.suggestion }}</p>
              </template>
            </article>
          </section>
        </aside>
      </div>
      <div v-if="session.status === 'active'" id="interview-room-controls" class="room-controls" aria-label="面试操作"><div id="interview-device-controls" class="device-controls"><button class="secondary camera-control" type="button" @click="devices.cameraStream ? disableCamera() : enableCamera()">{{ devices.cameraStream ? '关闭摄像头' : '开启摄像头' }}</button></div></div>
      <div v-if="session.status === 'active' && devices.cameraStream" ref="cameraElement" class="camera-preview" :style="cameraStyle"><div class="camera-drag-bar" @pointerdown.prevent="startCameraDrag"><span>本地预览</span><button type="button" aria-label="拖动摄像头预览" title="拖动摄像头预览">移动</button></div><video ref="video" autoplay muted playsinline aria-label="本地摄像头预览" /><button class="camera-toggle" type="button" title="关闭摄像头" aria-label="关闭摄像头" @click="disableCamera">×</button></div>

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
.ai-workspace { --studio-line:#e1e8e3; --studio-muted:#6e7973; position:relative; display:grid; gap:22px; max-width:1216px; margin:0 auto; padding:30px 0 32px; }
.ai-workspace > .studio-heading { margin:0 0 2px; display:flex; justify-content:space-between; align-items:center; gap:16px; }
.studio-kicker { display:block; color:#167151; font-size:10px; font-weight:750; letter-spacing:2px; margin-bottom:7px; }
.studio-heading h1 { font-size:27px; line-height:1.3; margin:0; }
.ai-workspace :deep(button) { border-radius:999px; }
.ai-workspace > .studio-heading button { font-size:12px; padding:10px 18px; }
.setup-layout { display:grid; grid-template-columns:minmax(0,1.12fr) minmax(0,1fr); gap:24px; align-items:stretch; }
.interview-introduction { padding:38px; background:var(--mint-wash); border-radius:30px; display:flex; flex-direction:column; min-height:535px; }
.interview-introduction h2 { margin:0; font-size:44px; letter-spacing:-1.2px; line-height:1.2; color:#101713; }
.interview-introduction > p { color:#56705f; margin:16px 0 0; font-size:14px; }
.story-bottom { display:flex; justify-content:space-between; align-items:flex-end; gap:20px; margin-top:auto; padding-top:42px; }
.interview-introduction ul { list-style:none; padding:0; margin:0; display:grid; gap:13px; }
.interview-introduction li { display:flex; align-items:center; gap:13px; font-size:13px; color:#263e2e; }
.interview-introduction li span { font-size:10px; color:#688574; }
.ai-workspace .setup { display:flex; flex-direction:column; padding:34px; border:1px solid var(--studio-line); border-radius:26px; box-shadow:none; }
.setup h2 { margin:0; font-size:25px; letter-spacing:-.5px; }
.setup-fields { display:grid; gap:22px; margin:24px 0; }
.setup-fields label { display:grid; gap:9px; font-size:12px; font-weight:650; margin:0; }
.ai-workspace :deep(.styled-select > button) { min-height:44px; padding:10px 12px; border-radius:9px; background:#f8faf8; }
.scoring-rules { color:var(--studio-muted); font-size:11px; }
.scoring-rules summary { cursor:pointer; width:fit-content; }
.scoring-rules p { margin:8px 0 0; line-height:1.8; }
.setup-guidance { font-size:12px; color:var(--studio-muted); }
.setup-guidance p { margin:0 0 6px; }
.setup-foot { margin-top:auto; padding-top:12px; }
.setup-foot .primary { width:100%; min-height:50px; display:flex; justify-content:center; gap:10px; }
.setup-foot > p { font-size:11px; text-align:center; margin:12px 0 0; color:var(--studio-muted); }
.interview-history { display:grid; gap:14px; padding:0; background:transparent; border:0; box-shadow:none; }
.saved-session { display:flex; justify-content:space-between; align-items:center; gap:22px; width:100%; text-align:left; border:1px solid var(--studio-line); background:white; border-radius:20px; padding:23px 26px; }
.saved-session > div { min-width:0; display:grid; gap:7px; overflow-wrap:anywhere; }
.saved-session strong { font-size:16px; color:#101713; }
.saved-session small { color:var(--studio-muted); font-size:12px; }
.session-badge { justify-self:start; padding:3px 8px; border-radius:6px; background:var(--mint-wash); color:#146943; font-size:10px; font-weight:700; }
.session-badge.pending { background:#f0f3f0; color:var(--studio-muted); }
.saved-session > .history-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:8px; }
.history-actions button { font-size:12px; flex-shrink:0; }
.time-row { display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:-4px; }
.session-live { display:flex; align-items:center; gap:10px; font-size:12px; }
.session-live i { width:7px; height:7px; border-radius:50%; background:#00be80; box-shadow:0 0 0 4px #00be8015; }
.session-clock { font-size:22px; font-weight:750; font-variant-numeric:tabular-nums; }
.session-clock small { font-size:12px; font-weight:400; color:var(--studio-muted); }
.interview-columns { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:20px; align-items:stretch; }
.interviewer-stage,.response-stage,.transcript-history { min-width:0; min-height:430px; padding:28px; border:1px solid var(--studio-line); border-radius:26px; box-shadow:none; }
.interviewer-stage { background:var(--mint-wash); display:flex; flex-direction:column; }
.interviewer-avatar { display:grid; justify-items:center; gap:18px; padding-top:28px; padding-bottom:24px; margin:0; }
.interviewer-avatar small { font-size:11px; color:#688574; }
.module-progress { font-size:11px; color:#658370; margin:25px 0 10px; }
.current-question { font-size:22px; font-weight:700; line-height:1.7; letter-spacing:-.3px; margin:0; overflow-wrap:anywhere; }
.response-stage { display:flex; flex-direction:column; background:white; }
.room-controls { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:16px 22px; background:white; border:1px solid var(--studio-line); border-radius:20px; }
.device-controls { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.room-controls button { font-size:12px; padding:10px 14px; }
.room-controls :deep(.voice-controls) { flex:1; justify-content:flex-end; }
.camera-preview { position:fixed; z-index:5; width:160px; overflow:hidden; border-radius:16px; background:#243d30; color:#dbece0; box-shadow:0 8px 35px #102b2320; }
.camera-preview video { display:block; width:100%; aspect-ratio:4/3; object-fit:cover; transform:scaleX(-1); }
.camera-drag-bar { display:flex; align-items:center; justify-content:space-between; height:30px; padding:0 10px; background:#1c3126; font-size:10px; cursor:grab; touch-action:none; }
.camera-drag-bar button { padding:2px 6px; border:0; color:white; background:transparent; font-size:10px; cursor:grab; touch-action:none; }
.camera-toggle { position:absolute; top:36px; right:6px; width:25px; height:25px; padding:0; border:0; background:#10251a99; color:white; }
.opening-announcement { margin:20px 0; color:#365740; line-height:1.8; font-size:18px; }
.actions { display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }
.turn { border-top:1px solid var(--studio-line); padding-top:14px; margin-top:14px; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.review-module + .review-module { border-top:1px solid var(--studio-line); margin-top:18px; padding-top:12px; }
.review-score { font-size:32px; font-weight:700; }
.review-score small { font-size:14px; }
.dialog-backdrop { position:fixed; inset:0; z-index:120; display:grid; place-items:center; padding:20px; background:#10251a66; backdrop-filter:blur(5px); }
.dialog { width:min(480px,100%); padding:30px; border-radius:24px; box-shadow:0 30px 100px #102d2530; }
.exit-actions { display:grid; gap:10px; margin:22px 0 12px; }
.resume-check { min-width:0; }
@media(max-width:1000px) { .interview-introduction { padding:28px; }.interview-introduction h2 { font-size:35px; }.story-bottom { gap:12px; }.story-bottom :deep(.interview-orb) { width:98px; height:98px; } }
@media(max-width:700px) { .ai-workspace { gap:18px; }.ai-workspace > .studio-heading { flex-direction:row; align-items:center; }.studio-heading h1 { font-size:24px; }.studio-kicker { font-size:9px; }.setup-layout,.interview-columns { grid-template-columns:1fr; gap:18px; }.interview-introduction { min-height:310px; padding:26px; }.interview-introduction h2 { font-size:32px; }.story-bottom { padding-top:28px; }.interview-introduction ul { gap:8px; }.setup { padding:25px; }.setup h2 { font-size:23px; }.interviewer-stage,.response-stage,.transcript-history { min-height:350px; padding:24px; }.interviewer-avatar { padding-top:10px; }.current-question { font-size:20px; }.saved-session { flex-direction:column; align-items:stretch; padding:22px; }.saved-session > .history-actions { justify-content:flex-start; }.room-controls { padding:14px; }.room-controls :deep(.voice-controls) { flex-basis:100%; justify-content:flex-start; }.camera-preview { width:132px; }.session-clock { font-size:19px; } }
</style>
