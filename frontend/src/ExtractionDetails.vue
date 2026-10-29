<script setup lang="ts">
import type { ExtractionPage } from './api'
defineProps<{ pages?: ExtractionPage[] }>()
</script>
<template>
  <details v-if="pages?.some(page => page.method === 'ocr')" class="extraction-details">
    <summary>查看逐页识别记录</summary>
    <div v-for="page in pages" :key="page.page">
      <h3>第 {{ page.page }} 页 · {{ page.method === 'ocr' ? '图像识别' : '文字提取' }}</h3>
      <p v-for="(line, index) in page.lines" :key="index">{{ line.text }} <small>识别置信度 {{ Math.round(line.confidence * 100) }}%</small></p>
    </div>
    <small>置信度仅供核对文字参考，不代表内容真实性；此处保留原始识别结果。</small>
  </details>
</template>
<style scoped>
.extraction-details { margin: 20px 0; } summary { cursor: pointer; } p { overflow-wrap: anywhere; }
</style>
