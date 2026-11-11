<template>
  <section class="resume-upload-wait" aria-labelledby="resume-upload-wait-title">
    <div class="wait-content" role="status">
      <div class="hourglass-tile" aria-hidden="true">
        <svg class="hourglass" viewBox="0 0 64 64" fill="none">
          <path class="sand" d="M25 20h14c-.5 4-4 7-7 9-3-2-6.5-5-7-9Zm0 24h14c-.5-4-4-7-7-9-3 2-6.5 5-7 9Z" />
          <path d="M16 13h32M16 51h32M20 13v6c0 6 5 10 10 13-5 3-10 7-10 13v6m24-38v6c0 6-5 10-10 13 5 3 10 7 10 13v6" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </div>
      <h1 id="resume-upload-wait-title">正在上传并解析简历…</h1>
    </div>
  </section>
</template>

<style scoped>
.resume-upload-wait {
  display: grid;
  min-block-size: clamp(320px, 66svh, 640px);
  padding: 40px 0;
  place-items: center;
  text-align: center;
}

.wait-content {
  display: grid;
  gap: 24px;
  justify-items: center;
}

.hourglass-tile {
  display: grid;
  inline-size: 108px;
  block-size: 108px;
  place-items: center;
  border: 1px solid var(--mint-line);
  border-radius: 8px 32px 32px;
  background: var(--mint-wash);
  color: var(--ink);
}

.hourglass {
  inline-size: 64px;
  block-size: 64px;
  animation: hourglass-flip 1.8s infinite;
}

.sand { fill: var(--accent-ink); }

h1 { margin: 0; font-size: clamp(22px, 3vw, 30px); }

@keyframes hourglass-flip {
  0%, 28% { transform: translateY(0) rotate(0deg); }
  48% { transform: translateY(-16px) rotate(80deg); }
  67%, 100% { transform: translateY(0) rotate(180deg); }
}

@media (prefers-reduced-motion: reduce) {
  .hourglass { animation: none; }
}
</style>
