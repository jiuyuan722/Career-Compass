<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { ResumeDraft, ResumePersonal, ResumeSection, Version } from './api'
import { clone, emptyContent, newEntry, sectionNames } from './resumeContent'
import ResumeExpectations from './ResumeExpectations.vue'
import ExtractionDetails from './ExtractionDetails.vue'

const props = defineProps<{ version: Version; draft: ResumeDraft; busy: boolean; active: boolean; expectationConflictRevision?: number }>()
const emit = defineEmits<{ 'update:draft': [draft: ResumeDraft, sourceVersionId: string]; complete: [sourceVersionId: string]; back: []; saved: [id: string] }>()
const sourceVersionId = props.version.id
const local = ref<ResumeDraft>({ sourceSpans: clone(props.version.source_spans || {}), contentEvidence: clone(props.version.content_evidence || {}), protectedPaths: clone(props.version.protected_paths || []), aiStatus: props.version.ai_status, suggestedExpectations: props.version.suggested_expectations, ...clone(props.draft), content: clone(props.draft.content || props.version.content || emptyContent(props.draft.text)) })
const content = computed(() => local.value.content!)
content.value.other = ''
const hasContent = computed(() => Object.values(content.value.personal).some(value => value.trim()) || !!content.value.advantages.trim() || Object.keys(sectionNames).some(key => content.value[key as ResumeSection].some(entry => Object.entries(entry).some(([field, value]) => field !== 'id' && value.trim()))))
const editing = ref('')
const before = ref<unknown>(null)
const beforeProtected = ref<string[]>([])
const error = ref('')
const fillError = computed(() => local.value.aiStatus && !['success', 'basic'].includes(local.value.aiStatus.status) ? local.value.aiStatus.message : '')
const expectationsReady = ref(false)
const personalLabels: Record<keyof ResumePersonal, string> = { name: '姓名', gender: '性别', birth_date: '出生年月', identity: '当前身份', phone: '电话', wechat: '微信号（选填）', email: '邮箱（选填）', birthplace: '出生地' }
const standardSections: ResumeSection[] = ['work', 'projects', 'education']
const customSections: ResumeSection[] = ['certificates', 'organizations', 'volunteering', 'skills']
const visibleSections = computed(() => [...standardSections, ...customSections.filter(key => content.value[key].length || editing.value === key)])
watch(local, value => emit('update:draft', clone(value), sourceVersionId), { deep: true, immediate: true })
function edit(key: 'advantages' | ResumeSection, add = false) {
  if (editing.value) { error.value = '请先完成或取消正在编辑的区块。'; return }
  error.value = ''; before.value = clone(content.value[key]); beforeProtected.value = (local.value.protectedPaths || []).filter(path => path === key || path.startsWith(key + '.')); editing.value = key
  if (add && Array.isArray(content.value[key])) { content.value[key].push(newEntry()); touch(key) }
}
function touch(path: string) { local.value.protectedPaths = [...new Set([...(local.value.protectedPaths || []), path])] }
function cancel() {
  local.value.protectedPaths = [...(local.value.protectedPaths || []).filter(path => path !== editing.value && !path.startsWith(editing.value + '.')), ...beforeProtected.value]
  Object.assign(content.value, { [editing.value]: clone(before.value) }); editing.value = ''; error.value = ''
}
async function submit() {
  error.value = ''
  if (!expectationsReady.value) { error.value = '请先等待求职期望加载或同步完成。'; return }
  await nextTick()
  emit('update:draft', clone(local.value), sourceVersionId)
  emit('complete', sourceVersionId)
}
const birthMonth = computed({ get: () => { const value = content.value.personal.birth_date.match(/((?:19|20)\d{2})[年./-](\d{1,2})/); return value ? `${value[1]}-${value[2]!.padStart(2, '0')}` : '' }, set: value => { content.value.personal.birth_date = value; touch('personal.birth_date') } })
const fields = (key: ResumeSection) => {
  if (key === 'education') return [['organization', '学校'], ['major', '专业'], ['degree', '学历']]
  if (key === 'work') return [['organization', '单位'], ['role', '职位']]
  if (key === 'projects') return [['title', '项目名称'], ['role', '项目角色']]
  if (key === 'certificates') return [['title', '证书名称'], ['organization', '颁发机构']]
  if (key === 'skills') return [['title', '技能名称']]
  return [['organization', '组织/单位'], ['title', '活动名称'], ['role', '角色']]
}
</script>

