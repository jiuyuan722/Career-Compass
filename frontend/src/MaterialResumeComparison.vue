<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, useId, watch } from 'vue'
import { api, json } from './api'
import StyledSelect from './StyledSelect.vue'

type ComparisonRow = {
  label: string
  status: 'matches' | 'differs' | 'needs_review'
  material_values: string[]
  resume_value: string
  sources: string[]
  message: string
}
type Comparison = { rows: ComparisonRow[]; message: string }

const props = defineProps<{
  materialId: string
  revision: number
  text: string
  category: string
  options: { value: string; label: string }[]
  disabled: boolean
}>()
const versionId = defineModel<string>({ required: true })
const headingId = useId()
const selectId = useId()
const statuses = { matches: '一致', differs: '有差异', needs_review: '待核对' }
const options = computed(() => [{ value: '', label: '不对照简历' }, ...props.options])
const hasVersion = computed(() => props.options.some(option => option.value === versionId.value))
const input = computed(() => ({
  materialId: props.materialId,
  payload: { resume_version_id: versionId.value, text: props.text, category: props.category },
}))
type ComparisonInput = typeof input.value
const request = shallowRef<{ input: ComparisonInput; result?: Comparison; error?: string }>()
const current = computed(() => request.value?.input === input.value ? request.value : undefined)
const result = computed(() => current.value?.result)
let controller: AbortController | null = null

async function compare() {
  controller?.abort()
  request.value = undefined
  if (!hasVersion.value) return

  const comparisonInput = input.value
  const abort = new AbortController()
  controller = abort
  request.value = { input: comparisonInput }
  try {
    const comparison = await api<Comparison>(`/materials/${comparisonInput.materialId}/resume-comparison`, {
      ...json('POST', comparisonInput.payload), signal: abort.signal,
    })
    if (!abort.signal.aborted) request.value = { input: comparisonInput, result: comparison }
  } catch {
    if (!abort.signal.aborted) request.value = { input: comparisonInput, error: '暂时无法对照，请重试或重新选择简历版本。' }
  }
}

watch([() => props.materialId, () => props.revision, versionId, hasVersion], compare, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="resume-comparison" :aria-labelledby="headingId">
    <h3 :id="headingId"><label :for="selectId">对照简历</label></h3>
    <StyledSelect
      v-if="props.options.length || versionId"
      :id="selectId"
      v-model="versionId"
      :options="options"
      label="对照简历"
      placeholder="所选简历版本已不可用"
      :disabled="disabled"
    />
    <p v-else class="comparison-note">保存一份简历后可与材料对照。</p>
    <p v-if="versionId && !hasVersion" class="comparison-note">请重新选择简历版本或取消对照。</p>
    <div v-else-if="hasVersion" aria-live="polite">
      <template v-if="result">
        <p v-if="result.message" class="comparison-note">{{ result.message }}</p>
        <ul class="comparison-list">
          <li v-for="row in result.rows" :key="row.label" :class="row.status">
            <div class="comparison-heading">
              <strong>{{ row.label }}</strong>
              <span>{{ statuses[row.status] }}</span>
            </div>
            <dl class="comparison-values">
              <div><dt>材料</dt><dd>{{ row.material_values.join('、') || '未识别' }}</dd></div>
              <div><dt>简历</dt><dd>{{ row.resume_value || '未填写' }}</dd></div>
            </dl>
            <p v-if="row.message" class="comparison-note">{{ row.message }}</p>
            <blockquote v-for="source in row.sources" :key="source">{{ source }}</blockquote>
          </li>
        </ul>
      </template>
      <div v-else-if="!current || current.error" class="comparison-action">
        <p v-if="current?.error" class="error-text">{{ current.error }}</p>
        <button type="button" :disabled="disabled" @click="compare">
          {{ current?.error ? '重试对照' : '对照当前文字' }}
        </button>
      </div>
      <p v-else class="comparison-note">正在对照简历…</p>
    </div>
  </section>
</template>

<style scoped>
.resume-comparison { margin: 18px 0; padding: 16px; border: 1px solid var(--line); border-radius: 12px; }
.resume-comparison h3 { margin: 0 0 8px; font-size: 15px; }
.resume-comparison label { margin: 0; color: inherit; font: inherit; }
.comparison-note { margin: 8px 0 0; color: var(--muted); font-size: 13px; }
.comparison-list { list-style: none; margin: 12px 0 0; padding: 0; }
.comparison-list li + li { border-top: 1px solid var(--line); margin-top: 10px; padding-top: 10px; }
.comparison-heading { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 15px; }
.comparison-heading span { color: #526746; font-size: 13px; flex-shrink: 0; }
.differs .comparison-heading span { color: #98531c; font-weight: 650; }
.needs_review .comparison-heading span { color: #705c36; }
.comparison-values { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 6px 0 0; font-size: 15px; }
.comparison-values dt { color: var(--muted); font-size: 13px; }
.comparison-values dd { margin: 2px 0 0; overflow-wrap: anywhere; }
.comparison-list blockquote { margin: 6px 0 0; padding: 6px 8px; background: #f6f8f2; border-radius: 6px; font-size: 13px; overflow-wrap: anywhere; }
.comparison-action { margin-top: 10px; }
</style>
