<script setup lang="ts">
import {KeyRound,ChevronRight,ChevronLeft} from 'lucide-vue-next';
import {computed,nextTick,onMounted,ref,watch} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {accountRequest,accountUser} from '../accountState';
import GuestSignup from './GuestSignup.vue';
import AccountExtras from './AccountExtras.vue';
const name=ref(accountUser.value?.name||''),currentPassword=ref(''),password=ref(''),confirm=ref(''),proof=ref(''),recovery=ref(''),busy=ref(false),error=ref(''),notice=ref(''),sessions=ref(0),hasRecovery=ref(false);
const passwordOtp=ref(''),recoveryOtp=ref('');
const securityStatus=ref<{email:boolean;mfa:boolean}|null>(null),route=useRoute(),root=ref<HTMLElement|null>(null);
const router=useRouter();
const sections=[['profile','显示名称'],['password','登录密码'],['recovery','恢复码'],['email','账号邮箱'],['mfa','两步验证'],['devices','登录设备'],['delete','注销账号']] as const;
const detail=computed(()=>sections.find(([id])=>route.hash==='#account-'+id)?.[0]||'');
function openSection(id:string){void router.replace({path:route.path,query:route.query,hash:id?'#account-'+id:''});}
watch(detail,()=>{currentPassword.value='';password.value='';confirm.value='';proof.value='';passwordOtp.value='';recoveryOtp.value='';recovery.value='';error.value='';notice.value='';});
async function locateSection(){
  await nextTick();
  const target=[...(root.value?.querySelectorAll<HTMLElement>('[id]')||[])].find(node=>'#'+node.id===route.hash);
  target?.scrollIntoView({block:'start'});
}
watch(()=>route.hash,locateSection);
onMounted(locateSection);

