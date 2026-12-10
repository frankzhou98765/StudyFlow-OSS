<script setup lang="ts">

import {ref} from 'vue';
import {accountRequest} from '../accountState';
import {ArrowRight,KeyRound,MailCheck} from 'lucide-vue-next';
import PublicHeader from './PublicHeader.vue';
const params=new URLSearchParams(location.hash.slice(1)),kind=params.get('kind')||'reset',token=ref(params.get('token')||''),username=ref(''),password=ref(''),confirmation=ref(''),otp=ref(''),busy=ref(false),error=ref(''),notice=ref(''),recovery=ref('');
const tokenFromLink=!!token.value;
history.replaceState(null,'','/account-action');
async function submit(){if(busy.value)return;if(kind==='reset'&&password.value!==confirmation.value){error.value='两次密码不一致';return;}busy.value=true;error.value='';try{if(kind==='verify'){await accountRequest('/email/confirm',{token:token.value});notice.value='邮箱已验证，可以返回学习空间。';}else if(kind==='recover-email'){const value=await accountRequest<{message:string}>('/email/recover',{username:username.value});notice.value=value.message;}else if(kind==='cancel'){await accountRequest('/deletion/cancel',{username:username.value,password:password.value,otp:otp.value});notice.value='注销已撤回，请重新登录。';}else{const value=await accountRequest<{recovery_code:string}>('/reset/confirm',{token:token.value,password:password.value,otp:otp.value});recovery.value=value.recovery_code;notice.value='密码已设置，请保存新的恢复码，然后返回登录。';}password.value='';confirmation.value='';otp.value='';}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
</script>
<template>
  <div class="account-gate">
    <PublicHeader compact back-to="/login" back-label="登录"/>
    <main class="account-main account-action">
      <form class="account-card" aria-label="账号操作" @submit.prevent="submit">
        <div class="account-heading">
          <span class="account-symbol"><MailCheck v-if="kind==='verify'" :size="20"/><KeyRound v-else :size="20"/></span>
          <h1>{{ kind==='verify'?'验证邮箱':kind==='recover-email'||kind==='reset'&&tokenFromLink?'通过邮箱找回':kind==='cancel'?'撤回账号注销':'设置登录密码' }}</h1>
          <p v-if="kind==='verify'">确认将此邮箱用于账号验证与找回。</p>
          <p v-else-if="kind==='reset'">为这个账号设置新的登录密码。</p>
        </div>
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-if="notice" role="status">{{ notice }}</p>
        <template v-if="!notice">
          <dl v-if="kind==='verify'" class="plan-facts account-action-facts">
            <div><dt>操作</dt><dd>验证邮箱</dd></div>
            <div><dt>状态</dt><dd>{{ token ? '等待确认' : '缺少验证凭据' }}</dd></div>
          </dl>
          <label v-if="['recover-email','cancel'].includes(kind)">账号<input v-model="username" autocomplete="username" required maxlength="64"></label>
          <label v-if="kind==='reset'&&!tokenFromLink">一次性重置凭据<input v-model="token" autocomplete="off" required maxlength="100"></label>
          <label v-if="['reset','cancel'].includes(kind)">{{ kind==='cancel'?'登录密码':'新密码' }}<input v-model="password" type="password" minlength="6" maxlength="256" required :autocomplete="kind==='cancel'?'current-password':'new-password'"></label>
          <label v-if="kind==='reset'">再次输入新密码<input v-model="confirmation" type="password" required minlength="6" autocomplete="new-password"></label>
          <details data-disclosure="inline" v-if="['reset','cancel'].includes(kind)" class="account-action-otp"><summary><KeyRound :size="16" aria-hidden="true" class="disclosure-icon"/>使用两步验证</summary><label>动态验证码或备用码<input v-model="otp" autocomplete="one-time-code" placeholder="已启用两步验证时填写"></label></details>
          <button class="button primary" :disabled="busy||kind==='verify'&&!token"><ArrowRight :size="15"/>{{ busy?'正在处理…':kind==='verify'?'确认验证':kind==='reset'?'重置密码':'确认操作' }}</button>
        </template>
        <template v-if="recovery"><p>恢复码只显示一次，请保存。</p><code class="recovery-secret">{{ recovery }}</code></template>
        <a v-if="notice" class="button secondary" :href="kind==='verify'?'/':'/login'">{{ kind==='verify'?'返回学习空间':'返回登录' }}</a>
      </form>
    </main>
    <footer class="account-footer">知序 · 学习规划</footer>
  </div>
</template>
<style scoped>
.account-action {max-width:340px}
.account-action .account-symbol {width:34px;height:34px;border-radius:7px;margin-bottom:9px}
.account-action .account-action-facts {margin:0}
.account-action-otp{font-size:12px;color:var(--muted)}
.account-action-otp summary{cursor:pointer}
.account-action-otp label{display:grid;gap:5px;margin-top:8px}
</style>
