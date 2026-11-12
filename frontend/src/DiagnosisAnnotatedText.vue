<script setup lang="ts">
import { computed } from 'vue'
import type { ResumeDiagnosisIssue } from './api'
import { annotationSegments } from './diagnosisAnnotations'
const props = defineProps<{ text: string; issues: ResumeDiagnosisIssue[]; active: number }>()
const emit = defineEmits<{ select: [index: number] }>()
const segments = computed(() => annotationSegments(props.text, props.issues))
</script>

<template>
  <span class="annotated-text"><template v-for="(segment, index) in segments" :key="index"><button v-if="segment.issues.length" type="button" class="diagnosis-mark" :data-issues="segment.issues.join(',')" :class="{ urgent: segment.issues.some(i => issues[i]?.priority === '优先处理') }" :aria-pressed="segment.issues.includes(active)" :aria-label="`查看建议 ${segment.issues.map(i => i + 1).join('、')}：${segment.text}`" @click="emit('select', segment.issues.includes(active) ? active : segment.issues[0]!)">{{ segment.text }}<sup>{{ segment.issues.map(i => i + 1).join('·') }}</sup></button><template v-else>{{ segment.text }}</template></template></span>
</template>

<style scoped>
.annotated-text{white-space:pre-wrap;overflow-wrap:anywhere}.diagnosis-mark{display:inline;border:0;border-radius:3px;padding:1px 0;color:inherit;font:inherit;line-height:inherit;text-align:left;background:#e8f7f0;text-decoration:underline dashed #65b497;text-underline-offset:4px;cursor:pointer}.diagnosis-mark.urgent{background:#fff1d3;text-decoration-color:#deaa49}.diagnosis-mark[aria-pressed=true]{background:#c6efdc;box-shadow:0 0 0 2px #b1ddc7}.diagnosis-mark.urgent[aria-pressed=true]{background:#ffe1a0;box-shadow:0 0 0 2px #f4d394}.diagnosis-mark:focus-visible{outline:2px solid #167453;outline-offset:3px}.diagnosis-mark sup{font-size:10px;font-weight:700;margin-left:4px}
</style>
