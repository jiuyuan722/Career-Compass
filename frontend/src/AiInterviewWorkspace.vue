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
  userAvatar?: string | null
  userName?: string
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
const cameraStyle = computed(() => cameraPosition.value.left === null
  ? {} : { position: 'fixed' as const, top: `${cameraPosition.value.top}px`, left: `${cameraPosition.value.left}px`, right: 'auto', transform: 'none' })
const interviewerAnnouncement = ref('')
const voiceAutoConnect = ref(false)
const voicePhase = ref('disconnected')
const revealedQuestion = ref('')
let questionAnimation: ReturnType<typeof setInterval> | undefined
const spokenContent = computed(() => interviewerAnnouncement.value || (props.session?.pending_question ? '' : props.session?.questions[props.session.question_index] || ''))
watch(spokenContent, text => {
  if (questionAnimation) clearInterval(questionAnimation)
  revealedQuestion.value = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? text : ''
  if (!text || revealedQuestion.value === text) return
  const chars = Array.from(text)
  let count = 0
  questionAnimation = setInterval(() => {
    if (voicePhase.value === 'paused') return
    count = Math.min(chars.length, count + 2)
    revealedQuestion.value = chars.slice(0, count).join('')
    if (count === chars.length && questionAnimation) clearInterval(questionAnimation)
  }, 45)
}, { immediate: true })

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
    if (disposed || props.session?.status !== 'active') {
      stream.getTracks().forEach(track => track.stop())
      return
    }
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
onBeforeUnmount(() => { disposed = true; if (questionAnimation) clearInterval(questionAnimation); if (timer) clearInterval(timer); stopCameraDrag(); releaseCamera() })
</script>

