<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, json, statusName } from './api'
import type { Job, ResumeDiagnosis, ResumeDraft, ResumeSection, Version } from './api'
import StyledSelect from './StyledSelect.vue'
import DiagnosisAnnotatedText from './DiagnosisAnnotatedText.vue'
import InlineResumeEditor from './InlineResumeEditor.vue'
import ProcessingIndicator from './ProcessingIndicator.vue'
import ResumeCareerProfile from './ResumeCareerProfile.vue'
import { annotationSegments, orderDiagnosisIssues } from './diagnosisAnnotations'

const props = defineProps<{
  resumeId: string
  resumeOptions: { value: string; label: string }[]
  version?: Version
  draft?: ResumeDraft
  busy: boolean
  modelConfigured: boolean
  generateProfile: (versionId: string) => Promise<void>
}>()
const emit = defineEmits<{ selectResume: [id: string]; saved: [version: Version]; matchResume: [versionId: string]; targetAdded: [job: Job] }>()
const editing = ref(false)
const selectedReport = ref<ResumeDiagnosis | null>(null)
const reports = ref<ResumeDiagnosis[]>([])
const activeIssue = ref(0)
const showHistory = ref(false)
const showProfile = ref(false)
const workspaceHeading = ref<HTMLElement | null>(null)
const profileEntry = ref<HTMLButtonElement | null>(null)
const sidebarTop = ref(100)
const diagnosisSidebar = ref<HTMLElement | null>(null)
const diagnosisScrollSpace = ref<HTMLElement | null>(null)
let headerObserver: ResizeObserver | undefined
const loading = ref(false)
const diagnosingModel = ref(false)
const error = ref('')
const historyUnavailable = ref(false)
const modelFailed = ref(false)
let retryTimer: ReturnType<typeof setTimeout> | undefined
let automaticRetries = 0
const historyRequest = new AbortController()
const disabled = computed(() => props.busy || loading.value)
const canDiagnose = computed(() => props.version?.status === 'confirmed' && !!props.version.text?.trim())
const visibleReports = computed(() => {
  const resumeIds = new Set(props.resumeOptions.map(option => option.value))
  return reports.value.filter(report => resumeIds.has(report.resume_snapshot.resume_id))
})
const displayVersion = computed(() => selectedReport.value?.resume_snapshot || props.version || props.draft)
const displayStatus = computed(() => {
  if (!props.version) return '未保存'
  return props.version.status === 'confirmed' ? '已保存' : statusName(props.version.status)
})
const rawIssues = computed(() => selectedReport.value?.issues || [])
const blocks = computed(() => {
  const version = displayVersion.value
  const content = version?.content
  const result: { title: string; lines: string[] }[] = []
  if (content) {
    if (content.advantages) result.push({ title: '个人优势', lines: [content.advantages] })
    const sections: [ResumeSection, string][] = [['education', '教育经历'], ['projects', '项目经历'], ['work', '工作 / 实习经历'], ['skills', '专业能力'], ['certificates', '荣誉与证书'], ['organizations', '社团 / 组织经历'], ['volunteering', '志愿者经历']]
    for (const [key, title] of sections) {
      const lines = (content[key] || []).flatMap(entry => [
        [entry.title, entry.organization, entry.role, entry.major, entry.degree].filter(Boolean).join(' · '),
        [entry.start, entry.end].filter(Boolean).join(' — '), entry.description,
      ]).filter(Boolean)
      if (lines.length) result.push({ title, lines })
    }
    if (content.other) result.push({ title: '其他信息', lines: [content.other] })
  }
  if (!result.length && version?.text) result.push({ title: '简历原文', lines: [version.text] })
  else if (rawIssues.value.some((_, index) => annotationSegments(version?.text || '', rawIssues.value).some(segment => segment.issues.includes(index)) && !result.some(block => block.lines.some(line => annotationSegments(line, rawIssues.value).some(segment => segment.issues.includes(index)))))) {
    if (version?.text) result.push({ title: '完整简历原文', lines: [version.text] })
  }
  return result
})
const issues = computed(() => orderDiagnosisIssues(blocks.value.flatMap(block => block.lines), rawIssues.value))
const locatedIssues = computed(() => new Set(blocks.value.flatMap(block => block.lines.flatMap(line => annotationSegments(line, issues.value).flatMap(segment => segment.issues)))))
const contacts = computed(() => {
  const personal = displayVersion.value?.content?.personal
  return personal ? [personal.phone, personal.email, personal.wechat].filter(Boolean).join(' · ') : ''
})
async function selectIssue(index: number, locate = false) {
  activeIssue.value = index
  await nextTick()
  if (locate) {
    const marks = document.querySelectorAll<HTMLElement>('.diagnosis-workspace [data-issues]')
    Array.from(marks).find(mark => mark.dataset.issues?.split(',').includes(String(index)))?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  } else {
    const sidebar = diagnosisSidebar.value
    const title = sidebar?.querySelector<HTMLElement>('.issue-tab[aria-pressed="true"]')
    if (!sidebar || !title) return
    if (window.matchMedia('(min-width: 761px)').matches) {
      // Scroll this pane only, including enough trailing space for the final item.
      const space = diagnosisScrollSpace.value
      if (space) space.style.height = `${window.innerHeight}px`
      const top = title.getBoundingClientRect().top - sidebar.getBoundingClientRect().top + sidebar.scrollTop
      sidebar.scrollTo({ top, behavior: 'smooth' })
    } else {
      title.scrollIntoView({ block: 'start', behavior: 'smooth' })
    }
  }
}


