<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { api } from './api'
import type { SharedJob } from './api'
import JobDetailPage from './JobDetailPage.vue'
import PreparationCards from './PreparationCards.vue'
import ResumePaper from './ResumePaper.vue'
import HomeIntroduction from './HomeIntroduction.vue'
import JobCatalogCard from './JobCatalogCard.vue'
import StyledSelect from './StyledSelect.vue'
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
const materialType = ref('certificate')
const materialOptions = [{ value: 'certificate', label: '证书' }, { value: 'agreement', label: '协议' }, { value: 'other', label: '其他' }]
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
  <div class="guest-workspace" :class="{ 'job-explorer': section === 'recommend' }">
    <template v-if="section === 'overview'">
      <section class="welcome-hero">
        <HomeIntroduction @navigate="emit('navigate', $event)" />
        <div class="dashboard-resume-stack"><div class="dashboard-resume"><ResumePaper name="我的简历" /><footer class="resume-stack-footer"><span>我的简历 · 待添加</span><button class="link" @click="emit('navigate', 'resume')">准备好，向前一步 ↗</button></footer></div></div>
      </section>
      <div class="dashboard-strip"><span>简历准备</span><span>岗位探索</span><span>面试练习</span></div>
      <PreparationCards @navigate="emit('navigate', $event)" />
      <section class="dashboard-interview"><div><span class="section-kicker">模拟面试</span><h2>先练习，<br>再从容开口。</h2><p>围绕项目、实习与岗位专业能力，练习表达。</p><button class="link" @click="emit('navigate', 'interview')">进入模拟面试 →</button></div><div class="dashboard-question"><div class="dashboard-question-title"><span class="journey-symbol">AI</span><strong>AI 面试官</strong></div><blockquote>请介绍一个你在项目中解决的关键问题。</blockquote><span class="dashboard-wave" aria-hidden="true">▁ ▃ ▅ ▂ ▆ ▃ ▁ ▄ ▂ ▅</span></div></section>
      <section class="guest-features" aria-label="更多功能"><header class="feature-heading"><span class="section-kicker">求职工具</span><h2>继续准备。</h2></header><div class="feature-grid"><article v-for="item in features.slice(3)" :key="item.key" class="feature-tile"><span class="feature-number">{{ item.number }}</span><h3>{{ item.title }}</h3><p>{{ item.text }}</p><button class="link" @click="emit('navigate', item.key)">{{ item.action }} →</button></article></div></section>
      <div class="planned-features"><span>更多成长方向</span><p>用户能力画像 · 研究生精准育人与就业</p><small>规划中</small></div>
    </template>

    <template v-else-if="section === 'recommend'">
      <JobDetailPage v-if="selected" :job="selected" @back="selected = null"><template #actions><button class="primary" @click="emit('login', '登录后可添加目标岗位')">添加为目标</button></template></JobDetailPage>
      <template v-else>
        <header class="explorer-hero"><span class="section-kicker">发现机会 / FIND YOUR NEXT</span><h1>好机会，与你更近一步。</h1><p>直接找岗位，也可以带着你的期望和经历来。</p></header>
        <div class="explorer-tools"><section class="tool-panel"><div class="section-heading"><h2>求职期望</h2><button class="secondary" @click="emit('login', '登录后可保存求职期望')">添加期望</button></div><p class="empty">请上传求职期望</p></section><section class="tool-panel"><div class="section-heading"><h2>根据简历匹配</h2></div><div class="resume-summary"><strong>选择一份简历</strong></div><div class="resume-choice"><button class="secondary" @click="emit('login', '登录后可选择个人简历')">选择已保存的简历</button><button class="primary" @click="emit('login', '登录后可根据简历匹配岗位')">开始匹配</button></div></section></div>
        <form class="explorer-search" role="search" aria-label="岗位查找" @submit.prevent="search"><input v-model="keyword" type="search" aria-label="搜索岗位" placeholder="输入岗位、公司或 JD 关键词" maxlength="200"><button class="primary">查找岗位</button></form>
        <section aria-label="浏览岗位"><div class="section-heading"><h2>浏览岗位</h2><small>共 {{ total }} 个岗位</small></div>
          <p v-if="error" role="alert">{{ error }} <button class="link" @click="browse(false)">重试</button></p><p v-if="loading" role="status">正在加载岗位…</p>
          <div v-else class="job-catalog-grid"><JobCatalogCard v-for="job in jobs" :key="job.id" :job="job" @details="selected = job" @add="emit('login', '登录后可添加目标岗位')" /></div>
          <div v-if="!loading && !jobs.length && !error" class="card empty">暂无符合条件的岗位。</div><div class="actions pagination"><button class="secondary" :disabled="loading || page <= 1" @click="page--; browse(false)">上一页</button><span>{{ page }} / {{ Math.max(1, Math.ceil(total / 12)) }}</span><button class="secondary" :disabled="loading || page * 12 >= total" @click="page++; browse(false)">下一页</button></div>
        </section>
      </template>
    </template>

    <template v-else>
      <header class="heading"><div><span class="section-kicker">求职成长工具</span><h1>{{ features.find(item => item.key === section)?.title || '个人记录' }}</h1><p>{{ features.find(item => item.key === section)?.text }}</p></div></header>
      <div v-if="section === 'resume'" class="guest-dual"><article class="card feature-action"><span class="feature-number">↑</span><h2>上传已有简历</h2><p>支持 PDF、Word、图片与文本文件。</p><button class="primary" @click="emit('login', '登录后可上传和保存简历')">上传简历</button></article><article class="card feature-action"><span class="feature-number">＋</span><h2>没有简历？自己填写</h2><p>从个人信息、教育和项目经历开始。</p><button class="secondary" @click="emit('login', '登录后可填写和保存简历')">立即填写</button></article></div>
      <section v-else-if="section === 'interview'" class="card guest-interview"><div class="interview-intro"><span class="interview-avatar">AI</span><h2>面试准备</h2><p>围绕简历、项目与岗位专业能力动态提问。</p><div class="job-tags"><span>实时语音</span><span>项目深挖</span><span>面试复盘</span></div></div><div><label>简历版本<button class="guest-select" @click="emit('login', '登录后可选择个人简历')">选择已保存的简历 <span>⌄</span></button></label><label>目标岗位<button class="guest-select" @click="emit('login', '登录后可选择目标岗位')">选择目标岗位 <span>⌄</span></button></label><div class="actions"><button class="primary" @click="emit('login', '登录后可开始模拟面试')">开始面试</button><button class="secondary" @click="emit('login', '登录后可查看面试历史记录')">历史记录</button></div></div></section>
      <section v-else-if="section === 'diagnosis'" class="card feature-action"><span class="feature-number">↗</span><h2>让经历表达得更清楚</h2><p>根据简历内容检查表达、结构与证据，不需要选择岗位。</p><div class="actions"><button class="primary" @click="emit('login', '登录后可选择简历并开始诊断')">选择简历并诊断</button><button class="secondary" @click="emit('login', '登录后可查看诊断记录')">诊断记录</button></div></section>
      <section v-else-if="section === 'materials'" class="card feature-action"><span class="feature-number">▤</span><h2>就业材料识别</h2><label>上传材料类型<StyledSelect v-model="materialType" label="上传材料类型" :options="materialOptions" /></label><p>识别文字后对照原件核对；识别结果不代表材料真伪。</p><button class="primary" @click="emit('login', '登录后可上传和保存就业材料')">上传材料</button></section>
      <section v-else class="card feature-action"><span class="feature-number">☆</span><h2>为感兴趣的机会做好准备</h2><p>登录后查看你保存的目标岗位。</p><div class="actions"><button class="primary" @click="emit('login', '登录后可查看个人目标岗位')">查看我的目标岗位</button><button class="secondary" @click="emit('navigate', 'recommend')">先浏览岗位</button></div></section>
    </template>
  </div>
</template>