const imported=ref<{goals:number;tasks:number;chats:number;notes:number;focus_sessions:number}|null>(null);
async function load(){const value=await accountRequest<{active_sessions:number;has_recovery_code:boolean;imported_workspace?:typeof imported.value}>('/profile');sessions.value=value.active_sessions;hasRecovery.value=value.has_recovery_code;imported.value=value.imported_workspace||null;}
async function run(action:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await action();}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
async function saveName(){await run(async()=>{const value=await accountRequest<{user:typeof accountUser.value}>('/profile',{name:name.value},'PATCH');accountUser.value=value.user;notice.value='显示名称已保存。';});}
async function changePassword(){if(password.value!==confirm.value){error.value='两次输入的密码不一致。';return;}await run(async()=>{await accountRequest('/password',{current_password:currentPassword.value,password:password.value,otp:passwordOtp.value});passwordOtp.value='';currentPassword.value='';password.value='';confirm.value='';location.replace('/login');});}
async function generateRecovery(){await run(async()=>{const value=await accountRequest<{recovery_code:string}>('/recovery-code',{current_password:proof.value,otp:recoveryOtp.value});recoveryOtp.value='';proof.value='';recovery.value=value.recovery_code;hasRecovery.value=true;notice.value='新恢复码已生成，旧码已失效。请立即妥善保存。';});}
async function revoke(){await run(async()=>{await accountRequest('/sessions/revoke-others',{});await load();notice.value='其他设备已退出，当前设备保持登录。';});}
async function copy(){try{await navigator.clipboard.writeText(recovery.value);notice.value='恢复码已复制，请保存到安全位置。';}catch{notice.value='请选中恢复码，手动复制保存。';}}
onMounted(()=>{if(accountUser.value?.kind!=='guest')void run(load);});
</script>
<template>
 <GuestSignup v-if="accountUser?.kind==='guest'"/>
 <section v-else ref="root" class="account-settings" aria-label="账号与安全">
  <template v-if="!detail">
    <section class="settings-card"><h3>个人资料</h3><button class="pref-row pref-action" @click="openSection('profile')"><b>显示名称</b><span>{{ accountUser?.name }}<ChevronRight :size="14"/></span></button></section>
    <section class="settings-card"><h3>登录与找回</h3><button v-for="[id,label] in sections.slice(1,-1)" :key="id" class="pref-row pref-action" @click="openSection(id)"><b>{{ label }}</b><span>{{ id==='recovery'?(hasRecovery?'已设置':'未设置'):id==='mfa'?(securityStatus?.mfa?'已开启':'未开启'):id==='email'?(securityStatus?.email?'已验证':'查看与绑定'):id==='devices'?'查看设备':'修改' }}<ChevronRight :size="14"/></span></button></section>
    <section class="settings-card"><button class="settings-link" @click="openSection('delete')">注销账号<ChevronRight :size="14"/></button></section>
  </template>
  <button v-else class="settings-link security-back" @click="openSection('')"><ChevronLeft :size="14"/>返回账号与安全</button>
  <div class="account-security-content">
  <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
  <div v-if="imported"><h3>原学习空间已接入</h3><p>已保留 {{ imported.goals }} 个计划、{{ imported.tasks }} 项任务、{{ imported.chats }} 个聊天、{{ imported.notes }} 篇笔记和 {{ imported.focus_sessions }} 条专注记录。打卡、历史版本、日期安排和原任务关联一并保留。</p></div>
  <form v-if="detail==='profile'" id="account-profile" class="panel preference-card" @submit.prevent="saveName"><h3>个人资料</h3><p>账号 {{ accountUser?.username }}</p><label>显示名称<input v-model="name" required maxlength="80" autocomplete="nickname" :disabled="busy"></label><button class="button secondary" :disabled="busy">保存名称</button></form>
  <form v-if="detail==='password'" id="account-password" class="panel preference-card" @submit.prevent="changePassword"><h3>修改密码</h3><p>修改成功后，所有设备需要使用新密码重新登录。</p><label>当前密码<input v-model="currentPassword" type="password" autocomplete="current-password" minlength="6" maxlength="256" required :disabled="busy"></label><div class="form-row"><label>新密码<input v-model="password" type="password" autocomplete="new-password" minlength="6" maxlength="256" required placeholder="至少 6 个字符" :disabled="busy"></label><label>确认新密码<input v-model="confirm" type="password" autocomplete="new-password" minlength="6" maxlength="256" required :disabled="busy"></label></div><details data-disclosure="inline" class="security-extra"><summary><KeyRound :size="16" aria-hidden="true" class="disclosure-icon"/>使用两步验证</summary><label>修改密码的动态验证码或备用码<input v-model="passwordOtp" autocomplete="one-time-code" maxlength="100" placeholder="已启用两步验证时填写" :disabled="busy"></label></details><button class="button secondary" :disabled="busy">更新密码并重新登录</button></form>
  <form v-if="detail==='recovery'" id="account-recovery" class="panel preference-card" @submit.prevent="generateRecovery"><h3>账号恢复码</h3><p>{{ hasRecovery?'已设置恢复码。已有恢复码无法再次查看；需要时可以生成新码，旧码立即失效。':'尚未设置恢复码。设置后，忘记密码时可以自行找回账号。' }}恢复码只显示一次，不会发送到邮箱或手机。</p><label>验证当前密码<input v-model="proof" type="password" autocomplete="current-password" minlength="6" maxlength="256" required :disabled="busy"></label><label>恢复码操作的动态验证码或备用码<input v-model="recoveryOtp" autocomplete="one-time-code" maxlength="100" placeholder="已启用两步验证时填写" :disabled="busy"></label><button class="button secondary" :disabled="busy">生成新恢复码</button><template v-if="recovery"><code class="account-secret" data-testid="settings-recovery-code">{{ recovery }}</code><div class="set-actions"><button type="button" class="button secondary" @click="copy">复制恢复码</button><button type="button" class="button subtle" @click="recovery=''">已保存，隐藏恢复码</button></div></template></form>
  <section v-if="detail==='devices'" class="panel preference-card"><h3>登录设备</h3><p>当前有 {{ sessions }} 个有效登录会话。</p><button type="button" class="button secondary" :disabled="busy" @click="revoke">退出其他设备</button></section>
    <AccountExtras :detail="detail" @status="securityStatus=$event"/>
  </div>

 </section>
</template>
<style scoped>
.account-settings .account-security-content {min-width:0}
.account-settings .panel {padding:17px 19px;margin-bottom:14px;max-width:none}
.account-settings form>h3 {margin:0 0 7px}
.account-settings .security-extra {margin:8px 0;color:var(--muted);font-size:12px}
.account-settings .security-extra summary {cursor:pointer}
.account-settings :target {scroll-margin-top:14px}
.security-summary h2 {font-size:16px}.account-settings h3{font-size:16px;margin:0}.account-settings label{display:grid;gap:6px;max-width:none;margin:10px 0}.account-settings input{min-width:0;width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:7px;background:var(--surface);color:var(--text);font:inherit;font-size:14px}.account-settings input:focus-visible{outline:2px solid var(--accent-ink);outline-offset:2px}.account-settings .button{justify-self:start;max-width:100%;white-space:normal}.account-settings [role=alert]{color:var(--danger)}.account-secret{display:block;overflow-wrap:anywhere;user-select:all;padding:16px;background:var(--surface-muted);border:1px solid var(--border);border-radius:12px;line-height:1.8;max-width:440px}
</style>
