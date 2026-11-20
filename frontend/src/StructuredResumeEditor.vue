<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { ResumeDraft, ResumePersonal, ResumeSection, Version } from './api'
import { clone, emptyContent, hasResumeContent, newEntry, sectionNames } from './resumeContent'
import { matchBirthplace } from './birthplace'
import BirthplaceSelect from './BirthplaceSelect.vue'
import ResumeExpectations from './ResumeExpectations.vue'
import ExtractionDetails from './ExtractionDetails.vue'
import StyledSelect from './StyledSelect.vue'

const props = defineProps<{ version?: Version; editorId: string; manual: boolean; backLabel: string; draft: ResumeDraft; busy: boolean; active: boolean; expectationConflictRevision?: number }>()
const emit = defineEmits<{ 'update:draft': [draft: ResumeDraft, editorId: string]; complete: [editorId: string]; back: []; saved: [id: string] }>()
const editorId = props.editorId
const local = ref<ResumeDraft>({ ...clone(props.draft), content: clone(props.draft.content || emptyContent()) })
const content = computed(() => local.value.content!)
content.value.other = ''
if (!matchBirthplace(content.value.personal.birthplace)) content.value.personal.birthplace = ''
const title = computed(() => props.manual ? '填写简历内容' : '核对并补充简历')
const parsedVersion = computed(() => props.version?.status !== 'confirmed' || props.version?.auto_saved ? props.version : undefined)
const hasContent = computed(() => hasResumeContent(content.value))
const editing = ref('')
const before = ref<unknown>(null)
const beforeProtected = ref<string[]>([])
const error = ref('')
const fillError = computed(() => local.value.aiStatus && !['success', 'basic'].includes(local.value.aiStatus.status) ? local.value.aiStatus.message : '')
const expectationsReady = ref(false)
const canSavePreferences = computed(() => expectationsReady.value || (props.manual && !local.value.preferences?.dirty))
const personalLabels: Record<keyof ResumePersonal, string> = { name: '姓名', gender: '性别', birth_date: '出生年月', identity: '当前身份', phone: '电话', wechat: '微信号（选填）', email: '邮箱（选填）', birthplace: '出生地' }
const standardSections: ResumeSection[] = ['work', 'projects', 'education']
const customSections: ResumeSection[] = ['certificates', 'organizations', 'volunteering', 'skills']
const genderOptions = [{ value: '', label: '未填写' }, { value: '男', label: '男' }, { value: '女', label: '女' }, { value: '不便透露', label: '不便透露' }]
const identityOptions = computed(() => {
  const standard = ['学生', '应届生', '在职', '其他']
  const current = content.value.personal.identity
  return [{ value: '', label: '未填写' }, ...standard.map(value => ({ value, label: value })), ...(current && !standard.includes(current) ? [{ value: current, label: current }] : [])]
})
const visibleSections = computed(() => [...standardSections, ...customSections.filter(key => content.value[key].length || editing.value === key)])
watch(local, value => emit('update:draft', clone(value), editorId), { deep: true, immediate: true })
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
  if (!canSavePreferences.value) { error.value = '请先等待求职期望加载或同步完成。'; return }
  await nextTick()
  emit('update:draft', clone(local.value), editorId)
  emit('complete', editorId)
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
  <section class="card structured-resume" :aria-label="title">
    <header class="editor-heading"><h2>{{ title }}</h2><button class="link" :disabled="busy" @click="emit('back')">{{ backLabel }}</button></header>
    <p v-if="version?.parse_error" class="error-text" role="alert">{{ version.parse_error }} 可在下方手动补充。</p>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    <p v-if="fillError && !version?.parse_error" class="error-text" role="alert">{{ fillError }}</p>
    <fieldset :disabled="busy">
      <label>简历名称<input v-model="local.name" maxlength="120" required></label>
      <section class="resume-section" aria-label="个人信息">
        <div class="section-heading"><h3>个人信息</h3></div>
        <div class="field-grid">
          <template v-for="(label, key) in personalLabels" :key="key"><BirthplaceSelect v-if="key === 'birthplace'" v-model="content.personal.birthplace" @update:model-value="touch('personal.birthplace')" /><label v-else>{{ label }}
            <StyledSelect v-if="key === 'gender'" v-model="content.personal[key]" :label="label" :options="genderOptions" :disabled="busy" @change="touch('personal.' + key)" />
            <StyledSelect v-else-if="key === 'identity'" v-model="content.personal[key]" :label="label" :options="identityOptions" :disabled="busy" @change="touch('personal.' + key)" />
            <template v-else-if="key === 'birth_date'"><input v-model="birthMonth" type="month"><small v-if="content.personal.birth_date && !birthMonth">识别值：{{ content.personal.birth_date }}，请选择年月核对。</small></template>
            <input v-else v-model="content.personal[key]" maxlength="500" @input="touch('personal.' + key)">
          </label></template>

        </div>
      </section>
      <section class="resume-section" aria-label="个人优势">
        <div class="section-heading"><h3>个人优势</h3><button v-if="editing !== 'advantages'" class="link" @click="edit('advantages')">编辑个人优势</button></div>
        <template v-if="editing === 'advantages'"><label>个人优势<textarea v-model="content.advantages" rows="5" maxlength="10000" @input="touch('advantages')" /></label><div class="actions"><button class="secondary" @click="cancel">取消</button><button class="primary" @click="editing = ''">完成</button></div></template>
        <p v-else class="section-text">{{ content.advantages || '补充你的优势与能力。' }}</p>
      </section>
      <ResumeExpectations :expectation-conflict-revision="expectationConflictRevision" :state="local.preferences" :parsed="parsedVersion?.parsed_profile?.fields" :parsed-groups="parsedVersion ? local.suggestedExpectations : undefined" :busy="busy" :active="active" :defer-save="manual" @update:state="local.preferences = $event" @saved="emit('saved', $event)" @ready="expectationsReady = $event" />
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
      <details v-if="!manual && version && (version.source_text || Object.keys(version.content_evidence || {}).length)" class="parse-evidence"><summary>查看解析依据</summary><p>以下为原始提取内容，修改后的分析以当前表单为准。</p><pre>{{ version.source_text || version.text }}</pre></details>
      <ExtractionDetails :pages="version?.extraction_pages" />
      <footer class="editor-footer">
        <button class="primary" :disabled="busy || !local.name.trim() || !hasContent || !canSavePreferences" @click="submit">{{ busy ? '正在保存…' : '保存简历' }}</button>
      </footer>
    </fieldset>
  </section>