<template>
  <section class="card structured-resume" aria-label="核对并补充简历">
    <header class="editor-heading"><div><h2>核对并补充简历</h2><p>已预填明确识别的信息，按区块核对、修改和补充。</p></div><button class="link" :disabled="busy" @click="emit('back')">返回选择</button></header>
    <p v-if="version.parse_error" class="error-text" role="alert">{{ version.parse_error }} 可在下方手动补充。</p>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    <p v-if="fillError && !version.parse_error" class="error-text" role="alert">{{ fillError }}</p>
    <fieldset :disabled="busy">
      <label>简历名称<input v-model="local.name" maxlength="120" required></label>
      <section class="resume-section" aria-label="个人信息">
        <div class="section-heading"><h3>个人信息</h3></div>
        <div class="field-grid">
          <label v-for="(label, key) in personalLabels" :key="key">{{ label }}
            <select v-if="key === 'gender'" v-model="content.personal[key]" @change="touch('personal.' + key)"><option value="">未填写</option><option>男</option><option>女</option><option>不便透露</option></select>
            <select v-else-if="key === 'identity'" v-model="content.personal[key]" @change="touch('personal.' + key)"><option value="">未填写</option><option>学生</option><option>应届生</option><option>在职</option><option>其他</option><option v-if="content.personal[key] && !['学生','应届生','在职','其他'].includes(content.personal[key])">{{ content.personal[key] }}</option></select>
            <template v-else-if="key === 'birth_date'"><input v-model="birthMonth" type="month"><small v-if="content.personal.birth_date && !birthMonth">识别值：{{ content.personal.birth_date }}，请选择年月核对。</small></template>
            <input v-else v-model="content.personal[key]" maxlength="500" @input="touch('personal.' + key)">
          </label>
        </div>
      </section>
      <section class="resume-section" aria-label="个人优势">
        <div class="section-heading"><h3>个人优势</h3><button v-if="editing !== 'advantages'" class="link" @click="edit('advantages')">编辑个人优势</button></div>
        <template v-if="editing === 'advantages'"><label>个人优势<textarea v-model="content.advantages" rows="5" maxlength="10000" @input="touch('advantages')" /></label><div class="actions"><button class="secondary" @click="cancel">取消</button><button class="primary" @click="editing = ''">完成</button></div></template>
        <p v-else class="section-text">{{ content.advantages || '补充你的优势与能力。' }}</p>
      </section>
      <ResumeExpectations :expectation-conflict-revision="expectationConflictRevision" :state="local.preferences" :parsed="version.status === 'confirmed' ? undefined : version.parsed_profile?.fields" :parsed-groups="version.status === 'confirmed' ? undefined : local.suggestedExpectations" :busy="busy" :active="active" @update:state="local.preferences = $event" @saved="emit('saved', $event)" @ready="expectationsReady = $event" />
      <section v-for="key in visibleSections" :key="key" class="resume-section" :aria-label="sectionNames[key]">
        <div class="section-heading"><h3>{{ sectionNames[key] }}</h3><button v-if="editing !== key" class="link" @click="edit(key, !content[key].length)">{{ content[key].length ? '编辑' : '添加' }}{{ sectionNames[key] }}</button></div>
        <template v-if="editing === key">
          <article v-for="(entry, index) in content[key]" :key="entry.id" class="entry-editor" :aria-label="`${sectionNames[key]}第${index + 1}条`" @input="touch(key)">
            <div class="section-heading"><strong>第 {{ index + 1 }} 条</strong><button class="link" @click="content[key].splice(index, 1); touch(key)">删除此条</button></div>
            <div class="field-grid"><label v-for="[field, label] in fields(key)" :key="field">{{ label }}<input v-model="entry[field as keyof typeof entry]" maxlength="4000"></label><label>开始时间<input v-model="entry.start" placeholder="例如 2022-09" maxlength="100"></label><label>结束时间<input v-model="entry.end" placeholder="例如 至今" maxlength="100"></label></div>
            <label>经历描述<textarea v-model="entry.description" rows="4" maxlength="4000" /></label>
          </article>
          <button class="secondary" :disabled="content[key].length >= 50" @click="content[key].push(newEntry()); touch(key)">再添加一条</button>
          <div class="actions"><button class="secondary" @click="cancel">取消</button><button class="primary" @click="editing = ''">完成</button></div>
        </template>
        <template v-else><article v-for="entry in content[key]" :key="entry.id" class="entry-summary"><strong>{{ [entry.organization, entry.title, entry.role].filter(Boolean).join(' · ') || '待补充记录' }}</strong><small>{{ [entry.start, entry.end].filter(Boolean).join(' — ') }} {{ entry.degree }} {{ entry.major }}</small><p class="section-text">{{ entry.description }}</p></article><p v-if="!content[key].length" class="muted">尚未填写</p></template>
      </section>
      <section class="resume-section" aria-label="自定义添加"><h3>自定义添加</h3><div class="custom-grid"><button v-for="key in customSections" :key="key" class="custom-option" @click="edit(key, true)"><strong>{{ sectionNames[key] }}</strong><span aria-hidden="true">＋</span></button></div></section>
      <details v-if="version.source_text || Object.keys(version.content_evidence || {}).length" class="parse-evidence"><summary>查看解析依据</summary><p>以下为原始提取内容，修改后的分析以当前表单为准。</p><pre>{{ version.source_text || version.text }}</pre></details>
      <ExtractionDetails :pages="version.extraction_pages" />
      <footer class="recommend-banner" aria-label="查看岗位推荐">
        <div class="recommend-copy"><h3>查看为你简历匹配的职位列表</h3><p>保存简历和求职期望后查看推荐</p><button class="primary" :disabled="busy || !local.name.trim() || !hasContent || !expectationsReady" @click="submit">{{ busy ? '正在保存…' : '立即查看' }}</button></div>
        <svg class="recommend-art" viewBox="0 0 260 145" aria-hidden="true"><rect x="34" y="22" width="156" height="116" rx="12" fill="white" fill-opacity=".76" stroke="#bac4ff"/><rect x="48" y="37" width="32" height="31" rx="7" fill="#d4dcff"/><path d="M94 43h68M94 56h48M48 85h114M48 101h98M48 117h66" stroke="#c0cbf5" stroke-width="8" stroke-linecap="round"/><rect x="164" y="73" width="65" height="57" rx="15" fill="#5360fb"/><path d="m180 101 10 10 23-24" fill="none" stroke="white" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><path d="m213 17 4 10 10 4-10 4-4 10-4-10-10-4 10-4Z" fill="#9aa6ff"/></svg>
      </footer>
    </fieldset>
  </section>
