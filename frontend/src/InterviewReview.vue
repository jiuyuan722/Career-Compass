<script setup lang="ts">
import { computed } from 'vue'
import type { Interview } from './api'
const props = defineProps<{ session: Interview }>()
const moduleGroups = computed(() => {
  const grouped = new Map<string, { module: string; turns: { turn: Interview['turns'][number]; index: number }[] }>()
  props.session.turns.forEach((turn, index) => {
    const module = turn.module || '未分类'
    if (!grouped.has(module)) grouped.set(module, { module, turns: [] })
    grouped.get(module)!.turns.push({ turn, index })
  })
  return [...grouped.values()]
})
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
      <section v-for="group in moduleGroups" :key="group.module" class="review-module">
        <h3>{{ group.module }}</h3>
        <article v-for="item in group.turns" :key="item.turn.id || item.index" class="review-turn">
          <h4>{{ item.index + 1 }}. {{ item.turn.question }}</h4>
          <p class="answer-text">{{ item.turn.answer }}</p>
          <template v-if="item.turn.feedback">
            <strong>表达线索 {{ item.turn.feedback.score }} / 100<span v-if="item.turn.weight === 1.5"> · 权重 1.5</span></strong>
            <p>结构 {{ item.turn.feedback.clarity }}/4 · 方法 {{ item.turn.feedback.method }}/4 · 结果 {{ item.turn.feedback.result }}/4</p>
            <blockquote>回答依据：{{ item.turn.feedback.evidence }}</blockquote>
            <p>{{ item.turn.feedback.suggestion }}</p>
          </template>
          <p v-else class="muted">评估尚未完成</p>
        </article>
      </section>
    </section>
  </section>
</template>

<style scoped>
.interview-review { display:grid; gap:18px; min-width:0; }
.review-score { font-size:32px; font-weight:700; }
.review-score small { font-size:14px; font-weight:500; }
.review-turn { border-top:1px solid var(--line); margin-top:16px; padding-top:16px; }
.review-module + .review-module { border-top:1px solid var(--line); margin-top:18px; padding-top:12px; }
.review-module > h3 { margin:0; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
blockquote { margin-inline:0; padding-left:12px; border-left:3px solid var(--mint-line); overflow-wrap:anywhere; }
</style>
