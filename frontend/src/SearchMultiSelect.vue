<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { FilterOption } from './api'

const props = defineProps<{ id: string; label: string; modelValue: string[]; options: FilterOption[]; disabled?: boolean; creatable?: boolean; compact?: boolean; single?: boolean; hideUnlimited?: boolean; hideSearch?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string[]] }>()
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const input = ref<HTMLInputElement | null>(null)
const list = ref<HTMLElement | null>(null)
const open = ref(false)
const query = ref('')
const search = ref('')
const showAll = ref(false)
const selectedGroups = ref<string[]>([])
const groups = computed(() => [...new Set(props.options.map(option => option.group).filter((value): value is string => !!value))])
const composing = ref(false)
const normalize = (value: string) => value.replace(/\s+/g, '').toLocaleLowerCase()
const active = ref(0)
const scrollTop = ref(0)
let timer: ReturnType<typeof setTimeout> | undefined
const candidates = computed(() => {
  const term = normalize(search.value)
  const grouped = selectedGroups.value.length ? props.options.filter(option => !!option.group && selectedGroups.value.includes(option.group)) : props.options
  const matches = term ? grouped.filter(option => [option.label || option.value, option.group || '', ...(option.aliases || [])].some(value => normalize(value).includes(term))) : props.hideSearch || showAll.value || selectedGroups.value.length ? grouped : grouped.slice(0, props.compact ? 30 : 12)
  return props.creatable && term && !props.options.some(option => [option.label || option.value, ...(option.aliases || [])].some(value => normalize(value) === term))
    ? [{ value: search.value.trim() }, ...matches] : matches
})
const start = computed(() => Math.max(0, Math.floor(scrollTop.value / 40) - 4))
const visible = computed(() => candidates.value.slice(start.value, start.value + 16))
const labelFor = (value: string) => props.options.find(option => option.value === value)?.label || value
watch(selectedGroups, () => { active.value = 0; scrollTop.value = 0; if (list.value) list.value.scrollTop = 0 })
function toggleGroup(name: string) {
  selectedGroups.value = selectedGroups.value.includes(name) ? selectedGroups.value.filter(value => value !== name) : [...selectedGroups.value, name]
}
function scheduleSearch() {
  clearTimeout(timer)
  if (composing.value) return
  timer = setTimeout(() => { search.value = query.value; active.value = 0; scrollTop.value = 0; if (list.value) list.value.scrollTop = 0 }, 100)
}
watch(query, scheduleSearch)
watch(() => props.disabled, disabled => { if (disabled) open.value = false })
async function openPanel() {
  if (props.disabled) return
  clearTimeout(timer)
  open.value = true; query.value = ''; search.value = ''; selectedGroups.value = []; showAll.value = false; scrollTop.value = 0; active.value = 0
  await nextTick()
  if (!props.hideSearch) input.value?.focus()
  else trigger.value?.focus()
}
function closePanel() { open.value = false; trigger.value?.focus() }
function toggle(value: string) {
  if (props.single) { emit('update:modelValue', [value]); closePanel(); return }
  emit('update:modelValue', props.modelValue.includes(value) ? props.modelValue.filter(item => item !== value) : [...props.modelValue, value])
}
function clear() { emit('update:modelValue', []); if (props.single) closePanel() }
function keys(event: KeyboardEvent) {
  if (event.isComposing || composing.value) return
  if (event.key === 'Escape' && open.value) { event.preventDefault(); event.stopPropagation(); closePanel() }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (!open.value) { void openPanel(); return }
    active.value = Math.max(0, Math.min(candidates.value.length - 1, active.value + (event.key === 'ArrowDown' ? 1 : -1)))
    if (list.value) {
      const top = active.value * 40
      if (top < list.value.scrollTop) list.value.scrollTop = top
      if (top + 40 > list.value.scrollTop + list.value.clientHeight) list.value.scrollTop = top + 40 - list.value.clientHeight
      scrollTop.value = list.value.scrollTop
    }
  }
  if (event.key === 'Enter' && (event.target === input.value || (props.hideSearch && open.value && event.target === trigger.value))) {
    event.preventDefault()
    const option = candidates.value[active.value]
    if (option) toggle(option.value)
  }
}
function outside(event: PointerEvent) { if (open.value && !root.value?.contains(event.target as Node)) open.value = false }
onMounted(() => document.addEventListener('pointerdown', outside))
onBeforeUnmount(() => { clearTimeout(timer); document.removeEventListener('pointerdown', outside) })
</script>

