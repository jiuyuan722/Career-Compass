<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { api, json, jobCategoryName } from './api'
import type { ExpectationFilters, FilterOptions, JobExpectation, Version, ResumeDraft } from './api'
import SearchMultiSelect from './SearchMultiSelect.vue'
import StructuredResumeEditor from './StructuredResumeEditor.vue'

const props = defineProps<{ busy: boolean; hasUpload: boolean; resumeDraft: ResumeDraft; active: boolean; expectationConflictRevision?: number }>()
const emit = defineEmits<{ upload: [file: File]; resumeUpload: []; writtenForm: []; manual: []; saved: [id: string]; complete: [sourceVersionId: string]; back: []; 'update:resumeDraft': [draft: ResumeDraft, sourceVersionId: string] }>()
function updateUploaded(draft: ResumeDraft, sourceVersionId: string) { emit('update:resumeDraft', draft, sourceVersionId) }
const uploaded = ref<Version | null>(null)
type FormSnapshot = { draft: ExpectationFilters; existing: JobExpectation | null; uploaded: Version | null }
const writtenForm = ref<FormSnapshot | null>(null)
function rememberForm() {
  if (!loaded.value || uploaded.value) return
  const snapshot = JSON.parse(JSON.stringify({ draft: draft.value, existing: existing.value, uploaded: uploaded.value })) as FormSnapshot
  writtenForm.value = snapshot
}
function restoreForm(snapshot: FormSnapshot) {
  draft.value = JSON.parse(JSON.stringify(snapshot.draft)); existing.value = snapshot.existing; uploaded.value = snapshot.uploaded; loaded.value = true
}
function showEntries() { rememberForm(); filling.value = false }
async function openWrittenForm() {
  rememberForm()
  if (writtenForm.value) restoreForm(writtenForm.value)
  else { uploaded.value = null; loaded.value = false }
  emit('writtenForm')
  await openForm()
}
async function prepareUpload(version: Version) {
  rememberForm()
  uploaded.value = version
  filling.value = true
}
defineExpose({ showEntries, prepareUpload })
const filling = ref(false)
const saving = ref(false)
const loading = ref(false)
const loaded = ref(false)
const metadataReady = ref(true)
const error = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const form = ref<HTMLElement | null>(null)
const choices = ref<FilterOptions>({ locations: [], positions: [], industries: [], job_functions: [], majors: [] })
const existing = ref<JobExpectation | null>(null)
const draft = ref<ExpectationFilters>({ positions: [], locations: [], categories: [], education: '', min_salary: 0, industries: [], majors: [], job_functions: [], published_days: 0 })
const education = computed({ get: () => draft.value.education ? [draft.value.education] : [], set: (v: string[]) => { draft.value.education = v[0] || '' } })
const salary = computed({ get: () => draft.value.min_salary ? [String(draft.value.min_salary)] : [], set: (v: string[]) => { draft.value.min_salary = Number(v[0] || 0) } })
const educations = ['中专', '高中', '大专', '本科', '硕士', '博士'].map(value => ({ value }))
const salaries = [1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 15000, 20000, 30000].map(value => ({ value: String(value), label: `${value.toLocaleString()} 元/月` }))
const categories = ['full_time', 'internship'].map(value => ({ value, label: jobCategoryName(value) }))
const cities = computed(() => [...choices.value.locations, ...['郑州', '北京', '上海', '广州', '深圳', '杭州', '南京', '武汉', '成都', '西安'].filter(value => !choices.value.locations.some(item => item.value === value)).map(value => ({ value }))])

function selectFile(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.[0]) emit('upload', input.files[0])
  input.value = ''
}
async function openForm() {
  filling.value = true
  await nextTick()
  form.value?.focus()
  if (loaded.value) {
    loading.value = true; error.value = ''
    try {
      const saved = await api<JobExpectation[]>('/job-expectations')
      existing.value = saved.find(item => item.id === existing.value?.id) || saved[0] || null
      metadataReady.value = true
    } catch (e) { metadataReady.value = false; error.value = e instanceof Error ? e.message : '期望加载失败，请重试' }
    finally { loading.value = false }
    return
  }
  loading.value = true; error.value = ''
  try {
    const [options, saved] = await Promise.all([api<FilterOptions>('/shared-jobs/options'), api<JobExpectation[]>('/job-expectations')])
    choices.value = options
    existing.value = saved[0] || null
    if (existing.value) draft.value = JSON.parse(JSON.stringify(existing.value.filters))
    else draft.value = { positions: [], locations: [], categories: [], education: '', min_salary: 0, industries: [], majors: [], job_functions: [], published_days: 0 }
    loaded.value = true
    metadataReady.value = true
  } catch (e) { error.value = e instanceof Error ? e.message : '选项加载失败，请重试' }
  finally { loading.value = false }
}
async function proceed() {
  if (!loaded.value || !metadataReady.value || saving.value || props.busy) return
  saving.value = true; error.value = ''
  try {
    existing.value = await api<JobExpectation>(existing.value ? `/job-expectations/${existing.value.id}` : '/job-expectations', json(existing.value ? 'PATCH' : 'POST', { filters: draft.value, ...(existing.value ? { revision: existing.value.revision } : {}) }))
    emit('saved', existing.value.id); emit('manual')
  } catch (e) { error.value = e instanceof Error ? e.message : '保存失败，请重试' }
  finally { saving.value = false }
}
</script>

