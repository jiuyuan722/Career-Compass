<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, jobCategoryName, json, streamRecommendations } from "./api";
import type {
  ExpectationFilters,
  FilterOptions,
  Job,
  JobExpectation,
  Recommendation,
  Resume,
  SharedJob,
} from "./api";
import SearchMultiSelect from "./SearchMultiSelect.vue";
import JobDetailPage from "./JobDetailPage.vue";
import JobCatalogCard from './JobCatalogCard.vue';
import StyledSelect from './StyledSelect.vue';
import ProcessingIndicator from './ProcessingIndicator.vue';
import JobMatchDetailPage from './JobMatchDetailPage.vue';
import type { JobMatchDetail } from './api';

const props = defineProps<{
  initialExpectationId?: string;
  resumes: Resume[];
  versionId: string;
  enabled: boolean;
  jobs: SharedJob[];
  targets: Job[];
}>();
const emit = defineEmits<{
  chooseVersion: [id: string];
  targetAdded: [job: Job];
  viewTarget: [id: string];
  matchTarget: [job: Job];
  removeTarget: [job: Job];
}>();
const defaults = (): ExpectationFilters => ({
  locations: [],
  positions: [],
  categories: [],
  industries: [],
  job_functions: [],
  majors: [],
  education: "",
  min_salary: 0,
  published_days: 0,
});
const expectations = ref<JobExpectation[]>([]);
const options = ref<FilterOptions>({
  locations: [],
  positions: [],
  industries: [],
  job_functions: [],
  majors: [],
});
const loading = ref(true);
const initializationFailed = ref(false);
const error = ref("");
const notice = ref("");
const activeId = ref("");
const keyword = ref("");
const appliedKeyword = ref("");
const appliedVersion = ref("");
const editing = ref(false);
const editId = ref("");
const editRevision = ref<number>();
const draft = ref(defaults());
const saving = ref(false);
const deleting = ref(false);
const confirmDelete = ref(false);
const searchMode = ref<"search" | "match" | null>(null);
const searching = computed(() => searchMode.value !== null);
const searched = ref(false);
const result = ref<Recommendation | null>(null);
const matchDetail = ref<JobMatchDetail | null>(null);
const filteredJobs = ref<SharedJob[]>([]);
const adding = ref<string[]>([]);
const page = ref(1);
const showingTargets = ref(false);
const matching = ref(false);
const draftVersion = ref(props.versionId);
watch(() => props.versionId, value => { draftVersion.value = value; });
const selectedResume = computed(() => props.resumes.flatMap(resume => resume.versions).find(version => version.id === draftVersion.value));
watch(() => [props.versionId, selectedResume.value?.text], () => {
  result.value = null;
  matchDetail.value = null;
});

const resumeOptions = computed(() => props.resumes.flatMap(resume => resume.versions.filter(version => version.status === 'confirmed').map(version => ({ value: version.id, label: version.name, group: resume.name }))));
const ready = computed(() =>
  props.resumes.some((resume) =>
    resume.versions.some(
      (version) =>
        version.id === draftVersion.value && version.status === "confirmed",
    ),
  ),
);
const sortVersion = computed(() => (matching.value && ready.value ? draftVersion.value : ""));
const activeExpectation = computed(() =>
  expectations.value.find((item) => item.id === activeId.value),
);
const positionOptions = computed(
  () => options.value.roles || options.value.positions,
);
const positionName = (value: string) =>
  positionOptions.value.find((option) => option.value === value)?.label ||
  value;
const label = (item: JobExpectation) =>
  item.filters.positions.map(positionName).join(" / ") || "岗位不限";
