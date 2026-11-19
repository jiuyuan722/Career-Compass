<script setup lang="ts">
import { computed } from 'vue'
import { jobCategoryName } from './api'
import type { Recommendation, SharedJob } from './api'
import { jobSourceUrl, openJobSource } from './jobSource'

const props = defineProps<{
  job: SharedJob
  match?: Recommendation['jobs'][number]
  added?: boolean
  targetMode?: boolean
  adding?: boolean
}>()
const emit = defineEmits<{ details: []; add: []; viewTarget: []; matchTarget: []; removeTarget: []; matchDetails: [] }>()
function openCard() {
  if (props.match) emit('matchDetails')
  else openJobSource(props.job)
}
const matchReasons = computed(() => [...new Set(props.match?.items
  .filter(item => ['matched', 'supported', 'partial'].includes(item.status) && item.resume_evidence?.trim())
  .map(item => item.explanation?.trim() || item.resume_evidence.trim()) || [])].slice(0, 2))
const matchGaps = computed(() => [...new Set(props.match?.items
  .filter(item => ['partial', 'missing_evidence', 'conflict', 'missing', 'unsupported'].includes(item.status))
  .map(item => item.explanation?.trim() || (item.status === 'conflict' ? `不满足：${item.requirement}` : `未提供证据：${item.requirement}`)) || [])].slice(0, 2))
const summary = computed(() => props.job.card_summary?.status === 'ready' ? props.job.card_summary : undefined)
</script>

<template>
  <article class="card job-catalog-card explorer-job-card" :class="{ 'has-source': match || jobSourceUrl(job) }" :tabindex="match || jobSourceUrl(job) ? 0 : undefined" :aria-label="job.title" @click="openCard" @keydown.enter.self.prevent="openCard" @keydown.space.self.prevent="openCard">
    <div class="job-card-heading">
      <div><h3>{{ job.title }}</h3><p class="company-name">{{ job.company || '单位未提供' }} · {{ job.location || '地点未提供' }}</p></div>
      <span v-if="match" class="match-priority"><b>{{ match.priority_score }}</b><small>% 匹配度</small></span>
    </div>
    <div class="job-salary">{{ job.salary || '薪资未提供' }}<small>· {{ jobCategoryName(job.category) }}</small></div>
    <div class="job-tags">
      <span>{{ job.location || '地点未提供' }}</span><span>{{ job.education || '学历未提供' }}</span><span>{{ jobCategoryName(job.category) }}</span>
    </div>
    <div v-if="summary && (summary.duties.length || summary.qualifications.length)" class="job-work-summary job-summary-sections" aria-label="岗位摘要">
      <section v-if="summary.duties.length" aria-label="工作内容"><h4>工作内容</h4><p v-for="point in summary.duties" :key="point.text">{{ point.text }}</p></section>
      <section v-if="summary.qualifications.length" aria-label="任职要求"><h4>任职要求</h4><p v-for="point in summary.qualifications" :key="point.text">{{ point.text }}</p></section>
    </div>
    <div v-if="match" class="match-evidence" aria-label="匹配概览">
      <strong class="match-insight-title">匹配概览</strong>
      <div v-if="matchReasons.length" class="match-insight-line"><span class="match-signal" aria-hidden="true">↗</span><div><small>匹配理由</small><p v-for="text in matchReasons" :key="text">{{ text }}</p></div></div>
      <div v-if="matchGaps.length" class="match-insight-line gap"><span class="match-signal" aria-hidden="true">·</span><div><small>差距</small><p v-for="text in matchGaps" :key="text">{{ text }}</p></div></div>
      <p v-if="!matchReasons.length && !matchGaps.length">暂无可展示的匹配依据</p>
    </div>
    <div class="card-footer">
      <small>{{ job.source || '岗位来源' }}</small><small>{{ job.published_at || '发布日期未提供' }}</small>
    </div>
    <div class="target-actions" :class="{ 'has-match': match }" @click.stop>
      <button v-if="match" type="button" class="detail-button match-detail-button" aria-label="查看匹配详情" @click="$emit('matchDetails')">查看匹配详情</button>
      <button v-if="targetMode" type="button" class="target-button" @click="$emit('matchTarget')">岗位匹配</button>
      <button v-else type="button" class="target-button" :class="{ added }" :disabled="added || adding" @click="$emit('add')">{{ added ? '已添加到目标' : adding ? '添加中…' : '添加为目标' }}</button>
      <button type="button" class="detail-button"  :disabled="!jobSourceUrl(job)" @click="openJobSource(job)">查看详细信息</button>
      <button v-if="targetMode" type="button" class="link danger-text" @click="$emit('removeTarget')">删除</button>
      <button v-else-if="added" type="button" class="link" @click="$emit('viewTarget')">查看目标</button>
    </div>
  </article>
</template>

<style scoped>
.has-source { cursor: pointer; }
.has-source:focus-visible { outline: 2px solid var(--accent, #23845c); outline-offset: 3px; }
</style>
