<script setup lang="ts">
defineProps<{ targetCount?: number }>()
const emit = defineEmits<{ navigate: [section: string] }>()
const steps = [
  { title: '完善简历', detail: '梳理经历，找到能证明能力的细节。', action: '打开我的简历', section: 'resume' },
  { title: '发现岗位', detail: '按城市和方向筛选感兴趣的机会。', action: '浏览推荐岗位', section: 'recommend' },
  { title: '准备面试', detail: '围绕项目与岗位能力练习表达。', action: '开始模拟面试', section: 'interview' },
]
</script>

<template>
  <section class="preparation" aria-label="求职准备步骤">
    <header class="preparation-heading"><div><span>求职准备</span><h2>每一步，都有方向。</h2><p>按自己的节奏完成准备。</p></div><span v-if="targetCount !== undefined" class="target-count">{{ targetCount }} 个目标岗位</span></header>
    <ol class="preparation-grid"><li v-for="(step, index) in steps" :key="step.section"><span class="preparation-number" aria-hidden="true">0{{ index + 1 }}</span><h3>{{ step.title }}</h3><p>{{ step.detail }}</p><button type="button" class="link" @click="emit('navigate', step.section)">{{ step.action }} →</button></li></ol>
  </section>
</template>

<style scoped>
.preparation { margin-top: 64px; }
.preparation-heading { display: flex; justify-content: space-between; align-items: end; gap: 24px; margin-bottom: 36px; }
.preparation-heading > div > span { font-size: 15px; font-weight: 600; }
.preparation-heading h2 { font-size: clamp(30px, 3.1vw, 48px); line-height: 1.2; margin: 20px 0 10px; }
.preparation-heading p { margin: 0; color: var(--muted); font-size: 17px; }
.target-count { background: var(--mint-wash); border-radius: 24px; padding: 8px 16px; font-size: 15px; white-space: nowrap; }
.preparation-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 24px; margin: 0; padding: 0; list-style: none; }
.preparation-grid li { display: flex; flex-direction: column; align-items: start; padding: 30px; min-height: 276px; border: 1px solid var(--line); border-radius: 30px 30px 30px 4px; background: #fff; }
.preparation-number { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; background: var(--mint); color: var(--ink); font-size: 16px; font-weight: 700; margin-bottom: 24px; }
.preparation-grid h3 { margin: 0 0 10px; font-size: 25px; line-height: 1.3; }
.preparation-grid p { margin: 0 0 24px; font-size: 16px; line-height: 1.7; color: var(--muted); }
.preparation-grid .link { margin-top: auto; font-size: 18px; font-weight: 700; min-height: 44px; text-align: left; }
@media(max-width:760px) { .preparation { margin-top: 40px; }.preparation-heading { flex-wrap: wrap; margin-bottom: 24px; }.preparation-grid { grid-template-columns: 1fr; gap: 18px; }.preparation-grid li { min-height: 250px; padding: 26px; } }
</style>
