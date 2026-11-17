<script setup lang="ts">
import {ref} from 'vue'
import {api,json} from './api'
import type {User} from './api'
import StyledSelect from './StyledSelect.vue'
const props=defineProps<{user:User}>()
const emit=defineEmits<{updated:[user:User];back:[]}>()
const name=ref(props.user.name), age=ref(props.user.personal_info?.age?.toString() || '')
const gender=ref(props.user.personal_info?.gender || ''), university=ref(props.user.personal_info?.university || ''), education=ref(props.user.personal_info?.education || '')
const busy=ref(false), error=ref(''), saved=ref(false)
const options=(items:string[])=>[{value:'',label:'请选择'},...items.map(value=>({value,label:value}))]
async function save(){busy.value=true;error.value='';saved.value=false;try{emit('updated',await api<User>('/auth/personal-info',json('PATCH',{name:name.value,age:age.value===''?null:Number(age.value),gender:gender.value,university:university.value,education:education.value})));saved.value=true}catch(cause){error.value=cause instanceof Error?cause.message:'保存失败'}finally{busy.value=false}}
</script>
<template>
<section class="personal-page" aria-label="个人信息页面"><button type="button" class="link" :disabled="busy" @click="emit('back')">← 返回</button><header><h1>个人信息</h1></header><form @submit.prevent="save"><div class="personal-heading"><span class="profile-avatar"><img v-if="user.avatar" :src="user.avatar" alt="头像"/><template v-else>{{name.slice(0,1)}}</template></span><div><h2>{{user.name}}</h2><p>{{user.username}}</p></div></div><p v-if="error" role="alert">{{error}}</p><p v-if="saved" role="status">个人信息已保存</p><div class="personal-fields"><label>姓名<input v-model="name" required maxlength="80" :disabled="busy" autocomplete="name"/></label><label>年龄<input v-model="age" type="number" min="1" max="120" step="1" :disabled="busy"/></label><div><label id="personal-gender-label">性别</label><StyledSelect label="性别" v-model="gender" :options="options(['男','女','不愿透露'])" :disabled="busy"/></div><label>毕业院校<input v-model="university" maxlength="200" :disabled="busy"/></label><div><label>学历层次</label><StyledSelect label="学历层次" v-model="education" :options="options(['高中及以下','中专/中职','大专','本科','硕士','博士','其他'])" :disabled="busy"/></div></div><footer><button type="submit" class="primary" :disabled="busy">{{busy?'保存中…':'保存个人信息'}}</button></footer></form></section>
</template>
<style scoped>
.personal-page{max-width:900px;margin:32px auto 80px}.personal-page header{margin:26px 0}.personal-page h1{font-size:34px;margin:0}.personal-page form{border:1px solid var(--line);border-radius:24px;background:white;padding:36px}.personal-heading{display:flex;align-items:center;gap:20px;padding-bottom:28px;margin-bottom:28px;border-bottom:1px solid var(--line)}.profile-avatar{width:68px;height:68px;display:grid;place-items:center;overflow:hidden;background:var(--mint);border-radius:50%;font-size:24px}.profile-avatar img{width:100%;height:100%;object-fit:cover}.personal-heading h2{font-size:21px;margin:0 0 8px}.personal-heading p{color:var(--muted);margin:0;font-size:13px}.personal-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}.personal-fields label{display:grid;gap:9px;font-size:13px;margin:0 0 8px}.personal-fields input{width:100%;min-height:44px;padding:10px 12px;border:1px solid var(--line);border-radius:9px;font:inherit;color:var(--ink);background:white}.personal-page footer{margin-top:32px;display:flex;justify-content:flex-end}[role=alert]{color:#b03535}[role=status]{color:#147346}@media(max-width:650px){.personal-page{margin:20px auto}.personal-page form{padding:24px}.personal-fields{grid-template-columns:1fr;gap:18px}}
</style>