<template>
  <section v-if="!filling" class="resume-entry" aria-label="选择简历创建方式">
    <div class="resume-entry-grid">
      <article class="resume-entry-card" @dragover.prevent @drop.prevent="!busy && $event.dataTransfer?.files[0] && emit('upload', $event.dataTransfer.files[0])">
        <span class="resume-entry-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12 16V4m-4 4 4-4 4 4M5 14v5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-5" /></svg></span>
        <h2>已有简历？直接导入</h2>
        <p>选择文件或拖拽到此处，导入后核对简历内容。</p>
        <small>支持 DOC、DOCX、PDF（含扫描件）、TXT、PNG、JPEG，最大 5 MB</small>
        <div class="actions"><button type="button" class="primary" :disabled="busy" @click="hasUpload ? emit('resumeUpload') : fileInput?.click()">{{ hasUpload ? '继续完善' : '选择文件' }}</button><button v-if="hasUpload" type="button" class="link" :disabled="busy" @click="fileInput?.click()">重新选择文件</button></div>
        <input ref="fileInput" class="resume-file-input" type="file" accept=".doc,.docx,.pdf,.txt,.png,.jpg,.jpeg" aria-label="上传已有简历" :disabled="busy" @change="selectFile">
      </article>
      <article class="resume-entry-card">
        <span class="resume-entry-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8M9 15l1-4 8-8 3 3-8 8-4 1ZM9 17h6" /></svg></span>
        <h2>没有简历？自己填写</h2>
        <p>先填写求职期望，再补充教育、技能和项目经历。</p>
        <small>按步骤填写，随时核对与修改</small>
        <button type="button" class="secondary" :disabled="busy" @click="openWrittenForm">立即填写</button>
      </article>
    </div>
  </section>
  <StructuredResumeEditor v-else-if="uploaded" :key="uploaded.id" :expectation-conflict-revision="expectationConflictRevision" :version="uploaded" :draft="resumeDraft" :busy="busy" :active="active" @update:draft="updateUploaded" @back="emit('back')" @complete="emit('complete', $event)" @saved="emit('saved', $event)" />
  <section v-else ref="form" class="card resume-profile" tabindex="-1" aria-label="填写求职期望">
    <div class="resume-profile-heading"><div><h2>填写求职期望</h2><p>按需选择，未选择的项目均为不限。</p></div><button type="button" class="link" :disabled="saving || loading || busy" @click="emit('back')">返回选择</button></div>
    <p v-if="loading" role="status">正在加载选项…</p>
    <div v-if="error" role="alert"><p class="error-text">{{ error }}</p><button v-if="!loaded || !metadataReady" class="secondary" @click="openForm">重试加载</button></div>
    <form @submit.prevent="proceed">
      <fieldset :disabled="saving || loading || busy || !loaded">
        <div class="resume-profile-grid">
          <SearchMultiSelect id="resume-position" label="期望岗位" v-model="draft.positions" :options="choices.roles || choices.positions" creatable :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-city" label="意向城市" v-model="draft.locations" :options="cities" creatable :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-category" label="工作性质" v-model="draft.categories" :options="categories" :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-education" label="本人学历" v-model="education" :options="educations" single :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-salary" label="最低月薪" v-model="salary" :options="salaries" single :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-industry" label="行业类别" v-model="draft.industries" :options="choices.industries" :disabled="saving || !loaded" />
          <SearchMultiSelect id="resume-major" label="需求专业" v-model="draft.majors" :options="choices.majors" :disabled="saving || !loaded" />
        </div>
        <div class="resume-profile-footer"><small>求职期望将同步用于岗位推荐。</small><button class="primary" :disabled="saving || busy || !loaded || !metadataReady">{{ saving || busy ? '正在保存…' : '下一步：填写简历' }}</button></div>
      </fieldset>
    </form>
  </section>
</template>

<style scoped>
.resume-entry { padding: 70px 0; }
.resume-entry-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; max-width: 900px; margin: 0 auto; }
.resume-entry-card { position: relative; padding: 34px 30px; border: 1px solid #dce2ee; border-radius: 16px; background: white; }
.resume-entry-card:focus-within { border-color: #7182fa; }
.resume-entry-icon { display: grid; place-items: center; width: 48px; height: 48px; margin-bottom: 24px; color: #4e63f5; background: #eef0ff; border-radius: 12px; }
.resume-entry-icon svg { width: 26px; height: 26px; }
.resume-entry-card h2 { margin-bottom: 8px; }
.resume-entry-card p { color: #6d7890; margin: 0 0 10px; }
.resume-entry-card small { display: block; margin-bottom: 28px; }
.resume-file-input { display: none; }
.resume-profile { max-width: 900px; margin: 20px auto; padding: 40px; }
.resume-profile-heading, .resume-profile-footer { display: flex; justify-content: space-between; align-items: center; gap: 20px; }
.resume-profile-heading { margin-bottom: 30px; }
.resume-profile-heading p { margin: 0; }
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; }
.resume-profile-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px 40px; }
.resume-profile-footer { margin-top: 36px; }
.parse-evidence { margin-bottom: 24px; color: #596783; font-size: 13px; }
.parse-evidence summary { cursor: pointer; }
@media (max-width: 760px) { .resume-entry { padding: 16px 0; } .resume-entry-grid, .resume-profile-grid { grid-template-columns: 1fr; } .resume-profile { padding: 24px; } .resume-profile-heading, .resume-profile-footer { flex-wrap: wrap; } }
</style>
