<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from './api'
import StyledSelect from './StyledSelect.vue'

export type InterviewDevices = { microphoneId: string; cameraId: string; speakerId: string; cameraStream: MediaStream | null; textOnly: boolean }
const props = defineProps<{ entering?: boolean }>()
const emit = defineEmits<{ ready: [devices: InterviewDevices]; back: [] }>()
const consent = ref(false)
const cameraEnabled = ref(true)
const cameraStream = ref<MediaStream | null>(null)
const microphoneStream = ref<MediaStream | null>(null)
const cameraId = ref('')
const microphoneId = ref('')
const speakerId = ref('')
const cameras = ref<MediaDeviceInfo[]>([])
const microphones = ref<MediaDeviceInfo[]>([])
const speakers = ref<MediaDeviceInfo[]>([])
const cameraOptions = computed(() => cameras.value.map((item, index) => ({ value: item.deviceId, label: item.label || `摄像头 ${index + 1}` })).concat(cameras.value.length ? [] : [{ value: '', label: '未检测到摄像头（可继续）' }]))
const microphoneOptions = computed(() => microphones.value.map((item, index) => ({ value: item.deviceId, label: item.label || `麦克风 ${index + 1}` })).concat(microphones.value.length ? [] : [{ value: '', label: '未检测到麦克风' }]))
const speakerOptions = computed(() => speakers.value.map((item, index) => ({ value: item.deviceId, label: item.label || `扬声器 ${index + 1}` })).concat(canChooseSpeaker ? [] : [{ value: '', label: '使用系统默认扬声器（浏览器不支持选择）' }]))
const checking = ref(false)
const switchingMicrophone = ref(false)
const networkOk = ref(false)
const speechConfigured = ref(false)
const ttsOk = ref(false)
const heardAudio = ref(false)
const textOnly = ref(false)
const recording = ref(false)
const recognizing = ref(false)
const asrAvailable = ref(false)
const transcript = ref('')
const recognized = ref(false)
const micError = ref('')
const error = ref('')
const video = ref<HTMLVideoElement | null>(null)
const canChooseSpeaker = typeof AudioContext !== 'undefined' && 'setSinkId' in AudioContext.prototype
const canEnter = computed(() => networkOk.value && speechConfigured.value && ttsOk.value && heardAudio.value &&
  asrAvailable.value && recognized.value && !!microphoneId.value && !switchingMicrophone.value)
let audio: AudioContext | undefined
let capture: AudioWorkletNode | undefined
let source: MediaStreamAudioSourceNode | undefined
let silencer: GainNode | undefined
let recordingChunks: ArrayBuffer[] = []
let flushDone: (() => void) | undefined
let preserveCamera = false
let sample: AudioBuffer | undefined
let recordingTimer: ReturnType<typeof setTimeout> | undefined

watch(cameraStream, stream => { if (video.value) video.value.srcObject = stream })
watch(video, element => { if (element) element.srcObject = cameraStream.value })
watch(cameraEnabled, value => { if (value && microphones.value.length) void useCamera(); else stopCamera() })

