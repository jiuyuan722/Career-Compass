<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from 'vue'
import { api, json, streamRecommendations } from './api'
import { careerDirectionPositions, careerDirectionIntroduction } from './careerProfileSearch'
import JobMatchDetailPage from './JobMatchDetailPage.vue'
import JobCatalogCard from './JobCatalogCard.vue'
import type { Recommendation, JobMatchDetail, SharedJob, Job, CareerProfileFinding, ResumeContent, Version } from './api'
import ProcessingIndicator from './ProcessingIndicator.vue'

const props = defineProps<{
  version?: Version
  draftContent?: ResumeContent
  labelledBy: string
  disabled: boolean
  modelConfigured: boolean
  generate: (versionId: string) => Promise<void>
}>()

const selectedDirection = ref<CareerProfileFinding | null>(null)
const emit = defineEmits<{ matchResume: [versionId: string]; targetAdded: [job: Job] }>()
const referenceJobs = ref<Recommendation['jobs']>([])
const matchingResultId = ref('')
const matchDetail = ref<JobMatchDetail | null>(null)
const detailLoading = ref(false)
const jobsLoading = ref(false)
const jobsError = ref('')
const addedJobs = ref<string[]>([])
const addingJob = ref('')
let jobsRequest: AbortController | undefined
onUnmounted(() => jobsRequest?.abort())
watch(() => selectedDirection.value, async direction => {
  jobsRequest?.abort()
  referenceJobs.value = []; matchingResultId.value = ''; matchDetail.value = null; jobsError.value = ''; jobsLoading.value = false
  if (!direction || !props.version || !saved.value) return
  const controller = new AbortController(); jobsRequest = controller; jobsLoading.value = true
  try {
    const result = await streamRecommendations({
      ...json('POST', { resume_version_id: props.version.id, positions: careerDirectionPositions(direction.title), keyword: '' }),
      signal: controller.signal,
    }, () => {})
    if (controller.signal.aborted) return
    matchingResultId.value = result.id
    referenceJobs.value = [...result.jobs].sort((a, b) => b.priority_score - a.priority_score).slice(0, 3)
  } catch (cause) { if (!controller.signal.aborted) jobsError.value = cause instanceof Error ? cause.message : '岗位匹配失败' }
  finally { if (!controller.signal.aborted) jobsLoading.value = false }
})
async function openReferenceMatch(jobId: string) {
  if (!matchingResultId.value || detailLoading.value) return
  detailLoading.value = true; jobsError.value = ''
  try { matchDetail.value = await api<JobMatchDetail>(`/job-matching/${matchingResultId.value}/jobs/${jobId}`) }
  catch (cause) { jobsError.value = cause instanceof Error ? cause.message : '匹配详情加载失败' }
  finally { detailLoading.value = false }
}
async function addReferenceJob(job: SharedJob) {
  if (addingJob.value || addedJobs.value.includes(job.id)) return
  addingJob.value = job.id; jobsError.value = ''
  try { const added = await api<Job>(`/shared-jobs/${job.id}/target`, json('POST')); addedJobs.value.push(job.id); emit('targetAdded', added) }
  catch (cause) { jobsError.value = cause instanceof Error ? cause.message : '添加失败' }
  finally { addingJob.value = '' }
}

const content = computed(() => props.version?.content ?? props.draftContent)
const skills = computed(() => [...new Set((content.value?.skills ?? [])
  .map(entry => entry.title?.trim() || entry.description?.trim()).filter(Boolean))].slice(0, 8))
const education = computed(() => (content.value?.education ?? [])
  .map(entry => [entry.organization, entry.major, entry.degree].filter(Boolean).join(' · ') || entry.title || entry.description)
  .filter(Boolean).slice(0, 2))
const experiences = computed(() => [
  ...(content.value?.projects ?? []).map(entry => ({ section: '项目', title: entry.title || entry.description, detail: entry.role }))
    .filter(entry => entry.title?.trim()).slice(0, 2),
  ...(content.value?.work ?? []).map(entry => ({ section: '工作 / 实习', title: entry.role || entry.title || entry.organization || entry.description, detail: entry.role || entry.title ? entry.organization : '' }))
    .filter(entry => entry.title?.trim()).slice(0, 2),
])
const hasFacts = computed(() => skills.value.length || education.value.length || experiences.value.length)
const profile = computed(() => props.version?.career_profile)
const directionOverview = computed(() => {
  if (!selectedDirection.value) return ''
  return careerDirectionIntroduction(selectedDirection.value.title) || referenceJobs.value
    .flatMap(entry => entry.job.card_summary?.duties.map(point => point.text) || [])
    .filter((text, index, all) => all.indexOf(text) === index).slice(0, 3).join('；')
})
const saved = computed(() => props.version?.status === 'confirmed')
const loading = ref(false)
const error = ref('')