</template>

<style scoped>
.structured-resume { max-width: 900px; margin: 20px auto; padding: 36px 40px; }
.editor-heading,.section-heading,.editor-footer { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.editor-heading { margin-bottom: 24px; }.editor-heading p { margin-bottom: 0; }
fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
.resume-section { padding: 26px 0; border-top: 1px solid #e5e9f1; }.resume-section h3 { margin: 0 0 16px; font-size: 18px; }.section-heading h3 { margin: 0; }.section-heading { margin-bottom: 20px; }
.field-grid,.personal-summary { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 18px 28px; }.personal-summary { margin: 0; }.personal-summary div { min-width: 0; }dt { color: #6d7890; font-size: 13px; }dd { margin: 5px 0; overflow-wrap: anywhere; }
.entry-editor { background: #f7f8fc; border: 1px solid #e5e9f1; border-radius: 12px; padding: 20px; margin: 16px 0; }.entry-summary { margin: 20px 0; }.entry-summary small { display: block; margin: 8px 0; }.section-text,pre { white-space: pre-wrap; overflow-wrap: anywhere; }.custom-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; }.custom-option { display:flex; justify-content: space-between; gap: 12px; padding: 22px; color: #34436b; background: #f4f5fc; border: 1px solid #e2e6f2; border-radius: 12px; text-align: left; }.custom-option:hover { border-color: #7182fa; background: #eef0ff; }.custom-option span { color: #4e63f5; }.editor-footer { margin-top: 28px; }.parse-evidence { font-size: 13px; color:#596783; margin-top: 20px; }pre { font: inherit; }
@media(max-width:760px) { .structured-resume { padding:24px; }.field-grid,.personal-summary,.custom-grid { grid-template-columns: 1fr; }.editor-heading,.editor-footer { flex-wrap:wrap; }.entry-editor { padding:16px; } }
.recommend-banner { position:relative; display:flex; align-items:center; justify-content:space-between; gap:12px; margin-top:28px; padding:28px; overflow:hidden; border:1px solid #dbe1ff; border-radius:16px; background:linear-gradient(105deg,#eef0ff,#e4eaff); }.recommend-copy { position:relative; z-index:1; }.recommend-copy h3 { margin:0 0 8px; color:#3446b3; font-size:20px; }.recommend-copy p { margin:0 0 18px; color:#596783; font-size:13px; }.recommend-art { flex:0 0 235px; width:235px; max-width:40%; }
@media(max-width:560px) { .recommend-banner { padding:22px; }.recommend-copy h3 { font-size:18px; }.recommend-art { position:absolute; right:-55px; opacity:.3; max-width:none; }.recommend-copy { max-width:100%; } }
</style>
