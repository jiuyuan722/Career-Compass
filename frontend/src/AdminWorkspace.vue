<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, json, jobCategoryName } from './api'
import type { SharedJob } from './api'
import StyledSelect from './StyledSelect.vue'
import AdminQuestionFields from './AdminQuestionFields.vue'
import { emptyQuestion } from './adminTypes'
import type { AdminAccount, AuditEntry, BankQuestion, ImportItem, ImportTask } from './adminTypes'

type Tab = 'jobs' | 'questions' | 'users' | 'audits'
const tabs: { value: Tab; label: string; number: string }[] = [
  { value: 'jobs', label: '岗位管理', number: '01' }, { value: 'questions', label: '面试题库', number: '02' },
  { value: 'users', label: '用户管理', number: '03' }, { value: 'audits', label: '操作记录', number: '04' },
]
const tab = ref<Tab>('jobs')
const keyword = ref('')
const status = ref('')
const module = ref('')
const action = ref('')
const page = ref(1)
const total = ref(0)
const jobs = ref<SharedJob[]>([])
const questions = ref<BankQuestion[]>([])
const users = ref<AdminAccount[]>([])
const audits = ref<AuditEntry[]>([])
const busy = ref(false)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const selected = ref<string[]>([])
const jobDraft = ref<SharedJob | null>(null)
const questionDraft = ref<BankQuestion | null>(null)
const auditDetail = ref<AuditEntry | null>(null)
const temporaryPassword = ref<{ username: string; password: string } | null>(null)
const importView = ref(false)
const tasks = ref<ImportTask[]>([])
const importPage = ref(1)
const task = ref<ImportTask | null>(null)
const issue = ref<ImportItem | null>(null)
const candidate = ref<BankQuestion>(emptyQuestion())
const retryQuestion = ref('')
const retryAnswer = ref('')
const uploadFile = ref<File | null>(null)
let disposed = false
let requestId = 0
let polling = false
let poll: ReturnType<typeof setInterval> | undefined
const title = computed(() => tabs.find(item => item.value === tab.value)!.label)
const pages = computed(() => Math.max(1, Math.ceil(total.value / 25)))
const jobStatuses = [{ value:'',label:'全部状态' },{ value:'published',label:'审核通过' },{ value:'needs_review',label:'待审核' },{ value:'inactive',label:'已停用' }]
const activeStatuses = [{value:'',label:'全部状态'},{value:'true',label:'启用'},{value:'false',label:'停用'}]
const actions = [
  ['','全部操作'], ['job.create','新增岗位'], ['job.update','修改岗位'], ['question.create','新增题目'],
  ['question.update','修改题目'], ['question.delete','删除题目'], ['question.import','导入题目'],
  ['question.import_resolve','确认导入题目'], ['user.disable','停用账号'], ['user.enable','恢复账号'],
  ['user.reset_password','重置密码'], ['import.create','上传题库'], ['import.retry','重试文件'],
  ['import.item_retry','重试题目'], ['import.resolve','处理导入项'],
].map(([value,label]) => ({value: value!,label: label!}))
const nameOfAction = (value: string) => actions.find(item => item.value === value)?.label || value
const nameOfStatus = (value: string) => ({ published:'审核通过',needs_review:'待审核',inactive:'已停用',queued:'等待处理',running:'处理中',completed:'处理完成',failed:'失败',imported:'已入库',skipped:'已跳过' }[value] || value)
const date = (value: string | null) => value ? new Date(value).toLocaleString('zh-CN') : '—'
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value))
function questionBody(q: BankQuestion) {
  return { question:q.question, module:q.module, indicator_ids:q.indicator_ids, job_keywords:q.job_keywords,
    knowledge_points:q.knowledge_points || [], reference_answer:q.reference_answer,
    reference_points:q.reference_points.map(v=>v.trim()).filter(Boolean), anchors:q.anchors, enabled:q.enabled ?? true, ...(q.version ? {version:q.version}: {}) }
}
async function load() {
  const id = ++requestId
  loading.value = true
  const query = new URLSearchParams({ page:String(page.value), keyword:keyword.value })
  let endpoint: string = tab.value
  if (tab.value === 'jobs' && status.value) query.set('status',status.value)
  if (tab.value === 'questions') { endpoint = 'interview-questions'; if(status.value) query.set('enabled',status.value); if(module.value) query.set('module',module.value) }
  if (tab.value === 'users' && status.value) query.set('enabled',status.value)
  if (tab.value === 'audits' && action.value) query.set('action',action.value)
  try {
    const result = await api<{items: unknown[]; total:number}>(`/admin/${endpoint}?${query}`)
    if(disposed || id !== requestId) return
    total.value=result.total
    if (page.value > 1 && !result.items.length && total.value > 0) { page.value=Math.ceil(total.value/25);await load();return }
    if(tab.value==='jobs') jobs.value=result.items as SharedJob[]
    else if(tab.value==='questions') questions.value=result.items as BankQuestion[]
    else if(tab.value==='users') users.value=result.items as AdminAccount[]
    else audits.value=result.items as AuditEntry[]
    selected.value=[]
  } catch(e) { if(id===requestId) error.value=e instanceof Error?e.message:'加载失败' }
  finally { if(id===requestId) loading.value=false }
}
function switchTab(next: Tab) {
  if (busy.value) return
  tab.value=next; keyword.value=''; status.value=''; module.value=''; action.value='';page.value=1
  jobDraft.value=null;questionDraft.value=null;auditDetail.value=null;importView.value=false;issue.value=null;task.value=null
  temporaryPassword.value=null;error.value='';notice.value=''; void load()
}
function search() { page.value=1;void load() }
function changePage(delta: number) { page.value+=delta;void load() }
async function mutate(work:()=>Promise<void>, message='已保存') {
  if(busy.value) return
  busy.value=true; error.value='';notice.value=''
  try { await work(); notice.value=message } catch(e) { error.value=e instanceof Error?e.message:'操作失败' }
  finally { busy.value=false }
}
function newJob() {
  jobDraft.value={ id:'',title:'',company:'',location:'',salary:'',category:'full_time',description:'',education:'',major:'',industry:'',job_function:'',experience:'',source_url:'',status:'needs_review' } as SharedJob
}
function openJob(job: SharedJob) { jobDraft.value=clone(job);void nextTick(()=>document.getElementById('admin-editor')?.scrollIntoView({block:'start',behavior:'smooth'})) }
function saveJob(nextStatus?: string) { return mutate(async()=>{
  if(!jobDraft.value) return
  const draft=jobDraft.value
  const updated=await api<SharedJob>(draft.id?`/admin/jobs/${draft.id}`:'/admin/jobs',json(draft.id?'PATCH':'POST',{...draft,status:nextStatus||draft.status}))
  jobDraft.value=updated;await load()
}) }
function bulk(nextStatus: string) {
  const items=jobs.value.filter(job=>selected.value.includes(job.id)).map(job=>({id:job.id,revision:job.revision}))
  if(!items.length || !window.confirm(`将 ${items.length} 个岗位设为“${nameOfStatus(nextStatus)}”？`)) return
  return mutate(async()=>{await api('/admin/job-batches',json('POST',{items,status:nextStatus}));await load()},'批量操作完成')
}
function saveQuestion() { return mutate(async()=>{
  const draft=questionDraft.value!
  await api(draft.id?`/admin/interview-questions/${draft.id}`:'/admin/interview-questions',json(draft.id?'PUT':'POST',questionBody(draft)))
  questionDraft.value=null;await load()
}) }
function toggleQuestion(q: BankQuestion) { return mutate(async()=>{await api(`/admin/interview-questions/${q.id}`,json('PUT',questionBody({...q,enabled:q.enabled===false})));await load()}) }
function removeQuestion(q: BankQuestion) {
  if(!window.confirm('删除这道题目？已保存的历史面试不受影响。')) return
  return mutate(async()=>{await api(`/admin/interview-questions/${q.id}`,{method:'DELETE'});await load()},'题目已删除')
}
function toggleUser(user: AdminAccount) {
  if(!window.confirm(`${user.enabled?'停用':'恢复'}账号 ${user.username}？${user.enabled?'已有登录将立即失效。':''}`)) return
  return mutate(async()=>{await api(`/admin/users/${user.id}/status`,json('PATCH',{enabled:!user.enabled}));await load()})
}
function resetPassword(user: AdminAccount) {
  if(!window.confirm(`重置 ${user.username} 的密码？已有登录将立即失效。`)) return
  return mutate(async()=>{
    const result=await api<{temporary_password:string}>(`/admin/users/${user.id}/reset-password`,json('POST'))
    temporaryPassword.value={username:user.username,password:result.temporary_password}
  },'临时密码已生成，请转交用户')
}
async function loadImports() {
  const next = await api<ImportTask[]>(`/admin/question-imports?page=${importPage.value}`)
  if (!disposed && importView.value) tasks.value = next
}
function showImports() { importView.value=true;questionDraft.value=null;task.value=null;issue.value=null;void mutate(loadImports,'') }
function selectFile(event: Event) { uploadFile.value=(event.target as HTMLInputElement).files?.[0]||null }
function upload() { return mutate(async()=>{
  if(!uploadFile.value) return
  const body=new FormData();body.append('file',uploadFile.value)
  task.value=await api<ImportTask>('/admin/question-imports',{method:'POST',body});uploadFile.value=null;await loadImports()
},'已提交导入，可离开页面，任务会继续处理') }
async function openTask(id: string) { task.value=await api<ImportTask>(`/admin/question-imports/${id}`);issue.value=null }
function openIssue(current: ImportItem) {
  issue.value=clone(current);retryQuestion.value=current.question;retryAnswer.value=current.answer
  candidate.value=clone(current.candidate||emptyQuestion())
}
function retryFile() { return mutate(async()=>{task.value=await api<ImportTask>(`/admin/question-imports/${task.value!.id}/retry`,json('POST'));await loadImports()},'已重新排队') }
function retryItem() { return mutate(async()=>{
  task.value=await api<ImportTask>(`/admin/question-imports/${task.value!.id}/items/${issue.value!.id}/retry`,json('POST',{question:retryQuestion.value,answer:retryAnswer.value,revision:task.value!.revision}))
  issue.value=null;await loadImports()
},'已重新排队') }
function resolve(action: string, conflict?: BankQuestion) { return mutate(async()=>{
  if(action==='replace' && !window.confirm('用核对后的内容替换已有题目？历史面试不受影响。')) return
  const payload: Record<string, unknown> = { revision: task.value!.revision, action, target_id: conflict?.id, target_version: conflict?.version }
  if (action !== 'keep') payload.candidate = questionBody(candidate.value)
  task.value=await api<ImportTask>(`/admin/question-imports/${task.value!.id}/items/${issue.value!.id}/resolve`,json('POST',payload));issue.value=null;await loadImports()
}) }
async function downloadIssues() { await mutate(async()=>{
  const response=await fetch(`/api/v1/admin/question-imports/${task.value!.id}/issues`)
  if(!response.ok) throw new Error('下载失败，请重新登录后重试')
  const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download='导入问题清单.json';a.click();URL.revokeObjectURL(url)
},'') }
async function refreshTasks() {
  if(disposed||polling||busy.value||!importView.value||issue.value||document.visibilityState==='hidden') return
  polling=true
  try {
    if (task.value && ['queued','running'].includes(task.value.status)) {
      const currentId = task.value.id
      const updated = await api<ImportTask>(`/admin/question-imports/${currentId}`)
      if (!disposed && importView.value && task.value?.id === currentId) task.value = updated
    }
    await loadImports()
  }
  catch { /* Keep the last durable result; explicit refresh reports connectivity failures. */ }
  finally { polling=false }
}
onMounted(()=>{void load();poll=setInterval(()=>void refreshTasks(),2000)})
onBeforeUnmount(()=>{disposed=true;requestId++;if(poll)clearInterval(poll)})
</script>

