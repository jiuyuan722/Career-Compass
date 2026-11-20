<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import type { User } from './api'
const props = defineProps<{ user: User; disabled: boolean }>()
const emit = defineEmits<{ logout: []; switch: []; personal: []; account: [] }>()
const root = ref<HTMLElement | null>(null)
const opened = ref(false)
function outside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) opened.value = false }
function escape(event: KeyboardEvent) { if (event.key === 'Escape') opened.value = false }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', escape) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape) })
</script>
<template>
  <div ref="root" class="account-menu">
    <button class="account-trigger" type="button" aria-label="账号菜单" aria-haspopup="menu" :aria-expanded="opened" :disabled="disabled" @click="opened = !opened"><span class="account-avatar"><img v-if="user.avatar" :src="user.avatar" alt="" /><template v-else>{{ user.name.slice(0,1) }}</template></span><span class="account-name">{{ user.name }}</span><span aria-hidden="true">⌄</span></button>
    <div v-if="opened" class="account-popup" role="menu" aria-label="账号操作"><button role="menuitem" @click="opened = false; emit('personal')">个人信息</button><button role="menuitem" @click="opened = false; emit('account')">账号信息</button><button role="menuitem" @click="opened = false; emit('switch')">切换账号</button><button role="menuitem" @click="opened = false; emit('logout')">退出登录</button></div>

  </div>
</template>
<style scoped>
.account-menu{position:relative}.account-trigger{display:flex;align-items:center;gap:10px;background:transparent;border:0;padding:0;color:var(--ink);cursor:pointer}.account-avatar{display:grid;place-items:center;width:38px;height:38px;border-radius:50%;overflow:hidden;background:var(--mint);color:var(--ink);flex-shrink:0}.account-avatar img{width:100%;height:100%;object-fit:cover}.account-name{font-size:15px;font-weight:600}.account-popup{position:absolute;right:0;top:calc(100% + 12px);min-width:170px;padding:7px;background:white;border:1px solid var(--line);box-shadow:0 14px 40px #1026191a;border-radius:15px;z-index:120}.account-popup button{display:block;width:100%;text-align:left;border:0;border-radius:9px;padding:12px 15px;background:white;cursor:pointer;color:var(--ink)}.account-popup button:hover,.account-popup button:focus-visible{background:#ecffe0}.profile-dialog{border:1px solid var(--line);border-radius:24px;padding:28px;width:min(520px,calc(100vw - 32px));max-height:85vh;overflow:auto;color:var(--ink)}.profile-dialog::backdrop{background:#11291d66}.profile-dialog header{display:flex;align-items:center;justify-content:space-between;margin-bottom:22px}.profile-dialog h2{font-size:24px;margin:0}.profile-dialog h3{font-size:17px}.profile-dialog label{display:grid;gap:7px;font-size:15px;margin-bottom:16px}.profile-dialog input{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:9px;font:inherit}.profile-avatar-row{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:22px}.large{width:68px;height:68px;font-size:24px}.avatar-upload{position:relative;padding:10px 16px;border:1px solid var(--line);border-radius:25px;cursor:pointer;margin:0!important}.avatar-upload input{position:absolute;inset:0;opacity:0;cursor:pointer}.password-form{border-top:1px solid var(--line);padding-top:15px;margin-top:28px}[role=alert]{color:#b03535}[role=status]{color:#147346}@media(max-width:650px){.account-name{display:none}}
</style>
