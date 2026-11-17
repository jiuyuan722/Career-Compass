<script setup lang="ts">
import { computed } from 'vue'
import { jobCategoryName } from './api'
import type { Recommendation, SharedJob } from './api'
import { summarizeJobWork } from './jobDescription'

const props = defineProps<{
  job: SharedJob
  match?: Recommendation['jobs'][number]
  added?: boolean
  targetMode?: boolean
  adding?: boolean
}>()
defineEmits<{ details: []; add: []; viewTarget: []; matchTarget: []; removeTarget: []; matchDetails: [] }>()
const evidence = computed(() => [...new Set(props.match?.items
  .filter(item => item.resume_evidence?.trim())
  .map(item => item.resume_evidence.trim()) || [])].slice(0, 2))
const workSummary = computed(() => {
  if (!props.job.description?.trim() || ['obfuscated', 'missing', 'needs_review'].includes(props.job.description_quality || '')) return []
  return summarizeJobWork(props.job.description, 2)
})
</script>

<template>
  <article class="card job-catalog-card explorer-job-card">
    <div class="job-card-heading">
      <div><h3>{{ job.title }}</h3><p class="company-name">{{ job.company || '单位未提供' }} · {{ job.location || '地点未提供' }}</p></div>
      <span v-if="match" class="match-priority">{{ match.priority_score }}% 匹配度</span>
    </div>
    <div class="job-salary">{{ job.salary || '薪资未提供' }}<small>· {{ jobCategoryName(job.category) }}</small></div>
    <div class="job-tags">
      <span>{{ job.location || '地点未提供' }}</span><span>{{ job.education || '学历未提供' }}</span><span>{{ jobCategoryName(job.category) }}</span>
    </div>
    <div v-if="workSummary.length" class="job-work-summary" aria-label="工作内容概括">
      <strong>工作内容概括</strong>
      <ol><li v-for="(item, index) in workSummary" :key="index">{{ item }}</li></ol>
    </div>
    <div v-if="match" class="match-evidence">
      <p v-for="text in evidence" :key="text">{{ text }}</p>
      <p v-if="!evidence.length">暂无相关经历证据</p>
    </div>
    <div class="card-footer">
      <small>{{ job.source || '岗位来源' }}</small><small>{{ job.published_at || '发布日期未提供' }}</small>
    </div>
    <div class="target-actions">
      <button v-if="match" type="button" class="detail-button" @click="$emit('matchDetails')">查看匹配详情</button>
      <button v-if="targetMode" type="button" class="target-button" @click="$emit('matchTarget')">岗位匹配</button>
      <button v-else type="button" class="target-button" :class="{ added }" :disabled="added || adding" @click="$emit('add')">{{ added ? '已添加到目标' : adding ? '添加中…' : '添加为目标' }}</button>
      <button type="button" class="detail-button" @click="$emit('details')">查看详细信息</button>
      <button v-if="targetMode" type="button" class="link danger-text" @click="$emit('removeTarget')">删除</button>
      <button v-else-if="added" type="button" class="link" @click="$emit('viewTarget')">查看目标</button>
    </div>
  </article>
</template>
