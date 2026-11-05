<script setup lang="ts">
import type { Interview } from './api'
defineProps<{ session: Interview }>()
</script>

<template>
  <section class="interview-review" aria-label="面试复盘">
    <section class="card">
      <h2>{{ session.job_snapshot.title }}</h2>
      <p>{{ session.job_snapshot.company }} · {{ session.resume_snapshot.name }}</p>
      <span class="pill">{{ session.status === 'completed' ? '已完成' : '未完成 · 阶段复盘' }}</span>
      <p v-if="session.summary?.average != null" class="review-score">{{ session.summary.average }} <small>/ 100 · {{ session.summary.grade }}</small></p>
      <p v-else>暂无可评价的回答。</p>
      <p v-if="session.summary?.scoring_note" class="muted">{{ session.summary.scoring_note }}</p>
      <h3 v-if="session.summary?.strengths?.length">表现较好的方面</h3>
      <p v-for="item in session.summary?.strengths" :key="item">{{ item }}</p>
      <h3 v-if="session.summary?.improvements?.length">需要改进的方面</h3>
      <p v-for="item in session.summary?.improvements" :key="item">{{ item }}</p>
      <h3 v-if="session.summary?.suggestions?.length">下次练习建议</h3>
      <p v-for="item in session.summary?.suggestions" :key="item">{{ item }}</p>
    </section>
    <section class="card">
      <h2>回答与复盘</h2>
      <p v-if="!session.turns.length" class="muted">尚未提交回答。</p>
      <article v-for="(turn, index) in session.turns" :key="turn.id || index" class="review-turn">
        <h3>{{ index + 1 }}. {{ turn.question }}</h3>
        <p class="answer-text">{{ turn.answer }}</p>
        <template v-if="turn.feedback">
          <strong>表达线索 {{ turn.feedback.score }} / 100<span v-if="turn.weight === 1.5"> · 权重 1.5</span></strong>
          <p>结构 {{ turn.feedback.clarity }}/4 · 方法 {{ turn.feedback.method }}/4 · 结果 {{ turn.feedback.result }}/4</p>
          <blockquote>回答依据：{{ turn.feedback.evidence }}</blockquote>
          <p>{{ turn.feedback.suggestion }}</p>
        </template>
        <p v-else class="muted">评估尚未完成</p>
      </article>
    </section>
  </section>
</template>

<style scoped>
.interview-review { display:grid; gap:18px; min-width:0; }
.review-score { font-size:32px; font-weight:700; }
.review-score small { font-size:14px; font-weight:500; }
.review-turn { border-top:1px solid #e7ebf0; margin-top:16px; padding-top:16px; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
blockquote { margin-inline:0; padding-left:12px; border-left:3px solid #c8def5; overflow-wrap:anywhere; }
</style>
