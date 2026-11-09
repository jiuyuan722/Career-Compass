<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, json, jobCategoryName } from './api'
import type { ExpectationFilters, ExpectationState, FilterOptions, JobExpectation } from './api'
import { clone, emptyFilters } from './resumeContent'
import SearchMultiSelect from './SearchMultiSelect.vue'

const props = defineProps<{ state?: ExpectationState; parsed?: Partial<ExpectationFilters>; parsedGroups?: Partial<ExpectationFilters>[]; busy: boolean; active: boolean; deferSave?: boolean; expectationConflictRevision?: number }>()
const emit = defineEmits<{ 'update:state': [state: ExpectationState]; saved: [id: string]; ready: [ready: boolean] }>()
const local = ref<ExpectationState>(clone(props.state || { base: [], items: [], dirty: false }))
const options = ref<FilterOptions>({ locations: [], positions: [], industries: [], job_functions: [], majors: [] })
const loading = ref(true)
const loaded = ref(false)
const saving = ref(false)
const editing = ref(false)
const error = ref('')
const notice = ref('')
const snapshot = ref<ExpectationState>()
const conflict = ref(false)
watch(() => props.expectationConflictRevision, revision => {
  if (revision) { conflict.value = true; error.value = '求职期望已更新，草稿已保留，请重新核对后保存。' }
}, { immediate: true })
watch([loading, loaded, saving], () => emit('ready', loaded.value && !loading.value && !saving.value), { immediate: true })
const educations = ['中专','高中','大专','本科','硕士','博士'].map(value => ({ value }))
const salaries = [1000,2000,3000,4000,5000,6000,8000,10000,15000,20000,30000].map(value => ({ value: String(value), label: `${value.toLocaleString()} 元/月` }))
const categories = ['full_time','internship'].map(value => ({ value, label: jobCategoryName(value) }))
const cities = computed(() => [...options.value.locations, ...['郑州','北京','上海','广州','深圳','杭州','武汉','成都'].filter(value => !options.value.locations.some(item => item.value === value)).map(value => ({ value }))])
watch(local, value => emit('update:state', clone(value)), { deep: true })
function fromSaved(saved: JobExpectation[]): ExpectationState {
  return { base: saved.map(item => ({ id: item.id, revision: item.revision })), items: saved.map(item => ({ id: item.id, filters: { ...emptyFilters(), ...clone(item.filters) } })), dirty: false, edited: local.value.edited || false }
}
function offer(groups: Partial<ExpectationFilters>[]) {
  if (local.value.edited) return
  for (const group of groups) {
    const parsed = clone(group)
    if (parsed.positions) parsed.positions = parsed.positions.map(value => (options.value.roles || options.value.positions).find(option => [option.value, option.label, ...(option.aliases || [])].some(name => name?.toLowerCase() === value.toLowerCase()))?.value || value)
    const known = Object.entries(parsed).filter(([, value]) => value !== undefined)
    if (known.length && !local.value.items.some(item => known.every(([key, value]) => JSON.stringify(item.filters[key as keyof ExpectationFilters]) === JSON.stringify(value)))) {
      local.value.items.push({ id: crypto.randomUUID(), filters: { ...emptyFilters(), ...parsed } }); local.value.dirty = true
    }
  }
}
function candidates() {
  const qualifications = { ...(props.parsed?.education ? { education: props.parsed.education } : {}), ...(props.parsed?.majors?.length ? { majors: props.parsed.majors } : {}) }
  return props.parsedGroups?.length ? props.parsedGroups.map(group => ({ ...qualifications, ...group })) : props.parsed ? [props.parsed] : []
}
async function load() {
  loading.value = true; loaded.value = false; error.value = ''
  try {
    const [saved, choices] = await Promise.all([api<JobExpectation[]>('/job-expectations'), api<FilterOptions>('/shared-jobs/options')])
    options.value = choices
    const initializeParsed = !props.state
    if (initializeParsed || !local.value.dirty) {
      local.value = fromSaved(saved)
      if (initializeParsed) offer(candidates())
    }
    loaded.value = true
  } catch (e) { error.value = e instanceof Error ? e.message : '期望加载失败' }
  finally { loading.value = false }
}
onMounted(load)
watch(() => props.parsedGroups, () => { if (loaded.value) offer(candidates()) }, { deep: true })
watch(() => props.active, active => {
  if (active && loaded.value && !local.value.dirty && !editing.value) void load()
})
async function begin() {
  if (!loaded.value || editing.value) return
  error.value = ''; notice.value = ''
  if (!local.value.dirty) {
    loading.value = true
    try { local.value = fromSaved(await api<JobExpectation[]>('/job-expectations')) }
    catch (e) { error.value = e instanceof Error ? e.message : '期望刷新失败'; return }
    finally { loading.value = false }
  }
  snapshot.value = clone(local.value); editing.value = true
  if (!local.value.items.length) add()
}
function add() {
  if (local.value.items.length >= 5) return
  local.value.items.push({ id: crypto.randomUUID(), filters: emptyFilters() }); changed()
}
function changed() { local.value.dirty = true; local.value.edited = true; notice.value = '' }
function cancel() {
  if (snapshot.value) local.value = clone(snapshot.value)
  editing.value = false; error.value = ''; conflict.value = false
}
async function recheck() {
  loading.value = true
  try {
    const saved = await api<JobExpectation[]>('/job-expectations')
    const original = new Set(local.value.base.map(item => item.id))
    for (const item of saved) if (!original.has(item.id) && !local.value.items.some(row => row.id === item.id)) local.value.items.push({ id: item.id, filters: clone(item.filters) })
    local.value.base = saved.map(item => ({ id: item.id, revision: item.revision })); local.value.requestId = undefined
    error.value = ''; conflict.value = false; notice.value = '已载入最新期望，请核对后保存。'
  } catch (e) { error.value = e instanceof Error ? e.message : '重新核对失败' }
  finally { loading.value = false }
}
async function save() {
  if (saving.value || loading.value) return
  if (local.value.items.length > 5) { error.value = '最多保存五组期望，请先调整，当前草稿已保留。'; return }
  if (props.deferSave) { editing.value = false; return }
  saving.value = true; error.value = ''; notice.value = ''
  const signature = JSON.stringify({ base: local.value.base, items: local.value.items })
  if (signature !== local.value.signature) { local.value.signature = signature; local.value.requestId = crypto.randomUUID() }
  try {
    const saved = await api<JobExpectation[]>('/job-expectations', json('PUT', { request_id: local.value.requestId, base: local.value.base, items: local.value.items }))
    local.value = fromSaved(saved); editing.value = false; conflict.value = false
    notice.value = '已同步到岗位推荐，各组结果将合并去重。'; emit('saved', 'all')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '同步失败，草稿已保留'
    conflict.value = error.value.includes('已更新')
  } finally { saving.value = false }
}
const roleName = (value: string) => (options.value.roles || options.value.positions).find(option => option.value === value)?.label || value
</script>