async function generateProfile() {
  if (!props.version || !saved.value || props.disabled || !props.modelConfigured || loading.value) return
  loading.value = true
  error.value = ''
  try {
    await props.generate(props.version.id)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'AI 画像生成失败，请重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="career-profile" :aria-labelledby="labelledBy" :aria-busy="loading">
    <JobMatchDetailPage v-if="matchDetail" :detail="matchDetail" @back="matchDetail = null" />
    <template v-else>
    <header v-if="profile && !selectedDirection" class="profile-hero">
      <div>
        <p class="profile-kicker">能力画像</p>
        <h2>{{ profile.strengths[0]?.title || '从经历中发现你的能力优势' }}</h2>
        <p v-if="profile.strengths[0]?.reason" class="profile-hero-copy">{{ profile.strengths[0].reason }}</p>
        <ul class="profile-skills hero-tags"><li v-for="item in profile.strengths" :key="item.title">{{ item.title }}</li></ul>
      </div>
      <button v-if="saved && modelConfigured" type="button" class="secondary profile-regenerate" :disabled="disabled || loading" @click="generateProfile">{{ loading ? '正在生成…' : '重新生成' }}</button>
    </header>
    <ProcessingIndicator v-if="loading" label="正在生成 AI 画像" />
    <p v-if="error" class="profile-error" role="alert">{{ error }}</p>
    <div class="profile-layout" :class="{ 'showing-direction': selectedDirection }">
      <aside class="profile-facts">
        <h2>简历概要</h2>
        <template v-if="hasFacts">
          <div v-if="education.length"><h3>教育背景</h3><ul><li v-for="(item, index) in education" :key="index">{{ item }}</li></ul></div>
          <div v-if="skills.length"><h3>专业技能</h3><ul class="profile-skills"><li v-for="skill in skills" :key="skill">{{ skill }}</li></ul></div>
          <div v-if="experiences.length"><h3>代表经历</h3><ul class="profile-experience"><li v-for="(item, index) in experiences" :key="index"><span>{{ item.section }}</span><strong>{{ item.title }}</strong><small v-if="item.detail">{{ item.detail }}</small></li></ul></div>
        </template>
        <p v-else class="profile-note">补充技能、教育或经历后，这里会展示简历概要。</p>
      </aside>
      <div class="profile-content">
        <template v-if="profile">
          <section v-if="selectedDirection" class="profile-card profile-direction-detail" aria-label="职业方向详情">
            <button type="button" class="profile-text-button" aria-label="返回能力画像" @click="selectedDirection = null">← 返回能力画像</button>
            <div class="profile-direction-introduction">
              <div class="profile-direction-title"><span class="profile-direction-kicker">职业方向</span><h2>{{ selectedDirection.title }}</h2></div>
              <div class="profile-direction-explanation">
                <section v-if="directionOverview"><span class="profile-intro-index" aria-hidden="true">01</span><div><h3>这份工作，解决什么问题</h3><p>{{ directionOverview }}</p></div></section>
                <section><span class="profile-intro-index" aria-hidden="true">{{ directionOverview ? '02' : '01' }}</span><div><h3>你的经历，如何用在这里</h3><p>{{ selectedDirection.reason }}</p><p v-if="selectedDirection.quote" class="profile-intro-practice">你的{{ selectedDirection.source || '简历' }}中提到“{{ selectedDirection.quote }}”</p></div></section>
              </div>
            </div>
            <section class="profile-reference-jobs job-explorer" aria-label="对应岗位参考">
              <div class="profile-reference-heading"><h3>对应岗位参考</h3><button v-if="version && saved" type="button" class="profile-text-button" @click="emit('matchResume', version.id)">使用当前简历匹配</button></div>
              <ProcessingIndicator v-if="jobsLoading" label="正在匹配该方向的岗位" />
              <p v-if="jobsError" class="profile-error" role="alert">{{ jobsError }}</p>
              <p v-if="!jobsLoading && !jobsError && !referenceJobs.length" class="profile-note">暂未找到该方向的在招岗位，试试使用当前简历匹配。</p>
              <div v-if="referenceJobs.length" class="job-catalog-grid"><JobCatalogCard v-for="entry in referenceJobs" :key="entry.job.id" :job="entry.job" :match="entry" :added="addedJobs.includes(entry.job.id)" :adding="addingJob === entry.job.id" @add="addReferenceJob(entry.job)" @view-target="emit('matchResume', version!.id)" @match-details="openReferenceMatch(entry.job.id)" /></div>
            </section>
          </section>
          <template v-else>
            <section class="profile-card"><h2>你的能力优势</h2><p v-if="!profile.strengths.length" class="profile-note">简历中的可用依据不足。</p><ul v-else class="profile-strengths" :style="{ '--strength-count': Math.min(profile.strengths.length, 3) }"><li v-for="(item,index) in profile.strengths" :key="item.title"><span class="profile-number">{{ String(index + 1).padStart(2, '0') }}</span><h3>{{ item.title }}</h3><p>{{ item.reason }}</p></li></ul></section>
            <section class="profile-card"><h2>值得探索的职业方向</h2><p v-if="!profile.directions.length" class="profile-note">简历中的可用依据不足。</p><ul v-else class="profile-directions"><li v-for="(item,index) in profile.directions" :key="item.title"><span class="profile-number">{{ String(index + 1).padStart(2, '0') }}</span><h3>{{ item.title }}</h3><p>{{ item.reason }}</p><button type="button" class="profile-text-button" :aria-label="`查看${item.title}方向详情`" @click="selectedDirection = item">查看详情</button></li></ul></section>
          </template>
        </template>
        <section v-else class="profile-card profile-empty"><h2>能力分析</h2><p v-if="!saved" class="profile-note">保存当前简历后，即可生成 AI 画像。</p><p v-else-if="!modelConfigured" class="profile-note">AI 画像暂不可用。</p><button v-else-if="!loading" type="button" class="primary" :disabled="disabled" @click="generateProfile">{{ error ? '重试生成 AI 画像' : '生成 AI 画像' }}</button></section>
      </div>
    </div>
    </template>
  </section>
</template>

<style scoped>
.profile-direction-introduction{display:grid;grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr);gap:64px;padding:8px 0 5px}.profile-direction-title{min-width:0;padding:6px 26px 0 0}.profile-direction-kicker{display:block;font-size:13px;letter-spacing:2px;color:var(--muted);margin-bottom:12px}.profile-direction-detail .profile-direction-title h2{font-size:33px;line-height:1.5;letter-spacing:-.7px;max-width:390px}.profile-direction-explanation{min-width:0;border-left:1px solid var(--line);padding-left:35px}.profile-direction-explanation section{display:grid;grid-template-columns:30px minmax(0,1fr);gap:16px}.profile-direction-explanation section+section{border-top:1px solid var(--line);margin-top:23px;padding-top:23px}.profile-intro-index{font:13px/1.8 monospace;color:#98aaa0;padding-top:1px}.profile-direction-explanation h3{font-size:15px}.profile-direction-explanation p{font-size:15px;line-height:1.95;color:var(--body);margin-top:11px;overflow-wrap:anywhere}.profile-direction-explanation .profile-intro-practice{font-size:13px;color:var(--muted)}@media(max-width:900px){.profile-direction-introduction{grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:28px}.profile-direction-detail .profile-direction-title h2{font-size:27px}.profile-direction-explanation{padding-left:24px}}@media(max-width:720px){.profile-direction-introduction{grid-template-columns:1fr;gap:25px}.profile-direction-title{padding:0}.profile-direction-detail .profile-direction-title h2{font-size:26px}.profile-direction-explanation{border-left:0;padding:0}.profile-direction-explanation section{grid-template-columns:24px minmax(0,1fr);gap:10px}}


.profile-reference-jobs{margin-top:28px;padding-top:24px;border-top:1px solid var(--line)}.profile-reference-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:18px}.showing-direction{grid-template-columns:1fr!important}.showing-direction>.profile-facts{display:none}.profile-reference-jobs :deep(.job-catalog-grid){grid-template-columns:repeat(3,minmax(0,1fr))}.profile-reference-jobs :deep(.job-card-heading h3){font-size:17px}.profile-reference-jobs :deep(.job-catalog-card p){margin:0}.profile-reference-jobs :deep(.job-card-heading){align-items:start}@media(max-width:1000px){.profile-reference-jobs :deep(.job-catalog-grid){grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:650px){.profile-reference-jobs :deep(.job-catalog-grid){grid-template-columns:1fr}}

.career-profile{min-width:0;overflow-wrap:anywhere;color:var(--ink,#15231f)}
.career-profile h2,.career-profile h3,.career-profile p{margin:0}.career-profile h2{font-size:20px;line-height:1.5}.career-profile h3{font-size:15px;line-height:1.6}.career-profile ul{list-style:none;margin:0;padding:0}
.profile-hero{display:flex;justify-content:space-between;align-items:center;gap:28px;background:#eaffe8;border:1px solid #dcefdc;border-radius:24px;padding:30px 34px;margin-bottom:26px}.profile-hero h2{font-size:26px}.profile-kicker{font-size:13px;color:#64816c;margin-bottom:10px!important}.profile-hero-copy{max-width:780px;line-height:1.9;font-size:15px;color:#566c5e;margin-top:10px!important}.profile-regenerate{flex-shrink:0}
.profile-layout{display:grid;grid-template-columns:240px minmax(0,1fr);gap:28px;align-items:start}.profile-facts{padding:22px 16px;display:grid;gap:24px}.profile-facts h2{font-size:17px}.profile-facts h3{font-size:13px;color:var(--muted);font-weight:500;margin-bottom:10px}.profile-facts li{font-size:15px;line-height:1.8;color:var(--body,#52675a)}.career-profile .profile-skills{display:flex;flex-wrap:wrap;gap:7px}.profile-skills li{padding:4px 10px;background:#eff5f0;border-radius:7px;font-size:13px;max-width:100%;color:#506859}.career-profile .hero-tags{margin-top:18px}.profile-experience li+li{margin-top:17px}.profile-experience span,.profile-experience small{display:block;color:var(--muted);font-size:13px}.profile-experience strong{font-size:15px;font-weight:600}
.profile-content{display:grid;gap:24px;min-width:0}.profile-card{border:1px solid var(--line,#e4eae6);border-radius:24px;padding:28px;background:white;min-width:0}.career-profile .profile-strengths{display:grid;grid-template-columns:repeat(var(--strength-count,3),minmax(0,1fr));gap:24px;margin-top:24px}.profile-strengths li{padding-right:22px;border-right:1px solid var(--line,#e4eae6)}.profile-strengths li:last-child{border:0;padding-right:0}.profile-number{font:13px/1.6 monospace;color:#8b9e91}.profile-strengths h3{margin-top:13px}.profile-strengths p,.profile-directions p{font-size:15px;line-height:1.9;color:var(--body,#637368);margin-top:8px}.career-profile .profile-directions{margin-top:20px}.profile-directions li{display:grid;grid-template-columns:26px minmax(90px,.55fr) minmax(0,1fr) 76px;gap:14px;align-items:center;border-top:1px solid var(--line,#e4eae6);padding:22px 0}.profile-directions li:last-child{padding-bottom:0}.profile-directions p{margin:0}.profile-text-button{padding:6px 0;border:0;background:transparent;color:#34845c;font-size:13px;font-weight:600;white-space:nowrap;border-radius:4px;cursor:pointer}.profile-text-button:focus-visible{outline:2px solid #218d5e;outline-offset:4px}.profile-empty{display:grid;gap:20px;justify-items:start}.profile-note{font-size:15px;color:var(--muted);line-height:1.8}.profile-card>h2+.profile-note{margin-top:16px}.career-profile .profile-error{color:#a33532;margin-bottom:18px}.profile-direction-detail>.profile-text-button{margin-bottom:24px}.profile-direction-detail h2{font-size:28px}.career-profile .profile-detail-reason{margin-top:16px;font-size:15px;line-height:1.9;color:var(--body)}.profile-direction-evidence{border-top:1px solid var(--line);padding-top:24px;margin-top:28px}.profile-direction-evidence h3{margin-bottom:12px}.profile-direction-evidence blockquote{margin:12px 0 0;padding:16px 20px;background:#f4f8f4;border-radius:12px;font-size:15px;color:var(--body);line-height:1.9}
@media(max-width:1100px){.profile-layout{grid-template-columns:200px minmax(0,1fr);gap:20px}.career-profile .profile-strengths{grid-template-columns:1fr;gap:20px}.profile-strengths li{border-right:0;border-bottom:1px solid var(--line);padding:0 0 20px}.profile-directions li{grid-template-columns:22px 1fr 76px}.profile-directions p{grid-column:2;grid-row:2}.profile-directions button{grid-column:3;grid-row:1}}
@media(max-width:720px){.profile-hero{padding:24px;align-items:start;flex-direction:column;gap:20px}.profile-hero h2{font-size:23px}.profile-layout{grid-template-columns:1fr;gap:18px}.profile-facts{padding:4px;gap:18px}.profile-card{padding:22px}.profile-directions li{gap:10px}.profile-content{gap:18px}}
</style>
