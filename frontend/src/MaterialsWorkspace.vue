<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, json, statusName } from './api'
import StyledSelect from './StyledSelect.vue'

type OCRPage = { page: number; method: string; lines: { text: string; confidence: number }[] }
type Material = { id: string; name: string; filename: string; category: string; text: string; status: string; parse_error: string | null; revision: number; fields: { label: string; value: string; source: string }[]; extraction_pages: OCRPage[] }
const items = ref<Material[]>([])
const selected = ref<Material | null>(null)
const draft = ref({ name: '', text: '', category: 'certificate' })
const category = ref('certificate')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const categoryOptions = [{ value: 'certificate', label: '证书' }, { value: 'agreement', label: '协议' }, { value: 'other', label: '其他' }]
function select(item: Material) { selected.value = item; draft.value = { name: item.name, text: item.text, category: item.category } }
async function run(action: () => Promise<void>) {
  busy.value = true; error.value = ''; notice.value = ''
  try { await action() } catch (e) { error.value = e instanceof Error ? e.message : '处理失败，请重试' }
  finally { busy.value = false }
}
async function load() { items.value = await api<Material[]>('/materials') }
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]; input.value = ''
  if (!file) return
  await run(async () => {
    if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) throw new Error('请选择 PDF、PNG 或 JPEG 文件')
    if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('文件不能为空，且不得超过 5 MB')
    const form = new FormData(); form.append('file', file); form.append('category', category.value)
    const result = await api<Material>('/materials', { method: 'POST', body: form })
    await load(); select(result)
    notice.value = result.parse_error ? '原文件已保存，可手动补录或重试识别。' : '识别完成，请对照原文件核对后保存。'
  })
}
async function save() {
  if (!selected.value) return
  await run(async () => {
    const result = await api<Material>(`/materials/${selected.value!.id}`, json('PATCH', { ...draft.value, revision: selected.value!.revision }))
    await load(); select(result); notice.value = '材料已确认保存。'
  })
}
async function retry() {
  if (!selected.value || !window.confirm('重新识别会替换尚未保存的文本，是否继续？')) return
  await run(async () => {
    const result = await api<Material>(`/materials/${selected.value!.id}/reparse`, json('POST'))
    await load(); select(result); notice.value = '已重新识别，请核对结果。'
  })
}
async function remove() {
  if (!selected.value || !window.confirm('删除这份材料及原文件？此操作无法恢复。')) return
  await run(async () => {
    await api(`/materials/${selected.value!.id}`, json('DELETE'))
    selected.value = null; await load(); notice.value = '材料已删除。'
  })
}
onMounted(() => run(load))
</script>

<template>
  <section aria-label="就业材料">
    <div class="heading"><div><h1>就业材料</h1><p>从证书、协议和扫描件中提取文字，对照原文件核对保存。</p></div></div>
    <p class="muted">识别在本地完成。提取内容可能有误，不代表材料真实性或法律效力的判定。</p>
    <p v-if="error" role="alert" class="error-text">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="busy" role="status">正在处理，请稍候…</p>
    <div class="card material-upload">
      <label>上传材料类型<StyledSelect v-model="category" label="上传材料类型" :options="categoryOptions" :disabled="busy" /></label>
      <button class="primary" :disabled="busy" @click="fileInput?.click()">上传材料</button>
      <input ref="fileInput" class="material-file" type="file" accept=".pdf,.png,.jpg,.jpeg" aria-label="选择就业材料文件" :disabled="busy" @change="upload">
      <small>PDF、PNG、JPEG，最大 5 MB；每份最多 10 个扫描页面。</small>
    </div>
    <div class="material-layout">
      <aside class="card" aria-label="已上传材料">
        <h2>我的材料</h2><p v-if="!items.length">上传一份证书或协议，开始识别与核对。</p>
        <button v-for="item in items" :key="item.id" class="material-item secondary" :aria-pressed="selected?.id === item.id" :disabled="busy" @click="select(item)"><strong>{{ item.name }}</strong><small>{{ statusName(item.status) }}</small></button>
      </aside>
      <section v-if="selected" class="card" aria-label="核对就业材料">
        <h2>核对与保存</h2>
        <p v-if="selected.parse_error" class="error-text">{{ selected.parse_error }}</p>
        <form @submit.prevent="save">
          <label>材料名称<input v-model="draft.name" required maxlength="120" :disabled="busy"></label>
          <label>材料类型<StyledSelect v-model="draft.category" label="材料类型" :options="categoryOptions" :disabled="busy" /></label>
          <label>材料文字<textarea v-model="draft.text" required maxlength="40000" rows="14" :disabled="busy" placeholder="请核对识别结果；未识别的内容可手动补充。" /></label>
          <div class="actions"><button class="primary" :disabled="busy || !draft.text.trim() || !draft.name.trim()">确认并保存材料</button><a class="secondary" :href="`/api/v1/materials/${selected.id}/file`" target="_blank" rel="noopener">查看原文件</a><button v-if="selected.status !== 'confirmed'" type="button" class="secondary" :disabled="busy" @click="retry">重新识别</button><button type="button" class="danger" :disabled="busy" @click="remove">删除材料</button></div>
        </form>
        <h3>已保存文字中的关键信息</h3>
        <p class="muted">仅提取有明确标签的内容。可在上方修改文字后保存；多个候选保留供人工核对。</p>
        <p v-if="!selected.fields.length">尚无明确标签字段，请查看完整文字。</p>
        <dl v-for="(field, index) in selected.fields" :key="index"><dt>{{ field.label }}：{{ field.value }}</dt><dd>原文：{{ field.source }}</dd></dl>
        <details v-if="selected.extraction_pages.length"><summary>查看逐页识别记录</summary><div v-for="page in selected.extraction_pages" :key="page.page"><h3>第 {{ page.page }} 页 · {{ page.method === 'ocr' ? '图像识别' : '文字提取' }}</h3><p v-for="(line, index) in page.lines" :key="index">{{ line.text }} <small>识别置信度 {{ Math.round(line.confidence * 100) }}%</small></p></div><small>置信度仅表示模型对识别文字的判断，不表示材料真实程度；记录保留最初识别结果。</small></details>
      </section>
    </div>
  </section>
</template>

<style scoped>
.material-upload { display: flex; align-items: end; gap: 16px; flex-wrap: wrap; margin: 24px 0; }
.material-upload label { margin: 0; min-width: 160px; }
.material-file { display: none; }
.material-layout { display: grid; grid-template-columns: minmax(180px, 260px) minmax(0, 1fr); gap: 24px; align-items: start; }
.material-item { display: grid; width: 100%; text-align: left; justify-content: start; margin-top: 10px; overflow-wrap: anywhere; }
.material-item[aria-pressed=true] { border-color: var(--action); background: var(--mint-wash); }
dd { margin-left: 0; color: var(--muted); overflow-wrap: anywhere; }
details { margin-top: 24px; } summary { cursor: pointer; }
@media (max-width: 760px) { .material-layout { grid-template-columns: 1fr; } }
</style>