</template>

<style scoped>
.structured-resume { max-width: 900px; margin: 20px auto; padding: 36px 40px; }
.editor-heading,.section-heading,.editor-footer { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.editor-heading { margin-bottom: 24px; }.editor-heading p { margin-bottom: 0; }
fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
.resume-section { padding: 26px 0; border-top: 1px solid var(--line); }.resume-section h3 { margin: 0 0 16px; font-size: 18px; }.section-heading h3 { margin: 0; }.section-heading { margin-bottom: 20px; }
.field-grid,.personal-summary { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 18px 28px; }.personal-summary { margin: 0; }.personal-summary div { min-width: 0; }dt { color: var(--muted); font-size: 15px; }dd { margin: 5px 0; overflow-wrap: anywhere; }
.entry-editor { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin: 16px 0; }.entry-summary { margin: 20px 0; }.entry-summary small { display: block; margin: 8px 0; }.section-text,pre { white-space: pre-wrap; overflow-wrap: anywhere; }.custom-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; }.custom-option { display:flex; justify-content: space-between; gap: 12px; padding: 22px; color: var(--body); background: var(--surface); border: 1px solid var(--line); border-radius: 12px; text-align: left; }.custom-option:hover { border-color: var(--focus); background: var(--mint-wash); }.custom-option span { color: var(--action); }.editor-footer { margin-top: 28px; }.parse-evidence { font-size: 15px; color:var(--body); margin-top: 20px; }pre { font: inherit; }
@media(max-width:760px) { .structured-resume { padding:24px; }.field-grid,.personal-summary,.custom-grid { grid-template-columns: 1fr; }.editor-heading,.editor-footer { flex-wrap:wrap; }.entry-editor { padding:16px; } }
.editor-footer { justify-content: flex-end; }
</style>
