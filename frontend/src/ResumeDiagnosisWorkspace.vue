<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, json, resumeVersionStatus } from './api'
import type { Resume, ResumeDiagnosis } from './api'
import StyledSelect from './StyledSelect.vue'

const props = defineProps<{ resumes: Resume[]; initialVersionId?: string; modelConfigured: boolean }>()
const selectedVersionId = ref(props.initialVersionId || '')
const selectedReport = ref<ResumeDiagnosis | null>(null)
const reports = ref<ResumeDiagnosis[]>([])
const expanded = ref(false)
const loading = ref(false)
const error = ref('')
const historyUnavailable = ref(false)
const modelFailed = ref(false)
let retryTimer: ReturnType<typeof setTimeout> | undefined
let automaticRetries = 0
const versions = computed(() => props.resumes.flatMap(resume => resume.versions.map(version => ({ ...version, resumeName: resume.name }))))
const versionOptions = computed(() => versions.value.map(version => ({ value: version.id, label: `${version.resumeName} · v${version.number} · ${resumeVersionStatus(version)}` })))
const selectedVersion = computed(() => versions.value.find(version => version.id === selectedVersionId.value))
const visibleIssues = computed(() => selectedReport.value?.issues.slice(0, expanded.value ? undefined : 5) || [])

watch(versions, all => {
  if (!all.some(version => version.id === selectedVersionId.value)) selectedVersionId.value = all.find(version => version.text?.trim())?.id || all[0]?.id || ''
}, { immediate: true })
watch(selectedVersionId, () => { modelFailed.value = false; error.value = '' })

async function refresh() {
  if (retryTimer) clearTimeout(retryTimer)
  error.value = ''; historyUnavailable.value = false
  try {
    reports.value = await api<ResumeDiagnosis[]>('/resume-diagnoses')
    automaticRetries = 0
  }
  catch (cause) {
    historyUnavailable.value = cause instanceof Error && cause.message === 'Not Found'
    error.value = historyUnavailable.value
      ? '后端版本未更新，请启动当前工作目录的后端，然后重试。'
      : cause instanceof Error ? cause.message : '诊断记录加载失败'
    if (historyUnavailable.value && automaticRetries < 2) {
      automaticRetries++
      retryTimer = setTimeout(refresh, 2000)
    }
  }
}
async function runDiagnosis(mode: 'rules' | 'model') {
  if (!selectedVersion.value?.text?.trim() || loading.value) return
  loading.value = true; error.value = ''; modelFailed.value = false
  try {
    const report = await api<ResumeDiagnosis>('/resume-diagnoses', json('POST', { resume_version_id: selectedVersionId.value, mode }))
    reports.value.unshift(report); selectedReport.value = report; expanded.value = false
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '诊断失败'
    modelFailed.value = mode === 'model'
  } finally { loading.value = false }
}
async function removeReport(report: ResumeDiagnosis) {
  if (!window.confirm('删除这条诊断记录？简历版本不会删除。')) return
  loading.value = true; error.value = ''
  try {
    await api(`/resume-diagnoses/${report.id}`, json('DELETE'))
    reports.value = reports.value.filter(item => item.id !== report.id)
    if (selectedReport.value?.id === report.id) selectedReport.value = null
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '删除失败' }
  finally { loading.value = false }
}
function openReport(report: ResumeDiagnosis) { selectedReport.value = report; expanded.value = false; error.value = '' }
onMounted(refresh)
onUnmounted(() => { if (retryTimer) clearTimeout(retryTimer) })
</script>