<template>
  <section class="resume-section" aria-label="期望职位" :aria-busy="loading || saving">
    <div class="section-heading"><h3>期望职位</h3><button v-if="!editing" type="button" class="link" :disabled="loading || !loaded || busy" @click="begin">编辑期望职位</button></div>
    <p class="muted">{{ deferSave ? '选填，随简历保存。' : '多组推荐结果合并去重，可单独同步或随简历保存。' }}</p>
    <p v-if="loading" role="status">正在加载期望…</p>
    <p v-if="notice" class="note" role="status">{{ notice }}</p>
    <div v-if="error" role="alert"><p class="error-text">{{ error }}</p><button v-if="!loaded" class="secondary" type="button" @click="load">重试加载</button><button v-if="conflict" class="secondary" type="button" @click="recheck">重新核对</button></div>
    <p v-if="local.dirty && !editing" class="note">有待核对的期望，可编辑核对后在页面底部统一保存。</p>
    <fieldset v-if="editing" :disabled="saving || loading || busy">
      <article v-for="(item, index) in local.items" :key="item.id" class="expectation-editor" :aria-label="`求职期望第${index + 1}组`">
        <div class="section-heading"><strong>第 {{ index + 1 }} 组期望</strong><button type="button" class="link" @click="local.items.splice(index, 1); changed()">删除此组</button></div>
        <div class="field-grid">
          <SearchMultiSelect :id="`structured-position-${item.id}`" label="期望岗位" v-model="item.filters.positions" :options="options.roles || options.positions" creatable @update:model-value="changed" />
          <SearchMultiSelect :id="`structured-city-${item.id}`" label="意向城市" v-model="item.filters.locations" :options="cities" creatable @update:model-value="changed" />
          <SearchMultiSelect :id="`structured-category-${item.id}`" label="工作性质" v-model="item.filters.categories" :options="categories" @update:model-value="changed" />
          <SearchMultiSelect :id="`structured-salary-${item.id}`" label="最低月薪" :model-value="item.filters.min_salary ? [String(item.filters.min_salary)] : []" :options="salaries" single @update:model-value="item.filters.min_salary = Number($event[0] || 0); changed()" />
        </div>
        <details><summary>补充筛选条件</summary><div class="field-grid extra-fields">
          <SearchMultiSelect :id="`structured-degree-${item.id}`" label="本人学历" :model-value="item.filters.education ? [item.filters.education] : []" :options="educations" single @update:model-value="item.filters.education = $event[0] || ''; changed()" />
          <SearchMultiSelect :id="`structured-industry-${item.id}`" label="行业类别" v-model="item.filters.industries" :options="options.industries" @update:model-value="changed" />
          <SearchMultiSelect :id="`structured-major-${item.id}`" label="需求专业" v-model="item.filters.majors" :options="options.majors" @update:model-value="changed" />
        </div></details>
      </article>
      <button type="button" class="secondary" :disabled="local.items.length >= 5" @click="add">添加一组期望</button>
      <p v-if="local.items.length >= 5" class="muted">最多保存五组期望，新增前请先删除或修改已有组。</p>
      <div class="actions"><button type="button" class="secondary" @click="cancel">取消</button><button type="button" class="primary" @click="save">{{ saving ? '正在同步…' : '完成' }}</button></div>
    </fieldset>
    <template v-else><article v-for="item in local.items" :key="item.id" class="expectation-summary"><strong>{{ item.filters.positions.map(roleName).join('、') || '岗位不限' }}</strong><p>{{ item.filters.locations.join('、') || '城市不限' }} · {{ item.filters.categories.map(jobCategoryName).join('、') || '工作性质不限' }} · {{ item.filters.min_salary ? `最低 ${item.filters.min_salary.toLocaleString()} 元/月` : '薪资不限' }}</p><small v-if="item.filters.education || item.filters.majors.length">{{ item.filters.education }} {{ item.filters.majors.join('、') }}</small></article><p v-if="!local.items.length" class="muted">尚未设置期望，推荐条件暂不限。</p></template>
  </section>
</template>

<style scoped>
.resume-section { border-top:1px solid var(--line); padding:26px 0; }.section-heading { display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:18px; }h3 { margin:0; font-size:18px; }.field-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px 28px; }.expectation-editor { padding:20px; margin:16px 0; border:1px solid var(--line); background:var(--surface); border-radius:12px; }.expectation-summary { margin:18px 0; }.expectation-summary p { margin:8px 0; }.extra-fields { margin-top:20px; }details { margin-top:20px; }fieldset { padding:0; margin:0; border:0; min-width:0; }@media(max-width:760px) { .field-grid { grid-template-columns:1fr; }.expectation-editor { padding:16px; } }
</style>
