<script setup lang="ts">
import { statusName } from './api'
import type { Version } from './api'
import ExtractionDetails from './ExtractionDetails.vue'
const props = defineProps<{ editing: boolean; manual: boolean; busy: boolean; version?: Version; draft: { name: string; text: string } }>()
const emit = defineEmits<{
  'update:draft': [draft: { name: string; text: string }]; back: []; new: []; save: []
}>()
function update(field: 'name' | 'text', event: Event) { emit('update:draft', { ...props.draft, [field]: (event.target as HTMLInputElement).value }) }
</script>

<template>
  <section class="card resume-document" :aria-label="editing ? '编辑简历内容' : '已提交的简历'">
    <div class="resume-document-heading">
      <button v-if="editing" class="secondary" type="button" :disabled="busy" @click="emit('back')">上一步</button>
      <button v-if="editing" class="link" type="button" :disabled="busy" @click="emit('new')">上传新简历</button>
      <span v-if="version" class="pill" :class="{ green: version.status === 'confirmed' }">{{ statusName(version.status) }} · v{{ version.number }}</span>
    </div>
    <template v-if="editing">
      <h2>{{ manual ? '填写简历内容' : '核对与修改简历' }}</h2>
      <p class="muted">补充真实的教育、技能和项目经历，保存后可继续核对和修改。</p>
      <p v-if="version?.parse_error" class="error-text">{{ version.parse_error }}</p>
      <form @submit.prevent="emit('save')">
        <label>简历名称<input :value="draft.name" required maxlength="120" :disabled="busy" @input="update('name', $event)"></label>
        <label>简历文本<textarea :value="draft.text" required maxlength="40000" rows="14" :disabled="busy" placeholder="填写真实的教育背景、专业技能和项目经历…" @input="update('text', $event)" /></label>
        <div class="resume-document-footer"><small>{{ version ? '修改会保存为新版本，已有版本和历史报告保留。' : '请核对真实经历，确认后保存简历内容。' }}</small><button class="primary" :disabled="busy || !draft.text.trim()">{{ version ? '确认并保存新版本' : '确认并保存简历' }}</button></div>
      </form>
    </template>
    <template v-else>
      <h2>{{ version?.name || '我的简历' }}</h2>
      <div class="resume-document-tools">
        <div class="resume-version-summary"><p class="muted">已提交简历与版本</p><p>{{ version?.name }} · v{{ version?.number }} · {{ statusName(version?.status || '') }}</p></div>
        <button class="primary" :disabled="busy" @click="emit('new')">上传新简历</button>
      </div>
      <p v-if="version?.parse_error" class="error-text">{{ version.parse_error }}</p>
      <div class="resume-content" aria-label="简历内容">{{ version?.text || '暂未提取到简历内容，请上传新简历。' }}</div>
      <ExtractionDetails :pages="version?.extraction_pages" />
    </template>
  </section>
</template>

<style scoped>
.resume-document { max-width: 900px; margin: 20px auto; padding: 40px; }
.resume-document-heading, .resume-document-tools, .resume-document-footer { display: flex; justify-content: space-between; align-items: center; gap: 20px; }
.resume-document-heading { margin-bottom: 28px; justify-content: flex-end; }
.resume-document-heading button { margin-right: auto; }
.resume-document h2 { font-size: 22px; }
.resume-document-tools { align-items: end; margin: 24px 0; }
.resume-version-summary { min-width: 0; }
.resume-version-summary p { margin: 0 0 6px; }
.resume-document-footer { margin-top: 28px; }
.resume-content { white-space: pre-wrap; overflow-wrap: anywhere; min-height: 240px; padding: 24px 0; line-height: 1.9; border-block: 1px solid #e5e9f1; }
@media (max-width: 760px) { .resume-document { padding: 24px; } .resume-document-tools, .resume-document-footer { align-items: start; flex-direction: column; } .resume-document-tools label { width: 100%; } }
</style>
