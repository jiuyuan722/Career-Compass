<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, useId, watch } from 'vue'
import { api, json, statusName, type Resume } from './api'
import MaterialResumeComparison from './MaterialResumeComparison.vue'
import StyledSelect from './StyledSelect.vue'
type Material = { id: string; name: string; filename: string; category: string; text: string; status: string; parse_error: string | null; revision: number; resume_version_id?: string; ai_status?: { status: string; message: string } | null; fields: { label: string; value: string; source: string; method?: 'ai' }[]; checks: { label: string; status: string; message: string }[] }
const props = defineProps<{ resumes: Resume[] }>()
const items = ref<Material[]>([]), selected = ref<Material | null>(null)
const draft = ref({ name: '', text: '', category: 'certificate' })
const processingText = ref('')
const editFormId = useId()
const resumeVersionId = ref('')
const resumeOptions = computed(() => props.resumes.flatMap(resume => resume.versions
  .filter(version => version.status === 'confirmed' && version.text.trim())
  .map(version => ({ value: version.id, label: `${version.name} · v${version.number}` }))))
const category = ref('certificate'), busy = ref(false), error = ref(''), notice = ref(''), tab = ref('fields'), editing = ref(false), uploadOpen = ref(false), zoom = ref(100), previewUrl = ref(''), previewError = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const categoryOptions = [{value:'education',label:'学历'},{value:'certificate',label:'证书'},{value:'internship',label:'实习证明'},{value:'agreement',label:'协议（已有材料）'},{value:'other',label:'其他'}]
const uploadOptions = categoryOptions.filter(x => ['education','certificate','internship'].includes(x.value))
const categoryName = (key: string) => categoryOptions.find(x=>x.value===key)?.label || '其他'
const pending = computed(()=>selected.value?.checks?.filter(x=>x.status==='needs_confirmation') || [])
const imagePreview = computed(()=>/\.(png|jpe?g)$/i.test(selected.value?.filename || ''))
let previewSequence = 0
watch(()=>selected.value?.id, async id=>{
  const sequence=++previewSequence
  if(previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value='';previewError.value=''
  if(!id)return
  try { const response=await fetch(`/api/v1/materials/${id}/file`,{credentials:'same-origin'});if(!response.ok)throw new Error('原文件暂时无法预览，请重试');const blob=await response.blob();if(sequence!==previewSequence)return;previewUrl.value=URL.createObjectURL(new Blob([blob],{type:imagePreview.value?(selected.value?.filename.toLowerCase().endsWith('.png')?'image/png':'image/jpeg'):'application/pdf'})) }
  catch(e){if(sequence===previewSequence)previewError.value=e instanceof Error?e.message:'原件加载失败'}
})
onBeforeUnmount(()=>{previewSequence++;if(previewUrl.value)URL.revokeObjectURL(previewUrl.value)})
function select(item: Material, versionId = item.resume_version_id || '') {
  selected.value = item
  draft.value = { name: item.name, text: item.text, category: item.category }
  resumeVersionId.value = versionId
  editing.value = false
  tab.value = 'fields'
  zoom.value = 100
}
async function run(action: () => Promise<void>, message = '正在处理，请稍候…') {
  busy.value = true
  processingText.value = message
  error.value = ''
  notice.value = ''
  try { await action() }
  catch (e) { error.value = e instanceof Error ? e.message : '处理失败，请重试' }
  finally { busy.value = false }
}
async function load(){items.value=await api<Material[]>('/materials')}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  await run(async () => {
    if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) throw new Error('请选择 PDF、PNG 或 JPEG 文件')
    if (!file.size || file.size > 5 * 1024 * 1024) throw new Error('文件不能为空，且不得超过 5 MB')
    const form = new FormData()
    form.append('file', file)
    form.append('category', category.value)
    const result = await api<Material>('/materials', { method: 'POST', body: form })
    items.value = [result, ...items.value]
    select(result)
    uploadOpen.value = false
    notice.value = result.parse_error ? '识别未完成，请查看原因并重试。' : '识别完成，请对照原件核对。'
  }, '正在识别并填充材料…')
}
function updateItem(item: Material) {
  items.value = items.value.map(current => current.id === item.id ? item : current)
}
async function save() {
  const item = selected.value
  if (!item) return
  await run(async () => {
    const result = await api<Material>(`/materials/${item.id}`, json('PATCH', {
      ...draft.value, revision: item.revision, resume_version_id: resumeVersionId.value || null,
    }))
    updateItem(result)
    select(result)
    notice.value = '材料已确认保存。'
  })
}
async function autofill() {
  const item = selected.value
  if (!item) return
  await run(async () => {
    const result = await api<Material>(`/materials/${item.id}/autofill`, json('POST', { revision: item.revision }))
    updateItem(result)
    select(result, resumeVersionId.value)
    if (result.ai_status?.status !== 'fallback') {
      tab.value = 'fields'
      notice.value = result.ai_status?.message || ''
    }
  }, '正在用 AI 填充缺失字段…')
}
async function retry() {
  const item = selected.value
  if (!item || !window.confirm('重新识别会替换当前识别文字，是否继续？')) return
  await run(async () => {
    const result = await api<Material>(`/materials/${item.id}/reparse`, json('POST'))
    updateItem(result)
    select(result, resumeVersionId.value)
    notice.value = result.parse_error ? '识别未完成，请查看原因并重试。' : '已重新识别，请核对结果。'
  }, '正在重新识别并填充材料…')
}
async function remove(){if(!selected.value||!window.confirm('删除这份材料及原文件？此操作无法恢复。'))return;await run(async()=>{await api(`/materials/${selected.value!.id}`,json('DELETE'));selected.value=null;await load();notice.value='材料已删除。'})}
function edit(){editing.value=true;draft.value={name:selected.value!.name,text:selected.value!.text,category:selected.value!.category}}
function cancelEdit() {
  if (!selected.value) return
  const { name, text, category } = selected.value
  draft.value = { name, text, category }
  editing.value = false
}
onMounted(()=>run(async()=>{await load();if(items.value[0])select(items.value[0])}))
</script>
<template>
<section class="materials-workspace" aria-label="就业材料">
  <div class="heading"><div><h1>就业材料</h1><p>审核学历、证书与实习证明，逐项核对材料信息。</p></div><button class="primary" :disabled="busy" @click="uploadOpen=true">＋ 上传材料</button></div>
  <p v-if="error" role="alert" class="error-text">{{error}}</p><p v-if="notice" role="status">{{notice}}</p><p v-if="busy" role="status">{{processingText}}</p>
  <input ref="fileInput" class="material-file" type="file" accept=".pdf,.png,.jpg,.jpeg" aria-label="选择就业材料文件" :disabled="busy" @change="upload">
  <section v-if="uploadOpen" class="upload-panel card" aria-label="上传材料">
    <div class="upload-intro"><h2>上传材料</h2><p>识别后的文字会发送至已配置的模型，用于填充缺失字段。</p></div>
    <div class="upload-controls"><label>上传材料类型<StyledSelect v-model="category" label="上传材料类型" :options="uploadOptions" :disabled="busy" /></label><div class="upload-actions"><button class="primary" :disabled="busy" @click="fileInput?.click()">选择文件</button><button class="secondary" :disabled="busy" @click="uploadOpen=false">取消</button></div></div>
    <small class="upload-formats">支持 PDF、PNG、JPEG。每份最大 5 MB，最多 10 个扫描页面。</small>
  </section>
  <div v-if="items.length" class="material-list" aria-label="我的材料"><button v-for="item in items" :key="item.id" class="material-item" :class="{selected:selected?.id===item.id}" :aria-pressed="selected?.id===item.id" :disabled="busy" @click="select(item)"><span class="file-icon">{{/\.pdf$/i.test(item.filename)?'PDF':'IMG'}}</span><span class="material-title"><strong>{{item.name}}</strong><small>{{categoryName(item.category)}} · {{statusName(item.status)}}</small></span><span class="material-state">{{item.parse_error?'识别失败':item.checks?.some(x=>x.status==='needs_confirmation')?'待核对':'内容已识别'}}</span></button></div>
  <div v-else-if="!busy" class="empty card"><h2>准备好你的第一份就业材料</h2><p>学历、各类证书、实习证明，集中上传与核对。</p><button class="primary" @click="uploadOpen=true">上传材料</button></div>
  <div v-if="selected" class="material-layout">
    <section class="original-panel" aria-label="材料原件"><div class="panel-head"><h2>{{selected.filename}}</h2><div class="zoom"><button aria-label="缩小原件" @click="zoom=Math.max(70,zoom-10)">−</button><span>{{zoom}}%</span><button aria-label="放大原件" @click="zoom=Math.min(150,zoom+10)">＋</button></div></div><div class="preview"><p v-if="previewError" role="alert">{{previewError}}</p><p v-else-if="!previewUrl">正在加载原件…</p><img v-else-if="imagePreview" :src="previewUrl" alt="材料原件" :style="{width:`${zoom}%`}"><iframe v-else :key="zoom" :src="`${previewUrl}#zoom=${zoom}&toolbar=0`" title="材料 PDF 原件" /></div><div class="original-footer"><span>原文件预览</span><a :href="`/api/v1/materials/${selected.id}/file`" target="_blank" rel="noopener">下载原文件 ↗</a></div></section>
    <section class="review-panel" aria-label="核对就业材料"><div class="review-heading"><div><span class="eyebrow">材料检查</span><h2>{{selected.parse_error?'材料识别未完成':pending.length?`有 ${pending.length} 项内容需要核对`:'请对照原件确认信息'}}</h2></div><span class="review-symbol">{{pending.length||selected.parse_error?'!':'≡'}}</span></div><p class="review-intro">{{categoryName(selected.category)}} · {{statusName(selected.status)}}</p><p v-if="selected.parse_error" class="error-text">{{selected.parse_error}}</p>
      <p v-if="selected.ai_status?.status === 'fallback'" class="ai-feedback">AI 填充未完成。{{selected.ai_status.message}}</p>
      <div class="metrics"><div><strong>{{selected.fields.length}}</strong><span>已识别字段</span></div><div><strong>{{pending.length}}</strong><span>待核对</span></div><div><strong>{{selected.status==='confirmed'?'已保存':'待确认'}}</strong><span>材料状态</span></div></div>
      <div class="review-tabs" role="tablist" aria-label="材料检查分类"><button v-for="t in [{key:'fields',label:'识别字段'},{key:'authenticity',label:'真伪核验'},{key:'comparison',label:'简历匹配'}]" :key="t.key" role="tab" :aria-selected="tab===t.key" :class="{active:tab===t.key}" @click="tab=t.key">{{t.label}}</button></div>
      <template v-if="!editing">
        <div v-if="tab==='fields' && pending.length" class="checks"><article v-for="(check,index) in pending" :key="check.label" class="check-item"><div><span class="check-number">{{String(index+1).padStart(2,'0')}}</span><h3>{{check.label}}</h3><span class="check-status" :class="{recognized:check.status==='recognized'}">{{check.status==='recognized'?'已识别':'待核对'}}</span></div><p>{{check.message}}</p><blockquote v-for="(field,i) in selected.fields.filter(x=>x.label===check.label || (check.label==='实习时间' && x.label==='开始日期'))" :key="i">{{field.source}}</blockquote></article><p v-if="!selected.checks?.length">请在识别信息中核对材料内容。</p></div>
        <div v-if="tab==='fields'" class="fields"><dl v-for="(field,index) in selected.fields" :key="index"><dt>{{field.label}}<span v-if="field.method === 'ai'" class="field-method">AI 补充</span></dt><dd>{{field.value}}<small>{{field.source}}</small></dd></dl><p v-if="!selected.fields.length">未提取到字段，可修改识别文字补充。</p><details><summary>查看完整识别文字</summary><pre>{{selected.text}}</pre></details></div>
        <div v-if="tab==='authenticity'" class="authenticity-panel"><div class="verification-summary"><span class="verification-badge">待核验</span><h3>尚未取得真实性核验结果</h3><p>字段完整性与简历一致性分别在其他两个部分查看。</p></div><div class="verification-evidence"><div><span>AI 异常检查</span><strong>未执行</strong></div><div><span>官方或出具单位反馈</span><strong>未取得</strong></div><div><span>核验依据</span><strong>暂无</strong></div></div><div class="channel"><template v-if="selected.category==='education'"><h3>学信网 · 学历查询与验证</h3><p>核对姓名、毕业院校、学历层次、专业及毕业时间。</p><a href="https://www.chsi.com.cn/" target="_blank" rel="noopener noreferrer">前往学信网 ↗</a></template><template v-else-if="selected.category==='certificate'"><h3>按证书类型选择核验渠道</h3><p>职业资格、技能等级：对应主管部门的查询平台。</p><p>语言与考试：考试主办机构的成绩或证书查询服务。</p><p>竞赛获奖：赛事官网、获奖公示或主办方。</p><p>培训及其他证书：证书所列颁发机构。</p></template><template v-else><h3>向出具单位核实</h3><p>通过单位官网公布的联系方式，核对材料的出具情况及人员、岗位、日期。</p></template></div></div>
      </template>
      <form v-else :id="editFormId" @submit.prevent="save"><label>材料名称<input v-model="draft.name" required maxlength="120" :disabled="busy"></label><label>材料类型<StyledSelect v-model="draft.category" label="材料类型" :options="categoryOptions" :disabled="busy" /></label><label>材料文字<textarea v-model="draft.text" rows="12" required maxlength="40000" :disabled="busy" /></label></form>
      <MaterialResumeComparison
        v-show="tab === 'comparison' || editing"
        v-model="resumeVersionId"
        :material-id="selected.id"
        :revision="selected.revision"
        :category="draft.category"
        :text="draft.text"
        :options="resumeOptions"
        :disabled="busy"
      />
      <div class="review-actions" v-if="editing">
        <button type="button" class="secondary" :disabled="busy" @click="cancelEdit">取消</button>
        <button type="submit" :form="editFormId" class="primary" :disabled="busy || !draft.text.trim() || !draft.name.trim()">确认并保存材料</button>
      </div>
      <div class="review-actions" v-else>
        <button :disabled="busy" @click="edit">修改识别信息</button>
        <button class="primary" :disabled="busy || !draft.text.trim()" @click="save">确认并保存材料</button>
      </div>
      <div class="bottom-actions"><button v-if="selected.status!=='confirmed'" :disabled="busy" @click="retry">重新识别</button><button v-if="!editing && selected.text.trim() && selected.ai_status?.status !== 'completed'" :disabled="busy" @click="autofill">{{selected.ai_status?.status === 'fallback' ? '重试 AI 填充' : 'AI 填充'}}</button><button class="delete" :disabled="busy" @click="remove">删除材料</button></div>
    </section>
  </div>
