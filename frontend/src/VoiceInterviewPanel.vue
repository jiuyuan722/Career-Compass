<script setup lang="ts">
import { watch, computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, json } from './api'
import type { Interview } from './api'
import { mergeTranscript } from './transcript'
import ProcessingIndicator from './ProcessingIndicator.vue'

const props = defineProps<{ session: Interview; microphoneDeviceId?: string; speakerDeviceId?: string; textOnly?: boolean; autoConnect?: boolean }>()
const emit = defineEmits<{ updated: [session: Interview]; elapsed: [seconds: number]; clockRunning: [running: boolean]; exitRequest: []; announcement: [text: string]; phase: [state: string] }>()
let userPaused = false
let pendingQuestionPlayback = false
const state = ref('disconnected')
watch(state, value => emit('phase', value), { immediate: true })
const transcript = ref('')
let serverTranscript = ''
let draftEdited = false
function receiveTranscript(text: string) {
  transcript.value = draftEdited ? mergeTranscript(serverTranscript, transcript.value, text).slice(0, 10000) : text
  serverTranscript = text
}
const error = ref('')
let aiFailure = false
const connected = ref(false)
const connecting = ref(false)
const muted = ref(false)
const editing = ref(false)
const correction = ref('')
const revisionBusy = ref(false)
const lastTurn = computed(() => props.session.turns.at(-1))
const label = computed(() => ({ disconnected: '尚未连接', connecting: '正在连接', paused: '已暂停',
  synthesizing: '准备播报', speaking: '面试官正在提问', listening: muted.value ? '麦克风已关闭' : '请回答',
  finalizing: '正在确认转写', generating: '准备下一题', finished: '生成面试复盘', ready: '问题已就绪' }[state.value] || '语音面试'))
const processingAnswer = computed(() => state.value === 'finalizing' || state.value === 'generating')
let socket: WebSocket | undefined
let heartbeat: ReturnType<typeof setInterval> | undefined
let audio: AudioContext | undefined
let stream: MediaStream | undefined
let capture: AudioWorkletNode | undefined
let microphone: MediaStreamAudioSourceNode | undefined
let silent: GainNode | undefined
let sources = new Set<AudioBufferSourceNode>()
let playAt = 0
let playbackFinished = false
let started = false
let closingPlayback = false
let closingRequestedFor = ''
let generation = 0
let destroyed = false
let intent = ''
let pendingFlush: (() => void) | undefined
let openingTimer: ReturnType<typeof setTimeout> | undefined

