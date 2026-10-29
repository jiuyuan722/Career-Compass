<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { jobCategoryName } from './api'
import type { Recommendation, SharedJob } from './api'

const props = defineProps<{ job: Partial<SharedJob> | null; match?: Recommendation['jobs'][number] }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const titleId = useId()
watch(() => props.job, async job => {
  await nextTick()
  if (job && props.job === job) {
    if (!dialog.value?.open) dialog.value?.showModal()
    if (dialog.value) dialog.value.scrollTop = 0
  } else if (!props.job) dialog.value?.close()
}, { immediate: true })
onBeforeUnmount(() => dialog.value?.close())
</script>

<template>
  <dialog ref="dialog" class="job-detail-dialog" :aria-labelledby="titleId" @cancel.prevent="emit('close')" @close="!dialog?.open && emit('close')" @click="$event.target === dialog && emit('close')">
    <section v-if="job" class="job-detail-content">
      <div class="dialog-heading"><span class="pill">岗位详情</span><button type="button" class="secondary" autofocus aria-label="关闭岗位详情" @click="emit('close')">关闭</button></div>
      <h2 :id="titleId">{{ job.title }}</h2>
      <p>{{ job.company || '单位未提供' }}</p>
      <dl class="detail-fields">
        <div><dt>地点</dt><dd>{{ job.location || '未提供' }}</dd></div>
        <div><dt>薪资</dt><dd>{{ job.salary || '未提供' }}</dd></div>
        <div><dt>学历</dt><dd>{{ job.education || '未提供' }}</dd></div>
        <div><dt>工作性质</dt><dd>{{ jobCategoryName(job.category || 'unknown') }}</dd></div>
        <div><dt>专业</dt><dd>{{ job.major || '未提供' }}</dd></div>
        <div><dt>行业</dt><dd>{{ job.industry || '未提供' }}</dd></div>
        <div><dt>职能</dt><dd>{{ job.job_function || '未提供' }}</dd></div>
        <div><dt>经验</dt><dd>{{ job.experience || '未提供' }}</dd></div>
      </dl>
      <h3>岗位描述 JD</h3>
      <p class="jd-full-text">{{ ['obfuscated', 'missing', 'needs_review'].includes(job.description_quality || '') ? '岗位描述尚未完整解析，请查看原始来源。' : job.description || '岗位描述未提供，请查看原始来源。' }}</p>
      <template v-if="match">
        <h3>匹配依据与信息不足项</h3>
        <p>{{ match.priority }} · {{ match.priority_score }} 分 · 可判断要求占 {{ match.coverage }}%</p>
        <div v-for="(evidence, index) in match.items" :key="index" class="item">
          <div><strong>{{ evidence.requirement }}</strong><p>{{ evidence.explanation }}</p><blockquote>岗位：{{ evidence.job_evidence }}</blockquote><blockquote>简历：{{ evidence.resume_evidence || '简历未提及；请核对并补充真实经历。' }}</blockquote></div>
          <span class="pill" :class="evidence.status === '满足' ? 'green' : 'amber'">{{ evidence.status }}</span>
        </div>
      </template>
      <p class="muted">来源：{{ job.source || '未提供' }} · 发布：{{ job.published_at || '未提供' }}<br>最近核验：{{ job.last_checked_at || '未提供' }}</p>
      <div class="actions"><a v-if="job.source_url" class="primary" :href="job.source_url" target="_blank" rel="noopener noreferrer">查看原始岗位</a><slot name="actions" /></div>
    </section>
  </dialog>
</template>

<style scoped>
.job-detail-dialog { border: 1px solid #e5e9f1; border-radius: 16px; width: min(780px, calc(100% - 32px)); max-height: 88vh; padding: 0; color: #172033; }
.job-detail-dialog::backdrop { background: #17203366; }
.job-detail-content { padding: 24px; }
.dialog-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.job-detail-content h2 { margin-top: 18px; font-size: 23px; }
.detail-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; padding: 16px; background: #f5f7fb; border-radius: 10px; }
.detail-fields dt { color: #6d7890; font-size: 12px; }
.detail-fields dd { margin: 0; overflow-wrap: anywhere; }
.jd-full-text { white-space: pre-wrap; overflow-wrap: anywhere; }
@media(max-width: 650px) { .job-detail-content { padding: 18px; }.detail-fields { grid-template-columns: 1fr; } }
</style>