<template>
  <div class="admin-workspace">
    <aside class="admin-sidebar"><span class="admin-kicker">内部工作台</span><h1>管理中心<span>↗</span></h1><nav aria-label="后台导航"><button v-for="item in tabs" :key="item.value" :class="{active:tab===item.value}" :aria-current="tab===item.value?'page':undefined" :disabled="busy" @click="switchTab(item.value)"><span>{{ item.number }}</span>{{ item.label }}<b v-if="tab===item.value">↗</b></button></nav></aside>
    <section class="admin-content" :aria-label="title">
      <header class="admin-heading"><div><span class="admin-kicker">工作台 / {{ title }}</span><h2>{{ importView?'题库导入':title }}</h2></div><div class="actions"><template v-if="tab==='jobs'"><button class="primary" :disabled="busy" @click="newJob">新增岗位</button></template><template v-if="tab==='questions'"><button class="secondary" :disabled="busy" @click="showImports">导入与记录</button><button class="primary" :disabled="busy" @click="importView=false;questionDraft=emptyQuestion()">新增题目</button></template><button class="secondary" :disabled="busy||loading" @click="importView?mutate(loadImports,''):load()">刷新</button></div></header>
      <div v-if="error" class="admin-alert error" role="alert">{{ error }}<button type="button" aria-label="关闭错误" @click="error=''">×</button></div>
      <div v-if="notice" class="admin-alert success" role="status">{{ notice }}</div>

      <template v-if="importView">
        <button class="link" @click="importView=false;task=null;issue=null;load()">← 返回题库</button>
        <section class="admin-panel upload-panel"><h3>上传题库</h3><form @submit.prevent="upload"><label>题库文件<input type="file" accept=".xlsx,.docx,.doc,.pdf" :disabled="busy" @change="selectFile" /></label><button class="primary" :disabled="busy||!uploadFile">{{ busy?'处理中…':'开始识别并导入' }}</button></form><p class="muted">XLSX、Word、PDF，最大5 MB；Excel使用“题目”“答案”列，单次最多200题。</p></section>
        <section class="admin-panel"><h3>导入记录</h3><div v-if="!tasks.length" class="admin-empty">暂无导入记录</div><div v-else class="table-scroll"><table><thead><tr><th>文件</th><th>时间</th><th>状态</th><th>已入库 / 跳过 / 待处理</th><th>操作</th></tr></thead><tbody><tr v-for="record in tasks" :key="record.id"><td>{{ record.filename }}</td><td>{{ date(record.created_at) }}</td><td>{{ nameOfStatus(record.status) }}</td><td>{{ record.counts.imported }} / {{ record.counts.skipped }} / {{ (record.counts.failed||0)+(record.counts.needs_review||0) }}</td><td><button class="link" :disabled="busy" @click="mutate(()=>openTask(record.id),'')">查看结果</button></td></tr></tbody></table></div><div class="admin-pagination"><button class="secondary" :disabled="busy||importPage===1" @click="importPage--;mutate(loadImports,'')">上一页</button><span>{{ importPage }}</span><button class="secondary" :disabled="busy||tasks.length<25" @click="importPage++;mutate(loadImports,'')">下一页</button></div></section>
        <section v-if="task" class="admin-panel" aria-label="导入结果"><div class="admin-heading"><h3>{{ task.filename }} · {{ nameOfStatus(task.status) }}</h3><button class="secondary" :disabled="busy" @click="downloadIssues">下载问题清单</button></div><p>共 {{ task.total }} 项 · 入库 {{ task.counts.imported }} · 跳过 {{ task.counts.skipped }} · 待核对 {{ task.counts.needs_review }} · 失败 {{ task.counts.failed }}</p><div v-if="task.error" role="alert" class="admin-alert error">{{ task.error }}<button class="secondary" :disabled="busy" @click="retryFile">重新解析文件</button></div><div v-if="['queued','running'].includes(task.status)" role="status">正在处理，结果会自动更新。</div><ul class="import-items"><li v-for="current in task.items" :key="current.id"><div><strong>{{ current.position }}. {{ current.question||'未识别题目' }}</strong><small>{{ current.original.location }} {{ current.reason }}</small><small v-if="current.similar?.length">发现 {{ current.similar.length }} 道近似题，可在题库中搜索对照。</small></div><span class="status-chip">{{ nameOfStatus(current.status) }}</span><button v-if="['failed','needs_review'].includes(current.status)" class="secondary" :disabled="busy||['queued','running'].includes(task.status)" @click="openIssue(current)">处理</button></li></ul></section>
        <section v-if="issue" class="admin-panel" aria-label="处理导入题目"><h3>核对题目</h3><details><summary>查看原始题目与答案</summary><p>{{ issue.original.question }}</p><p class="prewrap">{{ issue.original.answer }}</p></details><p v-if="issue.suggested_answer" class="prewrap">建议答案：{{ issue.suggested_answer }}</p><form @submit.prevent="retryItem"><label>待重试题目<textarea v-model="retryQuestion" required maxlength="500" rows="3" /></label><label>待重试答案<textarea v-model="retryAnswer" required maxlength="3000" rows="5" /></label><button class="secondary" :disabled="busy">修改后重新转换</button></form><template v-if="issue.candidate"><details v-if="issue.similar?.length"><summary>近似题目</summary><p v-for="similar in issue.similar" :key="similar.id">{{ similar.question }}</p></details><h4>入库内容</h4><AdminQuestionFields v-model="candidate" /><div v-for="conflict in issue.conflicts" :key="conflict.id" class="conflict"><strong>已有题目 · 版本 {{ conflict.version }}</strong><p>{{ conflict.question }}</p><p class="prewrap">{{ conflict.reference_answer }}</p><button class="secondary" :disabled="busy" @click="resolve('replace',conflict)">替换此题</button></div><div class="actions"><button class="primary" :disabled="busy" @click="resolve(issue.conflicts?.length?'separate':'approve')">{{ issue.conflicts?.length?'作为独立题目入库':'确认并入库' }}</button><button class="secondary" :disabled="busy" @click="resolve('keep')">{{ issue.conflicts?.length?'保留已有题目':'忽略此项' }}</button><button class="secondary" :disabled="busy" @click="issue=null">返回</button></div></template><button v-else class="secondary" :disabled="busy" @click="resolve('keep')">忽略此项</button></section>
      </template>

      <template v-else>
        <form class="admin-filters" @submit.prevent="search"><label class="admin-search">{{ tab==='users'?'搜索账号或姓名':tab==='audits'?'搜索操作人或对象':'搜索' }}<input v-model="keyword" :placeholder="tab==='jobs'?'岗位、单位或城市':tab==='questions'?'题目、岗位方向或知识点':''" maxlength="120" /></label><label v-if="tab!=='audits'">状态<StyledSelect v-model="status" label="状态" :options="tab==='jobs'?jobStatuses:activeStatuses" /></label><label v-if="tab==='questions'">分类<StyledSelect v-model="module" label="分类" :options="[{value:'',label:'全部题库'},{value:'岗位专业能力',label:'专业知识'},{value:'行为与通用能力',label:'行为与通用能力'}]" /></label><label v-if="tab==='audits'">操作类型<StyledSelect v-model="action" label="操作类型" :options="actions" /></label><button class="primary" :disabled="busy||loading">查询</button></form>
        <section class="admin-panel list-panel"><div class="list-heading"><span>共 <strong>{{ total }}</strong> 条记录</span><span v-if="loading" role="status">正在加载…</span></div>
          <div v-if="tab==='jobs'&&selected.length" class="bulk-toolbar"><strong>已选 {{ selected.length }} 项</strong><button class="secondary" :disabled="busy" @click="bulk('published')">批量审核通过 / 恢复</button><button class="secondary" :disabled="busy" @click="bulk('needs_review')">批量退回待审核</button><button class="danger" :disabled="busy" @click="bulk('inactive')">批量停用</button></div>
          <div class="table-scroll"><table v-if="tab==='jobs'"><thead><tr><th><input type="checkbox" aria-label="选择当前页岗位" :checked="!!jobs.length&&selected.length===jobs.length" :disabled="busy||loading" @change="selected=($event.target as HTMLInputElement).checked?jobs.map(job=>job.id):[]" /></th><th>岗位 / 单位</th><th>城市</th><th>性质</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="job in jobs" :key="job.id" class="admin-job" :class="{selected:jobDraft?.id===job.id}"><td><input v-model="selected" type="checkbox" :value="job.id" :disabled="busy||loading" :aria-label="`选择岗位 ${job.title}`" /></td><td><strong>{{ job.title }}</strong><small>{{ job.company }}</small></td><td>{{ job.location||'—' }}</td><td>{{ jobCategoryName(job.category) }}</td><td><span class="status-chip" :class="{enabled:job.status==='published'}">{{ nameOfStatus(job.status) }}</span></td><td><button class="link" :disabled="busy" @click="openJob(job)">详情</button></td></tr></tbody></table>
          <table v-else-if="tab==='questions'"><thead><tr><th>题目</th><th>分类 / 岗位方向</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="q in questions" :key="q.id"><td class="question-cell"><strong>{{ q.question }}</strong><small>{{ q.knowledge_points?.join(' · ') }}</small></td><td>{{ q.module==='岗位专业能力'?'专业知识':q.module }}<small>{{ q.job_keywords.join('、')||'通用' }}</small></td><td><span class="status-chip" :class="{enabled:q.enabled!==false}">{{ q.enabled===false?'停用':'启用' }}</span></td><td><div class="table-actions"><button class="link" :disabled="busy" @click="questionDraft={...clone(q),knowledge_points:q.knowledge_points||[],enabled:q.enabled!==false}">编辑</button><button class="link" :disabled="busy" @click="toggleQuestion(q)">{{ q.enabled===false?'恢复':'停用' }}</button><button class="link danger-text" :disabled="busy" @click="removeQuestion(q)">删除</button></div></td></tr></tbody></table>
          <table v-else-if="tab==='users'"><thead><tr><th>账号</th><th>姓名</th><th>状态</th><th>注册时间</th><th>最近登录</th><th>操作</th></tr></thead><tbody><tr v-for="account in users" :key="account.id"><td>{{ account.username }}</td><td>{{ account.name }}</td><td><span class="status-chip" :class="{enabled:account.enabled}">{{ account.enabled?'启用':'停用' }}</span></td><td>{{ date(account.created_at) }}</td><td>{{ date(account.last_login_at) }}</td><td><div class="table-actions"><button class="link" :disabled="busy" @click="toggleUser(account)">{{ account.enabled?'停用':'恢复' }}</button><button class="link" :disabled="busy" @click="resetPassword(account)">重置密码</button></div></td></tr></tbody></table>
          <table v-else><thead><tr><th>操作人</th><th>时间</th><th>操作</th><th>对象</th><th>详情</th></tr></thead><tbody><tr v-for="entry in audits" :key="entry.id"><td>{{ entry.actor }}</td><td>{{ date(entry.created_at) }}</td><td>{{ nameOfAction(entry.action) }}</td><td class="object-id">{{ entry.target_id }}</td><td><button class="link" @click="auditDetail=entry">查看变更</button></td></tr></tbody></table></div>
          <div v-if="!loading&&!total" class="admin-empty">没有符合条件的记录</div><div class="admin-pagination"><button class="secondary" :disabled="busy||loading||page<=1" @click="changePage(-1)">上一页</button><span>{{ page }} / {{ pages }}</span><button class="secondary" :disabled="busy||loading||page>=pages" @click="changePage(1)">下一页</button></div>
        </section>
        <form v-if="jobDraft" id="admin-editor" class="admin-panel editor" @submit.prevent="saveJob()"><div class="admin-heading"><h3>{{ jobDraft.id?'核对与审核':'新增岗位' }}</h3><button type="button" class="secondary" :disabled="busy" @click="jobDraft=null">返回</button></div><div class="form-row"><label>岗位名称<input v-model="jobDraft.title" required maxlength="120" /></label><label>单位<input v-model="jobDraft.company" maxlength="120" /></label></div><div class="form-row"><label>地点<input v-model="jobDraft.location" maxlength="120" /></label><label>薪资<input v-model="jobDraft.salary" maxlength="120" /></label></div><div class="form-row"><label>岗位类型<StyledSelect v-model="jobDraft.category" label="岗位类型" :options="[{value:'full_time',label:'全职'},{value:'internship',label:'实习'},{value:'unspecified',label:'未注明'}]" /></label><label>学历要求<input v-model="jobDraft.education" maxlength="300" /></label></div><label>专业要求<input v-model="jobDraft.major" maxlength="500" /></label><label>JD<textarea v-model="jobDraft.description" required rows="12" maxlength="20000" /></label><div class="form-row"><label>行业类别<input v-model="jobDraft.industry" maxlength="200" /></label><label>职能类别<input v-model="jobDraft.job_function" maxlength="200" /></label></div><label>经验要求<input v-model="jobDraft.experience" maxlength="200" /></label><label>原始来源<input v-model="jobDraft.source_url" required type="url" /></label><p v-if="jobDraft.id" class="muted">解析质量：{{ jobDraft.description_quality }} · 最近核验：{{ date(jobDraft.last_checked_at||null) }}</p><div class="actions"><button class="secondary" :disabled="busy">保存修改</button><button type="button" class="primary" :disabled="busy" @click="saveJob('published')">审核通过</button><button type="button" class="secondary" :disabled="busy" @click="saveJob('needs_review')">退回待审核</button><button type="button" class="danger" :disabled="busy" @click="saveJob('inactive')">停用</button></div></form>
        <form v-if="questionDraft" class="admin-panel editor" aria-label="编辑题目" @submit.prevent="saveQuestion"><div class="admin-heading"><h3>{{ questionDraft.id?'编辑题目':'新增题目' }}</h3><button type="button" class="secondary" :disabled="busy" @click="questionDraft=null">返回</button></div><AdminQuestionFields v-model="questionDraft" /><button class="primary" :disabled="busy">保存题目</button></form>
        <section v-if="auditDetail" class="admin-panel"><div class="admin-heading"><h3>{{ nameOfAction(auditDetail.action) }}</h3><button class="secondary" @click="auditDetail=null">关闭详情</button></div><div class="audit-diff"><div><h4>修改前</h4><pre>{{ JSON.stringify(auditDetail.before,null,2) }}</pre></div><div><h4>修改后</h4><pre>{{ JSON.stringify(auditDetail.after,null,2) }}</pre></div></div></section>
      </template>
      <section v-if="temporaryPassword" class="admin-panel password-result" role="dialog" aria-label="临时密码"><h3>{{ temporaryPassword.username }} 的临时密码</h3><code>{{ temporaryPassword.password }}</code><p>仅本次显示。用户下次登录必须修改密码。</p><button class="primary" @click="temporaryPassword=null">已记录并关闭</button></section>
    </section>
  </div>