watch(() => props.resumeId, id => {
  editing.value = false
  showProfile.value = false
  modelFailed.value = false
  if (!historyUnavailable.value) error.value = ''
  if (selectedReport.value?.resume_snapshot.resume_id !== id) selectedReport.value = null
})

async function changeProfileView(open: boolean) {
  showProfile.value = open
  await nextTick()
  const focusTarget = open ? workspaceHeading.value : profileEntry.value
  focusTarget?.focus({ preventScroll: true })
  window.scrollTo({ top: 0, behavior: 'instant' })
}

async function refresh() {
  if (retryTimer) clearTimeout(retryTimer)
  error.value = ''; historyUnavailable.value = false
  try {
    reports.value = await api<ResumeDiagnosis[]>('/resume-diagnoses', { signal: historyRequest.signal })
    automaticRetries = 0
  }
  catch (cause) {
    if (historyRequest.signal.aborted) return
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
  const version = props.version
  if (!version || !canDiagnose.value || disabled.value) return
  loading.value = true; error.value = ''; modelFailed.value = false
  diagnosingModel.value = mode === 'model'
  try {
    const cached = reports.value.filter(report => report.mode === mode
      && report.resume_version_id === version.id
      && report.resume_snapshot.text === version.text
      && JSON.stringify(report.resume_snapshot.content) === JSON.stringify(version.content))
      .sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
    const report = cached || await api<ResumeDiagnosis>('/resume-diagnoses', json('POST', { resume_version_id: version.id, mode }))
    if (!reports.value.some(item => item.id === report.id)) reports.value.unshift(report)
    selectedReport.value = report; activeIssue.value = 0; showHistory.value = false
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '诊断失败'
    modelFailed.value = mode === 'model'
  } finally {
    diagnosingModel.value = false
    loading.value = false
  }
}
async function removeReport(report: ResumeDiagnosis) {
  if (disabled.value) return
  if (!window.confirm('删除这条诊断记录？简历版本不会删除。')) return
  loading.value = true; error.value = ''
  try {
    await api(`/resume-diagnoses/${report.id}`, json('DELETE'))
    reports.value = reports.value.filter(item => item.id !== report.id)
    if (selectedReport.value?.id === report.id) selectedReport.value = null
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '删除失败' }
  finally { loading.value = false }
}
function selectResume(id: string | number) {
  selectedReport.value = null
  showHistory.value = false
  emit('selectResume', String(id))
}
function openReport(report: ResumeDiagnosis) {
  if (disabled.value) return
  emit('selectResume', report.resume_snapshot.resume_id)
  selectedReport.value = report; activeIssue.value = 0; showHistory.value = false; error.value = ''
}
onMounted(() => {
  void refresh()
  const header = document.querySelector<HTMLElement>('.topbar')
  if (header) {
    const measure = () => { sidebarTop.value = Math.ceil(header.getBoundingClientRect().height) + 24 }
    measure()
    headerObserver = new ResizeObserver(measure)
    headerObserver.observe(header)
  }
})
onUnmounted(() => {
  headerObserver?.disconnect()
  historyRequest.abort()
  if (retryTimer) clearTimeout(retryTimer)
})
</script>

<template>
  <section class="diagnosis-workspace" aria-label="简历工作台">
    <ProcessingIndicator v-if="diagnosingModel" card label="正在诊断简历" />
    <header class="diagnosis-heading">
      <div>
        <h1 id="resume-workspace-heading" ref="workspaceHeading" tabindex="-1">{{ showProfile ? '能力画像' : '我的简历' }}</h1>
        <p v-if="showProfile" class="workspace-subtitle">
          {{ version?.name || draft?.name || '当前简历' }}<template v-if="version"> · v{{ version.number }}</template>
        </p>
        <p v-else class="workspace-subtitle">让每一段经历，都有清晰的表达。</p>
      </div>
      <div class="diagnosis-actions">
        <button v-if="showProfile" type="button" class="secondary" @click="changeProfileView(false)">返回简历</button>
        <template v-else>
          <div class="diagnosis-choice"><StyledSelect id="resume-choice" label="切换简历" :model-value="resumeId" :options="resumeOptions" :disabled="disabled || editing" @update:model-value="selectResume" /></div>
          <button type="button" class="secondary" :disabled="disabled || editing" @click="selectedReport = null; showHistory = !showHistory">{{ showHistory ? '返回简历' : '诊断记录' }}</button>
          <slot name="heading-actions" :disabled="disabled || editing" />
        </template>
      </div>
    </header>
    <template v-if="!showProfile">
      <div v-if="error" class="diagnosis-error" role="alert">{{ error }}<button v-if="historyUnavailable" type="button" class="secondary" @click="refresh">重试加载诊断记录</button></div>
      <p v-if="version?.parse_error" class="diagnosis-warning">解析提示：{{ version.parse_error }}</p>
      <p v-if="canDiagnose && !modelConfigured" class="diagnosis-warning">AI 诊断暂不可用。</p>
      <p v-if="modelFailed" class="diagnosis-warning">AI 诊断失败，请稍后重试。</p>
    </template>
    <ResumeCareerProfile v-if="showProfile" :key="version?.id || resumeId" :version="version" :draft-content="draft?.content"
      labelled-by="resume-workspace-heading" :disabled="disabled" :model-configured="modelConfigured" :generate="generateProfile" @match-resume="emit('matchResume', $event)" @target-added="emit('targetAdded', $event)" />
    <section v-else-if="showHistory" class="diagnosis-history" aria-label="诊断记录">
      <h2>诊断记录</h2><p v-if="!visibleReports.length" class="muted">暂无诊断记录</p>
      <div v-for="report in visibleReports" :key="report.id" class="diagnosis-history-row"><button type="button" class="diagnosis-history-open" :disabled="disabled" @click="openReport(report)"><strong>{{ report.resume_snapshot.name }} · v{{ report.resume_snapshot.number }}</strong><small>{{ new Date(report.created_at).toLocaleString() }} · {{ report.mode === 'model' ? 'AI 诊断' : '基础检查' }} · {{ report.issues.length }} 项</small></button><button type="button" class="diagnosis-delete" :disabled="disabled" :aria-label="`删除 ${report.resume_snapshot.name} 的诊断记录`" @click="removeReport(report)">删除</button></div>
    </section>
    <div v-else class="diagnosis-layout">
      <div class="resume-column">
        <section class="diagnosis-toolbar" aria-label="简历操作">
          <div id="inline-edit-actions" v-if="editing"></div>
          <button v-if="version && !editing" type="button" class="secondary" :aria-label="`编辑 ${version.name}`" :disabled="disabled" @click="selectedReport = null; editing = true">编辑简历</button>
        </section>
        <InlineResumeEditor v-if="editing && version" :version="version" @cancel="editing = false" @saved="editing = false; emit('saved', $event)" />
      <article v-else class="diagnosis-resume" aria-label="简历正文">
        <header class="resume-header">
          <div>
            <h2>{{ displayVersion?.content?.personal.name || displayVersion?.name || '我的简历' }}</h2>
            <p v-if="contacts">{{ contacts }}</p>
            <p v-if="selectedReport">{{ new Date(selectedReport.created_at).toLocaleString() }} · 诊断时的简历</p>
            <p v-else>{{ displayStatus }}<template v-if="version"> · v{{ version.number }}</template></p>
          </div>

        </header>
        <slot name="after-resume-header" />
        <section v-for="block in blocks" :key="block.title" class="resume-section"><h3>{{ block.title }}</h3><p v-for="(line, index) in block.lines" :key="index"><DiagnosisAnnotatedText :text="line" :issues="issues" :active="activeIssue" @select="selectIssue" /></p></section>
        <details v-if="selectedReport" class="diagnosis-snapshot"><summary>查看诊断时的简历快照</summary><pre>{{ selectedReport.resume_snapshot.text }}</pre></details>
      </article>
        <div class="resume-secondary-actions"><slot name="resume-actions" :disabled="disabled || editing" /></div>
      </div>
      <aside ref="diagnosisSidebar" class="diagnosis-sidebar" :class="{ 'has-diagnosis': selectedReport }" :style="{ '--sidebar-top': `${sidebarTop}px` }" :aria-label="selectedReport ? '诊断建议' : '简历工具'">
        <template v-if="selectedReport">
          <section class="diagnosis-summary"><div class="summary-heading"><h2>诊断建议</h2><button type="button" class="secondary" :disabled="disabled" @click="selectedReport = null">收起诊断标记</button></div>
            <p v-if="!issues.length">本次未发现可确定的问题。</p>
            <div class="diagnosis-issue-list" aria-label="建议列表">
              <div v-for="(issue, index) in issues" :key="index" class="issue-row">
                <button type="button" class="issue-tab" :aria-pressed="activeIssue === index" @click="selectIssue(index, true)"><span class="issue-index" :class="{ urgent: issue.priority === '优先处理' }">{{ index + 1 }}</span><span><strong>{{ issue.location || issue.category }}</strong><small>{{ issue.category }} · {{ issue.priority }}</small></span></button>
                <section v-if="activeIssue === index" class="diagnosis-suggestion" aria-label="当前修改建议" aria-live="polite"><blockquote v-if="issue.quote">{{ issue.quote }}</blockquote><small v-if="!locatedIssues.has(index)" class="unlocated">未能准确定位原文</small><p>{{ issue.reason }}</p><h4>修改建议</h4><p>{{ issue.suggestion }}</p><template v-if="issue.fact_to_confirm"><h4>待确认</h4><p>{{ issue.fact_to_confirm }}</p></template></section>
              </div>
            </div>
          </section>
          <div ref="diagnosisScrollSpace" class="diagnosis-scroll-space" aria-hidden="true"></div>
        </template>
        <template v-else>
          <div class="tools-heading"><span>简历成长工具</span><h2>下一步，由你开启。</h2><p>打磨表达 · 认识自己 · 发现机会</p></div>
          <div class="resume-tool-panel">
          <section class="diagnosis-guide">
            <div class="tool-kicker"><span aria-hidden="true">✦</span> 打磨表达 <small>01</small></div><h2>简历诊断</h2>
            <p v-if="canDiagnose">找出值得修改的地方，让经历更有说服力。</p>
            <p v-else>编辑并保存简历正文后即可开始诊断。</p>
            <div class="diagnosis-start-actions"><button type="button" class="primary" :disabled="disabled || editing || !canDiagnose || !modelConfigured" @click="runDiagnosis('model')" aria-label="开始诊断">开始诊断</button></div>
          </section>
          <section class="diagnosis-guide" aria-labelledby="career-profile-entry-title">
            <div class="tool-kicker"><span aria-hidden="true">◎</span> 发现优势 <small>02</small></div>
            <h2 id="career-profile-entry-title">能力画像</h2>
            <p>查看当前简历的技能、经历和 AI 职业方向。</p>
            <div class="diagnosis-start-actions">
              <button ref="profileEntry" type="button" class="primary" :disabled="disabled || editing" @click="changeProfileView(true)" aria-label="查看能力画像">查看能力画像</button>
            </div>
          </section>
          <section class="diagnosis-guide" aria-labelledby="resume-match-entry-title">
            <div class="tool-kicker"><span aria-hidden="true">↗</span> 连接机会 <small>03</small></div>
            <h2 id="resume-match-entry-title">岗位匹配</h2>
            <p>简历编辑完成？试试匹配。</p>
            <div class="diagnosis-start-actions">
              <button type="button" class="primary" :disabled="disabled || editing || !canDiagnose" @click="props.version && emit('matchResume', props.version.id)" aria-label="去匹配岗位">去匹配岗位</button>
            </div>
          </section>
          </div>
        </template>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.diagnosis-workspace{max-width:1280px;margin:0 auto;min-width:0}.diagnosis-heading{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px 20px;margin-bottom:26px}.diagnosis-heading h1{margin:0;font-size:30px}.diagnosis-toolbar{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:18px 22px;background:white;border:1px solid var(--line);border-radius:18px;margin-bottom:24px}.diagnosis-choice{display:flex;align-items:center;gap:16px;min-width:0}.diagnosis-choice label{margin:0;font-size:15px;color:var(--muted);white-space:nowrap}.diagnosis-choice :deep(.styled-select){width:clamp(240px,32vw,380px)}.diagnosis-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.diagnosis-layout{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:24px;align-items:start}.diagnosis-resume{background:white;padding:36px 40px;border:1px solid #c2d0c7;border-radius:16px 40px 40px 40px;min-width:0}.resume-header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:start;gap:12px 20px;padding-bottom:24px;border-bottom:1px solid var(--line)}.resume-header > div{flex:1 1 180px;min-width:0}.resume-header h2{font-size:29px;margin:0 0 10px;overflow-wrap:anywhere}.resume-header p{font-size:13px;color:var(--muted);margin:6px 0;overflow-wrap:anywhere}.resume-section{padding-top:26px}.resume-section h3{display:flex;gap:12px;align-items:center;font-size:16px;margin:0 0 14px}.resume-section h3:before{content:'';width:4px;height:16px;background:#00cf8a;border-radius:3px;flex-shrink:0}.resume-section p{font-size:15px;line-height:2;color:var(--body);margin:8px 0;overflow-wrap:anywhere}.diagnosis-sidebar{display:grid;gap:16px;min-width:0}.diagnosis-summary,.diagnosis-guide,.diagnosis-suggestion{border:1px solid var(--line);border-radius:22px;padding:24px;background:white;min-width:0}.diagnosis-summary,.diagnosis-guide{background:#ecffe0}.summary-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.summary-heading h2,.diagnosis-guide h2{font-size:18px;margin:0}.summary-heading span{font-size:13px;color:#187150}.issue-total{display:block;font-size:36px;margin:18px 0}.issue-total small{font-size:15px;font-weight:500;color:#55705c}.diagnosis-stats{display:flex;gap:18px;font-size:13px;color:#55705c}.diagnosis-issue-list{display:grid;gap:6px;max-height:340px;overflow:auto}.issue-tab{display:flex;gap:12px;align-items:center;width:100%;padding:12px;text-align:left;border:1px solid transparent;border-radius:12px;background:transparent;cursor:pointer;color:var(--ink);min-width:0}.issue-tab[aria-pressed=true]{border-color:#bdd8c6;background:white}.issue-tab:hover{background:#f0f5f0}.issue-index{flex-shrink:0;background:#e8f7f0;color:#167453;width:25px;height:25px;border-radius:7px;display:grid;place-items:center;font-size:13px}.issue-index.urgent{background:#fff1d3;color:#986215}.issue-tab strong{display:block;font-size:15px;overflow-wrap:anywhere}.issue-tab small{display:block;font-size:13px;color:var(--muted);margin-top:5px}.diagnosis-suggestion{scroll-margin-top:24px;overflow-wrap:anywhere}.diagnosis-suggestion header{display:flex;align-items:center;justify-content:space-between;font-size:13px;color:var(--muted)}.diagnosis-suggestion header span{padding:5px 8px;border-radius:6px;background:#fff1d3;color:#976110}.diagnosis-suggestion h3{font-size:18px;margin:18px 0 14px}.diagnosis-suggestion blockquote{margin:0 0 16px;padding:12px 14px;background:#f6f8f6;border-left:2px solid #d5dfd8;border-radius:0 10px 10px 0;font-size:15px;line-height:1.9;white-space:pre-wrap;color:var(--body)}.diagnosis-suggestion p{font-size:15px;line-height:1.9;white-space:pre-wrap;margin:7px 0;color:var(--body)}.diagnosis-suggestion h4{font-size:15px;margin:20px 0 7px}.confirm-fact{background:#ecffe0;padding:14px;border-radius:12px}.next-issue{margin-top:20px}.diagnosis-guide p{font-size:15px;line-height:1.9;color:#55705c;margin:14px 0 0}.diagnosis-history{padding:24px;background:white;border:1px solid var(--line);border-radius:22px}.diagnosis-history-row{display:flex;align-items:center;gap:12px;border-bottom:1px solid var(--line)}.diagnosis-history-open{display:grid;gap:5px;width:100%;min-width:0;text-align:left;padding:16px 0;background:transparent;border:0;cursor:pointer;color:var(--ink);overflow-wrap:anywhere}.diagnosis-history-open small{font-size:13px;color:var(--muted)}.diagnosis-delete{border:0;background:transparent;color:#a33532;padding:10px;cursor:pointer;flex-shrink:0}.diagnosis-snapshot{margin-top:28px;border-top:1px solid var(--line);padding-top:18px}.diagnosis-snapshot summary{cursor:pointer;font-size:15px;color:#187150}.diagnosis-snapshot pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;font-size:15px;line-height:1.9;max-height:45vh;overflow:auto}.diagnosis-warning,.unlocated{color:#9a4b12;font-size:15px}.diagnosis-error{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:12px 16px;margin-bottom:16px;background:#fff0ed;color:#a32b24}
@media(max-width:1050px){.diagnosis-layout{grid-template-columns:minmax(0,1fr) 300px;gap:18px}.diagnosis-resume{padding:28px}.diagnosis-toolbar{flex-wrap:wrap}}
@media(max-width:760px){.diagnosis-heading h1{font-size:26px}.diagnosis-toolbar{padding:16px}.diagnosis-choice{width:100%;flex-wrap:wrap;gap:10px}.diagnosis-choice :deep(.styled-select){min-width:0;width:100%}.diagnosis-toolbar .diagnosis-actions{width:100%}.diagnosis-layout{grid-template-columns:minmax(0,1fr)}.diagnosis-resume{padding:24px 20px;border-radius:14px 28px 28px 28px}.resume-header h2{font-size:25px}.diagnosis-summary,.diagnosis-suggestion,.diagnosis-guide{padding:20px}.diagnosis-history{padding:18px}.diagnosis-history-open strong{font-size:15px}.diagnosis-stats{flex-wrap:wrap}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}

.workspace-subtitle{font-size:15px;color:var(--muted);margin:10px 0 0}.resume-column{min-width:0}.diagnosis-toolbar{margin:0;border-radius:18px 18px 0 0;border-bottom:0;padding:16px 20px}.diagnosis-layout{grid-template-columns:minmax(0,1fr) 310px;gap:28px}.diagnosis-resume{border-color:var(--line);border-radius:0 0 24px 24px;padding:40px 44px;box-shadow:0 12px 35px #18321e05}.resume-header{border-bottom:2px solid var(--ink)}.diagnosis-sidebar{position:sticky;top:24px}.diagnosis-guide{padding:26px}.diagnosis-orb{width:45px;height:45px;display:grid;place-items:center;border-radius:15px;background:var(--ink);color:var(--mint);font-size:24px;margin-bottom:22px}.diagnosis-start-actions{display:grid;gap:10px;margin-top:24px}.diagnosis-start-actions .primary{background:var(--mint);color:var(--ink);border:1px solid var(--ink)}.diagnosis-summary{background:white}.diagnosis-issue-list{max-height:none;overflow:visible}.issue-row{border-bottom:1px solid var(--line);padding:12px 0}.diagnosis-suggestion{border:0;border-radius:0;padding:8px 4px;background:transparent}.diagnosis-suggestion h4{margin-top:12px}.issue-tab[aria-pressed=true]{border-color:transparent;background:transparent;color:#00885b}.diagnosis-choice :deep(.styled-select){width:260px}
@media(max-width:760px){.diagnosis-layout{grid-template-columns:minmax(0,1fr)}.diagnosis-sidebar{position:static}.diagnosis-resume{padding:28px 22px}.diagnosis-toolbar{flex-wrap:wrap}.diagnosis-choice :deep(.styled-select){width:100%}.diagnosis-toolbar .diagnosis-choice{flex:1;min-width:160px}}
@media(min-width:761px){
  .diagnosis-sidebar{position:sticky;top:var(--sidebar-top,100px);max-height:calc(100dvh - var(--sidebar-top,100px) - 24px);overflow-y:auto;overscroll-behavior-y:contain;scrollbar-width:none;align-content:start;grid-auto-rows:max-content}
  .diagnosis-sidebar::-webkit-scrollbar{display:none}
  .diagnosis-issue-list{max-height:none;overflow:visible}
}
/* Layout A: compact controls and three immediately visible mint tools. */
.diagnosis-heading{margin-bottom:24px;align-items:center}.diagnosis-heading h1{font-size:30px;line-height:1.3;letter-spacing:-1px;display:flex;align-items:center;gap:12px}.diagnosis-heading h1:after{content:'';width:7px;height:7px;border-radius:50%;background:#00e89a}.workspace-subtitle{font-size:13px;margin-top:8px}.diagnosis-heading .diagnosis-actions{gap:12px}.diagnosis-heading :deep(button){font-size:13px;min-height:42px;border-radius:11px;padding:10px 17px}.diagnosis-heading :deep(.diagnosis-actions>button:last-child){background:#ecffe0;border-color:#dcebd3;color:#173e2d}
.diagnosis-toolbar{min-height:72px;border-bottom:1px solid var(--line);border-radius:20px 20px 0 0;gap:12px}.diagnosis-toolbar>.secondary{font-size:13px;padding:8px 12px;border-radius:9px}.diagnosis-layout{grid-template-columns:minmax(0,1fr) 314px;gap:24px}.resume-secondary-actions{margin-top:14px}.tools-heading{margin:0 0 6px}.tools-heading>span{font-size:13px;letter-spacing:1px;color:#7f9384}.tools-heading h2{font-size:22px;line-height:1.4;letter-spacing:-.7px;margin:6px 0}.tools-heading p{font-size:13px;color:#8a968d;margin:0}.diagnosis-sidebar{gap:12px}.diagnosis-guide{background:#ecffe0;border:1px solid #dcebd3;border-radius:16px;padding:16px 18px}.tool-kicker{display:flex;align-items:center;gap:8px;color:#7b897c;font-size:13px}.tool-kicker>span{font-size:17px;color:#267851}.tool-kicker small{margin-left:auto;color:#aabca6;font-size:13px}.diagnosis-guide h2{font-size:18px;margin:9px 0 5px;line-height:1.35}.diagnosis-guide p{font-size:13px;line-height:1.7;margin:0;color:#637e62}.diagnosis-start-actions{margin-top:13px}.diagnosis-start-actions .primary{display:flex;justify-content:space-between;align-items:center;width:100%;background:#00e89a;border:1px solid #00e89a;color:#133a26;border-radius:8px;font-size:13px;padding:8px 12px;min-height:38px}.diagnosis-start-actions .primary:after{content:'↗';font-size:16px;font-weight:400}
@media(min-width:761px){.diagnosis-sidebar{max-height:none;overflow:visible}.diagnosis-sidebar.has-diagnosis{max-height:calc(100dvh - var(--sidebar-top,100px) - 24px);overflow-y:auto}}
@media(min-width:761px) and (max-height:850px){.diagnosis-heading{margin-bottom:18px}.diagnosis-guide{padding:12px 16px}.diagnosis-sidebar{gap:9px}.tools-heading h2{font-size:20px}.tool-kicker{display:none}.diagnosis-guide h2{margin-top:0;font-size:17px}.diagnosis-start-actions{margin-top:9px}.diagnosis-start-actions .primary{min-height:34px;padding:6px 10px}}
@media(max-width:1050px) and (min-width:761px){.diagnosis-layout{grid-template-columns:minmax(0,1fr) 290px;gap:18px}}
@media(max-width:760px){.diagnosis-layout{grid-template-columns:minmax(0,1fr)}.diagnosis-heading h1{font-size:26px}.diagnosis-heading{gap:16px}.diagnosis-heading :deep(button){min-height:36px;padding:8px 12px}.diagnosis-sidebar{overflow:visible}.diagnosis-toolbar{min-height:64px}.diagnosis-choice{flex:1;min-width:140px}}
/* Quiet integrated tool panel. */
.tools-heading{padding:3px 4px 6px;margin:0}.tools-heading>span{font-size:13px;letter-spacing:0;color:#87938b}.tools-heading h2{font-size:21px;margin:7px 0 0;font-weight:650}.tools-heading p{display:none}
.resume-tool-panel{background:#fff;border:1px solid #e2e8e3;border-radius:20px;padding:0 22px;box-shadow:0 8px 32px #233a2904;min-width:0}
.diagnosis-guide{background:transparent;border:0;border-bottom:1px solid #edf0ec;border-radius:0;padding:24px 0;box-shadow:none}.diagnosis-guide:last-child{border-bottom:0}.tool-kicker{margin-bottom:13px;font-size:0}.tool-kicker>span{background:#eff5f0;border:1px solid #e7eee8;width:34px;height:34px;border-radius:11px;display:grid;place-items:center;font-size:17px;color:#456b53}.tool-kicker small{color:#b1bbb3;font-size:13px;letter-spacing:1px}.diagnosis-guide h2{font-size:18px;margin:0 0 6px;color:#263c2e;font-weight:650}.diagnosis-guide p{font-size:13px;line-height:1.8;color:#738278;margin:0}.diagnosis-start-actions{margin-top:15px}.diagnosis-start-actions .primary{width:max-content;max-width:100%;min-width:112px;gap:22px;border:1px solid #dfe7df;background:#fff;color:#345c42;border-radius:9px;padding:7px 12px;font-size:13px;line-height:1.6;min-height:36px}.diagnosis-guide:first-child .primary{background:#244a35;color:#fff;border-color:#244a35}.diagnosis-start-actions .primary:hover{background:#eff5f0}.diagnosis-guide:first-child .primary:hover{background:#193e2b}.diagnosis-start-actions .primary:after{font-size:15px}
@media(min-width:761px) and (max-height:850px){.diagnosis-guide{position:relative;padding:15px 0}.tool-kicker{display:flex;position:absolute;right:0;top:18px;margin:0}.tool-kicker small{display:none}.tool-kicker>span{width:28px;height:28px}.diagnosis-guide h2{padding-right:40px;font-size:17px}.diagnosis-guide p{font-size:13px}.diagnosis-start-actions{margin-top:12px}.tools-heading h2{font-size:20px}}
@media(max-width:760px){.resume-tool-panel{padding:0 20px}.diagnosis-guide{padding:20px 0}}
.diagnosis-scroll-space{pointer-events:none}.issue-tab{scroll-margin-top:var(--sidebar-top,100px)}
/* Keep selection with page actions and editing within the resume surface. */
.diagnosis-heading .diagnosis-choice :deep(.styled-select){width:260px}.diagnosis-heading .diagnosis-actions{align-items:center}.resume-column{position:relative}.diagnosis-toolbar{position:absolute;top:22px;right:22px;z-index:2;background:transparent;border:0;border-radius:0;padding:0;margin:0;min-height:0;width:auto}.diagnosis-resume{border-radius:24px}.resume-header{padding-right:120px}.resume-column:has(#inline-edit-actions) .diagnosis-toolbar{position:relative;top:auto;right:auto;justify-content:flex-end;margin-bottom:12px}
@media(max-width:760px){.diagnosis-heading .diagnosis-actions{width:100%;gap:8px}.diagnosis-heading .diagnosis-choice{flex:1 1 100%;min-width:0}.diagnosis-heading .diagnosis-choice :deep(.styled-select){width:100%}.diagnosis-toolbar{top:20px;right:20px;flex-wrap:nowrap}.resume-header{padding-right:100px}.diagnosis-resume{border-radius:20px}}
</style>
