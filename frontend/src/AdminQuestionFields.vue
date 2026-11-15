<script setup lang="ts">
import { computed } from 'vue'
import StyledSelect from './StyledSelect.vue'
import { indicatorOptions } from './adminTypes'
import type { BankQuestion } from './adminTypes'
const question = defineModel<BankQuestion>({ required: true })
const keywords = computed({ get: () => question.value.job_keywords.join('，'), set: value => { question.value.job_keywords = split(value) } })
const knowledge = computed({ get: () => question.value.knowledge_points.join('，'), set: value => { question.value.knowledge_points = split(value) } })
const points = computed({ get: () => question.value.reference_points.join('\n'), set: value => { question.value.reference_points = value.split('\n') } })
function split(value: string) { return [...new Set(value.split(/[,，、\n]/).map(v => v.trim()).filter(Boolean))] }
function switchModule() { question.value.indicator_ids = [indicatorOptions[question.value.module]![0]!.value] }
</script>
<template>
  <div class="question-fields">
    <label>题目<textarea v-model="question.question" required maxlength="500" rows="3" /></label>
    <div class="form-row"><label>题库分类<StyledSelect v-model="question.module" label="题库分类" :options="[{value:'岗位专业能力',label:'专业知识'},{value:'行为与通用能力',label:'行为与通用能力'}]" @change="switchModule" /></label><label>岗位方向<input v-model="keywords" maxlength="1000" placeholder="多个方向用逗号分隔，留空为通用" /></label></div>
    <label>知识点<input v-model="knowledge" maxlength="1000" placeholder="多个知识点用逗号分隔" /></label>
    <fieldset><legend>评分指标</legend><label v-for="option in indicatorOptions[question.module]" :key="option.value" class="check-inline"><input v-model="question.indicator_ids" type="checkbox" :value="option.value" />{{ option.label }}</label></fieldset>
    <label>参考答案<textarea v-model="question.reference_answer" required maxlength="3000" rows="6" /></label>
    <label>参考要点<textarea v-model="points" required rows="4" placeholder="每行一个要点，最多10项" /></label>
    <fieldset><legend>五档评分标准</legend><label v-for="(_, i) in question.anchors" :key="i">{{ i + 1 }} 分<textarea v-model="question.anchors[i]" required rows="2" /></label></fieldset>
    <label class="check-inline"><input v-model="question.enabled" type="checkbox" />启用题目</label>
  </div>
</template>
<style scoped>
.question-fields { display:grid; gap:18px; }.question-fields label { min-width:0; }fieldset { margin:0; border:1px solid #e0e6e2; border-radius:14px; padding:16px; display:flex; flex-wrap:wrap; gap:14px; }fieldset>label:not(.check-inline) { width:100%; }legend { font-size:13px; padding:0 6px; }.check-inline { display:inline-flex; align-items:center; gap:8px; }.check-inline input { width:16px; margin:0; }textarea { resize:vertical; }
</style>