<template>
  <div ref="root" class="multi-select" @keydown="keys">
    <span class="field-label" :id="`${id}-label`">{{ label }}</span>
    <button ref="trigger" type="button" role="combobox" :aria-label="label" :aria-expanded="open" :aria-controls="`${id}-list`" aria-haspopup="listbox" :disabled="disabled" class="multi-trigger" @click="open ? closePanel() : openPanel()">
      <span>{{ modelValue.length ? single ? labelFor(modelValue[0]!) : `已选择 ${modelValue.length} 项` : hideUnlimited ? `请选择${label}` : '不限' }}</span><span aria-hidden="true">⌄</span>
    </button>
    <div v-if="modelValue.length && !single" class="selected-values">
      <button v-for="value in modelValue" :key="value" type="button" class="selected-value" :disabled="disabled" :title="labelFor(value)" :aria-label="`移除${label}：${labelFor(value)}`" @click="toggle(value)">{{ labelFor(value) }} <span aria-hidden="true">×</span></button>
    </div>
    <template v-if="open">
      <div class="mobile-shade" @click="closePanel" />
      <div class="select-panel">
        <div class="panel-title"><strong>{{ label }}</strong><button type="button" class="link" @click="closePanel">完成选择</button></div>
        <input v-if="!hideSearch" ref="input" v-model="query" type="search" role="searchbox" :aria-label="`搜索${label}`" :aria-controls="`${id}-list`" :aria-activedescendant="candidates.length ? `${id}-option-${active}` : undefined" placeholder="输入关键词快速查找" autocomplete="off" @compositionstart="composing = true" @compositionend="composing = false; scheduleSearch()">
        <div v-if="groups.length" class="role-groups" role="group" aria-label="岗位大类"><button type="button" :aria-pressed="!selectedGroups.length" @click="selectedGroups = []">全部大类</button><button v-for="name in groups" :key="name" type="button" :aria-pressed="selectedGroups.includes(name)" @click="toggleGroup(name)">{{ name }}</button></div>
        <div :id="`${id}-list`" role="listbox" :aria-multiselectable="!single" :aria-label="`${label}选项`">
          <button v-if="!hideUnlimited" type="button" class="unlimited" role="option" aria-label="不限" :aria-selected="!modelValue.length" @click="clear">不限 <span v-if="!modelValue.length" aria-hidden="true">✓</span></button>
          <small class="option-hint">{{ hideSearch ? '请选择所需条件' : search ? `找到 ${candidates.length} 项` : selectedGroups.length ? `已选 ${selectedGroups.length} 个大类 · 岗位可多选` : showAll ? `全部 ${options.length} 项` : '常用选项 · 输入关键词可搜索全部' }}</small>
          <div v-if="compact" class="compact-options">
            <button v-for="(option, index) in candidates" :id="`${id}-option-${index}`" :key="option.value" type="button" role="option" :aria-label="option.label || option.value" :aria-selected="modelValue.includes(option.value)" :class="{ chosen: modelValue.includes(option.value) }" :title="option.label || option.value" @click="toggle(option.value)"><span>{{ option.label || option.value }}</span><small v-if="option.count !== undefined">{{ option.count }}</small></button>
          </div>
          <div v-else-if="candidates.length" ref="list" class="virtual-options" :style="{ height: `${Math.min(320, candidates.length * 40)}px` }" @scroll="scrollTop = ($event.target as HTMLElement).scrollTop">
            <div :style="{ height: `${candidates.length * 40}px`, position: 'relative' }">
              <button v-for="(option, index) in visible" :id="`${id}-option-${start + index}`" :key="option.value" type="button" role="option" class="virtual-option" :class="{ chosen: modelValue.includes(option.value), focused: active === start + index }" :style="{ top: `${(start + index) * 40}px` }" :aria-label="option.label || option.value" :aria-selected="modelValue.includes(option.value)" :title="option.label || option.value" @click="toggle(option.value)"><span>{{ option.label || option.value }}</span><small v-if="option.count !== undefined">{{ option.count }} 个岗位</small><small v-else-if="creatable">自定义关键词</small><span v-if="modelValue.includes(option.value)" aria-hidden="true">✓</span></button>
            </div>
          </div>
          <p v-if="!candidates.length" class="muted">没有匹配选项，请换个关键词。</p>
        </div>
        <button v-if="!hideSearch && !search && !selectedGroups.length && !showAll && options.length > (compact ? 30 : 12)" type="button" class="link all-options" @click="showAll = true">查看全部 {{ options.length }} 项</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.role-groups { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0; }