<template>
  <div class="ai-workspace interview-studio-a" :class="{ 'conversation-room': screen === 'interview' && session?.status === 'active', 'interviewer-speaking': voicePhase === 'speaking' }">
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
        <span class="interview-invitation">一场围绕你的面试</span>
        <h2>让每一次练习，<br>更接近理想的 offer。</h2>
        <p>从你的简历出发，深入项目与专业能力。<br>把熟悉的经历，表达得更有说服力。</p>
        <div class="setup-mascot"><InterviewAvatar /></div>
        <ol class="setup-flow" aria-label="面试流程"><li><span>01</span><strong>选择简历与岗位</strong><p>围绕真实经历展开</p></li><li><span>02</span><strong>检查设备与网络</strong><p>确认语音能够使用</p></li><li><span>03</span><strong>开始面试与复盘</strong><p>从自我介绍开始</p></li></ol>
      </aside>
      <div class="card setup">
      <h2>准备好，开始对话。</h2>
      <div class="setup-fields">
        <label><span class="setup-field-title"><b>01</b>面试简历</span><StyledSelect label="简历版本" :model-value="versionId" :options="resumeOptions" @update:model-value="emit('chooseVersion', String($event))" /></label>
        <label><span class="setup-field-title"><b>02</b>目标岗位</span><StyledSelect label="目标岗位" :model-value="jobId" :options="jobOptions" @update:model-value="emit('chooseJob', String($event))" /></label>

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
          <div class="interviewer-avatar" aria-label="AI 虚拟面试官"><InterviewAvatar /><small>职途面试官</small><span v-if="session.status === 'active'" class="host-phase">{{ voicePhase === 'speaking' ? '正在提问' : voicePhase === 'listening' ? '正在认真倾听' : voicePhase === 'paused' ? '面试已暂停' : '正在准备对话' }}</span></div>
          <div class="interviewer-speech">
          <p v-if="interviewerAnnouncement && session.status === 'active'" class="opening-announcement">{{ revealedQuestion }}</p>
          <p v-if="session.status === 'active' && session.question_index < session.questions.length" class="module-progress">问题 {{ String(session.question_index + 1).padStart(2, '0') }} · {{ currentModule }}</p>
          <h2 v-if="session.status === 'active' && !interviewerAnnouncement && session.questions[session.question_index]" class="current-question">{{ revealedQuestion }}</h2>
          <template v-else-if="session.status !== 'active'">
            <h2>{{ session.job_snapshot.title }}</h2>
            <p class="muted">简历：{{ session.resume_snapshot.name }} · 已回答 {{ session.turns.length }} 题</p>
            <p class="eyebrow">面试复盘</p>
          </template>
          </div>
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
          <div class="candidate-dialogue"><div class="candidate-speech"><h2 class="candidate-heading">我的回答</h2>
          <VoiceInterviewPanel :key="session.id" :session="session" :auto-connect="voiceAutoConnect" :microphone-device-id="devices.microphoneId" :speaker-device-id="devices.speakerId" :text-only="devices.textOnly" @updated="emit('updated', $event)" @elapsed="onVoiceElapsed" @clock-running="onClockRunning" @exit-request="exitDialog = true" @announcement="interviewerAnnouncement = $event" @phase="voicePhase = $event" />
          </div><div class="candidate-picture">
      <div v-if="devices.cameraStream" ref="cameraElement" class="camera-preview" :style="cameraStyle"><div class="camera-drag-bar" @pointerdown.prevent="startCameraDrag"><span>本地预览</span><button type="button" aria-label="拖动摄像头预览" title="拖动摄像头预览">移动</button></div><video ref="video" autoplay muted playsinline aria-label="本地摄像头预览" /><button class="camera-toggle" type="button" title="关闭摄像头" aria-label="关闭摄像头" @click="disableCamera">×</button></div><div v-if="!devices.cameraStream" class="camera-unavailable" aria-label="我的头像，摄像头已关闭"><span class="candidate-avatar"><img v-if="userAvatar" :src="userAvatar" alt="我的头像" /><span v-else>{{ (userName || '我').slice(0, 1) }}</span></span></div><strong>我</strong></div></div>
      <div v-if="session.status === 'active'" id="interview-room-controls" class="room-controls" aria-label="面试操作"><div id="interview-device-controls" class="device-controls"><button class="secondary camera-control" type="button" @click="devices.cameraStream ? disableCamera() : enableCamera()">{{ devices.cameraStream ? '关闭摄像头' : '开启摄像头' }}</button></div></div>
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
.studio-kicker { display:block; color:#167151; font-size:13px; font-weight:750; letter-spacing:2px; margin-bottom:7px; }
.studio-heading h1 { font-size:27px; line-height:1.3; margin:0; }
.ai-workspace :deep(button) { border-radius:999px; }
.ai-workspace > .studio-heading button { font-size:13px; padding:10px 18px; }
.setup-layout { display:grid; grid-template-columns:minmax(0,1.12fr) minmax(0,1fr); gap:24px; align-items:stretch; }
.interview-introduction { padding:38px; background:var(--mint-wash); border-radius:30px; display:flex; flex-direction:column; min-height:535px; }
.interview-introduction h2 { margin:0; font-size:44px; letter-spacing:-1.2px; line-height:1.2; color:#101713; }
.interview-introduction > p { color:#56705f; margin:16px 0 0; font-size:15px; }
.story-bottom { display:flex; justify-content:space-between; align-items:flex-end; gap:20px; margin-top:auto; padding-top:42px; }
.interview-introduction ul { list-style:none; padding:0; margin:0; display:grid; gap:13px; }
.interview-introduction li { display:flex; align-items:center; gap:13px; font-size:15px; color:#263e2e; }
.interview-introduction li span { font-size:13px; color:#688574; }
.ai-workspace .setup { display:flex; flex-direction:column; padding:34px; border:1px solid var(--studio-line); border-radius:26px; box-shadow:none; }
.setup h2 { margin:0; font-size:25px; letter-spacing:-.5px; }
.setup-fields { display:grid; gap:22px; margin:24px 0; }
.setup-fields label { display:grid; gap:9px; font-size:13px; font-weight:650; margin:0; }
.ai-workspace :deep(.styled-select > button) { min-height:44px; padding:10px 12px; border-radius:9px; background:#f8faf8; }
.scoring-rules { color:var(--studio-muted); font-size:13px; }
.scoring-rules summary { cursor:pointer; width:fit-content; }
.scoring-rules p { margin:8px 0 0; line-height:1.8; }
.setup-guidance { font-size:13px; color:var(--studio-muted); }
.setup-guidance p { margin:0 0 6px; }
.setup-foot { margin-top:auto; padding-top:12px; }
.setup-foot .primary { width:100%; min-height:50px; display:flex; justify-content:center; gap:10px; }
.setup-foot > p { font-size:13px; text-align:center; margin:12px 0 0; color:var(--studio-muted); }
.interview-history { display:grid; gap:14px; padding:0; background:transparent; border:0; box-shadow:none; }
.saved-session { display:flex; justify-content:space-between; align-items:center; gap:22px; width:100%; text-align:left; border:1px solid var(--studio-line); background:white; border-radius:20px; padding:23px 26px; }
.saved-session > div { min-width:0; display:grid; gap:7px; overflow-wrap:anywhere; }
.saved-session strong { font-size:16px; color:#101713; }
.saved-session small { color:var(--studio-muted); font-size:13px; }
.session-badge { justify-self:start; padding:3px 8px; border-radius:6px; background:var(--mint-wash); color:#146943; font-size:13px; font-weight:700; }
.session-badge.pending { background:#f0f3f0; color:var(--studio-muted); }
.saved-session > .history-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:8px; }
.history-actions button { font-size:13px; flex-shrink:0; }
.time-row { display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:-4px; }
.session-live { display:flex; align-items:center; gap:10px; font-size:13px; }
.session-live i { width:7px; height:7px; border-radius:50%; background:#00be80; box-shadow:0 0 0 4px #00be8015; }
.session-clock { font-size:22px; font-weight:750; font-variant-numeric:tabular-nums; }
.session-clock small { font-size:13px; font-weight:400; color:var(--studio-muted); }
.interview-columns { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:20px; align-items:stretch; }
.interviewer-stage,.response-stage,.transcript-history { min-width:0; min-height:430px; padding:28px; border:1px solid var(--studio-line); border-radius:26px; box-shadow:none; }
.interviewer-stage { background:var(--mint-wash); display:flex; flex-direction:column; }
.interviewer-avatar { display:grid; justify-items:center; gap:18px; padding-top:28px; padding-bottom:24px; margin:0; }
.interviewer-avatar small { font-size:13px; color:#688574; }
.module-progress { font-size:13px; color:#658370; margin:25px 0 10px; }
.current-question { font-size:22px; font-weight:700; line-height:1.7; letter-spacing:-.3px; margin:0; overflow-wrap:anywhere; }
.response-stage { display:flex; flex-direction:column; background:white; }
.room-controls { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:16px 22px; background:white; border:1px solid var(--studio-line); border-radius:20px; }
.device-controls { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.room-controls button { font-size:13px; padding:10px 14px; }
.room-controls :deep(.voice-controls) { flex:1; justify-content:flex-end; }
.camera-preview { position:fixed; z-index:5; width:160px; overflow:hidden; border-radius:16px; background:#243d30; color:#dbece0; box-shadow:0 8px 35px #102b2320; }
.camera-preview video { display:block; width:100%; aspect-ratio:4/3; object-fit:cover; transform:scaleX(-1); }
.camera-drag-bar { display:flex; align-items:center; justify-content:space-between; height:30px; padding:0 10px; background:#1c3126; font-size:13px; cursor:grab; touch-action:none; }
.camera-drag-bar button { padding:2px 6px; border:0; color:white; background:transparent; font-size:13px; cursor:grab; touch-action:none; }
.camera-toggle { position:absolute; top:36px; right:6px; width:25px; height:25px; padding:0; border:0; background:#10251a99; color:white; }
.opening-announcement { margin:20px 0; color:#365740; line-height:1.8; font-size:18px; }
.actions { display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }
.turn { border-top:1px solid var(--studio-line); padding-top:14px; margin-top:14px; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.review-module + .review-module { border-top:1px solid var(--studio-line); margin-top:18px; padding-top:12px; }
.review-score { font-size:32px; font-weight:700; }
.review-score small { font-size:15px; }
.dialog-backdrop { position:fixed; inset:0; z-index:120; display:grid; place-items:center; padding:20px; background:#10251a66; backdrop-filter:blur(5px); }
.dialog { width:min(480px,100%); padding:30px; border-radius:24px; box-shadow:0 30px 100px #102d2530; }
.exit-actions { display:grid; gap:10px; margin:22px 0 12px; }
.resume-check { min-width:0; }
@media(max-width:1000px) { .interview-introduction { padding:28px; }.interview-introduction h2 { font-size:35px; }.story-bottom { gap:12px; }.story-bottom :deep(.interview-orb) { width:98px; height:98px; } }
@media(max-width:700px) { .ai-workspace { gap:18px; }.ai-workspace > .studio-heading { flex-direction:row; align-items:center; }.studio-heading h1 { font-size:24px; }.studio-kicker { font-size:9px; }.setup-layout,.interview-columns { grid-template-columns:1fr; gap:18px; }.interview-introduction { min-height:310px; padding:26px; }.interview-introduction h2 { font-size:32px; }.story-bottom { padding-top:28px; }.interview-introduction ul { gap:8px; }.setup { padding:25px; }.setup h2 { font-size:23px; }.interviewer-stage,.response-stage,.transcript-history { min-height:350px; padding:24px; }.interviewer-avatar { padding-top:10px; }.current-question { font-size:20px; }.saved-session { flex-direction:column; align-items:stretch; padding:22px; }.saved-session > .history-actions { justify-content:flex-start; }.room-controls { padding:14px; }.room-controls :deep(.voice-controls) { flex-basis:100%; justify-content:flex-start; }.camera-preview { width:132px; }.session-clock { font-size:19px; } }
</style>

<style scoped>
.interview-introduction{position:relative;min-height:520px;padding:43px;background:#ecffe0;border-radius:28px}
.interview-invitation{align-self:flex-start;display:inline-flex;align-items:center;gap:7px;background:#ffffff99;border-radius:20px;padding:7px 11px;font-size:13px;color:#446953;margin-bottom:25px}
.interview-invitation:before{content:"";width:5px;height:5px;background:#409b6e;border-radius:50%}
.interview-introduction h2{font-size:39px;line-height:1.4;letter-spacing:-1.5px}
.interview-introduction>p{line-height:1.9;max-width:350px}
.setup-mascot{display:flex;justify-content:flex-end;margin:18px 0 24px}
.setup-mascot :deep(.interview-owl){width:116px;height:116px}
.setup-flow{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));list-style:none;margin:auto 0 0;padding:26px 0 0;border-top:1px solid #cce1c4}
.setup-flow li{display:block;padding:0 12px 0 0;min-width:0}
.setup-flow li+li{border-left:1px solid #cce1c4;padding-left:16px}
.setup-flow li>span{display:flex;align-items:center;gap:9px;font-size:13px;font-weight:700;color:#376349;margin-bottom:12px}
.setup-flow li>span:after{content:"";width:24px;height:1px;background:#8caf92}
.setup-flow strong{font-size:13px;line-height:1.6;display:block}
.setup-flow p{font-size:13px;line-height:1.7;color:#6f826e;margin:7px 0 0}
.setup-field-title{display:flex;align-items:center;gap:10px;font-size:15px}
.setup-field-title b{display:grid;place-items:center;width:27px;height:27px;background:#edf7e9;border-radius:8px;color:#528168;font-size:13px}
.setup-fields{gap:29px;margin-top:29px}
.setup :deep(.styled-select>button){min-height:52px;border-radius:12px;padding:14px 16px}
.setup-foot .primary{justify-content:space-between;padding:16px 22px}
@media(max-width:700px){.interview-introduction{min-height:0;padding:28px}.interview-introduction h2{font-size:30px}.setup-mascot{margin:20px 0}.setup-mascot :deep(.interview-owl){width:100px;height:100px}.setup-flow{padding-top:22px}.setup-flow li{padding-right:8px}.setup-flow li+li{padding-left:10px}.setup-flow strong{font-size:13px}.setup-flow p{font-size:13px}}
</style>

<style scoped>
.conversation-room{gap:14px;padding-top:20px}.conversation-room .interview-columns{display:flex;flex-direction:column;gap:20px;min-height:0}.conversation-room .interviewer-stage{display:grid;grid-template-columns:115px minmax(0,1fr);gap:22px;align-items:center;background:#f0f7eb;border:1px solid #dfe9d8;border-radius:24px;padding:20px 27px;min-height:0}.conversation-room .interviewer-avatar{padding:0;margin:0;gap:6px}.conversation-room .interviewer-avatar :deep(.interview-owl){width:88px;height:88px}.host-phase{font-size:9px;color:#71916b}.interviewer-speech{min-width:0}.conversation-room .module-progress{font-size:13px;margin:0 0 10px}.conversation-room .current-question,.conversation-room .opening-announcement{position:relative;background:white;border:1px solid #e1e8db;border-radius:4px 19px 19px 19px;padding:17px 22px;font-size:20px;line-height:1.7;margin:0}.conversation-room .current-question:before,.conversation-room .opening-announcement:before{content:"";position:absolute;left:-7px;top:24px;width:13px;height:13px;background:white;border-left:1px solid #e1e8db;border-bottom:1px solid #e1e8db;transform:rotate(45deg)}.conversation-room .interviewer-stage>.note,.conversation-room .interviewer-stage>button{grid-column:2}.conversation-room .response-stage{display:flex;flex-direction:column;min-height:0;border-radius:24px;padding:20px 27px}.candidate-dialogue{display:grid;grid-template-columns:minmax(0,1fr) 115px;gap:22px;flex:1;min-height:0}.candidate-speech{min-width:0;min-height:0;display:flex;flex-direction:column}.candidate-heading{font-size:13px;color:#63755d;margin:0 0 10px!important}.candidate-picture{display:flex;flex-direction:column;align-items:center;gap:10px;padding-top:30px}.candidate-picture>strong{font-size:13px;color:#60745d}.conversation-room .camera-preview{position:relative;top:auto;left:auto;right:auto;transform:none;width:104px;height:96px;border-radius:17px;border:1px solid #d9e2d2;box-shadow:none;z-index:5}.conversation-room .camera-preview video{width:100%;height:100%;object-fit:cover}.conversation-room .camera-drag-bar{position:absolute;z-index:2;top:0;left:0;right:0;padding:4px;font-size:8px;background:#ffffffba}.conversation-room .camera-drag-bar button{font-size:8px;padding:2px 5px}.conversation-room .camera-toggle{display:none}.camera-unavailable{width:104px;height:96px;display:grid;place-items:center;background:#e9efe4;border:1px solid #d9e2d2;border-radius:17px;color:#81917b;font-size:13px}.conversation-room .room-controls{border:0;border-top:1px solid #e8eee3;border-radius:0;padding:13px 0 0;margin-top:15px;background:transparent;flex-shrink:0}.conversation-room :deep(.voice-panel){position:relative;flex:1;min-height:0;background:#f6f8f3;border:1px solid #e1e7dc;border-radius:19px 4px 19px 19px;padding:14px 20px;gap:10px}.conversation-room :deep(.voice-panel):after{content:"";position:absolute;right:-7px;top:24px;width:13px;height:13px;background:#f6f8f3;border-top:1px solid #e1e7dc;border-right:1px solid #e1e7dc;transform:rotate(45deg)}.conversation-room :deep(.response-heading h2){font-size:13px}.conversation-room :deep(.voice-status){font-size:13px}.conversation-room :deep(.transcript-field){min-height:0}.conversation-room :deep(.transcript-field textarea){min-height:0;resize:none;overflow-y:auto;font-size:15px;line-height:1.9}.conversation-room :deep(.transcript-footer){padding-top:6px;font-size:13px}.interviewer-speaking .interviewer-avatar :deep(.interview-owl){animation:owl-speak 1.6s ease-in-out infinite}@keyframes owl-speak{50%{transform:translateY(-3px) rotate(2deg)}}
@media(min-width:801px){:global(.main:has(.conversation-room)){padding-bottom:0}.conversation-room{height:calc(100dvh - 78px);display:flex;flex-direction:column;padding-bottom:16px}.conversation-room>.studio-heading,.conversation-room>.time-row{flex-shrink:0}.conversation-room .interview-columns{flex:1}.conversation-room .response-stage{flex:1}.candidate-dialogue{grid-template-rows:minmax(0,1fr)}.conversation-room :deep(.voice-panel){overflow-y:auto}.conversation-room .room-controls button{padding:9px 12px;font-size:13px}.conversation-room .interviewer-stage{flex-shrink:0}.conversation-room .studio-kicker{display:none}}
@media(min-width:801px) and (max-height:760px){.conversation-room{gap:10px;padding-top:12px;padding-bottom:10px}.conversation-room .interviewer-stage{padding:12px 22px;grid-template-columns:90px minmax(0,1fr)}.conversation-room .interviewer-avatar :deep(.interview-owl){width:66px;height:66px}.conversation-room .current-question,.conversation-room .opening-announcement{font-size:18px;padding:13px 18px}.conversation-room .response-stage{padding:14px 22px}.conversation-room .session-clock{font-size:18px}.conversation-room .room-controls{margin-top:10px;padding-top:10px}}
@media(max-width:800px){.conversation-room .interviewer-stage{grid-template-columns:76px minmax(0,1fr);padding:20px;gap:16px}.conversation-room .interviewer-avatar :deep(.interview-owl){width:72px;height:72px}.conversation-room .current-question,.conversation-room .opening-announcement{font-size:18px;padding:16px}.conversation-room .response-stage{padding:20px}.candidate-dialogue{grid-template-columns:minmax(0,1fr) 76px;gap:15px}.conversation-room .camera-preview,.camera-unavailable{width:76px;height:85px}.conversation-room :deep(.voice-panel){padding:14px;min-height:280px}.conversation-room :deep(.transcript-field textarea){min-height:180px}.conversation-room .room-controls :deep(.voice-controls){flex-basis:100%}}
@media(prefers-reduced-motion:reduce){.interviewer-speaking .interviewer-avatar :deep(.interview-owl){animation:none}}
</style>

<style scoped>
@media(min-width:801px){:global(body:has(.conversation-room) .site-footer){display:none}:global(body:has(.conversation-room) .layout){min-height:0}:global(body:has(.conversation-room)){overflow:hidden}:global(body:has(.conversation-room) .main){padding-top:0;padding-bottom:0}.conversation-room{height:calc(100dvh - 76px);margin-top:0}}
</style>

<style scoped>
.conversation-room .interviewer-stage{grid-template-columns:145px minmax(0,1fr);padding:20px 28px}.conversation-room .interviewer-avatar :deep(.interview-owl){width:120px;height:120px}.conversation-room .interviewer-avatar{position:relative}.interviewer-speaking .interviewer-avatar:before{content:"";position:absolute;width:120px;height:120px;border:2px solid #96bd89;border-radius:50%;animation:owl-ring 1.5s ease-out infinite;pointer-events:none}.interviewer-speaking .current-question:after,.interviewer-speaking .opening-announcement:after{content:"";display:inline-block;width:2px;height:19px;background:#6e9566;vertical-align:middle;margin-left:4px;animation:owl-cursor .6s infinite alternate}@keyframes owl-ring{from{transform:scale(.85);opacity:.6}to{transform:scale(1.18);opacity:0}}@keyframes owl-cursor{to{opacity:0}}
@media(min-width:801px) and (max-height:760px){.conversation-room .interviewer-stage{grid-template-columns:120px minmax(0,1fr);padding:14px 22px}.conversation-room .interviewer-avatar :deep(.interview-owl){width:100px;height:100px}.interviewer-speaking .interviewer-avatar:before{width:100px;height:100px}}
@media(max-width:800px){.conversation-room .interviewer-stage{grid-template-columns:90px minmax(0,1fr);gap:16px;padding:20px}.conversation-room .interviewer-avatar :deep(.interview-owl){width:88px;height:88px}}
@media(prefers-reduced-motion:reduce){.interviewer-speaking .interviewer-avatar:before,.interviewer-speaking .current-question:after{animation:none}}
</style>

<style scoped>
.conversation-room .candidate-dialogue{grid-template-columns:minmax(0,1fr) 160px;gap:25px}.conversation-room .candidate-picture{padding-top:28px}.conversation-room .camera-preview,.conversation-room .camera-unavailable{width:152px;height:114px;min-height:114px;border-radius:17px}.conversation-room .camera-preview video{aspect-ratio:4/3;object-fit:cover}.conversation-room .camera-drag-bar{padding:5px 7px;font-size:9px}.conversation-room .camera-drag-bar button{font-size:9px;padding:2px 6px}
@media(min-width:801px) and (max-height:760px){.conversation-room .candidate-dialogue{grid-template-columns:minmax(0,1fr) 140px;gap:22px}.conversation-room .camera-preview,.conversation-room .camera-unavailable{width:132px;height:99px;min-height:99px}}
@media(max-width:800px){.conversation-room .candidate-dialogue{grid-template-columns:minmax(0,1fr) 96px;gap:16px}.conversation-room .camera-preview,.conversation-room .camera-unavailable{width:92px;height:69px;min-height:69px;border-radius:12px}.conversation-room .camera-drag-bar span{display:none}}
</style>

<style scoped>
@media(min-width:801px){.conversation-room :deep(.voice-panel){gap:7px}.conversation-room :deep(.voice-status){line-height:1.3}.conversation-room :deep(.response-heading){min-height:20px}.conversation-room :deep(.voice-wave){height:18px}.conversation-room :deep(.transcript-footer){padding-top:4px;line-height:1.3}.conversation-room .response-stage{padding-top:15px;padding-bottom:15px}.conversation-room .candidate-heading{margin-bottom:7px!important}}
</style>

<style scoped>
.conversation-room :deep(.voice-panel){overflow-x:hidden;scrollbar-width:none}.conversation-room :deep(.voice-panel::-webkit-scrollbar){display:none}.conversation-room :deep(.transcript-field){min-width:0;width:100%}.conversation-room :deep(.transcript-field textarea){min-width:0;max-width:100%;white-space:pre-wrap;overflow-wrap:anywhere;overflow-x:hidden;scrollbar-width:none}.conversation-room :deep(.transcript-field textarea::-webkit-scrollbar){display:none}.candidate-avatar{display:grid;place-items:center;width:72px;height:72px;border-radius:50%;overflow:hidden;background:#d6e6cc;color:#365a40;font-size:27px;font-weight:600}.candidate-avatar img{width:100%;height:100%;object-fit:cover}.conversation-room .camera-unavailable{padding:10px}.conversation-room :deep(.transcript-footer){flex-wrap:wrap}
@media(min-width:801px) and (max-height:760px){.candidate-avatar{width:64px;height:64px;font-size:24px}}@media(max-width:800px){.candidate-avatar{width:48px;height:48px;font-size:19px}.conversation-room .camera-unavailable{padding:8px}}
</style>
<style scoped>
@media(min-width:801px) and (max-height:760px){.conversation-room{gap:10px}.conversation-room .interview-columns{gap:14px}.conversation-room .response-stage{padding-top:12px;padding-bottom:12px}}
</style>
<style scoped>
@media(min-width:801px){.conversation-room :deep(.transcript-field textarea){min-height:72px}}
</style>
