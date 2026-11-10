<script setup lang="ts">
import { computed } from 'vue'
import type { Version } from './api'
const props = defineProps<{ version?: Version; name?: string; full?: boolean }>()
const content = computed(() => props.version?.content)
const education = computed(() => content.value?.education.map(entry => [entry.major, entry.organization, entry.degree].filter(Boolean).join(' · ')).filter(Boolean).join('；'))
const sections = computed(() => [
  { label: '项目经历', items: content.value?.projects },
  { label: '工作 / 实习经历', items: content.value?.work },
  { label: '专业能力', items: content.value?.skills },
].map(section => ({ label: section.label, text: section.items?.map(entry => [entry.title, entry.organization, entry.role, entry.description].filter(Boolean).join(' · ')).filter(Boolean).join('；') || '' })).filter(section => props.full || section.label !== '工作 / 实习经历' || section.text))
</script>

<template>
  <article class="resume-paper" :class="{ full }" aria-label="简历内容预览">
    <header class="paper-heading"><div><h2>{{ content?.personal.name || name || '我的简历' }}</h2><p>{{ education || (version ? '教育经历尚未填写' : '添加简历后展示你的教育经历') }}</p></div><span class="paper-label">RESUME<small v-if="version?.created_at">{{ new Date(version.created_at).getFullYear() }}</small></span></header>
    <section v-for="section in sections" :key="section.label" class="paper-section"><h3>{{ section.label }}</h3><p v-if="section.text">{{ section.text }}</p><p v-else>{{ version ? '尚未填写' : '添加简历后展示' }}</p></section>
    <section v-if="full && version?.text" class="paper-section"><h3>完整简历内容</h3><p>{{ version.text }}</p></section>
  </article>
</template>

<style scoped>
.resume-paper { padding: 36px; background: #fff; border-radius: 8px; box-shadow: 0 14px 38px #080a0914; min-width: 0; color: var(--ink); }
.paper-heading { display: flex; justify-content: space-between; align-items: start; gap: 20px; padding-bottom: 26px; border-bottom: 1px solid var(--line); }
.paper-heading h2 { margin: 0 0 10px; font-size: 30px; overflow-wrap: anywhere; }
.paper-heading p { margin: 0; font-size: 13px; color: var(--muted); }
.paper-label { color: var(--muted); font-size: 12px; flex-shrink: 0; }.paper-label small { display: block; font-size: 12px; }
.paper-section { padding-top: 28px; }.paper-section h3 { margin: 0 0 12px; font-size: 16px; }.paper-section p { margin: 0; color: var(--body); line-height: 1.8; font-size: 14px; overflow-wrap: anywhere; white-space: pre-wrap; }
.resume-paper:not(.full) .paper-section p { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
@media(max-width:760px) { .resume-paper { padding: 24px; }.paper-heading h2 { font-size: 25px; } }
</style>