<template>
  <div class="diagnosis-workspace">
    <div class="heading"><h1>简历诊断</h1></div>
    <div v-if="error" class="diagnosis-error" role="alert">{{ error }}<button v-if="historyUnavailable" type="button" class="secondary" @click="refresh">重试加载诊断记录</button></div>
    <section v-if="!selectedReport" class="diagnosis-main">
      <div class="diagnosis-controls">
        <label for="diagnosis-version">简历版本</label>
        <StyledSelect id="diagnosis-version" v-model="selectedVersionId" label="简历版本" :options="versionOptions" />

        <span v-if="selectedVersion?.parse_error" class="diagnosis-warning">解析提示：{{ selectedVersion.parse_error }}</span>
        <span v-if="selectedVersion && !selectedVersion.text?.trim()" class="diagnosis-warning">{{ selectedVersion.parse_error || '此版本没有可读内容，请先补充简历。' }}</span>
        <div class="diagnosis-actions">
          <button type="button" class="primary" :disabled="loading || !selectedVersion?.text?.trim() || !modelConfigured" @click="runDiagnosis('model')">AI 诊断</button>
          <button type="button" class="secondary" :disabled="loading || !selectedVersion?.text?.trim()" @click="runDiagnosis('rules')">基础检查</button>
        </div>
        <span v-if="!modelConfigured" class="diagnosis-warning">AI 暂不可用，可运行基础检查。</span>
        <span v-if="modelFailed" class="diagnosis-warning">AI 诊断失败。可自行选择基础检查。</span>
      </div>
      <section class="diagnosis-history" aria-label="诊断记录">
        <h2>诊断记录</h2>
        <p v-if="!reports.length" class="muted">暂无诊断记录</p>
        <div v-for="report in reports" :key="report.id" class="diagnosis-history-row">
          <button type="button" class="diagnosis-history-open" @click="openReport(report)"><strong>{{ report.resume_snapshot.name }} · v{{ report.resume_snapshot.number }}</strong><small>{{ new Date(report.created_at).toLocaleString() }} · {{ report.mode === 'model' ? 'AI 诊断' : '基础检查' }} · {{ report.issues.length }} 项</small></button>
          <button type="button" class="diagnosis-delete" :disabled="loading" :aria-label="`删除 ${report.resume_snapshot.name} 的诊断记录`" title="删除记录" @click="removeReport(report)">删除</button>
        </div>
      </section>
    </section>
    <section v-else class="diagnosis-report">
      <button type="button" class="secondary" @click="selectedReport = null">返回诊断记录</button>
      <div class="diagnosis-report-heading"><div><h2>{{ selectedReport.resume_snapshot.name }} · v{{ selectedReport.resume_snapshot.number }}</h2><span>{{ new Date(selectedReport.created_at).toLocaleString() }} · {{ selectedReport.mode === 'model' ? 'AI 诊断' : '基础检查' }}</span></div><strong>{{ selectedReport.issues.length }} 项待处理</strong></div>
      <p v-if="!selectedReport.issues.length" class="diagnosis-empty">本次未发现可确定的问题。</p>
      <ol v-else class="diagnosis-issues"><li v-for="issue in visibleIssues" :key="`${issue.location}-${issue.quote}-${issue.reason}`"><div class="diagnosis-issue-title"><span :class="{ urgent: issue.priority === '优先处理' }">{{ issue.priority }}</span><h3>{{ issue.location }}</h3><small>{{ issue.category }}</small></div><blockquote>{{ issue.quote }}</blockquote><p>{{ issue.reason }}</p><p><strong>建议</strong> {{ issue.suggestion }}</p><p v-if="issue.fact_to_confirm"><strong>待确认</strong> {{ issue.fact_to_confirm }}</p></li></ol>
      <button v-if="selectedReport.issues.length > 5" type="button" class="secondary" @click="expanded = !expanded">{{ expanded ? '收起' : `查看其余 ${selectedReport.issues.length - 5} 项` }}</button>
      <details class="diagnosis-snapshot"><summary>查看诊断时的简历快照</summary><pre>{{ selectedReport.resume_snapshot.text }}</pre></details>
      <p class="muted">{{ selectedReport.note }}</p>
    </section>
  </div>
</template>

<style scoped>
.diagnosis-workspace{max-width:1040px}.diagnosis-workspace .heading{margin-bottom:24px}.diagnosis-main{display:grid;gap:32px}.diagnosis-controls{display:grid;gap:12px;max-width:620px}.diagnosis-controls label{font-weight:700}.diagnosis-controls select{width:100%;padding:12px;border:1px solid var(--line);border-radius:16px;background:#fff}.diagnosis-actions{display:flex;gap:10px;flex-wrap:wrap}.diagnosis-warning{color:#9a4b12;font-size:14px}.diagnosis-error{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:12px 16px;margin-bottom:16px;background:#fff0ed;color:#a32b24;border-left:3px solid #d64b3b}.diagnosis-history{border-top:1px solid var(--line);padding-top:24px}.diagnosis-history h2{font-size:20px}.diagnosis-history-row{display:flex;align-items:center;gap:12px;border-bottom:1px solid #e3e9f0}.diagnosis-history-open{display:grid;gap:4px;flex:1;text-align:left;padding:16px 0;border:0;background:transparent;color:var(--ink);cursor:pointer}.diagnosis-history-open small{color:var(--muted)}.diagnosis-delete{border:0;background:transparent;color:#a33532;cursor:pointer;padding:10px}.diagnosis-report{display:grid;justify-items:start;gap:22px}.diagnosis-report-heading{display:flex;justify-content:space-between;align-items:center;gap:24px;width:100%;border-bottom:1px solid var(--line);padding-bottom:20px}.diagnosis-report-heading h2{margin:0 0 6px}.diagnosis-report-heading span{color:var(--muted)}.diagnosis-report-heading strong{white-space:nowrap}.diagnosis-issues{list-style:none;margin:0;padding:0;width:100%;display:grid;gap:12px}.diagnosis-issues li{padding:20px;border:1px solid var(--line);border-radius:16px;background:#fff}.diagnosis-issue-title{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.diagnosis-issue-title h3{margin:0;font-size:17px}.diagnosis-issue-title span{font-size:12px;color:var(--body);background:var(--surface);padding:4px 7px}.diagnosis-issue-title span.urgent{background:#fce7e0;color:#a13924}.diagnosis-issue-title small{color:var(--muted)}.diagnosis-issues blockquote{margin:14px 0;padding-left:12px;border-left:3px solid var(--mint-line);color:var(--body);overflow-wrap:anywhere}.diagnosis-issues p{margin:8px 0;line-height:1.7}.diagnosis-snapshot{width:100%;border-top:1px solid var(--line);padding-top:14px}.diagnosis-snapshot summary{cursor:pointer;color:var(--accent-ink);font-weight:600}.diagnosis-snapshot pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;font:inherit;max-height:45vh;overflow:auto}.diagnosis-empty{padding:32px 0}@media(max-width:600px){.diagnosis-report-heading{align-items:flex-start;flex-direction:column;gap:8px}.diagnosis-issues li{padding:16px}}
</style>
