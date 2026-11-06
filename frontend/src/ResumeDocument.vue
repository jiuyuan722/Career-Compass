<script setup lang="ts">
import { statusName } from './api'
import type { Version } from './api'

const props = defineProps<{ busy: boolean; version: Version; draft: { name: string; text: string } }>()
const emit = defineEmits<{
  'update:draft': [draft: { name: string; text: string }]; back: []; save: []
}>()

function update(field: 'name' | 'text', event: Event) {
  emit('update:draft', { ...props.draft, [field]: (event.target as HTMLInputElement).value })
}
</script>

<template>
  <section class="card resume-document" aria-label="编辑简历内容">
    <div class="resume-document-heading">
      <h2>编辑简历内容</h2>
      <span class="pill" :class="{ green: version.status === 'confirmed' }">{{ statusName(version.status) }} · v{{ version.number }}</span>
      <button class="link" type="button" :disabled="busy" @click="emit('back')">返回列表</button>
    </div>
    <form @submit.prevent="emit('save')">
      <label>简历名称<input :value="draft.name" required maxlength="120" :disabled="busy" @input="update('name', $event)"></label>
      <label>简历文本<textarea :value="draft.text" required maxlength="40000" rows="14" :disabled="busy" @input="update('text', $event)" /></label>
      <div class="resume-document-footer"><button class="primary" :disabled="busy || !draft.text.trim()">保存简历</button></div>
    </form>
  </section>
</template>

<style scoped>
.resume-document { max-width: 900px; margin: 20px auto; padding: 40px; }
.resume-document-heading, .resume-document-footer { display: flex; align-items: center; gap: 16px; }
.resume-document-heading { margin-bottom: 28px; flex-wrap: wrap; }
.resume-document-heading h2 { margin: 0; font-size: 22px; }
.resume-document-heading button { margin-left: auto; }
.resume-document-footer { margin-top: 28px; justify-content: flex-end; }
@media (max-width: 760px) { .resume-document { padding: 24px; } }
</style>
