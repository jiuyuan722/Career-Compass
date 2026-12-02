<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { api, json } from './api'
import type { Version } from './api'
import { clone, sectionNames } from './resumeContent'
const props = defineProps<{ version: Version }>()
const emit = defineEmits<{ cancel: []; saved: [version: Version] }>()
const draft = ref(clone(props.version))
const busy = ref(false)
const error = ref('')
const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(props.version))
const leaveDialog = ref<HTMLDialogElement | null>(null)
let pendingAction: HTMLElement | null = null
let leaving = false
const editingUrl = location.href
let pendingUrl = ''
function guardHistory(event: PopStateEvent) {
  if (!dirty.value && !busy.value) return
  pendingUrl = location.href
  event.stopImmediatePropagation()
  history.pushState(null, '', editingUrl)
  if (!busy.value) { pendingAction = null; leaveDialog.value?.showModal() }
}
function guardClick(event: MouseEvent) {
  const target = (event.target as HTMLElement).closest<HTMLElement>('button,a')
  if (leaving || !target || target.closest('#inline-resume-form,#inline-edit-actions,.inline-leave-dialog')) return
  if (busy.value || dirty.value) {
    event.preventDefault(); event.stopImmediatePropagation()
    if (!busy.value) { pendingUrl = ''; pendingAction = target; leaveDialog.value?.showModal() }
  }
}
function beforeUnload(event: BeforeUnloadEvent) { if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = '' } }
async function leave(saveFirst: boolean) {
  if (saveFirst && !await save()) return
  const action = pendingAction
  leaving = true
  leaveDialog.value?.close()
  if (!saveFirst) emit('cancel')
  setTimeout(() => { if (pendingUrl) location.assign(pendingUrl); else action?.click() }, 0)
}
onMounted(() => { document.addEventListener('click', guardClick, true); window.addEventListener('beforeunload', beforeUnload); window.addEventListener('popstate', guardHistory, true) })
onBeforeUnmount(() => { document.removeEventListener('click', guardClick, true); window.removeEventListener('beforeunload', beforeUnload); window.removeEventListener('popstate', guardHistory, true) })
function plainPaste(event: ClipboardEvent) {
  event.preventDefault()
  const field = event.target as HTMLElement
  let value = event.clipboardData?.getData('text/plain') || ''
  if (field.getAttribute('aria-multiline') !== 'true') value = value.replace(/[\r\n]+/g, ' ')
  document.execCommand('insertText', false, value)
}
function preventLineBreak(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.isComposing && (event.target as HTMLElement).getAttribute('aria-multiline') !== 'true') event.preventDefault()
}
function preventParagraph(event: InputEvent) {
  if (['insertParagraph','insertLineBreak'].includes(event.inputType) && (event.target as HTMLElement).getAttribute('aria-multiline') !== 'true') event.preventDefault()
}

