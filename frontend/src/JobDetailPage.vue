<script setup lang="ts">
import { computed } from 'vue'
import { jobCategoryName, safeExternalUrl } from './api'
import type { SharedJob } from './api'
import { formatJobDescription } from './jobDescription'

const props = defineProps<{ job: Partial<SharedJob> }>()
const emit = defineEmits<{ back: [] }>()

const overview = computed(() => [
  { label: '城市', value: props.job.location?.trim() || '' },
  { label: '薪资', value: props.job.salary?.trim() || '', emphasis: true },
  { label: '学历', value: props.job.education?.trim() || '' },
  { label: '工作性质', value: props.job.category && props.job.category !== 'unknown' ? jobCategoryName(props.job.category) : '' },
].filter(item => item.value))

const additional = computed(() => [
  { label: '需求专业', value: props.job.major?.trim() || '' },
  { label: '行业类别', value: props.job.industry?.trim() || '' },
  { label: '职能类别', value: props.job.job_function?.trim() || '' },
  { label: '工作经验', value: props.job.experience?.trim() || '' },
].filter(item => item.value))

const sourceDetails = computed(() => [
  { label: '来源', value: props.job.source?.trim() || '' },
  { label: '发布日期', value: props.job.published_at?.trim() || '' },
  { label: '最近核验', value: props.job.last_checked_at?.trim() || '' },
].filter(item => item.value))

const descriptionAvailable = computed(() =>
  !!props.job.description?.trim() &&
  !['obfuscated', 'missing', 'needs_review'].includes(props.job.description_quality || ''),
)
const descriptionBlocks = computed(() => formatJobDescription(props.job.description || ''))
</script>

<template>
  <article class="job-detail-page" aria-label="岗位详情">
    <header class="detail-header">
      <button type="button" class="secondary back-button" @click="emit('back')">返回</button>
      <div class="job-identity">
        <h1>{{ job.title }}</h1>
        <p>{{ job.company || '单位未提供' }}</p>
      </div>
      <dl v-if="overview.length" class="overview" aria-label="岗位条件概览">
        <div v-for="item in overview" :key="item.label">
          <dt>{{ item.label }}</dt>
          <dd :class="{ 'salary-value': item.emphasis }">{{ item.value }}</dd>
        </div>
      </dl>
    </header>

    <div class="detail-body">
      <section class="description" aria-label="岗位描述">
        <h2>岗位描述 JD</h2>
        <div v-if="descriptionAvailable" class="jd-content">
          <section v-for="(block, index) in descriptionBlocks" :key="index" class="jd-block">
            <h3 v-if="block.heading">{{ block.heading }}</h3>
            <p v-if="block.text" class="jd-full-text">{{ block.text }}</p>
            <ol v-if="block.items.length" class="jd-items">
              <li v-for="(item, itemIndex) in block.items" :key="itemIndex">{{ item }}</li>
            </ol>
          </section>
        </div>
        <p v-else class="jd-unavailable" role="status">{{ job.description?.trim() ? '岗位描述尚未完整解析。' : '岗位描述暂未提供。' }}{{ job.source_url ? '请查看原始岗位。' : '' }}</p>
        <section v-if="additional.length" class="below-section">
          <h2>其他条件</h2>
          <dl class="below-fields">
            <div v-for="item in additional" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
          </dl>
        </section>
        <section v-if="sourceDetails.length" class="below-section">
          <h2>岗位来源</h2>
          <dl class="below-fields">
            <div v-for="item in sourceDetails" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
          </dl>
        </section>
      </section>

      <aside class="detail-aside" aria-label="岗位操作">
        <div class="detail-actions">
          <slot name="actions" />
          <a v-if="safeExternalUrl(job.source_url)" class="primary source-link" :href="safeExternalUrl(job.source_url)" target="_blank" rel="noopener noreferrer">查看原始岗位</a>
        </div>
      </aside>
    </div>
  </article>
</template>

<style scoped>
.job-detail-page { width: min(100%, 1120px); margin: 0 auto; min-width: 0; }
.detail-header { border-bottom: 1px solid var(--line); padding-bottom: 26px; }
.back-button { margin-bottom: 24px; }
.job-identity h1 { font-size: 28px; line-height: 1.35; font-weight: 750; overflow-wrap: anywhere; }
.job-identity p { margin: 7px 0 0; color: var(--body); font-size: 15px; }
.overview { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 14px 24px; margin: 26px 0 0; }
.overview div { min-width: 0; }
dt { color: var(--muted); font-size: 13px; }
dd { margin: 5px 0 0; color: var(--ink); overflow-wrap: anywhere; }
.overview dd { font-size: 16px; font-weight: 650; }
.overview .salary-value { color: #16785e; }
.detail-body { display: grid; grid-template-columns: minmax(0, 1fr) minmax(220px, 280px); gap: 48px; padding-top: 34px; align-items: start; }
.description { min-width: 0; }
.description h2 { margin: 0 0 18px; font-size: 17px; }
.jd-content { max-width: 72ch; }
.jd-block + .jd-block { margin-top: 26px; }
.jd-block h3 { margin: 0 0 12px; font-size: 15px; }
.jd-full-text { max-width: 72ch; margin: 0; line-height: 1.9; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--body); }
.jd-items { margin: 0; padding-left: 30px; display: grid; gap: 12px; line-height: 1.9; color: var(--body); }
.jd-items li { padding-left: 3px; overflow-wrap: anywhere; }
.jd-items li::marker { color: var(--accent-ink); font-weight: 700; }
.jd-unavailable { max-width: 72ch; margin: 0; line-height: 1.8; color: #8a530e; }
.detail-aside { min-width: 0; border-left: 1px solid var(--line); padding-left: 24px; position: sticky; top: 24px; }
.detail-actions { display: grid; gap: 9px; }
.detail-actions :deep(button), .source-link { width: 100%; justify-content: center; }
.detail-actions :deep(.secondary) { color: white; background: var(--action); border-color: var(--action); }
.below-section { margin-top: 34px; padding-top: 22px; border-top: 1px solid var(--line); }
.below-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 24px; margin: 0; }
.below-fields dd { line-height: 1.55; }
@media (max-width: 850px) {
  .detail-body { grid-template-columns: minmax(0, 1fr); gap: 30px; }
  .detail-aside { position: static; border-left: 0; border-top: 1px solid var(--line); padding: 24px 0 0; }
}
@media (max-width: 650px) {
  .detail-header { padding-bottom: 22px; }
  .back-button { margin-bottom: 20px; }
  .job-identity h1 { font-size: 23px; }
  .overview { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 14px; margin-top: 23px; }
  .detail-body { padding-top: 26px; }
  .below-fields { grid-template-columns: 1fr; }
}
</style>