.role-groups button { padding: 6px 8px; border: 1px solid var(--line); border-radius: 6px; color: var(--body); background: #f3f5fa; font-size: 13px; }
.role-groups button[aria-pressed=true] { color: var(--accent-ink); background: var(--mint-wash); }
.multi-select { position: relative; min-width: 0; }
.multi-select button:focus { outline: none; }
.multi-select button:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
.multi-select input:focus { outline: 2px solid var(--mint-line); border-color: var(--focus); }
.field-label { display: block; margin-bottom: 6px; color: var(--body); font-size: 15px; }
.multi-trigger { display: flex; width: 100%; min-height: 44px; align-items: center; justify-content: space-between; border: 1px solid var(--line); background: white; color: var(--ink); border-radius: 9px; padding: 10px 12px; text-align: left; }
.multi-trigger[aria-expanded=true] { border-color: var(--focus); box-shadow: 0 0 0 2px var(--mint-wash); }
.selected-values { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
.selected-value { max-width: 100%; padding: 3px 7px; border: 1px solid var(--mint-line); border-radius: 6px; color: var(--accent-ink); background: var(--mint-wash); font-size: 13px; overflow-wrap: anywhere; }
.select-panel { position: absolute; left: 0; top: 72px; width: max(100%, 360px); max-width: calc(100vw - 40px); z-index: 50; background: white; border: 1px solid var(--line); border-radius: 12px; padding: 14px; box-shadow: 0 12px 36px #17203326; }
.panel-title { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.panel-title .link { padding: 0; }
.unlimited { display: flex; justify-content: space-between; width: 100%; border: 0; border-radius: 6px; background: var(--surface); color: var(--accent-ink); padding: 8px 10px; margin-top: 10px; }
.option-hint { display: block; padding: 10px 0 5px; }
.virtual-options { overflow-y: auto; overscroll-behavior: contain; }
.virtual-option { display: flex; align-items: center; gap: 8px; position: absolute; width: 100%; height: 40px; padding: 0 9px; text-align: left; background: white; border: 0; border-radius: 5px; color: var(--body); }
.virtual-option > span:first-child { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.virtual-option small { flex-shrink: 0; font-size: 13px; }
.virtual-option:hover, .virtual-option.focused { background: #f2f5fc; }
.virtual-option.chosen, .compact-options .chosen { background: var(--mint-wash); color: var(--accent-ink); }
.compact-options { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; max-height: 320px; overflow-y: auto; }
.compact-options button { display: flex; align-items: center; justify-content: space-between; gap: 4px; border: 1px solid var(--line); background: white; border-radius: 6px; padding: 7px; text-align: left; color: var(--body); font-size: 13px; }
.compact-options span { overflow-wrap: anywhere; }
.select-panel > small { display: block; margin-top: 8px; font-size: 13px; }
.mobile-shade { display: none; }
@media(max-width: 650px) {
  .mobile-shade { display: block; position: fixed; inset: 0; background: #17203366; z-index: 99; }
  .select-panel { position: fixed; top: auto; left: 0; right: 0; bottom: 0; width: 100%; max-width: 100%; max-height: 85vh; overflow-y: auto; border-radius: 16px 16px 0 0; z-index: 100; padding: 18px 18px 28px; }
}
</style>
