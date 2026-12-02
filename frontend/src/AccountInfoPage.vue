<script setup lang="ts">
import { ref } from 'vue'
import { api, json } from './api'
import type { User } from './api'
const props = defineProps<{ user: User }>()
const emit = defineEmits<{ updated: [user: User]; back: [] }>()
const name = ref(''), username = ref(''), avatar = ref<string | null>(null)
const profileCurrentPassword = ref(''), passwordCurrentPassword = ref(''), password = ref(''), confirmation = ref('')
const busy = ref(false), error = ref(''), notice = ref('')
name.value = props.user.name; username.value = props.user.username; avatar.value = props.user.avatar || null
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
  try { emit('updated', await api<User>('/auth/profile', json('PATCH', { name: name.value, username: username.value, avatar: avatar.value, current_password: profileCurrentPassword.value }))); profileCurrentPassword.value = ''; notice.value = '账号信息已保存' }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '保存失败' } finally { busy.value = false }
}
async function savePassword() {
  if (password.value !== confirmation.value) { error.value = '两次输入的新密码不一致'; return }
  busy.value = true; error.value = ''; notice.value = ''
  try { emit('updated', await api<User>('/auth/password', json('POST', { current_password: passwordCurrentPassword.value, password: password.value }))); passwordCurrentPassword.value = ''; password.value = ''; confirmation.value = ''; notice.value = '密码已修改' }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '修改失败' } finally { busy.value = false }
}
</script>
<template><section class="account-page" aria-label="账号信息页面"><button type="button" class="link" :disabled="busy" @click="emit('back')">← 返回</button><h1>账号信息</h1><div class="account-content">      <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
      <form @submit.prevent="saveProfile"><div class="profile-avatar-row"><span class="account-avatar large"><img v-if="avatar" :src="avatar" alt="头像预览" /><template v-else>{{ name.slice(0,1) }}</template></span><label class="avatar-upload">修改头像<input type="file" accept="image/jpeg,image/png,image/webp" aria-label="修改头像" :disabled="busy" @change="chooseAvatar" /></label><button v-if="avatar" class="secondary" type="button" :disabled="busy" @click="avatar = null">移除头像</button></div><label>账号<input v-model="username" required minlength="3" maxlength="254" autocomplete="username" :disabled="busy" /></label><label v-if="username !== user.username">当前密码<input v-model="profileCurrentPassword" type="password" autocomplete="current-password" required :disabled="busy" /></label><button class="primary" :disabled="busy">保存账号信息</button></form>
      <form class="password-form" @submit.prevent="savePassword"><h3>修改密码</h3><label>当前密码<input v-model="passwordCurrentPassword" type="password" required autocomplete="current-password" :disabled="busy" /></label><label>新密码<input v-model="password" type="password" minlength="10" maxlength="128" required autocomplete="new-password" :disabled="busy" /></label><label>确认新密码<input v-model="confirmation" type="password" minlength="10" maxlength="128" required autocomplete="new-password" :disabled="busy" /></label><button class="primary" :disabled="busy">修改密码</button></form>
</div></section></template><style scoped>.account-page{border:1px solid var(--line);border-radius:24px;padding:28px;max-width:760px;margin:32px auto 80px;color:var(--ink)}.account-page::backdrop{background:#11291d66}.account-page header{display:flex;align-items:center;justify-content:space-between;margin-bottom:22px}.account-page h2{font-size:24px;margin:0}.account-page h3{font-size:17px}.account-page label{display:grid;gap:7px;font-size:15px;margin-bottom:16px}.account-page input{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:9px;font:inherit}.profile-avatar-row{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:22px}.large{width:68px;height:68px;font-size:24px}.avatar-upload{position:relative;padding:10px 16px;border:1px solid var(--line);border-radius:25px;cursor:pointer;margin:0!important}.avatar-upload input{position:absolute;inset:0;opacity:0;cursor:pointer}.password-form{border-top:1px solid var(--line);padding-top:15px;margin-top:28px}[role=alert]{color:#b03535}[role=status]{color:#147346}@media(max-width:650px){.account-name{display:none}}
 .account-avatar{display:grid;place-items:center;border-radius:50%;overflow:hidden;background:var(--mint);flex-shrink:0}.account-avatar img{width:100%;height:100%;object-fit:cover}.account-page h1{font-size:32px;margin:24px 0}.account-content{padding:32px;background:white;border:1px solid var(--line);border-radius:20px}@media(max-width:650px){.account-page{padding:0;border:0}.account-content{padding:22px}}</style>