function send(type: string, fields: Record<string, unknown> = {}) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type, event_id: crypto.randomUUID(), ...fields }))
}
function stopCapture() {
  capture?.disconnect()
  microphone?.disconnect()
  silent?.disconnect()
  capture = undefined
  microphone = undefined
  stream?.getTracks().forEach(track => { track.enabled = false })
}
function stopPlayback() {
  generation++
  for (const source of sources) { source.onended = null; try { source.stop() } catch { /* already ended */ } }
  sources.clear()
  playAt = 0
  started = false
  playbackFinished = false
  closingPlayback = false
}
async function startCapture() {
  stopCapture()
  if (!audio || !stream || muted.value || state.value !== 'listening') return
  await audio.resume()
  stream.getTracks().forEach(track => { track.enabled = true })
  capture = new AudioWorkletNode(audio, 'voice-capture')
  capture.port.onmessage = event => {
    if (event.data === 'flushed') { pendingFlush?.(); pendingFlush = undefined; return }
    if (event.data instanceof ArrayBuffer && state.value === 'listening' && socket?.readyState === WebSocket.OPEN) {
      if (socket.bufferedAmount > 128000) { pause(); error.value = '网络发送缓慢，已暂停。请恢复后继续回答。'; return }
      socket.send(event.data)
    }
  }
  microphone = audio.createMediaStreamSource(stream)
  silent = audio.createGain()
  silent.gain.value = 0
  microphone.connect(capture)
  capture.connect(silent)
  silent.connect(audio.destination)
}
async function flushCapture() {
  if (!capture) return
  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => { pendingFlush = undefined; reject(new Error('音频缓冲未完成，请重试。')) }, 1500)
    pendingFlush = () => { clearTimeout(timeout); resolve() }
    capture!.port.postMessage('flush')
  })
}
function maybeFinished() {
  if (playbackFinished && !sources.size && started && connected.value) {
    started = false
    if (closingPlayback) {
      closingPlayback = false
      send('closing_finished')
    } else send('playback_finished')
  }
}
async function play(bytes: ArrayBuffer) {
  if (!audio || !bytes.byteLength || !['synthesizing', 'speaking'].includes(state.value)) return
  const currentGeneration = generation
  await audio.resume()
  if (currentGeneration !== generation) return
  if (bytes.byteLength % 2) { error.value = '语音音频格式异常，请重连。'; return }
  const data = new DataView(bytes)
  const buffer = audio.createBuffer(1, bytes.byteLength / 2, 16000)
  const channel = buffer.getChannelData(0)
  for (let i = 0; i < channel.length; i++) channel[i] = data.getInt16(i * 2, true) / 32768
  const source = audio.createBufferSource()
  source.buffer = buffer
  source.connect(audio.destination)
  if (!started) { started = true; state.value = 'speaking'; send('playback_started') }
  const start = Math.max(audio.currentTime + .02, playAt)
  playAt = start + buffer.duration
  sources.add(source)
  source.onended = () => { sources.delete(source); source.disconnect(); if (currentGeneration === generation) maybeFinished() }
  source.start(start)
}
function requestQuestion() {
  if (userPaused) return
  if (props.session.status !== 'active' || props.session.pending_question || props.session.pending_closing || !connected.value) return
  stopCapture()
  stopPlayback()
  emit('clockRunning', true)
  if (props.textOnly) {
    state.value = 'synthesizing'
    pendingQuestionPlayback = false
    send('text_question', { question_index: props.session.question_index })
    return
  }
  pendingQuestionPlayback = false
  state.value = 'synthesizing'
  send('play', { question_index: props.session.question_index })
}
function updateSession(session: Interview) {
  if (session.pending_question) pendingQuestionPlayback = true
  emit('updated', session)
  if (aiFailure && !session.voice_error) { error.value = ''; aiFailure = false }
  if (session.voice_error) {
    aiFailure = true
    stopCapture(); stopPlayback()
    state.value = 'paused'
    error.value = `${session.voice_error_message || 'AI 处理失败，请重试。'} 已提交回答已保存。`
  } else if (session.status === 'reviewing') {
    emit('clockRunning', false)
    stopCapture(); stopPlayback(); state.value = 'finished'
  } else if (session.status === 'completed') {
    disconnect()
  } else if (session.pending_closing && connected.value && closingRequestedFor !== session.id) {
    closingRequestedFor = session.id
    state.value = 'synthesizing'
    send(props.textOnly ? 'text_closing' : 'play_closing')
  } else if (session.pending_question) {
    state.value = userPaused ? 'paused' : 'generating'
  }
}
function disconnect() {
  emit('clockRunning', false)
  if (openingTimer) { clearTimeout(openingTimer); openingTimer = undefined }
  if (heartbeat) clearInterval(heartbeat)
  heartbeat = undefined
  stopCapture()
  stopPlayback()
  socket?.close()
  socket = undefined
  stream?.getTracks().forEach(track => track.stop())
  stream = undefined
  void audio?.close()
  audio = undefined
  connected.value = false
  state.value = 'disconnected'
}
async function connect() {
  if (connecting.value) return
  connecting.value = true
  state.value = 'connecting'
  error.value = ''
  try {
    disconnect()
    state.value = 'connecting'
    if (!window.AudioContext || !window.isSecureContext) throw new Error('请使用支持音频的浏览器，并通过 HTTPS 或 localhost 打开。')
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { ...(props.microphoneDeviceId ? { deviceId: { exact: props.microphoneDeviceId } } : {}), channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      stream.getTracks().forEach(track => { track.enabled = false })
    } catch { throw new Error('麦克风不可用，请回到设备检测页重新选择麦克风。') }
    audio = new AudioContext()
    if (props.speakerDeviceId && 'setSinkId' in audio) await (audio as AudioContext & { setSinkId: (id: string) => Promise<void> }).setSinkId(props.speakerDeviceId)
    await audio.audioWorklet.addModule('/voice-capture.js')
    await audio.resume()
    const root = `/interviews/${props.session.id}`
    const checkpoint = await api<{ transcript: string; elapsed_seconds: number; played_index: number; interview: Interview }>(root + '/voice-state')
    receiveTranscript(checkpoint.transcript)
    emit('elapsed', checkpoint.elapsed_seconds)
    updateSession(checkpoint.interview)
    const connection = await api<{ url: string; protocols: string[] }>(root + '/voice-session', json('POST', { consent: true }))
    if (destroyed) { disconnect(); return }
    state.value = 'connecting'
    const target = new URL(connection.url, location.href)
    target.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(target, connection.protocols)
    socket = ws
    ws.binaryType = 'arraybuffer'
    let chain = Promise.resolve()
    ws.onmessage = message => {
      chain = chain.then(async () => {
        if (socket !== ws) return
        if (message.data instanceof ArrayBuffer) { await play(message.data); return }
        const event = JSON.parse(message.data)
        if (event.type === 'ready') {
          connected.value = true
          state.value = 'paused'
          receiveTranscript(event.transcript)
          updateSession(event.interview)
          await nextTick()
          // Reconnection restores the draft and stays paused. First use plays the question.
          if (event.interview.status === 'active' && !event.interview.voice_error && checkpoint.played_index !== event.interview.question_index) requestQuestion()
        } else if (event.type === 'question_text') {
          if (event.purpose === 'opening') {
            emit('announcement', event.question)
            if (openingTimer) clearTimeout(openingTimer)
            openingTimer = setTimeout(() => { openingTimer = undefined; send('opening_finished', { text_mode: true }) }, 4000)
          } else if (event.purpose === 'closing') {
            emit('announcement', event.question)
            if (openingTimer) clearTimeout(openingTimer)
            openingTimer = setTimeout(() => { openingTimer = undefined; send('text_closing_finished') }, 4000)
          } else if (event.purpose === 'question') {
            emit('announcement', '')
          }
        } else if (event.type === 'audio_start') {
          stopPlayback()
          closingPlayback = event.purpose === 'closing'
          emit('announcement', event.purpose === 'opening' ? event.text : '')
          state.value = 'synthesizing'
        } else if (event.type === 'audio_end') {
          if (!['synthesizing', 'speaking'].includes(state.value)) return
          playbackFinished = true
          if (!started) throw new Error('未收到播报音频，请重新连接。')
          maybeFinished()
        } else if (event.type === 'listening') {
          emit('announcement', '')
          intent = ''
          receiveTranscript(event.transcript)
          state.value = 'listening'
          if (!muted.value) await startCapture()
        } else if (event.type === 'transcript') {
          receiveTranscript(event.text)
        } else if (event.type === 'paused') {
          state.value = 'paused'
          if (intent === 'resume') { intent = ''; resume() }
          else if (pendingQuestionPlayback && !userPaused) { await nextTick(); requestQuestion() }
        } else if (event.type === 'heartbeat') {
          emit('elapsed', event.elapsed_seconds)
          if (typeof event.clock_running === 'boolean') emit('clockRunning', event.clock_running && !userPaused && props.session.status === 'active')
        } else if (event.type === 'answer_saved') {
          transcript.value = ''; serverTranscript = ''; draftEdited = false
          updateSession(event.interview)
        } else if (event.type === 'interview') {
          const previousIndex = props.session.question_index
          updateSession(event.interview)
          await nextTick()
          if (event.elapsed_seconds !== undefined) emit('elapsed', event.elapsed_seconds)
          if (event.interview.pending_closing && closingRequestedFor !== event.interview.id) {
            closingRequestedFor = event.interview.id
            state.value = 'synthesizing'
            send(props.textOnly ? 'text_closing' : 'play_closing')
          } else if (event.interview.status === 'active' && !event.interview.voice_error && !event.interview.pending_question && !event.interview.pending_closing &&
            (pendingQuestionPlayback || event.interview.question_index > previousIndex || state.value === 'generating')) requestQuestion()
        } else if (event.type === 'closing_skipped') {
          closingPlayback = false
          updateSession(event.interview)
        } else if (event.type === 'error') {
          error.value = event.message
          if (event.code !== 'busy') { stopCapture(); stopPlayback(); state.value = 'paused' }
        }
      }).catch(cause => { error.value = cause instanceof Error ? cause.message : '语音处理失败'; pause() })
    }
    ws.onclose = () => {
      if (socket !== ws) return
      connected.value = false
      emit('clockRunning', false)
      stopCapture(); stopPlayback()
      state.value = 'disconnected'
      if (heartbeat) clearInterval(heartbeat)
      stream?.getTracks().forEach(track => track.stop())
      if (!destroyed && props.session.status !== 'completed') error.value = '语音连接已断开。已提交回答会保留；当前题需重新作答。'
    }
    ws.onerror = () => { if (socket === ws) error.value = '无法连接语音服务，请检查网络后重试。' }
    heartbeat = setInterval(() => send('heartbeat'), 2500)
  } catch (cause) {
    disconnect()
    error.value = cause instanceof Error ? cause.message : '麦克风不可用，请检查设备和浏览器权限。'
  } finally { connecting.value = false }
}
function pause() {
  userPaused = true
  emit('clockRunning', false)
  stopCapture(); stopPlayback()
  state.value = 'paused'
  send('pause')
}
function resume() {
  error.value = ''
  userPaused = false
  emit('clockRunning', true)
  if (props.session.voice_error) { intent = 'resume'; send('retry'); return }
  if (props.session.status !== 'active') return
  if (state.value === 'paused') {
    // The server knows whether this question finished playback.
    send('resume')
  }
}
function toggleMute() {
  muted.value = !muted.value
  if (muted.value) stopCapture()
  else if (state.value === 'listening') void startCapture().catch(() => { pause(); error.value = '麦克风不可用，请重新检测设备。' })
}
async function answerEnd() {
  if (state.value === 'finalizing') return
  const previousState = state.value
  try {
    if (draftEdited || muted.value || state.value === 'paused') {
      if (!transcript.value.trim()) { error.value = '请填写回答。'; return }
      stopCapture()
      state.value = 'finalizing'
      send('text_answer', { text: transcript.value, submission_id: crypto.randomUUID(), question_index: props.session.question_index })
      return
    }
    state.value = 'finalizing'
    await flushCapture()
    stopCapture()
    send('answer_end', { submission_id: crypto.randomUUID(), question_index: props.session.question_index })
  } catch (cause) {
    state.value = previousState
    error.value = cause instanceof Error ? cause.message : '提交失败，请重试。'
  }
}
async function saveCorrection() {
  if (!lastTurn.value?.id || revisionBusy.value) return
  revisionBusy.value = true
  try {
    const next = await api<Interview>(`/interviews/${props.session.id}/turns/${lastTurn.value.id}/transcript`, json('PATCH', { text: correction.value }))
    emit('updated', next)
    editing.value = false
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '修正失败' }
  finally { revisionBusy.value = false }
}
function skipReverse() {
  stopCapture()
  send('text_answer', { text: '跳过反向提问', submission_id: crypto.randomUUID(), question_index: props.session.question_index })
  state.value = 'finalizing'
}
onMounted(() => { if (props.autoConnect) void connect() })
onBeforeUnmount(() => { destroyed = true; if (openingTimer) clearTimeout(openingTimer); disconnect() })
</script>