const sections = ['education', 'projects', 'work', 'skills', 'certificates', 'organizations', 'volunteering'] as const
function text(event: Event) { return (event.target as HTMLElement).innerText }
async function save() {
  if (busy.value) return false
  busy.value = true; error.value = ''
  try {
    const saved = await api<Version>(`/resume-versions/${props.version.id}`, json('PATCH', {
      name: draft.value.name, text: draft.value.text, content: draft.value.content,
      protected_paths: draft.value.protected_paths || [],
      source_spans: draft.value.source_spans, content_evidence: draft.value.content_evidence,
    }))
    emit('saved', saved)
    return true
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '保存失败'; return false }
  finally { busy.value = false }
}
</script>
<template>
  <form id="inline-resume-form" class="inline-resume-editor" aria-label="编辑简历正文" @submit.prevent="save" @paste="plainPaste" @keydown="preventLineBreak" @beforeinput="preventParagraph">
    <Teleport to="#inline-edit-actions"><div class="edit-actions"><button type="button" class="secondary" :disabled="busy" @click="emit('cancel')">取消</button><button type="submit" form="inline-resume-form" class="primary" :disabled="busy">{{ busy ? '保存中…' : '保存修改' }}</button></div></Teleport>
    <dialog ref="leaveDialog" class="inline-leave-dialog"><h3>有未保存的修改</h3><p>是否保存后离开？</p><div class="leave-actions"><button type="button" :disabled="busy" @click="leaveDialog?.close()">继续编辑</button><button type="button" :disabled="busy" @click="leave(false)">放弃修改</button><button type="button" class="primary" :disabled="busy" @click="leave(true)">保存并离开</button></div><p v-if="error" role="alert">{{ error }}</p></dialog>
    <p v-if="error" role="alert">{{ error }}</p>
    <header class="person">
      <div role="textbox" aria-label="简历名称" :contenteditable="!busy" class="resume-name" @input="draft.name = text($event)">{{ version.name }}</div>
      <template v-if="draft.content">
        <h2 role="textbox" aria-label="姓名" :contenteditable="!busy" @input="draft.content.personal.name = text($event)">{{ version.content?.personal.name }}</h2>
        <div class="contacts"><span v-for="(label, key) in {phone:'电话',email:'邮箱',wechat:'微信',gender:'性别',birth_date:'出生年月',identity:'当前身份',birthplace:'出生地'}" :key="key" role="textbox" :aria-label="label" :data-placeholder="label" :contenteditable="!busy" @input="draft.content.personal[key] = text($event)">{{ version.content?.personal[key] }}</span></div>
      </template>
    </header>
    <template v-if="draft.content">
      <section v-if="version.content?.advantages"><h3>个人优势</h3><p role="textbox" aria-label="个人优势" aria-multiline="true" :contenteditable="!busy" @input="draft.content.advantages = text($event)">{{ version.content?.advantages }}</p></section>
      <section v-for="key in sections.filter(k => draft.content![k].length)" :key="key"><h3>{{ sectionNames[key] }}</h3>
        <div v-for="(entry, index) in draft.content[key]" :key="entry.id" class="entry">
          <div class="entry-heading"><span v-for="(label, field) in {title:'名称',organization:'学校 / 单位',role:'角色',major:'专业',degree:'学历'}" :key="field" role="textbox" :aria-label="label" :data-placeholder="label" :contenteditable="!busy" @input="entry[field] = text($event)">{{ version.content?.[key][index]?.[field] }}</span></div>
          <div class="dates"><span v-for="(label, field) in {start:'开始时间',end:'结束时间'}" :key="field" role="textbox" :aria-label="label" :data-placeholder="label" :contenteditable="!busy" @input="entry[field] = text($event)">{{ version.content?.[key][index]?.[field] }}</span></div>
          <p role="textbox" aria-label="经历描述" aria-multiline="true" :contenteditable="!busy" @input="entry.description = text($event)">{{ version.content?.[key][index]?.description }}</p>
        </div>
      </section>
      <section v-if="version.content?.other"><h3>其他信息</h3><p role="textbox" aria-label="其他信息" aria-multiline="true" :contenteditable="!busy" @input="draft.content.other = text($event)">{{ version.content?.other }}</p></section>
    </template>
    <section v-else><h3>简历正文</h3><p class="legacy-text" role="textbox" aria-label="简历正文" aria-multiline="true" :contenteditable="!busy" @input="draft.text = text($event)">{{ version.text }}</p></section>
  </form>
</template>
<style scoped>
.inline-resume-editor{position:relative;background:white;border:1px solid var(--line);border-radius:0 0 24px 24px;padding:40px 44px;min-width:0}.edit-actions{display:flex;justify-content:flex-end;gap:10px;margin-bottom:0}.person{border-bottom:2px solid var(--ink);padding-bottom:24px}.resume-name{font-size:13px;color:var(--muted);margin-bottom:10px}h2{font-size:29px;margin:0 0 10px}.contacts,.entry-heading,.dates{display:flex;flex-wrap:wrap;gap:8px 14px}.contacts,.dates{font-size:13px;color:var(--muted)}.entry-heading{font-size:15px;font-weight:600}.dates{margin:6px 0}.entry+.entry{margin-top:20px}section{padding-top:26px}h3{font-size:16px;margin:0 0 14px;display:flex;align-items:center;gap:12px}h3:before{content:'';width:4px;height:16px;background:#00cf8a;border-radius:3px}p{font-size:15px;line-height:2;margin:8px 0;color:var(--body);white-space:pre-wrap;overflow-wrap:anywhere}[contenteditable]{border-radius:3px;outline:1px solid transparent;outline-offset:3px;min-width:30px;min-height:1.5em;cursor:text}[contenteditable]:hover{background:#f4fff7}[contenteditable]:focus{outline:1px solid #00b87d;background:#f4fff7}[contenteditable]:empty:before{content:attr(data-placeholder);color:var(--muted)}.legacy-text{min-height:400px}@media(max-width:760px){.inline-resume-editor{padding:28px 22px}h2{font-size:25px}}
.inline-leave-dialog{border:1px solid var(--line);border-radius:20px;max-width:460px;padding:26px}.inline-leave-dialog::backdrop{background:#10281c55}.leave-actions{display:flex;flex-wrap:wrap;gap:10px}</style>