function stopCamera() {
  cameraStream.value?.getTracks().forEach(track => track.stop())
  cameraStream.value = null
}
function stopMic() {
  microphoneStream.value?.getTracks().forEach(track => track.stop())
  microphoneStream.value = null
  microphoneId.value = ''
}
async function useCamera() {
  stopCamera()
  if (!cameraEnabled.value || !navigator.mediaDevices?.getUserMedia) return
  try {
    cameraStream.value = await navigator.mediaDevices.getUserMedia({ video: cameraId.value ? { deviceId: { exact: cameraId.value } } : true })
    cameraId.value = cameraStream.value.getVideoTracks()[0]?.getSettings().deviceId || cameraId.value
  } catch { cameraStream.value = null }
}
async function useMicrophone() {
  const selectedId = microphoneId.value
  switchingMicrophone.value = true
  recognized.value = false
  asrAvailable.value = false
  transcript.value = ''
  stopMic()
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('当前浏览器不支持麦克风。')
    microphoneStream.value = await navigator.mediaDevices.getUserMedia({ audio: { ...(selectedId ? { deviceId: { exact: selectedId } } : {}), channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    microphoneId.value = microphoneStream.value.getAudioTracks()[0]?.getSettings().deviceId || selectedId
    micError.value = ''
  } catch { microphoneId.value = ''; micError.value = '无法使用所选麦克风，请更换设备或检查浏览器权限。' }
  finally { switchingMicrophone.value = false }
}
async function startChecks() {
  if (!consent.value || checking.value) return
  checking.value = true
  error.value = ''
  networkOk.value = false
  try {
    await api('/health')
    networkOk.value = true
    const config = await api<{ speech?: { configured: boolean } }>('/config')
    speechConfigured.value = !!config.speech?.configured
    if (!speechConfigured.value) throw new Error('语音服务尚未配置。')
    await useMicrophone()
    if (!microphoneStream.value) throw new Error(micError.value || '麦克风不可用。')
    try {
      cameras.value = await navigator.mediaDevices.enumerateDevices().then(items => items.filter(item => item.kind === 'videoinput'))
      microphones.value = await navigator.mediaDevices.enumerateDevices().then(items => items.filter(item => item.kind === 'audioinput'))
      speakers.value = await navigator.mediaDevices.enumerateDevices().then(items => items.filter(item => item.kind === 'audiooutput'))
      if (!microphoneId.value) microphoneId.value = microphones.value[0]?.deviceId || ''
      if (!cameraId.value) cameraId.value = cameras.value[0]?.deviceId || ''
      if (cameraEnabled.value && cameras.value.length) await useCamera()
    } catch { cameras.value = []; speakers.value = [] }
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '网络或语音服务检查失败。' }
  finally { checking.value = false }
}
function audioFromBase64(value: string) {
  const raw = atob(value)
  const bytes = Uint8Array.from(raw, character => character.charCodeAt(0))
  const values = new Int16Array(bytes.buffer)
  const buffer = (audio || new AudioContext()).createBuffer(1, values.length, 16000)
  const channel = buffer.getChannelData(0)
  for (let index = 0; index < values.length; index++) channel[index] = values[index] / 32768
  return buffer
}
async function playSample() {
  error.value = ''
  let result: { audio_base64: string; sample_rate: number }
  try {
    result = await api<{ audio_base64: string; sample_rate: number }>('/speech/preflight/tts', { method: 'POST' })
    ttsOk.value = true
  } catch (cause) {
    ttsOk.value = false
    error.value = cause instanceof Error ? cause.message : '语音测试服务不可用。'
    return
  }
  try {
    if (!audio) audio = new AudioContext()
    if (speakerId.value && 'setSinkId' in audio) await (audio as AudioContext & { setSinkId: (id: string) => Promise<void> }).setSinkId(speakerId.value)
    sample = audioFromBase64(result.audio_base64)
    await audio.resume()
    const player = audio.createBufferSource()
    player.buffer = sample
    player.connect(audio.destination)
    await new Promise<void>(resolve => { player.onended = () => resolve(); player.start() })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '扬声器无法播放测试语音；可以选择屏幕文字。'
  }
}
function confirmSpeaker(heard: boolean) {
  heardAudio.value = true
  textOnly.value = !heard
}
async function beginRecording() {
  if (!microphoneStream.value || recording.value || recognizing.value) return
  try {
    if (!audio) audio = new AudioContext()
    await audio.resume()
    await audio.audioWorklet.addModule('/voice-capture.js')
    recordingChunks = []
    capture = new AudioWorkletNode(audio, 'voice-capture')
    capture.port.onmessage = event => {
      if (event.data === 'flushed') { flushDone?.(); flushDone = undefined }
      else if (event.data instanceof ArrayBuffer) recordingChunks.push(event.data)
    }
    source = audio.createMediaStreamSource(microphoneStream.value)
    silencer = audio.createGain()
    silencer.gain.value = 0
    source.connect(capture)
    capture.connect(silencer)
    silencer.connect(audio.destination)
    recording.value = true
    recordingTimer = setTimeout(() => { void finishRecording() }, 5000)
  } catch { micError.value = '麦克风采集初始化失败，请检查浏览器音频权限。' }
}
async function finishRecording() {
  if (!recording.value || !capture) return
  recording.value = false
  if (recordingTimer) clearTimeout(recordingTimer)
  recordingTimer = undefined
  await new Promise<void>(resolve => {
    const timeout = setTimeout(resolve, 250)
    flushDone = () => { clearTimeout(timeout); resolve() }
    capture?.port.postMessage('flush')
  })
  capture.disconnect(); source?.disconnect(); silencer?.disconnect()
  capture = undefined; source = undefined; silencer = undefined
  const size = recordingChunks.reduce((total, part) => total + part.byteLength, 0)
  const pcm = new Uint8Array(size)
  let offset = 0
  for (const part of recordingChunks) { pcm.set(new Uint8Array(part), offset); offset += part.byteLength }
  recordingChunks = []
  if (size < 3200) { micError.value = '没有收到足够的麦克风音频，请重试。'; return }
  recognizing.value = true
  recognized.value = false
  transcript.value = ''
  micError.value = ''
  asrAvailable.value = true
  try {
    const response = await fetch('/api/v1/speech/preflight/asr', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream' }, body: pcm })
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || '语音识别失败。')
    transcript.value = data.transcript || ''
    if (!transcript.value) micError.value = '没有识别到语音，请再读一次测试句。'
  } catch (cause) {
    asrAvailable.value = false
    micError.value = cause instanceof Error ? cause.message : '语音识别服务检查失败。'
  } finally { recognizing.value = false }
}
function acceptTranscript() { if (transcript.value.trim()) { recognized.value = true; micError.value = '' } }
function enterInterview() {
  if (!canEnter.value || props.entering) return
  preserveCamera = true
  emit('ready', { microphoneId: microphoneId.value, cameraId: cameraId.value, speakerId: speakerId.value, cameraStream: cameraEnabled.value ? cameraStream.value : null, textOnly: textOnly.value })
}
onBeforeUnmount(() => {
  if (recordingTimer) clearTimeout(recordingTimer)
  stopMic()
  if (!preserveCamera) stopCamera()
  capture?.disconnect(); source?.disconnect(); silencer?.disconnect()
  void audio?.close()
})
</script>

<template>
  <section class="device-check card" aria-label="面试设备检测">
    <div class="device-heading"><div><h2>设备与网络检测</h2><p>语音测试会将短句发送至阿里云百炼，可能产生用量；原始录音不保存。</p></div><button class="secondary" type="button" @click="emit('back')">返回修改</button></div>
    <div class="preflight-action">
      <label class="consent"><input v-model="consent" type="checkbox">我同意百炼处理本次语音测试与面试音频；系统只保存文字，不保存原始录音。</label>
      <button class="primary preflight-button" type="button" :disabled="!consent || checking" @click="startChecks">{{ checking ? '正在检查…' : '检查麦克风与网络' }}</button>
    </div>
    <div class="device-layout">
      <div class="local-preview">
        <div class="preview-screen">
          <video v-if="cameraStream" ref="video" autoplay muted playsinline aria-label="本地摄像头预览" />
          <span v-else>{{ cameraEnabled ? '摄像头未开启' : '摄像头已关闭' }}</span>
        </div>
        <label class="toggle-row"><input v-model="cameraEnabled" type="checkbox">开启摄像头本地预览</label>
        <div class="device-settings"><label>摄像头<StyledSelect v-model="cameraId" label="摄像头" :options="cameraOptions" :disabled="!cameraEnabled || !cameras.length" @change="useCamera" /></label>
        <label>麦克风<StyledSelect v-model="microphoneId" label="麦克风" :options="microphoneOptions" :disabled="!microphones.length || switchingMicrophone || checking || recording || recognizing" @change="useMicrophone" /></label>
        <label>扬声器<StyledSelect v-model="speakerId" label="扬声器" :options="speakerOptions" :disabled="!speakers.length || !canChooseSpeaker" /></label></div>
      </div>
      <div class="checklist">
        <p class="check-line"><span>网络与语音服务</span><strong :class="networkOk && speechConfigured ? 'ok' : ''">{{ networkOk && speechConfigured ? '可用' : '待检查' }}</strong></p>
        <p class="check-line"><span>麦克风</span><strong :class="microphoneId ? 'ok' : ''">{{ micError || (microphoneId ? '可用' : '待检查') }}</strong></p>
        <div class="speaker-check">
          <div class="speaker-heading"><div><span>语音与扬声器</span><strong :class="ttsOk && heardAudio ? 'ok' : ''">{{ !ttsOk ? '待检查' : textOnly ? '使用屏幕文字' : heardAudio ? '播放正常' : '请确认是否听到' }}</strong></div><button class="secondary" type="button" :disabled="!speechConfigured" @click="playSample">{{ ttsOk ? '重播测试语音' : '播放测试语音' }}</button></div>
          <div v-if="ttsOk" class="actions"><button type="button" class="secondary" @click="confirmSpeaker(true)">听到了</button><button type="button" class="secondary" @click="confirmSpeaker(false)">听不到，使用屏幕文字</button></div>
        </div>
        <div class="mic-check">
          <p>请朗读：<strong>我已准备好参加模拟面试。</strong></p>
          <div class="actions"><button v-if="!recording" type="button" class="secondary" :disabled="!microphoneId || recognizing" @click="beginRecording">录制测试语音</button><button v-else type="button" class="primary" @click="finishRecording">完成识别</button></div>
          <p v-if="recognizing" role="status">正在识别测试语音…</p>
          <label v-if="transcript">识别结果<textarea v-model="transcript" rows="2" maxlength="2000" /></label>
          <button v-if="transcript && !recognized" type="button" class="primary" @click="acceptTranscript">识别基本正确</button>
          <strong v-if="recognized" class="ok" role="status">麦克风与语音识别通过</strong>
        </div>
        <p v-if="textOnly" class="note">扬声器检测未通过。正式面试将显示面试官文字提示，语音回答和转写仍可使用。</p>
        <p v-if="error" class="banner error" role="alert">{{ error }}</p>
        <p v-if="micError" class="banner error" role="alert">{{ micError }}</p>
        <div class="actions footer-actions"><button class="secondary" type="button" :disabled="entering" @click="emit('back')">返回修改选择</button><button class="primary" type="button" :disabled="!canEnter || entering" @click="enterInterview">{{ canEnter ? '进入面试' : '完成必需检测后继续' }}</button></div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.device-check { max-width:none; padding:0; border:0; background:transparent; box-shadow:none; }
.device-heading { display:flex; justify-content:space-between; align-items:flex-start; gap:16px; }
.preflight-action { display:grid; gap:16px; margin-top:22px; padding:24px; border:1px solid #d2e9cc; border-radius:22px; background:var(--mint-wash); }
.consent { display:flex; align-items:flex-start; gap:8px; line-height:1.5; }
.consent input { width:auto; margin-top:4px; }
.preflight-button { width:100%; min-height:54px; font-size:16px; font-weight:700; }
.device-layout { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:24px; margin-top:24px; }
.local-preview,.checklist { min-width:0; display:grid; align-content:start; gap:16px; padding:28px; background:white; border:1px solid #e1e8e3; border-radius:26px; }
.local-preview > label { display:grid; gap:8px; font-size:13px; font-weight:600; }
.device-settings { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:16px; }
.device-settings label { display:grid; gap:8px; margin:0; font-size:13px; }
.local-preview > .toggle-row { display:flex; }
.device-heading h2 { margin:0; font-size:24px; }
.device-heading p { color:#6e7973; font-size:13px; line-height:1.7; }
.preview-screen { aspect-ratio:16/10; max-height:260px; display:grid; place-items:center; background:#eff4ef; color:#6e7973; overflow:hidden; border-radius:18px; }
.preview-screen video { width:100%; height:100%; object-fit:cover; transform:scaleX(-1); }
.toggle-row,.consent { display:flex; align-items:flex-start; gap:8px; line-height:1.5; }
.toggle-row input,.consent input { width:auto; margin-top:4px; }
.check-line { display:flex; justify-content:space-between; gap:16px; border-bottom:1px solid var(--line); padding:10px 0; margin:0; }
.ok { color:#13805c; }
.speaker-check,.mic-check { border-bottom:1px solid var(--line); padding:8px 0 14px; }
.speaker-heading { display:flex; align-items:center; justify-content:space-between; gap:14px; flex-wrap:wrap; }
.speaker-heading > div { display:grid; gap:5px; font-size:15px; }
.speaker-heading strong { font-size:13px; color:var(--muted); font-weight:500; }
.speaker-heading strong.ok { color:#13805c; }
.speaker-heading > button { flex-shrink:0; }
.actions { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
.footer-actions { justify-content:flex-end; margin-top:14px; }
@media(max-width:760px) { .device-layout { grid-template-columns:1fr; }.local-preview,.checklist { padding:22px; }.device-heading { flex-wrap:wrap; }.preflight-action { padding:20px; } }
</style>
