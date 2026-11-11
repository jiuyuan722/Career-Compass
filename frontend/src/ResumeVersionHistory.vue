<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { resumeVersionStatus } from './api'
import type { Resume, Version } from './api'

defineProps<{ resumes: Resume[]; busy: boolean }>()
const emit = defineEmits<{ edit: [version: Version]; remove: [resume: Resume] }>()
const selected = ref<Version | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
async function preview(version: Version) {
  selected.value = version
  await nextTick()
  dialog.value?.showModal()
}
function edit() {
  const version = selected.value
  dialog.value?.close()
  if (version) emit('edit', version)
}
</script>

<template>
  <section class="card resume-history" aria-label="简历历史版本">
    <h2>简历历史版本</h2>
    <p class="muted">查看已保存的内容，或选择一个版本继续编辑。保存会生成新版本。</p>
    <p v-if="!resumes.length" class="empty">暂无简历版本</p>
    <div v-for="resume in resumes" :key="resume.id" class="resume-history-group">
      <div class="resume-history-title"><h3>{{ resume.name }}</h3><button type="button" class="link danger-text" :disabled="busy" @click="emit('remove', resume)">删除简历</button></div>
      <button v-for="version in resume.versions" :key="version.id" class="job" :aria-label="`查看 ${resume.name} 第 ${version.number} 版`" :disabled="busy" @click="preview(version)">
        <span><strong>{{ version.name }} · v{{ version.number }}</strong><small>{{ resumeVersionStatus(version) }} · {{ version.created_at ? new Date(version.created_at).toLocaleString() : '' }}</small></span><span>查看</span>
      </button>
    </div>
  </section>
  <dialog ref="dialog" class="resume-history-dialog" aria-label="历史简历预览" @close="selected = null">
    <template v-if="selected"><header><div><h2>{{ selected.name }}</h2><small>v{{ selected.number }} · {{ resumeVersionStatus(selected) }}</small></div><button class="secondary" @click="dialog?.close()">关闭</button></header><pre>{{ selected.text || '此版本尚未提取到正文。' }}</pre><footer><p class="muted">已有草稿会保留，保存修改将生成新版本。</p><button class="primary" :disabled="busy" @click="edit">编辑此版本</button></footer></template>
  </dialog>
</template>

<style scoped>
.resume-history { margin-bottom:24px; }.resume-history-group + .resume-history-group { border-top:1px solid var(--line); padding-top:20px; margin-top:20px; }.resume-history-title{display:flex;justify-content:space-between;align-items:center;gap:12px}.resume-history-group h3 { font-size:16px; }.resume-history-dialog { width:760px; max-width:calc(100vw - 32px); border:1px solid var(--line); border-radius:16px; padding:28px; color:#10284b; }.resume-history-dialog::backdrop { background:rgba(12,25,52,.4); }.resume-history-dialog header,.resume-history-dialog footer { display:flex; gap:20px; align-items:center; justify-content:space-between; }.resume-history-dialog h2 { margin:0 0 8px; }.resume-history-dialog pre { max-height:60vh; overflow:auto; padding:22px 0; margin:20px 0; border-block:1px solid var(--line); white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; line-height:1.8; }.resume-history-dialog footer p { margin:0; }@media(max-width:560px) { .resume-history-dialog { padding:20px; }.resume-history-dialog footer { align-items:flex-start; flex-direction:column; } }
</style>
