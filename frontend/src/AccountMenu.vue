<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { api, json } from './api'
import type { User } from './api'
const props = defineProps<{ user: User; disabled: boolean }>()
const emit = defineEmits<{ updated: [user: User]; logout: []; switch: [] }>()
const root = ref<HTMLElement | null>(null)
const opened = ref(false)
const profileVisible = ref(false)
const dialog = ref<HTMLDialogElement | null>(null)
const name = ref(''), username = ref(''), avatar = ref<string | null>(null)
const currentPassword = ref(''), password = ref(''), confirmation = ref('')
const busy = ref(false), error = ref(''), notice = ref('')
function openProfile() {
  opened.value = false; name.value = props.user.name; username.value = props.user.username; avatar.value = props.user.avatar || null
  currentPassword.value = ''; password.value = ''; confirmation.value = ''; error.value = ''; notice.value = ''; profileVisible.value = true; dialog.value?.showModal()
}
function outside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) opened.value = false }
function escape(event: KeyboardEvent) { if (event.key === 'Escape') opened.value = false }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', escape) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape) })
async function chooseAvatar(event: Event) {
  const input = event.target as HTMLInputElement, file = input.files?.[0]; input.value = ''
  if (!file) return
  if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) { error.value = '请选择 5 MB 以内的 JPG、PNG 或 WebP 图片'; return }
  busy.value = true; error.value = ''
  try {
    const bitmap = await createImageBitmap(file)
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 192
    const ctx = canvas.getContext('2d')!; ctx.fillStyle = '#ffffff'; ctx.fillRect(0,0,192,192)
    const size = Math.min(bitmap.width,bitmap.height)
    ctx.drawImage(bitmap,(bitmap.width-size)/2,(bitmap.height-size)/2,size,size,0,0,192,192); bitmap.close()
    avatar.value = canvas.toDataURL('image/jpeg',.85)
  } catch { error.value = '图片读取失败，请重新选择' } finally { busy.value = false }
}
async function saveProfile() {
  busy.value = true; error.value = ''; notice.value = ''
  try { emit('updated', await api<User>('/auth/profile', json('PATCH', { name: name.value, username: username.value, avatar: avatar.value, current_password: currentPassword.value }))); currentPassword.value = ''; notice.value = '个人信息已保存' }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '保存失败' } finally { busy.value = false }
}
async function savePassword() {
  if (password.value !== confirmation.value) { error.value = '两次输入的新密码不一致'; return }
  busy.value = true; error.value = ''; notice.value = ''
  try { emit('updated', await api<User>('/auth/password', json('POST', { current_password: currentPassword.value, password: password.value }))); currentPassword.value = ''; password.value = ''; confirmation.value = ''; notice.value = '密码已修改' }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '修改失败' } finally { busy.value = false }
}
</script>
<template>
  <div ref="root" class="account-menu">
    <button class="account-trigger" type="button" aria-label="账号菜单" aria-haspopup="menu" :aria-expanded="opened" :disabled="disabled" @click="opened = !opened"><span class="account-avatar"><img v-if="user.avatar" :src="user.avatar" alt="" /><template v-else>{{ user.name.slice(0,1) }}</template></span><span class="account-name">{{ user.name }}</span><span aria-hidden="true">⌄</span></button>
    <div v-if="opened" class="account-popup" role="menu" aria-label="账号操作"><button role="menuitem" @click="openProfile">个人信息</button><button role="menuitem" @click="opened = false; emit('switch')">切换账号</button><button role="menuitem" @click="opened = false; emit('logout')">退出登录</button></div>
    <dialog ref="dialog" class="profile-dialog" aria-label="个人信息" @cancel="busy && $event.preventDefault()" @close="profileVisible = false"><header><h2>个人信息</h2><button type="button" class="secondary" :disabled="busy" aria-label="关闭个人信息" @click="dialog?.close()">关闭</button></header>
      <template v-if="profileVisible">
      <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
      <form @submit.prevent="saveProfile"><div class="profile-avatar-row"><span class="account-avatar large"><img v-if="avatar" :src="avatar" alt="头像预览" /><template v-else>{{ name.slice(0,1) }}</template></span><label class="avatar-upload">修改头像<input type="file" accept="image/jpeg,image/png,image/webp" aria-label="修改头像" :disabled="busy" @change="chooseAvatar" /></label><button v-if="avatar" class="secondary" type="button" :disabled="busy" @click="avatar = null">移除头像</button></div><label>姓名<input v-model="name" required maxlength="80" :disabled="busy" /></label><label>账号<input v-model="username" required minlength="3" maxlength="254" autocomplete="username" :disabled="busy" /></label><label v-if="username !== user.username">当前密码<input v-model="currentPassword" type="password" autocomplete="current-password" required :disabled="busy" /></label><button class="primary" :disabled="busy">保存个人信息</button></form>
      <form class="password-form" @submit.prevent="savePassword"><h3>修改密码</h3><label>当前密码<input v-model="currentPassword" type="password" required autocomplete="current-password" :disabled="busy" /></label><label>新密码<input v-model="password" type="password" minlength="10" maxlength="128" required autocomplete="new-password" :disabled="busy" /></label><label>确认新密码<input v-model="confirmation" type="password" minlength="10" maxlength="128" required autocomplete="new-password" :disabled="busy" /></label><button class="primary" :disabled="busy">修改密码</button></form>
      </template>
    </dialog>
  </div>
</template>
<style scoped>
.account-menu{position:relative}.account-trigger{display:flex;align-items:center;gap:10px;background:transparent;border:0;padding:0;color:var(--ink);cursor:pointer}.account-avatar{display:grid;place-items:center;width:38px;height:38px;border-radius:50%;overflow:hidden;background:var(--mint);color:var(--ink);flex-shrink:0}.account-avatar img{width:100%;height:100%;object-fit:cover}.account-name{font-size:13px;font-weight:600}.account-popup{position:absolute;right:0;top:calc(100% + 12px);min-width:170px;padding:7px;background:white;border:1px solid var(--line);box-shadow:0 14px 40px #1026191a;border-radius:15px;z-index:120}.account-popup button{display:block;width:100%;text-align:left;border:0;border-radius:9px;padding:12px 15px;background:white;cursor:pointer;color:var(--ink)}.account-popup button:hover,.account-popup button:focus-visible{background:#ecffe0}.profile-dialog{border:1px solid var(--line);border-radius:24px;padding:28px;width:min(520px,calc(100vw - 32px));max-height:85vh;overflow:auto;color:var(--ink)}.profile-dialog::backdrop{background:#11291d66}.profile-dialog header{display:flex;align-items:center;justify-content:space-between;margin-bottom:22px}.profile-dialog h2{font-size:24px;margin:0}.profile-dialog h3{font-size:17px}.profile-dialog label{display:grid;gap:7px;font-size:13px;margin-bottom:16px}.profile-dialog input{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:9px;font:inherit}.profile-avatar-row{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:22px}.large{width:68px;height:68px;font-size:24px}.avatar-upload{position:relative;padding:10px 16px;border:1px solid var(--line);border-radius:25px;cursor:pointer;margin:0!important}.avatar-upload input{position:absolute;inset:0;opacity:0;cursor:pointer}.password-form{border-top:1px solid var(--line);padding-top:15px;margin-top:28px}[role=alert]{color:#b03535}[role=status]{color:#147346}@media(max-width:650px){.account-name{display:none}}
</style>
