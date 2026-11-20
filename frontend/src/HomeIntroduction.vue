<script setup lang="ts">
defineProps<{ name?: string }>()
const emit = defineEmits<{ navigate: [section: string] }>()
</script>

<template>
  <div class="home-introduction">
    <span class="home-eyebrow"><i aria-hidden="true"></i>职途领航 · 求职成长平台</span>
    <h1>让求职的每一步，<br>更清晰一点。</h1>
    <p>整理简历，发现机会，练习面试。<br>把下一份工作的准备，放在同一个地方。</p>
    <div class="home-introduction-actions"><button class="primary" type="button" @click="emit('navigate', 'recommend')">发现适合的岗位 →</button><button class="secondary" type="button" @click="emit('navigate', 'resume')">查看我的简历</button></div>
    <div class="home-introduction-note"><span aria-hidden="true">{{ name?.slice(0, 1) || '↗' }}</span><small>从校园经历，到职业的第一步。</small></div>
  </div>
</template>

<style scoped>
.home-introduction { display:flex; flex-direction:column; align-items:flex-start; align-self:center; text-align:left; min-width:0; }
.home-eyebrow { display:flex; align-items:center; gap:10px; margin-bottom:28px; font-size:15px; color:var(--muted); }
.home-eyebrow i { width:8px; height:8px; border-radius:50%; background:var(--focus); flex-shrink:0; }
.home-introduction h1 { margin:0; font-size:clamp(38px,3.8vw,64px); line-height:1.18; letter-spacing:-.045em; font-weight:800; }
.home-introduction p { color:var(--body); font-size:18px; line-height:1.9; margin:28px 0 34px; }
.home-introduction-actions { display:flex; flex-wrap:wrap; gap:14px; }
.home-introduction-actions button { min-height:54px; padding:12px 24px; font-size:16px; }
.home-introduction-note { display:flex; align-items:center; gap:12px; margin-top:32px; color:var(--muted); }
.home-introduction-note > span { display:grid; place-items:center; width:36px; height:36px; border-radius:50%; background:var(--mint-wash); border:1px solid var(--mint-line); color:var(--accent-ink); font-size:15px; }
.home-introduction-note small { font-size:15px; }
@media(max-width:760px) { .home-eyebrow { margin-bottom:22px; }.home-introduction h1 { font-size:38px; }.home-introduction p { font-size:15px; margin:22px 0 26px; }.home-introduction-actions { gap:10px; }.home-introduction-actions button { padding:10px 16px; min-height:48px; font-size:15px; }.home-introduction-note { margin-top:24px; } }
</style>
