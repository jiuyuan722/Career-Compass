<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ResumeContent, Version } from './api'
import ProcessingIndicator from './ProcessingIndicator.vue'

const props = defineProps<{
  version?: Version
  draftContent?: ResumeContent
  labelledBy: string
  disabled: boolean
  modelConfigured: boolean
  generate: (versionId: string) => Promise<void>
}>()

const content = computed(() => props.version?.content ?? props.draftContent)
const skills = computed(() => [...new Set((content.value?.skills ?? [])
  .map(entry => entry.title?.trim() || entry.description?.trim()).filter(Boolean))].slice(0, 8))
const education = computed(() => (content.value?.education ?? [])
  .map(entry => [entry.organization, entry.major, entry.degree].filter(Boolean).join(' · ') || entry.title || entry.description)
  .filter(Boolean).slice(0, 2))
const experiences = computed(() => [
  ...(content.value?.projects ?? []).map(entry => ({ section: '项目', title: entry.title || entry.description, detail: entry.role }))
    .filter(entry => entry.title?.trim()).slice(0, 2),
  ...(content.value?.work ?? []).map(entry => ({ section: '工作 / 实习', title: entry.role || entry.title || entry.organization || entry.description, detail: entry.role || entry.title ? entry.organization : '' }))
    .filter(entry => entry.title?.trim()).slice(0, 2),
])
const hasFacts = computed(() => skills.value.length || education.value.length || experiences.value.length)
const profile = computed(() => props.version?.career_profile)
const saved = computed(() => props.version?.status === 'confirmed')
const loading = ref(false)
const error = ref('')

async function generateProfile() {
  if (!props.version || !saved.value || props.disabled || !props.modelConfigured || loading.value) return
  loading.value = true
  error.value = ''
  try {
    await props.generate(props.version.id)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'AI 画像生成失败，请重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="career-profile" :aria-labelledby="labelledBy">
    <section class="profile-card">
      <h2>简历概要</h2>
      <div v-if="hasFacts" class="profile-facts">
        <div v-if="skills.length">
          <h3>专业技能</h3>
          <ul class="profile-skills"><li v-for="skill in skills" :key="skill">{{ skill }}</li></ul>
        </div>
        <div v-if="education.length">
          <h3>教育背景</h3>
          <ul><li v-for="(item, index) in education" :key="index">{{ item }}</li></ul>
        </div>
        <div v-if="experiences.length">
          <h3>代表经历</h3>
          <ul class="profile-experience">
            <li v-for="(item, index) in experiences" :key="index">
              <span>{{ item.section }}</span>{{ item.title }}<small v-if="item.detail">{{ item.detail }}</small>
            </li>
          </ul>
        </div>
      </div>
      <p v-else class="profile-note">补充技能、教育或经历后，这里会展示简历概要。</p>
    </section>

    <section class="profile-card profile-ai" :aria-busy="loading">
      <template v-if="profile">
        <section v-for="group in [{ title: 'AI 优势分析', items: profile.strengths }, { title: 'AI 职业方向', items: profile.directions }]" :key="group.title" class="profile-findings">
          <h2>{{ group.title }}</h2>
          <p v-if="!group.items.length" class="profile-note">简历中的可用依据不足。</p>
          <ul v-else>
            <li v-for="item in group.items" :key="item.title">
              <strong>{{ item.title }}</strong>
              <p>{{ item.reason }}</p>
              <blockquote><span>{{ item.source }}</span>{{ item.quote }}</blockquote>
            </li>
          </ul>
        </section>
      </template>
      <template v-else>
        <h2>AI 分析</h2>
        <p v-if="!saved" class="profile-note">保存当前简历后，即可生成 AI 画像。</p>
        <p v-else-if="!modelConfigured" class="profile-note">AI 画像暂不可用。</p>
        <template v-else>
          <ProcessingIndicator v-if="loading" label="正在生成 AI 画像" />
          <p v-if="error" class="profile-error" role="alert">{{ error }}</p>
          <button v-if="!loading" type="button" class="primary" :disabled="disabled" @click="generateProfile">
            {{ error ? '重试生成 AI 画像' : '生成 AI 画像' }}
          </button>
        </template>
      </template>
    </section>
  </section>
</template>

<style scoped>
.career-profile { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); align-items: start; gap: 24px; min-width: 0; overflow-wrap: anywhere; }
.profile-card { min-width: 0; padding: 24px; border: 1px solid var(--line); border-radius: 22px; background: white; }
.career-profile h2 { margin: 0; font-size: 18px; }
.career-profile h3 { margin: 0 0 7px; font-size: 14px; }
.career-profile ul { list-style: none; margin: 0; padding: 0; }
.profile-facts { display: grid; gap: 18px; margin-top: 16px; }
.profile-facts li { color: var(--body); font-size: 14px; line-height: 1.6; }
.profile-skills { display: flex; flex-wrap: wrap; gap: 6px; }
.profile-skills li { max-width: 100%; padding: 3px 8px; border-radius: 6px; background: #eff7f2; color: #205844; }
.profile-experience li + li { margin-top: 6px; }
.profile-experience span { display: inline-block; margin-right: 7px; color: var(--muted); font-size: 11px; }
.profile-experience small { display: block; color: var(--muted); }
.profile-ai { display: grid; gap: 16px; justify-items: start; }
.profile-note, .profile-error { margin: 0; font-size: 14px; line-height: 1.55; color: var(--muted); }
.profile-card > h2 + .profile-note { margin-top: 12px; }
.profile-ai > h2 + .profile-note { margin-top: 0; }
.profile-error { color: #a33532; }
.profile-findings { width: 100%; }
.profile-findings h2 { margin-bottom: 12px; }
.profile-findings + .profile-findings { border-top: 1px solid var(--line); padding-top: 16px; }
.profile-findings ul { display: grid; gap: 14px; }
.profile-findings li { font-size: 14px; line-height: 1.55; }
.profile-findings li p { margin: 3px 0 7px; color: var(--body); }
.profile-findings blockquote { margin: 0; padding: 7px 10px; border-left: 2px solid #bed8ca; background: #f5f8f6; color: var(--body); font-size: 12px; }
.profile-findings blockquote span { display: block; margin-bottom: 3px; color: var(--muted); font-size: 11px; }
@media (max-width: 720px) {
  .career-profile { grid-template-columns: 1fr; gap: 16px; }
  .profile-card { padding: 20px; }
}
</style>
