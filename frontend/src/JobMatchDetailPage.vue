<script setup lang="ts">
import type { JobMatchDetail } from './api'
defineProps<{ detail: JobMatchDetail }>()
defineEmits<{back: []}>()
const names: Record<string,string> = {skill:'专业技能',project:'项目经历',experience:'实习／工作经历',education:'教育背景',other:'证书及其他要求'}
const statuses: Record<string,string> = {matched:'符合',partial:'部分符合',missing_evidence:'未提供证据',conflict:'明确不符合'}
const importance: Record<string,string> = {core:'核心要求',normal:'普通要求',preferred:'优先项'}
</script>
<template>
  <section class="match-detail-page" aria-label="岗位匹配详情">
    <button class="secondary" type="button" @click="$emit('back')">返回</button>
    <header class="match-summary card"><div><span class="section-kicker">岗位匹配详情</span><h1>{{ detail.job.title }}</h1><p>{{ detail.job.company }} · {{ detail.resume_name }}</p></div><strong v-if="detail.scorable" class="match-total">{{ detail.priority_score }}<small>匹配度</small></strong><p v-else>岗位要求不足，暂无法计算匹配度</p></header>
    <p v-if="detail.conflict" class="error">存在明确的岗位条件冲突，请查看下方要求与证据。</p>
    <div class="match-dimensions"><article v-for="(value,key) in detail.dimensions" :key="key" class="card"><span>{{ names[key] || key }}</span><strong>{{ value }}</strong><progress :value="value" max="100" /></article></div>
    <div class="match-insights"><section class="card"><h2>匹配优势</h2><p v-for="item in detail.items.filter(i=>i.score>=85)" :key="item.requirement">{{ item.requirement }}</p><p v-if="!detail.items.some(i=>i.score>=85)">暂无充分支撑的匹配项</p></section><section class="card"><h2>核心差距</h2><p v-for="item in detail.items.filter(i=>i.importance==='core' && i.score<85)" :key="item.requirement">{{ item.requirement }} · {{ statuses[item.status] }}</p><p v-if="!detail.items.some(i=>i.importance==='core' && i.score<85)">暂无已识别的核心差距</p></section></div>
    <section class="card match-requirements"><div class="section-heading"><h2>逐项核对</h2><span>证据覆盖 {{ detail.coverage }}%</span></div><article v-for="(item,index) in detail.items" :key="index"><header><h3>{{ item.requirement }}</h3><strong>{{ item.score }} 分</strong></header><p>{{ names[item.category] }} · {{ importance[item.importance] }} · {{ statuses[item.status] }}</p><blockquote><small>岗位要求</small>{{ item.job_evidence }}</blockquote><blockquote v-if="item.resume_evidence"><small>简历证据</small>{{ item.resume_evidence }}</blockquote><p v-else>简历未提供相关证据</p><p>{{ item.explanation }}</p></article></section>
    <section class="card"><div class="section-heading"><h2>相关成果</h2><strong>+{{ detail.bonus || 0 }} 分</strong></div><article v-for="item in detail.achievements" :key="item.label"><h3>{{ item.label }}</h3><p>{{ item.evidence }}</p><p>{{ item.reason }}</p></article><p v-if="!detail.achievements.length">暂无独立加分项</p></section>
  </section>
</template>
<style scoped>
.match-detail-page{display:grid;gap:24px;max-width:1120px;margin:auto}.match-detail-page>button{justify-self:start}.match-summary{display:flex;align-items:center;justify-content:space-between;gap:24px}.match-total{font-size:52px;color:var(--primary,#19856b);white-space:nowrap}.match-total small{display:block;font-size:14px;text-align:center}.match-dimensions{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px}.match-dimensions strong{display:block;font-size:28px;margin:12px 0}.match-dimensions progress{width:100%;accent-color:#19856b}.match-insights{display:grid;grid-template-columns:1fr 1fr;gap:20px}.match-requirements article{border-top:1px solid #e5ebe7;padding:22px 0}.match-requirements article header{display:flex;justify-content:space-between;gap:16px}blockquote{margin:12px 0;padding:14px 18px;background:#f5f8f6;border-left:3px solid #95bbaa;white-space:pre-wrap;overflow-wrap:anywhere}blockquote small{display:block;margin-bottom:7px;color:#64756b}h3{margin:0}p{line-height:1.8;overflow-wrap:anywhere}@media(max-width:650px){.match-insights{grid-template-columns:1fr}.match-total{font-size:36px}.match-summary{align-items:start}}
</style>