function overview(item: JobExpectation) {
  const f = item.filters;
  return [
    `城市：${f.locations.join("、") || "不限"}`,
    `工作性质：${f.categories.map(jobCategoryName).join("、") || "不限"}`,
    `本人学历：${f.education || "不限"}`,
    `最低月薪：${f.min_salary ? `${f.min_salary.toLocaleString()} 元/月` : "不限"}`,
    ...(f.industries.length ? [`行业：${f.industries.join("、")}`] : []),
    ...(f.majors.length ? [`专业：${f.majors.join("、")}`] : []),
    ...(f.job_functions.length
      ? [`已有职能条件：${f.job_functions.join("、")}`]
      : []),
  ];
}
const cityOptions = computed(() => {
  const present = new Set(
    options.value.locations.map((option) => option.value),
  );
  return [
    ...options.value.locations,
    ...[
      "郑州",
      "北京",
      "上海",
      "广州",
      "深圳",
      "杭州",
      "南京",
      "武汉",
      "成都",
      "西安",
    ]
      .filter((value) => !present.has(value))
      .map((value) => ({ value, count: 0 })),
  ];
});
const categoryOptions = ["full_time", "internship"].map((value) => ({
  value,
  label: jobCategoryName(value),
}));
const educationOptions = ["中专", "高中", "大专", "本科", "硕士", "博士"].map(
  (value) => ({ value }),
);
const salaryOptions = [
  1000, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 15000, 20000, 30000,
].map((value) => ({
  value: String(value),
  label: `${value.toLocaleString()} 元/月`,
}));
const educationChoice = computed({
  get: () => (draft.value.education ? [draft.value.education] : []),
  set: (values: string[]) => {
    draft.value.education = values[0] || "";
  },
});
const salaryChoice = computed({
  get: () => (draft.value.min_salary ? [String(draft.value.min_salary)] : []),
  set: (values: string[]) => {
    draft.value.min_salary = Number(values[0] || 0);
  },
});
function cardContentPriority(job: SharedJob) {
  const summary = job.card_summary;
  return summary?.status === 'ready' ? Number(summary.duties.some(point => point.text.trim())) + Number(summary.qualifications.some(point => point.text.trim())) : 0;
}
type Entry = { job: SharedJob; match?: Recommendation["jobs"][number]; targetId?: string };
const browseEntries = computed<Entry[]>(() =>
  result.value
    ? result.value.jobs.map((item) => ({ job: item.job, match: item }))
    : [...(searched.value ? filteredJobs.value : props.jobs)].sort((a,b) => cardContentPriority(b)-cardContentPriority(a)).map((job) => ({
        job,
      })),
);
const targetEntries = computed<Entry[]>(() => props.targets.map((target) => {
  const source = target.source_snapshot;
  return {
    targetId: target.id,
    job: {
      id: target.source_shared_job_id || source?.id || target.id,
      title: target.title,
      company: target.company,
      location: target.location,
      description: target.description,
      requirements: target.requirements,
      revision: source?.revision || target.revision,
      salary: source?.salary || '',
      category: source?.category || 'unknown',
      education: source?.education || '',
      major: source?.major || '',
      industry: source?.industry || '',
      job_function: source?.job_function || '',
      experience: source?.experience || '',
      source: source?.source || '手动添加',
      source_url: target.source_url || source?.source_url || '',
      source_key: source?.source_key || '',
      source_job_id: source?.source_job_id || '',
      published_at: source?.published_at || '',
      collected_at: source?.collected_at || '',
      last_checked_at: source?.last_checked_at || '',
      active: source?.active ?? true,
      status: source?.status || 'published',
      description_quality: target.description_warning ? 'needs_review' : source?.description_quality || 'readable',
    },
  };
}));
const entries = computed(() => showingTargets.value ? targetEntries.value : browseEntries.value);
const pages = computed(() => Math.max(1, Math.ceil(entries.value.length / 24)));
watch(pages, (max) => { if (page.value > max) page.value = max; });
const visibleEntries = computed(() =>
  entries.value.slice((page.value - 1) * 24, page.value * 24),
);
const stale = computed(
  () =>
    searched.value &&
    !error.value &&
    !searching.value &&
    (keyword.value !== appliedKeyword.value ||
      sortVersion.value !== appliedVersion.value),
);
const targets = computed(
  () =>
    new Map(
      props.targets
        .filter((job) => job.source_shared_job_id)
        .map((job) => [job.source_shared_job_id, job]),
    ),
);
const selected = ref<Entry | null>(null);
let requestId = 0;
let controller: AbortController | undefined;
let alive = true;
let applyLatestOnLoad = false;
let initializationTask: Promise<void> | null = null;

