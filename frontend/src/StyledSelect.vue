<script setup lang="ts" generic="T extends string | number">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'

export type SelectOption<T extends string | number = string | number> = { value: T; label: string; disabled?: boolean; group?: string }
const props = defineProps<{
  modelValue: T
  options: SelectOption<T>[]
  label: string
  placeholder?: string
  disabled?: boolean
  id?: string
}>()
const emit = defineEmits<{ 'update:modelValue': [value: T]; change: [value: T] }>()
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const panelStyle = ref<Record<string, string>>({})
function positionPanel() {
  const box = trigger.value?.getBoundingClientRect()
  if (!box) return
  if (innerWidth <= 650) { panelStyle.value = {}; return }
  const width = Math.min(Math.max(box.width, 240), innerWidth - 40)
  const below = innerHeight - box.bottom - 14
  const above = box.top - 14
  const upward = below < 180 && above > below
  panelStyle.value = { left: `${Math.max(20, Math.min(box.left, innerWidth - width - 20))}px`, width: `${width}px`, maxHeight: `${Math.max(100, Math.min(340, upward ? above : below))}px`, ...(upward ? { bottom: `${innerHeight - box.top + 6}px`, top: 'auto' } : { top: `${box.bottom + 6}px`, bottom: 'auto' }) }
}
const opened = ref(false)
const active = ref(-1)
const uid = useId()
const listId = `${uid}-list`
const optionId = (index: number) => `${uid}-option-${index}`
watch(() => props.disabled, value => { if (value) opened.value = false })
watch(opened, async value => {
  if (!value) return
  await nextTick()
  positionPanel()
  document.getElementById(optionId(active.value))?.scrollIntoView({ block: 'nearest' })
})
const selectedLabel = computed(() => props.options.find(option => String(option.value) === String(props.modelValue))?.label || props.placeholder || '请选择')
const enabled = computed(() => props.options.map((option, index) => option.disabled ? -1 : index).filter(index => index >= 0))
function toggle() {
  if (!opened.value) {
    active.value = props.options.findIndex(option => !option.disabled && String(option.value) === String(props.modelValue))
    if (active.value < 0) active.value = enabled.value[0] ?? -1
  }
  opened.value = !opened.value
}
function choose(option: SelectOption<T>) {
  if (option.disabled || props.disabled) return
  emit('update:modelValue', option.value)
  emit('change', option.value)
  close()
}
function close() { opened.value = false; trigger.value?.focus() }
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && opened.value) { event.preventDefault(); event.stopPropagation(); close(); return }
  if (event.key === 'Tab') { opened.value = false; return }
  if (props.disabled) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (!opened.value) { toggle(); return }
    const current = enabled.value.indexOf(active.value)
    const next = current + (event.key === 'ArrowDown' ? 1 : -1)
    active.value = enabled.value[Math.max(0, Math.min(enabled.value.length - 1, next))] ?? -1
    document.getElementById(optionId(active.value))?.scrollIntoView({ block: 'nearest' })
  }
  if (event.key === 'Enter' || event.key === ' ') {
    if (!opened.value) { event.preventDefault(); toggle(); return }
    const option = props.options[active.value]
    if (option) { event.preventDefault(); choose(option) }
  }
}
function outside(event: PointerEvent) { if (opened.value && !root.value?.contains(event.target as Node) && !panel.value?.contains(event.target as Node)) opened.value = false }
onMounted(() => { document.addEventListener('pointerdown', outside); window.addEventListener('resize', positionPanel); window.addEventListener('scroll', positionPanel, true) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); window.removeEventListener('resize', positionPanel); window.removeEventListener('scroll', positionPanel, true) })
</script>

<template>
  <div ref="root" class="styled-select" :class="{ opened, disabled }" @keydown="onKeydown">
    <button ref="trigger" :id="id" type="button" role="combobox" :aria-label="label" :aria-expanded="opened" :aria-valuetext="String(modelValue)" :aria-controls="listId" :aria-activedescendant="opened && active >= 0 ? optionId(active) : undefined" aria-haspopup="listbox" :disabled="disabled" @click="toggle">
      <span class="styled-select-value">{{ selectedLabel }}</span><span class="styled-select-arrow" aria-hidden="true">⌄</span>
    </button>
    <Teleport to="body"><div v-if="opened" ref="panel" :id="listId" class="styled-select-panel" :style="panelStyle" role="listbox" :aria-label="`${label}选项`" @keydown="onKeydown">
      <template v-for="(option,index) in options" :key="String(option.value)">
        <div v-if="option.group && option.group !== options[index - 1]?.group" class="styled-select-group">{{ option.group }}</div>
        <button :id="optionId(index)" type="button" role="option" :aria-label="option.label" :aria-selected="String(modelValue) === String(option.value)" :disabled="option.disabled" :class="{ active: active === index }" @mouseenter="active = index" @click="choose(option)">{{ option.label }}<span v-if="String(modelValue) === String(option.value)" aria-hidden="true">✓</span></button>
      </template>
    </div></Teleport>
  </div>
</template>

<style>
.styled-select { position: relative; width: 100%; min-width: 0; }
.styled-select > button[role=combobox] { display:flex; width:100%; min-width:0; min-height:44px; align-items:center; justify-content:space-between; gap:12px; padding:10px 12px; text-align:left; border:1px solid var(--line); border-radius:9px; background:#fff; color:var(--ink); }
.styled-select > button[aria-expanded=true] { outline:none; border-color:var(--focus); box-shadow:0 0 0 2px var(--mint-wash); }
.styled-select-value { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.styled-select-arrow { color:var(--muted); flex-shrink:0; }
.styled-select-panel { position:fixed; z-index:110; max-width:calc(100vw - 40px); max-height:min(340px,60vh); overflow:auto; padding:5px; border:1px solid var(--line); border-radius:12px; background:#fff; box-shadow:0 12px 36px #17203326; }
.styled-select-panel button { display:flex; width:100%; min-height:38px; align-items:center; justify-content:space-between; gap:12px; padding:8px 11px; border:0; border-radius:7px; background:#fff; color:var(--body); text-align:left; font-size:15px; }
.styled-select-panel button:hover,.styled-select-panel button.active { background:var(--mint-wash); color:var(--accent-ink); }
.styled-select-panel button[aria-selected=true] { background:#f0f9e9; color:var(--accent-ink); font-weight:650; }
.styled-select-panel button:disabled { opacity:.45; cursor:not-allowed; }
.styled-select-group { padding:8px 11px 4px; color:var(--muted); font-size:13px; font-weight:650; }
.styled-select.disabled { opacity:.55; }
@media(max-width:650px) { .styled-select-panel { position:fixed; top:auto; bottom:0; left:0; width:100%; max-width:100%; max-height:70vh; border-radius:16px 16px 0 0; padding:12px 16px max(20px,env(safe-area-inset-bottom)); } }
</style>