<template>
  <section class="voice-panel" aria-label="实时语音面试">
    <header class="response-heading"><h2>实时语音回答</h2><div class="voice-wave" :class="{ active: state === 'listening' && !muted }" aria-hidden="true"><i v-for="n in 9" :key="n" :style="{ '--n': n }" /></div></header>
    <div v-if="!processingAnswer" class="voice-status" role="status"><span :class="['voice-dot', { live: state === 'listening' && !muted }]" />{{ label }}</div>
    <p v-if="error" class="banner error" role="alert">{{ error }}</p>
    <template v-if="!connected">
      <p class="muted">{{ connecting ? '正在自动连接语音面试…' : '连接中断后可重试；原始录音不会保存。' }}</p>
      <button v-if="!connecting" type="button" class="primary" @click="connect">重新连接</button>
    </template>
    <template v-else>
      <Teleport v-if="session.status === 'active'" to="#interview-device-controls" defer><button type="button" class="secondary" :disabled="!['listening', 'paused'].includes(state)" @click="toggleMute">{{ muted ? '打开麦克风' : '关闭麦克风' }}</button></Teleport>
      <Teleport v-if="session.status === 'active'" to="#interview-room-controls" defer><div class="voice-controls">
        <ProcessingIndicator v-if="processingAnswer" :label="label" />
        <button v-if="session.modules?.[session.question_index] === '反向提问'" type="button" class="secondary" :disabled="!['listening', 'paused'].includes(state)" @click="skipReverse">跳过反向提问</button>
        <button type="button" class="primary" :disabled="!['listening', 'paused'].includes(state)" @click="answerEnd">回答结束</button>

        <button v-if="state === 'paused'" type="button" class="secondary" :disabled="!!session.voice_error" @click="resume">继续回答</button>
        <button v-else type="button" class="secondary" @click="pause">暂停面试</button>
        <button type="button" class="danger" :disabled="!!session.pending_question || !!session.pending_closing || state === 'finalizing'" @click="emit('exitRequest')">结束面试</button>
      </div></Teleport>
      <button v-if="session.voice_error" type="button" class="secondary" @click="error = ''; send('retry')">重试 AI 处理</button>
      <label v-if="session.status === 'active'" class="transcript-field"><span class="sr-only">实时转写</span>
        <textarea v-model="transcript" rows="9" maxlength="10000" :readonly="!['listening', 'paused'].includes(state)" @input="draftEdited = true" placeholder="回答内容会实时显示；点击“回答结束”后才会提交。" />
      </label>
      <div v-if="session.status === 'active'" class="transcript-footer"><span>{{ transcript.length }} 字</span><span v-if="['listening', 'paused'].includes(state)">可直接编辑当前回答</span></div>
      <button v-if="session.scoring_version !== 'evidence-v2' && state === 'paused' && lastTurn?.id" type="button" class="link" @click="editing = !editing; correction = lastTurn.answer">修正上一条转写</button>
      <form v-if="editing" @submit.prevent="saveCorrection">
        <label>修正上一条回答<textarea v-model="correction" rows="4" required maxlength="10000" /></label>
        <button type="submit" class="secondary" :disabled="revisionBusy || !correction.trim()">保存并重新评价</button>
      </form>
    </template>
  </section>