function initialize(): Promise<void> {
  if (!initializationTask)
    initializationTask = loadWorkspace().finally(() => {
      initializationTask = null;
    });
  return initializationTask;
}
async function loadWorkspace() {
  loading.value = true;
  initializationFailed.value = false;
  try {
    const [saved, choices] = await Promise.all([
      api<JobExpectation[]>("/job-expectations"),
      api<FilterOptions>("/shared-jobs/options"),
    ]);
    expectations.value = [...saved].sort((a, b) => b.created_at.localeCompare(a.created_at));
    options.value = choices;
    error.value = "";
    if (applyLatestOnLoad) {
      applyLatestOnLoad = false;
      editing.value = false;
      keyword.value = "";
      activeId.value = saved.length ? "all" : "";
      if (saved.length) await searchJobs();
      else openEditor();
    } else if (props.initialExpectationId && props.initialExpectationId !== 'all' && saved.some(item => item.id === props.initialExpectationId)) {
      activeId.value = props.initialExpectationId;
      if (props.enabled) await searchJobs();
    }
  } catch (e) {
    initializationFailed.value = true;
    error.value = e instanceof Error ? e.message : "期望加载失败，请重试";
  } finally {
    loading.value = false;
  }
}
async function openLatestExpectation() {
  applyLatestOnLoad = true;
  await initialize();
}
defineExpose({ openLatestExpectation });
onMounted(initialize);
onBeforeUnmount(() => {
  alive = false;
  requestId++;
  detailRequestId++;
  controller?.abort();
});
function openEditor(item?: JobExpectation) {
  error.value = "";
  notice.value = "";
  confirmDelete.value = false;
  editId.value = item?.id || "";
  editRevision.value = item?.revision;
  const values = defaults();
  for (const key of Object.keys(values) as (keyof ExpectationFilters)[]) {
    const value = item?.filters[key] ?? values[key];
    Object.assign(values, { [key]: Array.isArray(value) ? [...value] : value });
  }
  values.categories = values.categories.filter(
    (value) => value !== "part_time",
  );
  values.published_days = 0;
  draft.value = values;
  editing.value = true;
}
async function searchJobs() {
  const current = ++requestId;
  detailRequestId++;
  controller?.abort();
  controller = new AbortController();
  const requestedKeyword = keyword.value;
  const query = requestedKeyword.trim();
  const version = sortVersion.value;
  const expectation = activeId.value;
  error.value = "";
  searchMode.value = version ? "match" : "search";
  page.value = 1;
  closeDetails();
  const previousResult = result.value;
  try {
    const criteria: { keyword: string; expectation_id?: string; expectation_ids?: string[] } = {
      keyword: query,
      ...(expectation === 'all' ? { expectation_ids: expectations.value.map(item => item.id) } : expectation ? { expectation_id: expectation } : {}),
    };
    if (version) {
      const ranked = await streamRecommendations({
        ...json("POST", { ...criteria, resume_version_id: version }),
        signal: controller.signal,
      }, partial => {
        if (current === requestId && alive && props.versionId === version && draftVersion.value === version) result.value = partial;
      });
      if (current !== requestId || !alive) return;
      if (props.versionId !== version || draftVersion.value !== version) return;
      result.value = ranked;
    } else {
      const params = new URLSearchParams({ keyword: query });
      if (criteria.expectation_id) params.set('expectation_id', criteria.expectation_id);
      for (const id of criteria.expectation_ids || []) params.append('expectation_ids', id);
      const jobs = await api<SharedJob[]>(`/shared-jobs?${params}`, {
        signal: controller.signal,
      });
      if (current !== requestId || !alive) return;
      filteredJobs.value = jobs;
      result.value = null;
    }
    appliedKeyword.value = requestedKeyword;
    appliedVersion.value = version;
    searched.value = true;
  } catch (e) {
    if (current === requestId && alive) result.value = previousResult;
    if (current === requestId && alive)
      error.value = e instanceof Error ? e.message : "查找失败，请重试";
  } finally {
    if (current === requestId && alive) searchMode.value = null;
  }
}
function applyExpectation(item: JobExpectation) {
  editing.value = false;
  activeId.value = item.id;
  void searchJobs();
}
async function saveExpectation() {
  if (saving.value) return;
  saving.value = true;
  error.value = "";
  try {
    const saved = await api<JobExpectation>(
      editId.value ? `/job-expectations/${editId.value}` : "/job-expectations",
      json(editId.value ? "PATCH" : "POST", {
        filters: draft.value,
        revision: editRevision.value,
      }),
    );
    expectations.value = editId.value
      ? expectations.value.map((item) => (item.id === saved.id ? saved : item))
      : [saved, ...expectations.value];
    activeId.value = saved.id;
    editing.value = false;
    await searchJobs();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "保存失败，请重试";
  } finally {
    saving.value = false;
  }
}
async function deleteExpectation() {
  if (deleting.value) return;
  deleting.value = true;
  error.value = "";
  try {
    await api(`/job-expectations/${editId.value}`, json("DELETE"));
    expectations.value = expectations.value.filter(
      (item) => item.id !== editId.value,
    );
    const wasActive = activeId.value === editId.value || activeId.value === 'all';
    if (activeId.value === editId.value || !expectations.value.length) activeId.value = "";
    editing.value = false;
    confirmDelete.value = false;
    notice.value = "求职期望已删除。";
    if (wasActive) await searchJobs();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "删除失败，请重试";
  } finally {
    deleting.value = false;
  }
}
function unlimited() {
  activeId.value = "";
  void searchJobs();
}
function matchResume() {
  if (!ready.value) return;
  matching.value = true;
  void searchJobs();
}
function stopMatching() {
  matching.value = false;
  void searchJobs();
}
function clearKeyword() {
  keyword.value = "";
  void searchJobs();
}
async function addTarget(job: SharedJob) {
  if (adding.value.includes(job.id) || targets.value.has(job.id)) return;
  adding.value = [...adding.value, job.id];
  error.value = "";
  try {
    const target = await api<Job>(
      `/shared-jobs/${job.id}/target`,
      json("POST"),
    );
    if (alive) {
      emit("targetAdded", target);
    }
  } catch (e) {
    if (alive)
      error.value = e instanceof Error ? e.message : "添加失败，请重试";
  } finally {
    adding.value = adding.value.filter((id) => id !== job.id);
  }
}
function viewTarget(job: SharedJob) {
  const target = targets.value.get(job.id);
  if (target) {
    closeDetails();
    emit("viewTarget", target.id);
  }
}
function viewEntryTarget(entry: Entry) {
  const targetId = entry.targetId || targets.value.get(entry.job.id)?.id;
  if (!targetId) return;
  closeDetails();
  emit('viewTarget', targetId);
}
function removeEntryTarget(entry: Entry) {
  const target = props.targets.find(item => item.id === entry.targetId);
  if (target) emit('removeTarget', target);
}
function setListing(targetsOnly: boolean) {
  showingTargets.value = targetsOnly;
  page.value = 1;
  closeDetails();
}
function openDetails(entry: Entry) { selected.value = entry; }
function closeDetails() { selected.value = null; }
let detailRequestId = 0;
async function openMatchDetails(entry: Entry) {
  if (!result.value) return;
  const currentDetail = ++detailRequestId;
  if (!result.value.id) {
    matchDetail.value = { ...entry.match, resume_name: selectedResume.value?.name || '', resume_version_id: draftVersion.value } as JobMatchDetail;
    return;
  }
  try {
    const detail = await api<JobMatchDetail>(`/job-matching/${result.value.id}/jobs/${entry.job.id}`);
    if (currentDetail !== detailRequestId || !alive) return;
    matchDetail.value = detail;
  } catch (e) {
    if (currentDetail === detailRequestId && alive) error.value = e instanceof Error ? e.message : '加载失败';
  }
}
function matchEntryTarget(entry: Entry) {
  const target = props.targets.find(item => item.id === entry.targetId);
  if (target) emit('matchTarget', target);
}
</script>

