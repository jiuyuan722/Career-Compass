<script setup lang="ts">
withDefaults(defineProps<{ label?: string; card?: boolean }>(), { label: '正在处理' })
</script>

<template>
  <div class="processing-indicator" :class="{ 'processing-card': card }"
    :role="card ? 'region' : 'status'" :aria-label="card ? label : undefined">
    <span class="wait-spinner" aria-hidden="true"></span>
    <span :role="card ? 'status' : undefined">{{ label }}</span>
  </div>
</template>

<style scoped>
.processing-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  line-height: 1.35;
}

.processing-card {
  position: fixed;
  z-index: 15;
  inset: 50% auto auto 50%;
  transform: translate(-50%, -50%);
  pointer-events: none;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 24px;
  inline-size: min(calc(100% - 32px), 324px);
  min-block-size: 248px;
  padding: 28px 24px;
  border: 1px solid #deebe6;
  border-radius: 24px;
  background: #fff;
  box-shadow: 0 18px 44px rgba(35, 112, 98, .12), 0 3px 12px rgba(35, 112, 98, .04);
  font-size: 20px;
  font-weight: 700;
}

.wait-spinner {
  --ring-width: 2.5px;
  --ring-color: #2ebc98;
  --ring-cap: radial-gradient(circle closest-side, var(--ring-color) 90%, transparent);
  flex: none;
  inline-size: 18px;
  aspect-ratio: 1;
  border-radius: 50%;
  background:
    var(--ring-cap) top center / var(--ring-width) var(--ring-width) no-repeat,
    var(--ring-cap) right center / var(--ring-width) var(--ring-width) no-repeat,
    conic-gradient(#e5eeeb 90deg, var(--ring-color) 90deg);
  mask: radial-gradient(farthest-side, transparent calc(100% - var(--ring-width) - .5px), #000 calc(100% - var(--ring-width) + .5px));
  animation: wait-spin 1.2s linear infinite;
}

.processing-card .wait-spinner {
  --ring-width: 9px;
  inline-size: clamp(76px, 24vw, 104px);
}

@keyframes wait-spin { to { transform: rotate(1turn); } }

@media (prefers-reduced-motion: reduce) {
  .wait-spinner { animation: none; }
}
</style>
