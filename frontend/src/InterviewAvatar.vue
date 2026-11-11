<template>
  <div class="interview-orb" aria-hidden="true"><span /><span /></div>
</template>
<style scoped>
.interview-orb { width:124px; height:124px; flex-shrink:0; border-radius:36% 50% 43% 48%; background:radial-gradient(circle at 30% 23%,#ecffe0 0%,#86ffd0 30%,#00dc98 63%,#0a7855 100%); box-shadow:inset -10px -14px 25px #00674735,0 16px 35px #00bd7d23; display:flex; align-items:center; justify-content:center; gap:16px; transform:rotate(-8deg); }
.interview-orb span { width:8px; height:18px; background:#0b4e37; border-radius:20px; transform:rotate(8deg); }
.interview-orb span:last-child { height:14px; }
@media(max-width:700px) { .interview-orb { width:94px; height:94px; } }
</style>
