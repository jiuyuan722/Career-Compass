<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ busy: boolean; showBack: boolean }>()
const emit = defineEmits<{ upload: [file: File]; manual: []; back: [] }>()
const fileInput = ref<HTMLInputElement | null>(null)

function selectFile(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.[0]) emit('upload', input.files[0])
  input.value = ''
}
</script>

<template>
  <section class="resume-entry" aria-label="选择简历创建方式">
    <div v-if="showBack" class="resume-entry-back"><button type="button" class="link" :disabled="busy" @click="emit('back')">返回列表</button></div>
    <header class="resume-entry-heading"><span class="section-kicker">我的简历</span><h1>从你的经历开始。</h1><p>导入已有简历，或填写一份新的简历。</p></header>
    <div class="resume-entry-grid">
      <article class="resume-entry-card" @dragover.prevent @drop.prevent="!busy && $event.dataTransfer?.files[0] && emit('upload', $event.dataTransfer.files[0])">
        <span class="resume-entry-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12 16V4m-4 4 4-4 4 4M5 14v5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-5" /></svg></span>
        <h2>已有简历？直接导入</h2>
        <p>选择文件或拖拽到此处，导入后核对简历内容。</p>
        <small>支持 DOC、DOCX、PDF（含扫描件）、TXT、PNG、JPEG，最大 5 MB</small>
        <button type="button" class="primary" :disabled="busy" @click="fileInput?.click()">选择文件</button>
        <input ref="fileInput" class="resume-file-input" type="file" accept=".doc,.docx,.pdf,.txt,.png,.jpg,.jpeg" aria-label="上传已有简历" :disabled="busy" @change="selectFile">
      </article>
      <article class="resume-entry-card">
        <span class="resume-entry-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8M9 15l1-4 8-8 3 3-8 8-4 1ZM9 17h6" /></svg></span>
        <h2>没有简历？自己填写</h2>
        <p>填写个人信息、教育及项目经历。</p>
        <button type="button" class="secondary" :disabled="busy" @click="emit('manual')">立即填写</button>
      </article>
    </div>
  </section>
</template>

<style scoped>
.resume-entry { max-width: none; margin: 0 auto; padding: 0; }
.resume-entry-heading { padding: 36px; background: var(--mint-wash); border-radius: 16px 36px 36px 36px; margin-bottom: 28px; }
.resume-entry-heading h1 { font-size: 40px; margin-bottom: 12px; }
.resume-entry-heading p { color: var(--body); }
.resume-entry-back { margin-bottom: 16px; }
.resume-entry-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; }
.resume-entry-card { display: flex; flex-direction: column; align-items: start; padding: 40px; border: 1px solid var(--line); border-radius: 24px 24px 24px 8px; background: white; min-height: 320px; }
.resume-entry-card button { margin-top: auto; }
.resume-entry-card:focus-within { border-color: var(--focus); }
.resume-entry-icon { display: grid; place-items: center; width: 48px; height: 48px; margin-bottom: 24px; color: var(--action); background: var(--mint-wash); border-radius: 12px; }
.resume-entry-icon svg { width: 26px; height: 26px; }
.resume-entry-card h2 { margin-bottom: 8px; }
.resume-entry-card p { color: var(--muted); margin: 0 0 16px; }
.resume-entry-card small { display: block; margin-bottom: 24px; }
.resume-file-input { display: none; }
@media (max-width: 760px) { .resume-entry-heading { padding: 24px; }.resume-entry-heading h1 { font-size: 30px; }.resume-entry-grid { grid-template-columns: 1fr; }.resume-entry-card { padding: 28px; min-height: 280px; } }
</style>
