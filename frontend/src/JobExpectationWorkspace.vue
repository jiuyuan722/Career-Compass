<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { api, jobCategoryName, json } from "./api";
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
const searching = ref(false);
const searched = ref(false);
const result = ref<Recommendation | null>(null);
const filteredJobs = ref<SharedJob[]>([]);
const adding = ref<string[]>([]);
const page = ref(1);
const ready = computed(() =>
  props.resumes.some((resume) =>
    resume.versions.some(
      (version) =>
        version.id === props.versionId && version.status === "confirmed",
    ),
  ),
);
const sortVersion = computed(() => (ready.value ? props.versionId : ""));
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
type Entry = { job: SharedJob; match?: Recommendation["jobs"][number] };
const entries = computed<Entry[]>(() =>
  result.value
    ? result.value.jobs.map((item) => ({ job: item.job, match: item }))
    : (searched.value ? filteredJobs.value : props.jobs).map((job) => ({
        job,
      })),
);
const pages = computed(() => Math.max(1, Math.ceil(entries.value.length / 24)));
const visibleEntries = computed(() =>
  entries.value.slice((page.value - 1) * 24, page.value * 24),
);
const stale = computed(
  () =>
    searched.value &&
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
const dialog = ref<HTMLDialogElement | null>(null);
let requestId = 0;
let controller: AbortController | undefined;
let alive = true;

async function initialize() {
  loading.value = true;
  initializationFailed.value = false;
  try {
    const [saved, choices] = await Promise.all([
      api<JobExpectation[]>("/job-expectations"),
      api<FilterOptions>("/shared-jobs/options"),
    ]);
    expectations.value = saved;
    options.value = choices;
    error.value = "";
    if (props.initialExpectationId && saved.some(item => item.id === props.initialExpectationId)) {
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
onMounted(initialize);
onBeforeUnmount(() => {
  alive = false;
  requestId++;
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
  controller?.abort();
  controller = new AbortController();
  const requestedKeyword = keyword.value;
  const query = requestedKeyword.trim();
  const version = sortVersion.value;
  const expectation = activeId.value;
  error.value = "";
  searching.value = true;
  searched.value = true;
  result.value = null;
  filteredJobs.value = [];
  page.value = 1;
  closeDetails();
  try {
    const criteria = {
      keyword: query,
      ...(expectation ? { expectation_id: expectation } : {}),
    };
    if (version) {
      const ranked = await api<Recommendation>("/recommendations", {
        ...json("POST", { ...criteria, resume_version_id: version }),
        signal: controller.signal,
      });
      if (current !== requestId || !alive) return;
      result.value = ranked;
    } else {
      const params = new URLSearchParams(criteria);
      const jobs = await api<SharedJob[]>(`/shared-jobs?${params}`, {
        signal: controller.signal,
      });
      if (current !== requestId || !alive) return;
      filteredJobs.value = jobs;
    }
    appliedKeyword.value = requestedKeyword;
    appliedVersion.value = version;
  } catch (e) {
    if (current === requestId && alive)
      error.value = e instanceof Error ? e.message : "查找失败，请重试";
  } finally {
    if (current === requestId && alive) searching.value = false;
  }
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
      : [...expectations.value, saved];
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
    const wasActive = activeId.value === editId.value;
    if (wasActive) activeId.value = "";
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
      notice.value = "已添加到目标岗位，请在目标岗位中核对要求。";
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
async function openDetails(entry: Entry) {
  selected.value = entry;
  await nextTick();
  dialog.value?.showModal();
}
function closeDetails() {
  dialog.value?.close();
  selected.value = null;
}
</script>

<template>
  <div class="job-workspace">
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
    <template v-if="editing">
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
      <section class="card expectations" aria-labelledby="expectation-heading">
        <div class="section-heading">
          <div>
            <h2 id="expectation-heading">求职期望</h2>
            <small>已保存 {{ expectations.length }}/5</small>
          </div>
          <button
            type="button"
            class="primary"
            :disabled="
              loading || initializationFailed || expectations.length >= 5
            "
            @click="openEditor()"
          >
            添加期望
          </button>
        </div>
        <div v-if="expectations.length" class="expectation-list">
          <article
            v-for="item in expectations"
            :key="item.id"
            class="expectation-chip"
            :aria-current="activeId === item.id ? 'true' : undefined"
          >
            <div class="expectation-title">
              <strong>{{ label(item) }}</strong
              ><span class="expectation-actions"
                ><span v-if="activeId === item.id" class="expectation-state"
                  >已应用</span
                ><button
                  type="button"
                  class="detail-button"
                  @click.stop="openEditor(item)"
                >
                  详情
                </button></span
              >
            </div>
            <div class="expectation-summary">
              <span v-for="text in overview(item)" :key="text">{{ text }}</span>
            </div>
          </article>
        </div>
        <p
          v-else-if="!loading && !initializationFailed"
          class="empty expectation-empty"
        >
          请上传求职期望
        </p>
        <p v-if="expectations.length >= 5" class="muted">
          已保存五个期望；需要新增时，请先删除一个。
        </p>
      </section>
      <section
        class="job-browser"
        aria-labelledby="browse-heading"
        :aria-busy="searching"
      >
        <div class="section-heading">
          <h2 id="browse-heading">浏览岗位（{{ entries.length }}）</h2>
          <small>{{ result ? "简历匹配排序" : "最新岗位" }}</small>
        </div>
        <form
          class="card browse-search"
          role="search"
          aria-label="岗位查找"
          @submit.prevent="searchJobs"
        >
          <div class="search-line">
            <label
              >搜索岗位<input
                v-model="keyword"
                type="search"
                role="searchbox"
                maxlength="120"
                placeholder="搜索岗位名称、单位或 JD 关键词" /></label
            ><button class="primary" :disabled="!enabled || loading">
              {{ searching ? "查找中…" : "查找岗位" }}</button
            ><button
              v-if="keyword"
              type="button"
              class="link"
              @click="clearKeyword"
            >
              清空关键词
            </button>
          </div>
          <div class="sorting-line">
            <span class="current-expectation"
              ><span v-if="activeExpectation" class="muted"
                >当前期望：{{ label(activeExpectation) }}</span
              ><button
                v-if="activeExpectation"
                type="button"
                class="link"
                @click="unlimited"
              >
                清除期望筛选
              </button></span
            ><label
              >排序依据<select
                :value="sortVersion"
                @change="
                  emit(
                    'chooseVersion',
                    ($event.target as HTMLSelectElement).value,
                  )
                "
              >
                <option value="">不使用简历，仅筛选岗位</option>
                <optgroup
                  v-for="resume in resumes"
                  :key="resume.id"
                  :label="resume.name"
                >
                  <option
                    v-for="version in resume.versions.filter(
                      (item) => item.status === 'confirmed',
                    )"
                    :key="version.id"
                    :value="version.id"
                  >
                    v{{ version.number }} · {{ version.name }}
                  </option>
                </optgroup>
              </select></label
            >
          </div>
        </form>
        <p v-if="!enabled" class="card empty">
          共享岗位库尚未开放，请等待管理员完成审核和开放配置。
        </p>
        <p v-if="stale" class="note" role="status">
          关键词或排序依据已变更，请重新查找岗位。
        </p>
        <p v-if="searching" role="status" class="muted">
          正在查找符合条件的岗位…
        </p>
        <div v-if="!entries.length && !searching && enabled" class="card empty">
          <h3>
            {{ searched ? "没有符合条件的岗位" : "暂时没有可浏览的岗位" }}
          </h3>
          <p>
            {{
              searched
                ? "试试清空关键词，或调整求职期望中的条件。"
                : "管理员审核发布后，岗位会出现在这里。"
            }}
          </p>
        </div>
        <div class="job-catalog-grid">
          <article
            v-for="entry in visibleEntries"
            :key="entry.job.id"
            class="card job-catalog-card"
          >
            <div v-if="entry.match" class="card-match">
              <span
                class="pill"
                :class="entry.match.priority_score >= 50 ? 'green' : 'amber'"
                >{{ entry.match.priority }}</span
              ><span
                ><b>{{ entry.match.priority_score }}</b
                ><small> 字面证据分</small></span
              >
            </div>
            <h3>{{ entry.job.title }}</h3>
            <p class="company-name">{{ entry.job.company || "单位未提供" }}</p>
            <div class="job-tags">
              <span>{{ entry.job.location || "地点未提供" }}</span
              ><span>{{ entry.job.salary || "薪资未提供" }}</span
              ><span>{{ entry.job.education || "学历未提供" }}</span
              ><span>{{ jobCategoryName(entry.job.category) }}</span>
            </div>
            <div class="card-footer">
              <small>{{ entry.job.published_at || "发布日期未提供" }}</small
              ><button
                type="button"
                class="detail-button"
                @click="openDetails(entry)"
              >
                查看详细信息
              </button>
            </div>
            <div class="target-actions">
              <button
                type="button"
                class="secondary"
                :disabled="
                  targets.has(entry.job.id) || adding.includes(entry.job.id)
                "
                @click="addTarget(entry.job)"
              >
                {{
                  targets.has(entry.job.id)
                    ? "已添加"
                    : adding.includes(entry.job.id)
                      ? "添加中…"
                      : "添加为目标"
                }}</button
              ><button
                v-if="targets.has(entry.job.id)"
                type="button"
                class="link"
                @click="viewTarget(entry.job)"
              >
                查看目标
              </button>
            </div>
          </article>
        </div>
        <div v-if="pages > 1" class="actions" aria-label="岗位分页">
          <button class="secondary" :disabled="page <= 1" @click="page--">
            上一页</button
          ><span
            >第 {{ page }} / {{ pages }} 页 · 共
            {{ entries.length }} 个岗位</span
          ><button class="secondary" :disabled="page >= pages" @click="page++">
            下一页
          </button>
        </div>
      </section>
    </template>
    <dialog
      ref="dialog"
      class="job-detail-dialog"
      aria-labelledby="job-detail-title"
      @close="selected = null"
      @click="$event.target === dialog && closeDetails()"
    >
      <section v-if="selected" class="job-detail-content">
        <div class="section-heading">
          <span class="pill">岗位详情</span
          ><button
            type="button"
            class="secondary"
            autofocus
            aria-label="关闭岗位详情"
            @click="closeDetails"
          >
            关闭
          </button>
        </div>
        <h2 id="job-detail-title">{{ selected.job.title }}</h2>
        <p>{{ selected.job.company }}</p>
        <dl class="detail-fields">
          <div>
            <dt>地点</dt>
            <dd>{{ selected.job.location || "未提供" }}</dd>
          </div>
          <div>
            <dt>薪资</dt>
            <dd>{{ selected.job.salary || "未提供" }}</dd>
          </div>
          <div>
            <dt>学历</dt>
            <dd>{{ selected.job.education || "未提供" }}</dd>
          </div>
          <div>
            <dt>工作性质</dt>
            <dd>{{ jobCategoryName(selected.job.category) }}</dd>
          </div>
          <div>
            <dt>专业</dt>
            <dd>{{ selected.job.major || "未提供" }}</dd>
          </div>
          <div>
            <dt>行业</dt>
            <dd>{{ selected.job.industry || "未提供" }}</dd>
          </div>
          <div>
            <dt>职能</dt>
            <dd>{{ selected.job.job_function || "未提供" }}</dd>
          </div>
          <div>
            <dt>经验</dt>
            <dd>{{ selected.job.experience || "未提供" }}</dd>
          </div>
        </dl>
        <h3>岗位描述 JD</h3>
        <p class="jd-full-text">
          {{
            ["obfuscated", "missing", "needs_review"].includes(
              selected.job.description_quality,
            )
              ? "岗位描述尚未完整解析，请查看原始来源。"
              : selected.job.description || "岗位描述未提供，请查看原始来源。"
          }}
        </p>
        <template v-if="selected.match"
          ><h3>匹配依据与信息不足项</h3>
          <p>
            {{ selected.match.priority }} ·
            {{ selected.match.priority_score }} 分 · 可判断要求占
            {{ selected.match.coverage }}%
          </p>
          <div
            v-for="(evidence, index) in selected.match.items"
            :key="index"
            class="item"
          >
            <div>
              <strong>{{ evidence.requirement }}</strong>
              <p>{{ evidence.explanation }}</p>
              <blockquote>岗位：{{ evidence.job_evidence }}</blockquote>
              <blockquote>
                简历：{{
                  evidence.resume_evidence ||
                  "简历未提及；请核对并补充真实经历。"
                }}
              </blockquote>
            </div>
            <span
              class="pill"
              :class="evidence.status === '满足' ? 'green' : 'amber'"
              >{{ evidence.status }}</span
            >
          </div></template
        >
        <p class="muted">
          来源：{{ selected.job.source }} · 发布：{{
            selected.job.published_at || "未提供"
          }}<br />最近核验：{{ selected.job.last_checked_at || "未提供" }}
        </p>
        <div class="actions">
          <a
            class="primary"
            :href="selected.job.source_url"
            target="_blank"
            rel="noopener noreferrer"
            >查看原始岗位</a
          ><button
            type="button"
            class="secondary"
            :disabled="
              targets.has(selected.job.id) || adding.includes(selected.job.id)
            "
            @click="addTarget(selected.job)"
          >
            {{ targets.has(selected.job.id) ? "已添加" : "添加为目标" }}</button
          ><button
            v-if="targets.has(selected.job.id)"
            type="button"
            class="link"
            @click="viewTarget(selected.job)"
          >
            查看目标
          </button>
        </div>
      </section>
    </dialog>
  </div>
</template>

<style scoped>
.section-heading,
.card-footer,
.card-match {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.section-heading h2 {
  margin: 0;
}
.expectations {
  margin-bottom: 30px;
}
.expectation-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  margin-top: 20px;
}
.expectation-chip {
  display: block;
  width: 100%;
  text-align: left;
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
  border: 1px solid #dde3ef;
  color: #526077;
  background: white;
  border-radius: 9px;
  padding: 14px 16px;
}
.expectation-chip[aria-current="true"] {
  border-color: #7182fa;
  background: #eef0ff;
}
.expectation-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.expectation-title strong {
  font-size: 17px;
  font-weight: 700;
  color: #172033;
}
.expectation-actions {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}
.expectation-state {
  font-size: 12px;
  color: #4053df;
}
.expectation-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
  margin-top: 12px;
  line-height: 1.7;
  font-size: 13px;
}
.expectation-empty {
  margin-top: 20px;
}
.current-expectation {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.editor-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px 20px;
  align-items: start;
}
.editor-grid label {
  margin: 0;
}
.delete-confirm {
  margin-top: 20px;
  padding: 16px;
  background: #fff7f7;
  border: 1px solid #f1d4d7;
  border-radius: 10px;
}
.delete-confirm button {
  margin-right: 8px;
}
.browse-search {
  margin: 16px 0;
  padding: 18px 22px;
}
.search-line {
  display: flex;
  align-items: end;
  flex-wrap: wrap;
  gap: 12px;
}
.search-line label {
  flex: 1;
  min-width: 180px;
  margin: 0;
}
.search-line .link {
  padding: 10px 0;
}
.sorting-line {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-top: 14px;
}
.sorting-line label {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  white-space: nowrap;
}
.sorting-line select {
  width: min(280px, 100%);
  font-size: 12px;
}
.job-catalog-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.job-catalog-card {
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.job-catalog-card h3 {
  margin: 0;
  font-size: 17px;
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
.card-match b {
  color: #14785d;
  font-size: 20px;
}
.card-match small {
  font-size: 11px;
}
.card-footer {
  margin-top: auto;
  padding-top: 10px;
  flex-wrap: wrap;
}
.detail-button {
  color: #357ac5;
  background: #edf6ff;
  border: 1px solid #c8def5;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
}
.target-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  border-top: 1px solid #edf0f6;
  padding-top: 10px;
}
.target-actions .secondary {
  padding: 6px 12px;
  font-size: 12px;
}
.job-detail-dialog {
  border: 1px solid #e5e9f1;
  border-radius: 16px;
  width: min(780px, calc(100% - 32px));
  max-height: 88vh;
  padding: 0;
  color: #172033;
}
.job-detail-dialog::backdrop {
  background: #17203366;
}
.job-detail-content {
  padding: 24px;
}
.job-detail-content h2 {
  margin-top: 18px;
  font-size: 23px;
}
.detail-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  padding: 16px;
  background: #f5f7fb;
  border-radius: 10px;
}
.detail-fields dt {
  color: #6d7890;
  font-size: 12px;
}
.detail-fields dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.jd-full-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
@media (min-width: 1600px) {
  .job-catalog-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
@media (max-width: 1100px) {
  .editor-grid,
  .job-catalog-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 650px) {
  .editor-grid,
  .job-catalog-grid {
    grid-template-columns: 1fr;
  }
  .section-heading {
    flex-wrap: wrap;
  }
  .sorting-line label {
    display: grid;
    width: 100%;
  }
  .sorting-line select {
    width: 100%;
  }
  .job-detail-content {
    padding: 18px;
  }
  .detail-fields {
    grid-template-columns: 1fr;
  }
}
</style>