</section>
</template>
<style scoped>
.ai-feedback { color: var(--muted); font-size: 15px; }
.field-method { display: block; width: fit-content; margin-top: 4px; color: #526746; font-size: 13px; }
.materials-workspace{max-width:1440px;margin:auto}.heading{display:flex;align-items:center;justify-content:space-between;gap:20px}.heading p{color:#788473}.material-file{display:none}.upload-panel{display:flex;gap:14px;align-items:end;flex-wrap:wrap;margin:20px 0}.upload-panel h2{font-size:18px;margin:0}.upload-panel p{font-size:13px;color:#74806c;margin:6px 0}.upload-panel label{min-width:190px;margin:0}.upload-panel small{flex-basis:100%;color:#85917b}.material-list{display:flex;gap:12px;overflow-x:auto;padding:3px 2px 15px;margin:18px 0}.material-item{display:flex;align-items:center;text-align:left;gap:13px;min-width:270px;flex:1;padding:17px 18px;border:1px solid #e0e6da;border-radius:16px;background:white;color:inherit}.material-item.selected{background:#f0f6e9;border-color:#749569;box-shadow:0 0 0 1px #749569}.file-icon{display:grid;place-items:center;border:1px solid #dce5d5;border-radius:7px;background:white;min-width:36px;height:43px;font-size:13px;color:#577349}.material-title{min-width:0;flex:1}.material-title strong{font-size:15px;display:block;overflow-wrap:anywhere}.material-title small{display:block;color:#7c8972;font-size:13px;margin-top:3px}.material-state{font-size:13px;color:#657b52;white-space:nowrap}.material-layout{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr);gap:23px;align-items:start}.original-panel,.review-panel{background:white;border:1px solid #e0e6da;border-radius:20px;overflow:hidden}.panel-head{padding:16px 20px;border-bottom:1px solid #edf0e8;display:flex;justify-content:space-between;align-items:center;gap:10px}.panel-head h2{font-size:15px;margin:0;overflow-wrap:anywhere;min-width:0}.zoom{display:flex;gap:7px;align-items:center;font-size:13px;color:#7e8974;white-space:nowrap}.zoom button{padding:3px 9px}.preview{height:620px;background:#eceee8;overflow:auto;padding:22px;display:flex;align-items:flex-start;justify-content:flex-start}.preview img{height:auto;max-width:none;flex-shrink:0;box-shadow:0 4px 15px #0001}.preview iframe{border:0;width:100%;height:100%;background:#fff}.original-footer{display:flex;justify-content:space-between;gap:10px;padding:12px 20px;font-size:13px;color:#85917a}.original-footer a{color:#486d3e}.review-panel{padding:25px}.review-heading{display:flex;justify-content:space-between;align-items:center;gap:10px}.eyebrow{font-size:13px;letter-spacing:2px;color:#7b8b6e}.review-heading h2{font-size:23px;margin:6px 0;line-height:1.4}.review-symbol{background:#f4f0dc;color:#9c7e2e;width:40px;height:40px;border-radius:50%;display:grid;place-items:center;font-size:22px;flex-shrink:0}.review-intro{font-size:13px;color:#85917a;margin:4px 0 20px}.metrics{display:grid;grid-template-columns:repeat(3,1fr);padding:18px 0;border-block:1px solid #ecf0e6;margin-bottom:21px}.metrics>div{border-right:1px solid #e8eddf;padding-left:15px}.metrics>div:first-child{padding-left:0}.metrics>div:last-child{border:0}.metrics strong{font-size:21px;display:block}.metrics span{font-size:13px;color:#8b967f}.review-tabs{display:flex;gap:24px;border-bottom:1px solid #e7ecdf;margin-bottom:18px}.review-tabs button{background:none;border:0;border-bottom:2px solid transparent;border-radius:0;padding:0 0 12px;font-size:15px;color:#85917b}.review-tabs button.active{border-bottom-color:#557b49;color:#315430}.check-item{border:1px solid #e5eadf;border-radius:12px;padding:14px;margin-bottom:11px}.check-item>div{display:flex;align-items:center;gap:9px}.check-item h3{font-size:15px;margin:0}.check-number{background:#f1f3e9;color:#7c8b65;font-size:13px;border-radius:50%;width:23px;height:23px;display:grid;place-items:center}.check-status{margin-left:auto;background:#fff3dc;color:#96763d;padding:2px 7px;border-radius:5px;font-size:13px}.check-status.recognized{color:#607e49;background:#edf5e8}.check-item p{color:#89927f;font-size:13px;margin:8px 0 0}.check-item blockquote{margin:10px 0 0;padding:8px 11px;background:#f6f8f2;border-radius:7px;font-size:13px;overflow-wrap:anywhere}.review-actions{display:flex;justify-content:flex-end;gap:10px;margin-top:22px;flex-wrap:wrap}.bottom-actions{display:flex;gap:15px;margin-top:20px;border-top:1px solid #edf0e6;padding-top:14px}.bottom-actions button{padding:0;background:none;border:0;font-size:13px;color:#78886a}.bottom-actions .delete{color:#a66359}.fields dl{display:grid;grid-template-columns:95px 1fr;gap:10px;border-bottom:1px solid #edf0e8;padding:12px 0;margin:0;font-size:15px}.fields dt{color:#849078}.fields dd{margin:0;overflow-wrap:anywhere}.fields small{display:block;font-size:13px;color:#97a08c;margin-top:5px}.fields pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;font-size:13px}.fields details{margin-top:18px}.channel{padding:18px;background:#f2f7ed;border-radius:12px}.channel h3{margin:0 0 12px;font-size:15px}.channel p{font-size:15px;color:#748369}.channel a{color:#446b3a}.verification-state{border-top:1px solid #dce7d3;padding-top:12px}.empty{text-align:center;padding:65px 20px}button:focus-visible{outline:3px solid #00c887;outline-offset:3px}@media(max-width:900px){.material-layout{grid-template-columns:1fr 1fr;gap:15px}.review-panel{padding:18px}.review-heading h2{font-size:20px}.review-tabs{gap:16px}.preview{padding:12px;height:580px}}@media(max-width:700px){.material-layout{grid-template-columns:1fr}.heading{gap:12px}.heading h1{font-size:25px}.heading p{font-size:13px}.preview{height:430px}.review-panel{padding:20px}.material-item{min-width:245px}.upload-panel>div{width:100%}.review-actions button{flex:1}.panel-head{padding:14px}.metrics strong{font-size:19px}}
</style>

<style scoped>
.upload-panel{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px 32px;align-items:start;padding:24px}.upload-intro h2{margin:0 0 8px}.upload-intro p{margin:0;max-width:470px;line-height:1.85}.upload-controls{display:flex;align-items:flex-end;gap:14px}.upload-controls label{display:grid;gap:8px;min-width:190px}.upload-actions{display:flex;align-items:center;gap:10px}.upload-actions button{height:50px;min-width:88px;margin:0}.upload-controls :deep(.styled-select>button){height:50px}.upload-formats{grid-column:1/-1;line-height:1.7}
@media(max-width:1000px){.upload-panel{grid-template-columns:1fr}.upload-controls{justify-content:flex-start}.upload-controls label{flex:1;max-width:320px}}
@media(max-width:550px){.upload-panel{padding:20px;gap:18px}.upload-controls{display:grid;gap:16px}.upload-controls label{max-width:none;min-width:0}.upload-actions button{flex:1}.upload-formats{font-size:13px}}
</style>

<style scoped>
.verification-summary{padding:20px;background:#f6f7f2;border:1px solid #e5e9dd;border-radius:14px}.verification-badge{display:inline-block;padding:3px 10px;background:#fff0cf;color:#826326;border-radius:7px;font-size:13px}.verification-summary h3{font-size:18px;margin:13px 0 8px}.verification-summary p{font-size:13px;color:var(--muted);margin:0}.verification-evidence{margin:18px 0}.verification-evidence>div{display:flex;justify-content:space-between;gap:16px;padding:12px 0;border-bottom:1px solid var(--line);font-size:13px}.verification-evidence span{color:var(--muted)}.verification-evidence strong{font-weight:500}.review-tabs button{white-space:nowrap}.checks{margin-bottom:20px}
</style>