<template>
  <div class="job-workspace job-explorer">
    <div v-if="error" class="error" role="alert">
      {{ error
      }}<button
        v-if="initializationFailed"
        type="button"
        class="link"
        @click="initialize"
      >
        重试加载
      </button>
    </div>
    <p v-if="notice" class="note" role="status">{{ notice }}</p>
    <JobMatchDetailPage v-if="matchDetail" :detail="matchDetail" @back="matchDetail = null" />
    <JobDetailPage v-else-if="selected" :job="selected.job" @back="closeDetails">
      <template #actions>
        <button type="button" :class="selected.targetId || targets.has(selected.job.id) ? 'secondary' : 'primary'" :disabled="!!selected.targetId || targets.has(selected.job.id) || adding.includes(selected.job.id)" @click="addTarget(selected.job)">{{ selected.targetId || targets.has(selected.job.id) ? '已添加' : adding.includes(selected.job.id) ? '添加中…' : '添加为目标' }}</button>
        <button v-if="selected.targetId || targets.has(selected.job.id)" type="button" class="link" @click="viewEntryTarget(selected)">查看目标</button>
      </template>
    </JobDetailPage>
    <template v-else-if="editing">
      <div class="heading">
        <div>
          <h1>{{ editId ? "编辑求职期望" : "添加求职期望" }}</h1>
          <p>按需选择条件，未选择的项目均为不限。</p>
        </div>
        <button
          type="button"
          class="secondary"
          :disabled="saving || deleting"
          @click="editing = false"
        >
          返回
        </button>
      </div>
      <form
        class="card expectation-editor"
        aria-label="求职期望筛选"
        @submit.prevent="saveExpectation"
      >
        <div class="editor-grid">
          <SearchMultiSelect
            id="expected-positions"
            label="期望岗位"
            v-model="draft.positions"
            :options="positionOptions"
            creatable
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-cities"
            label="意向城市"
            v-model="draft.locations"
            :options="cityOptions"
            creatable
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-category"
            label="工作性质"
            v-model="draft.categories"
            :options="categoryOptions"
            hide-unlimited
            hide-search
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-education"
            label="本人学历"
            v-model="educationChoice"
            :options="educationOptions"
            single
            hide-search
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-salary"
            label="最低月薪"
            v-model="salaryChoice"
            :options="salaryOptions"
            single
            hide-search
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            v-if="draft.job_functions.length"
            id="expected-functions"
            label="已有职能条件"
            v-model="draft.job_functions"
            :options="options.job_functions"
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-industries"
            label="行业类别"
            v-model="draft.industries"
            :options="options.industries"
            compact
            hide-search
            :disabled="saving || deleting"
          />
          <SearchMultiSelect
            id="expected-majors"
            label="需求专业"
            v-model="draft.majors"
            :options="options.majors"
            :disabled="saving || deleting"
          />
        </div>
        <div class="actions">
          <button class="primary" :disabled="saving || deleting">
            {{ saving ? "正在保存…" : "保存并应用" }}</button
          ><button
            type="button"
            class="secondary"
            :disabled="saving || deleting"
            @click="draft = defaults()"
          >
            全部不限</button
          ><button
            v-if="editId"
            type="button"
            class="danger"
            :disabled="saving || deleting"
            @click="confirmDelete = true"
          >
            删除整个期望
          </button>
        </div>
        <div v-if="confirmDelete" class="delete-confirm" role="alert">
          <p>删除后无法恢复该期望，已有目标岗位和历史报告会保留。</p>
          <button
            type="button"
            class="danger"
            :disabled="deleting"
            @click="deleteExpectation"
          >
            确认删除期望</button
          ><button
            type="button"
            class="secondary"
            :disabled="deleting"
            @click="confirmDelete = false"
          >
            取消删除
          </button>
        </div>
      </form>
    </template>
    <template v-else>
      <header class="explorer-hero"><span class="section-kicker">发现机会 / FIND YOUR NEXT</span><h1>好机会，与你更近一步。</h1><p>直接找岗位，也可以带着你的期望和经历来。</p></header>
      <div class="explorer-tools">
        <section class="tool-panel expectations" aria-labelledby="expectation-heading">
          <div class="section-heading"><div><h2 id="expectation-heading">求职期望</h2><small>{{ expectations.length }}/5</small></div><button type="button" class="secondary" :disabled="loading || initializationFailed || expectations.length >= 5" @click="openEditor()">添加期望</button></div>
          <div v-if="expectations.length" class="expectation-list">
            <article v-for="item in expectations" :key="item.id" class="expectation-chip" :aria-current="activeId === item.id || activeId === 'all' ? 'true' : undefined">
              <div class="expectation-title"><strong>{{ label(item) }}</strong><div class="expectation-actions"><span v-if="activeId === item.id" class="expectation-state">已应用</span><button type="button" class="primary expectation-apply" :aria-label="`应用求职期望：${label(item)}`" :disabled="searching || !enabled" @click="activeId === item.id || activeId === 'all' ? unlimited() : applyExpectation(item)">{{ activeId === item.id || activeId === 'all' ? '取消应用' : '应用' }}</button><button type="button" class="link" @click="openEditor(item)">详情</button></div></div>
              <div class="expectation-summary"><span v-for="text in overview(item)" :key="text">{{ text }}</span></div>
            </article>
          </div>
          <p v-else-if="!loading && !initializationFailed" class="empty expectation-empty">请上传求职期望</p>
        </section>
        <section class="tool-panel atelier-match" aria-labelledby="resume-match-heading">
          <div class="atelier-top"><span class="atelier-label"><i></i>简历 × 机会</span><span class="atelier-mark" aria-hidden="true">✳</span></div>
          <div class="atelier-heading"><h2 id="resume-match-heading">让你的经历，<br>遇见合适的岗位<span>。</span></h2><p>选择简历，开启你的下一步。</p></div>
          <div class="atelier-bottom">
            <div class="atelier-picker"><span class="atelier-paper" aria-hidden="true"><i></i><i></i><i></i></span><div class="atelier-file"><small>使用简历</small><StyledSelect label="选择已保存简历" :model-value="draftVersion" :options="resumeOptions" placeholder="选择已保存的简历" :disabled="loading || searching" @update:model-value="draftVersion = String($event); emit('chooseVersion', String($event))" /></div></div>
            <button type="button" class="atelier-start" :disabled="!ready || !enabled || loading || searching" @click="matchResume">{{ searchMode === 'match' ? '匹配中…' : result ? '重新匹配' : '开始匹配' }}<span aria-hidden="true">↗</span></button>
          </div>
          <div class="atelier-status"><span>{{ searchMode === 'match' ? (result && !result.id ? `已找到 ${result.jobs.length} 个岗位，继续匹配中…` : '正在寻找适合你的岗位…') : result ? '已按匹配度排序' : '尚未匹配' }}</span><button v-if="result || matching" type="button" class="atelier-cancel" @click="stopMatching">取消匹配</button><span v-else>可结合求职期望筛选</span></div>
        </section>
      </div>
      <form class="explorer-search" role="search" aria-label="岗位查找" @submit.prevent="searchJobs"><input v-model="keyword" type="search" role="searchbox" aria-label="搜索岗位" maxlength="120" placeholder="输入岗位、公司或 JD 关键词"><button class="primary" :disabled="!enabled || loading">{{ searchMode === 'search' ? '查找中…' : '查找岗位' }}</button></form>
      <section class="job-browser" aria-labelledby="browse-heading">
        <div class="section-heading browse-heading"><h2 id="browse-heading">{{ showingTargets ? '目标岗位' : '浏览岗位' }}（{{ entries.length }}）</h2><div class="job-view-tabs" aria-label="岗位列表类型"><button type="button" :aria-pressed="!showingTargets" @click="setListing(false)">浏览岗位</button><button type="button" :aria-pressed="showingTargets" @click="setListing(true)">目标岗位</button></div></div>
        <div v-if="activeExpectation || activeId === 'all' || appliedKeyword || appliedVersion" class="query-chips"><span v-if="activeExpectation" class="query-chip">期望：{{ label(activeExpectation) }}<button type="button" aria-label="清除期望筛选" @click="unlimited">×</button></span><span v-if="activeId === 'all'" class="query-chip">全部求职期望<button type="button" aria-label="清除期望筛选" @click="unlimited">×</button></span><span v-if="appliedKeyword" class="query-chip">搜索：{{ appliedKeyword }}<button type="button" aria-label="清空关键词" @click="clearKeyword">×</button></span><span v-if="appliedVersion" class="query-chip">简历匹配<button type="button" aria-label="取消简历匹配" @click="stopMatching">×</button></span></div>
        <p v-if="!enabled" class="card empty">岗位库暂不可用，请稍后重试。</p>
        <p v-if="stale" class="note" role="status">条件已变更，请重新查找或匹配。</p>
        <ProcessingIndicator v-if="searchMode" class="muted" :label="searchMode === 'match' ? '正在匹配简历' : '正在查找岗位'" />
        <div v-if="!entries.length && !searching && enabled" class="card empty"><h3>{{ showingTargets ? '还没有目标岗位' : searched ? '没有符合条件的岗位' : '暂时没有可浏览的岗位' }}</h3><p>{{ showingTargets ? '在浏览岗位中添加目标岗位后，会显示在这里。' : searched ? '试试清空关键词，或调整求职期望。' : '暂无已发布岗位。' }}</p></div>
        <div class="job-catalog-grid" :aria-busy="searching"><JobCatalogCard v-for="entry in visibleEntries" :key="entry.targetId || entry.job.id" :job="entry.job" :target-mode="showingTargets" :match="entry.match" :added="!!entry.targetId || targets.has(entry.job.id)" :adding="adding.includes(entry.job.id)" @details="openDetails(entry)" @add="addTarget(entry.job)" @view-target="viewEntryTarget(entry)" @match-target="matchEntryTarget(entry)" @match-details="openMatchDetails(entry)" @remove-target="removeEntryTarget(entry)" /></div>
        <div v-if="pages > 1" class="actions job-pagination" aria-label="岗位分页"><button class="secondary" :disabled="page <= 1" @click="page--">上一页</button><span>第 {{ page }} / {{ pages }} 页 · 共 {{ entries.length }} 个岗位</span><button class="secondary" :disabled="page >= pages" @click="page++">下一页</button></div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.editor-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:24px 20px; align-items:start; }
