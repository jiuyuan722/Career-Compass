<script setup lang="ts">
import { computed } from 'vue'
import type { Interview } from './api'
import ProcessingIndicator from './ProcessingIndicator.vue'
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
    <section class="review-hero">
      <div class="review-introduction"><span class="review-kicker">INTERVIEW REVIEW</span>
      <h2>{{ session.job_snapshot.title }}</h2>
      <p>{{ session.job_snapshot.company }} · {{ session.resume_snapshot.name }}</p>
      <ProcessingIndicator v-if="session.status === 'reviewing' && !session.voice_error" label="正在生成复盘" />
      <span v-else class="pill">{{ session.status === 'completed' ? '已完成' : '未完成 · 阶段复盘' }}</span>
      <p v-if="session.summary?.average == null">{{ session.scoring_version === 'evidence-v2' ? '尚未完整评估，暂不生成全场总分。' : '暂无可评价的回答。' }}</p></div>
      <div v-if="session.summary?.average != null" class="score-ring"><p class="review-score">{{ session.scoring_version === 'evidence-v2' ? session.summary.average.toFixed(1) : session.summary.average }} <small>/ 100</small></p><span>{{ session.summary.grade || '面试评分' }}</span></div>
    </section>
    <section class="card review-assessment">
      <template v-if="session.scoring_version === 'evidence-v2' && session.summary">
        <p>已评估权重 {{ Math.round((session.summary.coverage || 0) * 100) }}%</p>
        <div class="module-scores"><article v-for="module in session.summary.module_scores" :key="module.module"><strong>{{ module.module }}</strong><p>{{ module.points.toFixed(1) }} / {{ module.weight }}<span v-if="!module.complete"> · 部分评估</span></p></article></div>
        <p v-for="gap in session.summary.core_gaps" :key="gap">{{ gap }}</p>
        <section v-for="item in session.summary.indicators" :key="item.id" class="review-turn"><h3>{{ item.label }} · 权重 {{ item.weight }}</h3><p>{{ item.description }}</p><strong v-if="item.raw_score != null">{{ item.raw_score }} / 5 · 得分 {{ item.points?.toFixed(1) }} / {{ item.weight }}</strong><p v-else>未评估</p><p>{{ item.reason }}</p><blockquote v-for="(evidence, index) in item.evidence" :key="index"><a :href="`#answer-${evidence.turn_id}`">回答依据</a>：{{ evidence.quote }}</blockquote></section>
        <p v-if="session.summary.missing?.length">待补充：{{ session.summary.missing.join('、') }}</p>
        <p>{{ session.summary.professional_note }}</p>
      </template>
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
      <p v-if="session.reverse_response">反向提问答复：{{ session.reverse_response }}</p>
      <p v-if="!session.turns.length" class="muted">尚未提交回答。</p>
      <section v-for="group in moduleGroups" :key="group.module" class="review-module">
        <h3>{{ group.module }}</h3>
        <article v-for="item in group.turns" :key="item.turn.id || item.index" :id="`answer-${item.turn.id}`" class="review-turn">
          <h4>{{ item.index + 1 }}. {{ item.turn.question }}</h4>
          <p class="answer-text">{{ item.turn.answer }}</p>
          <template v-if="session.scoring_version !== 'evidence-v2' && item.turn.feedback">
            <strong>表达线索 {{ item.turn.feedback.score }} / 100<span v-if="item.turn.weight === 1.5"> · 权重 1.5</span></strong>
            <p>结构 {{ item.turn.feedback.clarity }}/4 · 方法 {{ item.turn.feedback.method }}/4 · 结果 {{ item.turn.feedback.result }}/4</p>
            <blockquote>回答依据：{{ item.turn.feedback.evidence }}</blockquote>
            <p>{{ item.turn.feedback.suggestion }}</p>
          </template>
          <p v-else-if="item.turn.assessment_status !== 'done'" class="muted">评估尚未完成</p>
        </article>
      </section>
    </section>
  </section>
</template>

<style scoped>
.interview-review { display:grid; gap:18px; min-width:0; }
.review-hero { display:flex; align-items:center; justify-content:space-between; gap:28px; padding:34px; border-radius:26px; background:var(--mint-wash); overflow-wrap:anywhere; }
.review-introduction { min-width:0; }
.review-introduction h2 { margin:12px 0; font-size:28px; }
.review-introduction > p { color:#56705f; font-size:15px; line-height:1.8; }
.review-kicker { font-size:13px; letter-spacing:2px; color:#167151; font-weight:700; }
.score-ring { flex-shrink:0; width:145px; height:145px; border:7px solid #00d88c; border-radius:50%; display:flex; flex-direction:column; align-items:center; justify-content:center; background:#ffffff80; }
.score-ring .review-score { margin:0; font-size:34px; }
.score-ring > span { font-size:13px; color:#56705f; margin-top:6px; }
.interview-review > .card { padding:28px; border:1px solid #e1e8e3; border-radius:26px; box-shadow:none; }
.review-assessment:empty { display:none; }
.module-scores article { padding:16px; border-radius:14px; background:#f5f8f5; font-size:15px; }
.module-scores article p { margin:8px 0 0; color:#56705f; }
.review-module > h3 { color:#167151; font-size:15px; }
.review-turn h4 { font-size:16px; line-height:1.7; }
.answer-text { padding:18px; border-radius:14px; background:#f6f8f6; line-height:1.9; font-size:15px; }
@media(max-width:600px) { .review-hero { padding:24px; align-items:flex-start; flex-direction:column; }.review-introduction h2 { font-size:24px; }.score-ring { width:120px; height:120px; align-self:center; }.interview-review > .card { padding:22px; } }
.module-scores { display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:12px; }
.review-score { font-size:32px; font-weight:700; }
.review-score small { font-size:15px; font-weight:500; }
.review-turn { border-top:1px solid var(--line); margin-top:16px; padding-top:16px; }
.review-module + .review-module { border-top:1px solid var(--line); margin-top:18px; padding-top:12px; }
.review-module > h3 { margin:0; }
.answer-text { white-space:pre-wrap; overflow-wrap:anywhere; }
blockquote { margin-inline:0; padding-left:12px; border-left:3px solid var(--mint-line); overflow-wrap:anywhere; }
</style>
