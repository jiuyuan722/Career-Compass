<script setup lang="ts">
import { jobCategoryName } from "./api";
import type { Job } from "./api";

defineProps<{ jobs: Job[]; disabled: boolean }>();
defineEmits<{ details: [job: Job]; match: [job: Job]; browse: [] }>();
</script>

<template>
  <section aria-label="已保存目标岗位">
    <p class="target-count muted">已保存 {{ jobs.length }} 个目标岗位</p>
    <div v-if="!jobs.length" class="card empty">
      <h2>还没有目标岗位</h2>
      <p>根据最近的求职期望浏览推荐岗位，找到感兴趣的岗位后添加为目标。</p>
      <button
        type="button"
        class="primary"
        :disabled="disabled"
        @click="$emit('browse')"
      >
        去浏览岗位
      </button>
    </div>
    <div v-else class="target-job-grid">
      <article v-for="job in jobs" :key="job.id" class="card target-job-card">
        <div class="target-job-content">
          <h3>{{ job.title }}</h3>
          <p class="company-name">{{ job.company || "单位未提供" }}</p>
          <div class="job-tags">
            <span>{{ job.location || "地点未提供" }}</span>
            <span>{{ job.source_snapshot?.salary || "薪资未提供" }}</span>
            <span>{{ job.source_snapshot?.education || "学历未提供" }}</span>
            <span>{{
              jobCategoryName(job.source_snapshot?.category || "unknown")
            }}</span>
          </div>
          <p v-if="job.description_warning" class="target-warning">
            {{ job.description_warning }}
          </p>
        </div>
        <div class="target-job-actions">
          <div class="target-match">
            <span>简历匹配度：<strong>暂未计算</strong></span
            ><button
              type="button"
              class="detail-button"
              :disabled="disabled"
              @click="$emit('match', job)"
            >
              查看匹配
            </button>
          </div>
          <div class="card-footer">
            <small>{{
              job.source_snapshot?.published_at || "发布日期未提供"
            }}</small>
            <button
              type="button"
              class="detail-button"
              :disabled="disabled"
              @click="$emit('details', job)"
            >
              查看详细信息
            </button>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.target-count {
  margin: 0 0 16px;
}
.target-job-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.target-job-card {
  padding: 20px;
  display: grid;
  grid-template-rows: minmax(0, 1fr) auto;
  gap: 14px;
  min-width: 0;
}
.target-job-content {
  display: grid;
  align-content: start;
  gap: 10px;
  min-width: 0;
}
.target-job-actions {
  display: grid;
  grid-template-rows: minmax(52px, auto) minmax(52px, auto);
}
.target-job-card h3 {
  margin: 0;
  font-size: 17px;
  color: #172033;
  font-weight: 700;
}
.company-name {
  margin: 0;
  font-size: 12px;
}
.job-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.job-tags span {
  padding: 3px 7px;
  background: #f2f5fa;
  border-radius: 5px;
  color: #526077;
  font-size: 11px;
  overflow-wrap: anywhere;
}
.target-match,
.card-footer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
}
.target-match span,
.card-footer small { min-width: 0; overflow-wrap: anywhere; }
.detail-button { white-space: nowrap; }
.target-match {
  border-top: 1px solid #edf0f6;
  padding-top: 12px;
  font-size: 12px;
  color: #526077;
}
.target-match strong {
  font-weight: 500;
  color: #6d7890;
}
.target-warning {
  margin: 0;
  font-size: 12px;
  color: #a15d07;
}
.card-footer {
  padding-top: 10px;
}
.detail-button {
  color: #357ac5;
  background: #edf6ff;
  border: 1px solid #c8def5;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
}
@media (min-width: 1600px) {
  .target-job-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
@media (max-width: 1100px) {
  .target-job-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 650px) {
  .target-job-grid {
    grid-template-columns: 1fr;
  }
}
</style>