</template>

<style scoped>
.voice-panel { display:flex; flex:1; flex-direction:column; gap:16px; min-width:0; }
.response-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.response-heading h2 { margin:0; font-size:16px; }
.voice-wave { display:flex; align-items:center; gap:3px; height:26px; }
.voice-wave i { width:3px; height:calc(6px + mod(var(--n), 4) * 5px); border-radius:4px; background:#00be80; }
.voice-wave.active i { animation:wave 1s ease-in-out infinite alternate; animation-delay:calc(var(--n) * -100ms); }
@keyframes wave { to { transform:scaleY(.4); } }
@media(prefers-reduced-motion:reduce) { .voice-wave.active i { animation:none; } }
.transcript-field { display:flex; flex:1; margin:0; }
.transcript-field textarea { min-height:220px; flex:1; resize:vertical; border:0; border-radius:0; padding:8px 0; background:transparent; font-size:16px; line-height:1.9; box-shadow:none; }
.transcript-field textarea:focus-visible { outline:2px solid #00be80; outline-offset:5px; border-radius:6px; }
.transcript-footer { display:flex; align-items:center; justify-content:space-between; gap:10px; padding-top:14px; border-top:1px solid #e1e8e3; color:#6e7973; font-size:13px; }
.sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
.voice-status { display: flex; gap: 8px; align-items: center; font-weight: 600; color: #334155; }
.voice-dot { width: 10px; height: 10px; border-radius: 50%; background: #94a3b8; }
.voice-dot.live { background: #16a34a; box-shadow: 0 0 0 4px #dcfce7; }
.voice-consent { display: flex; gap: 8px; align-items: flex-start; font-size: 15px; line-height: 1.6; }
.voice-consent input { width: auto; flex-shrink: 0; margin-top: 5px; }
.voice-controls { display: flex; gap: 10px; flex-wrap: wrap; }
textarea { width: 100%; box-sizing: border-box; }
form { display: grid; gap: 12px; }
</style>