.editor-grid label { margin:0; }
.delete-confirm { margin-top:20px; padding:16px; background:#fff7f7; border:1px solid #f1d4d7; border-radius:10px; }
.delete-confirm button { margin-right:8px; }
.expectation-empty { margin-top:20px; }
@media(max-width:1100px) { .editor-grid { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:650px) { .editor-grid { grid-template-columns:1fr; } }

.atelier-match{position:relative;isolation:isolate;overflow:hidden;background:#183c30!important;border:1px solid #244d3e!important;border-radius:26px!important;padding:25px 28px 21px!important;min-height:326px;color:#fff;box-shadow:0 12px 30px #14332512;display:block}
.atelier-match:before{content:'';position:absolute;width:260px;height:260px;right:-90px;top:-115px;border:1px solid #ffffff0c;border-radius:50%;box-shadow:0 0 0 38px #ffffff03,0 0 0 78px #ffffff02;z-index:-1;pointer-events:none}
.atelier-top{display:flex;align-items:center;justify-content:space-between;height:25px}.atelier-label{font-size:13px;color:#bbcebf;letter-spacing:2px;display:flex;align-items:center;gap:8px}.atelier-label i{width:5px;height:5px;background:#b8f3b9;border-radius:50%}.atelier-mark{font-size:29px;color:#bfd8bf;font-weight:400;line-height:1}.atelier-heading{padding:17px 0 24px}.atelier-heading h2{font-size:27px;line-height:1.5;letter-spacing:1px;font-weight:600;color:#f5f9ef;margin:0}.atelier-heading h2>span{color:#b8f3b9}.atelier-heading p{font-size:13px;color:#9eb7a6;letter-spacing:.5px;margin:9px 0 0}
.atelier-bottom{display:flex;gap:10px;align-items:stretch}.atelier-picker{position:relative;background:#ffffff09;border:1px solid #ffffff21;border-radius:12px;padding:12px 14px;display:flex;align-items:center;gap:12px;flex:1;min-width:0;transition:background .2s,border-color .2s}.atelier-picker:hover,.atelier-picker:focus-within{background:#ffffff10;border-color:#abc5ab88}.atelier-paper{width:24px;height:31px;background:#cfdfc9;border-radius:3px;display:flex;flex-direction:column;gap:4px;padding:8px 5px;flex-shrink:0;transform:rotate(-5deg)}.atelier-paper i{height:1px;width:14px;background:#587b60}.atelier-paper i:last-child{width:9px}.atelier-file{min-width:0;flex:1}.atelier-file>small{font-size:9px;color:#a5b9a9;display:block;margin-bottom:3px;letter-spacing:.5px}.atelier-file :deep(.styled-select){width:100%;min-width:0}.atelier-file :deep(.styled-select > button){border:0!important;background:transparent!important;color:#eef5e9!important;font-size:13px!important;min-height:20px!important;padding:0!important;border-radius:0!important;box-shadow:none!important}.atelier-start{background:#dbefcc;color:#173e2c;border:0;border-radius:12px;padding:12px 16px;font-size:13px;font-weight:650;display:flex;gap:19px;align-items:center;box-shadow:0 2px 0 #ffffff18 inset;min-width:115px;justify-content:space-between;white-space:nowrap}.atelier-start:hover{background:#edffdf}.atelier-start>span{font-size:18px;font-weight:400}.atelier-status{display:flex;justify-content:space-between;gap:10px;margin-top:13px;min-height:17px;align-items:center;font-size:13px;color:#99b4a2}.atelier-cancel{border:0;background:none;color:#d9e9cd;font-size:13px;padding:0}.atelier-start:focus-visible,.atelier-cancel:focus-visible{outline:2px solid #d8efcb;outline-offset:4px}
@media(max-width:650px){.atelier-match{padding:23px 22px!important;min-height:320px}.atelier-heading h2{font-size:25px}.atelier-picker{padding:11px 10px;gap:9px}.atelier-start{min-width:95px;padding:10px 12px;gap:10px}.atelier-paper{display:none}.atelier-file :deep(.styled-select > button){font-size:13px!important}.atelier-status{gap:8px;font-size:9px}}
</style>
