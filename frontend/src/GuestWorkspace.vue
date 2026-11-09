<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { api, jobCategoryName } from './api'
import type { SharedJob } from './api'
import JobDetailPage from './JobDetailPage.vue'
const props = defineProps<{ section: string }>()
const emit = defineEmits<{ navigate: [section: string]; login: [reason: string] }>()
const features = [
  { key: 'resume', number: '01', title: '我的简历', text: '上传已有简历，或从教育、项目与经历开始填写。', action: '整理简历' },
  { key: 'recommend', number: '02', title: '岗位推荐', text: '发现真实岗位，按求职方向筛选值得投入的机会。', action: '浏览岗位' },
  { key: 'interview', number: '03', title: '模拟面试', text: '围绕个人经历与目标岗位，练习专业能力和表达。', action: '了解面试' },
  { key: 'jobs', number: '04', title: '目标岗位', text: '把感兴趣的岗位集中保存，为每个机会做好准备。', action: '查看目标岗位' },
  { key: 'diagnosis', number: '05', title: '简历诊断', text: '检查简历的表达、结构和经历证据，找到改进方向。', action: '了解诊断' },
  { key: 'materials', number: '06', title: '就业材料', text: '提取证书、协议及扫描件文字，对照原件核对。', action: '查看材料工具' },
]
const keyword = ref('')
const appliedKeyword = ref('')
const page = ref(1)
const total = ref(0)
const jobs = ref<SharedJob[]>([])
const selected = ref<SharedJob | null>(null)
const loading = ref(false)
const error = ref('')
let controller: AbortController | undefined
async function browse(reset = true) {
  if (reset) page.value = 1
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true; error.value = ''
  try {
    const data = await api<{ items: SharedJob[]; total: number }>(`/public/jobs?keyword=${encodeURIComponent(appliedKeyword.value)}&page=${page.value}`, { signal: request.signal })
    if (controller !== request) return
    jobs.value = data.items; total.value = data.total
  } catch (cause) {
    if (!request.signal.aborted) error.value = cause instanceof Error ? cause.message : '岗位加载失败'
  } finally { if (controller === request) loading.value = false }
}
function search() { appliedKeyword.value = keyword.value.trim(); void browse() }
watch(() => props.section, value => {
  selected.value = null
  if (value === 'recommend') void browse(false)
  else { controller?.abort(); loading.value = false }
}, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="guest-workspace">
    <template v-if="section === 'overview'">
      <section class="welcome-hero">
        <div class="welcome-copy"><span class="section-kicker">职途领航 · 从校园出发</span><h1>准备好，<br><em>奔赴下一站。</em></h1><p>整理简历，发现机会，练习面试。<br>让每一步求职准备，都有方向。</p><div class="actions"><button class="primary" @click="emit('navigate', 'recommend')">发现适合的岗位 →</button><button class="secondary" @click="emit('navigate', 'resume')">整理我的简历</button></div></div>
        <div class="dashboard-resume"><div class="dashboard-resume-header"><div><strong>我的简历</strong><small>记录你的教育、项目和专业技能</small></div><span class="pill">待添加</span></div><div v-for="label in ['教育经历', '项目经历', '工作 / 实习经历', '专业技能']" :key="label" class="dashboard-resume-section"><b>{{ label }}</b><p>尚未添加简历</p></div><button class="link" @click="emit('navigate', 'resume')">添加我的简历 →</button></div>
      </section>
      <div class="dashboard-strip"><span>简历准备</span><span>岗位探索</span><span>面试练习</span></div>
      <section class="guest-features" aria-label="求职准备"><header class="feature-heading"><span class="section-kicker">求职准备</span><h2>每一步，都有方向。</h2></header><div class="feature-grid"><article v-for="item in features.slice(0, 3)" :key="item.key" class="feature-tile"><span class="feature-number">{{ item.number }}</span><h3>{{ item.title }}</h3><p>{{ item.text }}</p><button class="link" @click="emit('navigate', item.key)">{{ item.action }} →</button></article></div></section>
      <section class="dashboard-interview"><div><span class="section-kicker">模拟面试</span><h2>先练习，<br>再从容开口。</h2><p>围绕项目、实习与岗位专业能力，练习表达。</p><button class="link" @click="emit('navigate', 'interview')">进入模拟面试 →</button></div><div class="dashboard-question"><div class="dashboard-question-title"><span class="journey-symbol">AI</span><strong>AI 面试官</strong></div><blockquote>请介绍一个你在项目中解决的关键问题。</blockquote><span class="dashboard-wave" aria-hidden="true">▁ ▃ ▅ ▂ ▆ ▃ ▁ ▄ ▂ ▅</span></div></section>
      <section class="guest-features" aria-label="更多功能"><header class="feature-heading"><span class="section-kicker">求职工具</span><h2>继续准备。</h2></header><div class="feature-grid"><article v-for="item in features.slice(3)" :key="item.key" class="feature-tile"><span class="feature-number">{{ item.number }}</span><h3>{{ item.title }}</h3><p>{{ item.text }}</p><button class="link" @click="emit('navigate', item.key)">{{ item.action }} →</button></article></div></section>
      <div class="planned-features"><span>更多成长方向</span><p>用户能力画像 · 研究生精准育人与就业</p><small>规划中</small></div>
    </template>

    <template v-else-if="section === 'recommend'">
      <JobDetailPage v-if="selected" :job="selected" @back="selected = null"><template #actions><button class="primary" @click="emit('login', '登录后可添加目标岗位')">添加为目标</button></template></JobDetailPage>
      <template v-else>
        <header class="heading"><div><span class="section-kicker">找到你的方向</span><h1>岗位推荐</h1></div></header>
        <section class="card guest-expectations"><div><h2>求职期望</h2><p>登录后保存求职期望，结合简历对岗位排序。</p></div><button class="secondary" @click="emit('login', '登录后可保存求职期望')">添加期望</button></section>
        <section aria-label="浏览岗位"><div class="heading"><h2>浏览岗位</h2><span class="muted">共 {{ total }} 个岗位</span></div><form class="guest-search" @submit.prevent="search"><input v-model="keyword" type="search" aria-label="搜索岗位" placeholder="搜索岗位、单位或 JD" maxlength="200"><button class="primary">查找岗位</button></form>
          <p v-if="error" role="alert">{{ error }} <button class="link" @click="browse(false)">重试</button></p><p v-if="loading" role="status">正在加载岗位…</p>
          <div v-else class="job-catalog-grid"><article v-for="job in jobs" :key="job.id" class="card job-catalog-card"><div class="catalog-identity"><span class="company-symbol">{{ job.company?.slice(0, 1) || '企' }}</span><span class="salary">{{ job.salary }}</span></div><h3>{{ job.title }}</h3><p class="company-name">{{ job.company }}</p><div class="job-tags"><span v-if="job.location">{{ job.location }}</span><span v-if="job.education">{{ job.education }}</span><span v-if="job.category && job.category !== 'unknown'">{{ jobCategoryName(job.category) }}</span></div><div class="card-footer"><button class="link" @click="selected = job">查看详细信息</button><button class="secondary" @click="emit('login', '登录后可添加目标岗位')">添加为目标</button></div></article></div>
          <div v-if="!loading && !jobs.length && !error" class="card empty">暂无符合条件的岗位。</div><div class="actions pagination"><button class="secondary" :disabled="loading || page <= 1" @click="page--; browse(false)">上一页</button><span>{{ page }} / {{ Math.max(1, Math.ceil(total / 12)) }}</span><button class="secondary" :disabled="loading || page * 12 >= total" @click="page++; browse(false)">下一页</button></div>
        </section>
      </template>
    </template>

    <template v-else>
      <header class="heading"><div><span class="section-kicker">求职成长工具</span><h1>{{ features.find(item => item.key === section)?.title || '个人记录' }}</h1><p>{{ features.find(item => item.key === section)?.text }}</p></div></header>
      <div v-if="section === 'resume'" class="guest-dual"><article class="card feature-action"><span class="feature-number">↑</span><h2>上传已有简历</h2><p>支持 PDF、Word、图片与文本文件。</p><button class="primary" @click="emit('login', '登录后可上传和保存简历')">上传简历</button></article><article class="card feature-action"><span class="feature-number">＋</span><h2>没有简历？自己填写</h2><p>从个人信息、教育和项目经历开始。</p><button class="secondary" @click="emit('login', '登录后可填写和保存简历')">立即填写</button></article></div>
      <section v-else-if="section === 'interview'" class="card guest-interview"><div class="interview-intro"><span class="interview-avatar">AI</span><h2>面试准备</h2><p>围绕简历、项目与岗位专业能力动态提问。</p><div class="job-tags"><span>实时语音</span><span>项目深挖</span><span>面试复盘</span></div></div><div><label>简历版本<button class="guest-select" @click="emit('login', '登录后可选择个人简历')">选择已保存的简历 <span>⌄</span></button></label><label>目标岗位<button class="guest-select" @click="emit('login', '登录后可选择目标岗位')">选择目标岗位 <span>⌄</span></button></label><div class="actions"><button class="primary" @click="emit('login', '登录后可开始模拟面试')">开始面试</button><button class="secondary" @click="emit('login', '登录后可查看面试历史记录')">历史记录</button></div></div></section>
      <section v-else-if="section === 'diagnosis'" class="card feature-action"><span class="feature-number">↗</span><h2>让经历表达得更清楚</h2><p>根据简历内容检查表达、结构与证据，不需要选择岗位。</p><div class="actions"><button class="primary" @click="emit('login', '登录后可选择简历并开始诊断')">选择简历并诊断</button><button class="secondary" @click="emit('login', '登录后可查看诊断记录')">诊断记录</button></div></section>
      <section v-else-if="section === 'materials'" class="card feature-action"><span class="feature-number">▤</span><h2>就业材料识别</h2><label>上传材料类型<select><option>证书</option><option>协议</option><option>其他</option></select></label><p>识别文字后对照原件核对；识别结果不代表材料真伪。</p><button class="primary" @click="emit('login', '登录后可上传和保存就业材料')">上传材料</button></section>
      <section v-else class="card feature-action"><span class="feature-number">☆</span><h2>为感兴趣的机会做好准备</h2><p>登录后查看你保存的目标岗位。</p><div class="actions"><button class="primary" @click="emit('login', '登录后可查看个人目标岗位')">查看我的目标岗位</button><button class="secondary" @click="emit('navigate', 'recommend')">先浏览岗位</button></div></section>
    </template>
  </div>
</template>