</template>

<style scoped>
.admin-workspace { display:grid;grid-template-columns:210px minmax(0,1fr);gap:34px;align-items:start;max-width:1500px;margin:0 auto; }.admin-sidebar { position:sticky;top:100px;padding:28px 0; }.admin-kicker { color:#718078;font-size:13px;letter-spacing:1px; }.admin-sidebar h1 { font-size:27px;margin:12px 0 36px;font-weight:800;color:#101914; }.admin-sidebar h1 span { color:#00a96e;padding-left:12px; }.admin-sidebar nav { display:grid;gap:8px; }.admin-sidebar nav button { display:flex;align-items:center;gap:14px;padding:16px;border:0;border-radius:12px;background:transparent;text-align:left;font-size:15px;color:#606d65; }.admin-sidebar nav button>span { font-size:13px;color:#89968d; }.admin-sidebar nav button b { margin-left:auto; }.admin-sidebar nav button.active { background:#eaffdd;color:#101914;font-weight:700; }.admin-content { min-width:0;display:grid;gap:22px;padding-top:24px; }.admin-heading { display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap; }.admin-heading h2 { margin:8px 0 0;font-size:32px;letter-spacing:-1px; }.admin-heading h3 { margin:0; }.admin-filters { padding:22px;background:#f4f7f4;border-radius:18px;display:flex;gap:14px;align-items:end;flex-wrap:wrap; }.admin-filters label { min-width:160px;flex:1; }.admin-filters .admin-search { flex:2; }.admin-filters button { flex-shrink:0; }.admin-panel { border:1px solid #e1e7e2;background:white;border-radius:20px;padding:26px;min-width:0; }.list-panel { padding:0;overflow:hidden; }.list-heading { padding:22px 24px;display:flex;justify-content:space-between;color:#718078;font-size:15px; }.list-heading strong { color:#18241c; }.table-scroll { overflow:auto;max-width:100%; }table { width:100%;min-width:680px;border-collapse:collapse;text-align:left;font-size:15px; }th { background:#f6f8f6;color:#738078;font-weight:500;white-space:nowrap;font-size:13px; }th,td { padding:17px 18px;border-bottom:1px solid #edf0ed; }td { vertical-align:middle; }td strong { font-weight:650;display:block;color:#18241c; }td small { display:block;margin-top:7px;color:#7d8981;line-height:1.5; }td input[type=checkbox],th input { width:16px;height:16px; }tbody tr:hover { background:#fbfdf9; }.selected { background:#f0ffe7; }.status-chip { background:#f1f3f2;color:#7b847e;display:inline-block;font-size:13px;border-radius:20px;padding:5px 10px;white-space:nowrap; }.status-chip.enabled { background:#e7f9eb;color:#287b47; }.table-actions { display:flex;gap:14px;white-space:nowrap; }.admin-pagination { display:flex;justify-content:flex-end;align-items:center;gap:16px;padding:22px;font-size:13px;color:#718078; }.bulk-toolbar { display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:16px 24px;border-top:1px solid #e1e7e2;background:#f0ffe7;font-size:15px; }.question-cell { min-width:220px;max-width:480px;line-height:1.6; }.object-id { max-width:180px;overflow-wrap:anywhere;font-size:13px;color:#718078; }.editor { display:grid;gap:20px;scroll-margin-top:110px; }.admin-empty { text-align:center;padding:52px 20px;color:#849087; }.admin-alert { padding:16px 20px;border-radius:12px;display:flex;gap:14px;align-items:center;justify-content:space-between; }.admin-alert.error { background:#fff1ef;color:#a44135; }.admin-alert.success { background:#eeffe7;color:#287b47; }.upload-panel form { display:flex;align-items:end;gap:20px;flex-wrap:wrap; }.upload-panel form label { flex:1;min-width:180px; }.import-items { list-style:none;padding:0;margin:22px 0 0; }.import-items li { display:flex;align-items:center;gap:16px;padding:18px 0;border-top:1px solid #edf0ed; }.import-items li>div { flex:1;min-width:0; }.import-items strong { font-size:15px;overflow-wrap:anywhere; }.import-items small { display:block;margin-top:8px;color:#87928a;font-size:13px; }.admin-panel form { display:grid;gap:18px; }.upload-panel form { display:flex; }.conflict { background:#fff9ed;border:1px solid #eadfc9;border-radius:12px;padding:20px;margin:18px 0; }.prewrap,pre { white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7; }.audit-diff { display:grid;grid-template-columns:1fr 1fr;gap:22px; }.audit-diff>div { min-width:0; }pre { background:#f5f7f4;padding:18px;border-radius:12px;font-size:13px;max-height:500px;overflow:auto; }.password-result { border-color:#00b57c; }.password-result code { display:block;font-size:22px;padding:20px;background:#f0ffe7;overflow-wrap:anywhere; }.danger-text { color:#b34b3e; }button { cursor:pointer; }button:disabled { cursor:default;opacity:.55; }
@media(max-width:1000px) { .admin-workspace { grid-template-columns:160px minmax(0,1fr);gap:18px; }.admin-sidebar nav button { gap:8px;padding:13px 10px; }.admin-heading .actions { gap:8px; } }
@media(max-width:760px) { .admin-workspace { display:block; }.admin-sidebar { position:static;padding:14px 0; }.admin-sidebar h1 { margin:8px 0 18px;font-size:23px; }.admin-sidebar nav { display:grid;grid-template-columns:repeat(2,1fr);gap:6px; }.admin-sidebar nav button { padding:12px; }.admin-content { padding-top:16px;gap:16px; }.admin-heading h2 { font-size:26px; }.admin-panel { padding:18px; }.list-panel { padding:0; }.admin-filters { padding:16px; }.admin-filters label { min-width:120px; }.admin-filters .admin-search { flex-basis:100%; }.admin-pagination { justify-content:center; }.audit-diff { grid-template-columns:1fr; }.import-items li { flex-wrap:wrap; }.import-items li>div { flex-basis:100%; } }
</style>
