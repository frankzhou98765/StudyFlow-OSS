<script setup lang="ts">
import { RefreshCw } from 'lucide-vue-next';
import {CircleHelp} from 'lucide-vue-next';
import { ref, onMounted, onUnmounted, defineAsyncComponent, computed, watch, nextTick } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ArrowRight, Eye, EyeOff, ShieldCheck, BookOpen, ChevronDown } from 'lucide-vue-next';
import { accountRequest, rememberAccount, announceAccountChange, AccountError, registrationOpen as registration, accountUser, type AccountUser } from './accountState';
import { configureStorageUser } from './userStorage';
import { guestLocation, clearPublicGoal, rememberPublicGoal, preparePublicGoal, hasOwnedPublicGoal, safeReturnPath } from './publicEntry';
import AccountAction from './components/AccountAction.vue';
import PublicHeader from './components/PublicHeader.vue';
import LandingView from './views/LandingView.vue';
import NotFoundView from './views/NotFoundView.vue';
import PublicStudyExample from './components/PublicStudyExample.vue';
import { readUpgrade, storeUpgrade, type GuestUpgrade } from './guestUpgrade';

const App = defineAsyncComponent(() => import('./App.vue'));
type AuthSession = { user: AccountUser; csrf: string;demo_set_id?:string };
type AuthStatus = { enabled: boolean; registration_open?: boolean; guest_enabled?: boolean; mail_ready?: boolean; user: AccountUser | null; csrf: string | null; upgraded_guest_id?:string|null;recovery_pending?:boolean };
const route = useRoute(), router = useRouter();
const ready = ref(false), enabled = ref(false), guestEnabled = ref(false), mailReady = ref(false);
const login = ref(''), password = ref(''), confirm = ref(''), otp = ref(''), busy = ref(false), error = ref(''), connectionError = ref('');
const mode = computed(() => route.path === '/register' ? 'register' : route.path === '/recover' ? 'recover' : 'login');
const actionPage = computed(() => route.path === '/account-action');
const missingPage=computed(()=>route.name==='not-found');
const authPage = computed(() => ['/login', '/register', '/recover'].includes(route.path));
const signedIn = computed(() => ready.value && (!enabled.value || !!accountUser.value));
const guestSession = computed(() => accountUser.value?.kind === 'guest');
const intent=ref(readUpgrade()), upgraded=ref(''), identityChecked=ref(false);
const guestBackPath = computed(() => safeReturnPath(route.query.guest_return || intent.value?.returnTo || guestLocation('return')));
const reissue = computed(()=>!!intent.value&&accountUser.value?.id===intent.value.id&&!guestSession.value&&!recovery.value);
const reauthenticate = computed(()=>!!intent.value&&!reissue.value&&!recovery.value&&accountUser.value?.id!==intent.value.id);
const orphanGuestForm=computed(()=>mode.value==='register'&&!!route.query.guest_return&&!intent.value&&!guestSession.value);
const visiblePassword = ref(false), otpExpanded = ref(false), otpInput = ref<HTMLInputElement | null>(null);
const recoveryInput = ref(''), recovery = ref(''), saved = ref(false), notice = ref(''), entryPending = ref(false);
const entryFromLanding = ref(false);
const landing = computed(() => route.path === '/' && !reissue.value&&!reauthenticate.value&& (!signedIn.value || entryPending.value&&entryFromLanding.value));
const title=computed(()=>{
  if(reauthenticate.value)return '核对注册结果';
  if(mode.value==='recover')return '找回你的学习空间';
  if(mode.value==='register')return guestSession.value?'保留这次学习记录':'创建知序账号';
  return guestSession.value?'登录已有账号':'登录知序';
});
const splitView=computed(()=>ready.value&&!recovery.value&&!reissue.value&&!reauthenticate.value&&!orphanGuestForm.value&&!entryPending.value&&(mode.value!=='register'||registration.value));
let checkVersion=0;
function setIntent(value:GuestUpgrade|null){storeUpgrade(value);intent.value=value;}
function rememberGuestForm(){
  if(mode.value==='register'&&guestSession.value&&accountUser.value&&!intent.value)
    setIntent({id:accountUser.value.id,returnTo:guestBackPath.value,submitted:false,username:''});
}
function loginAgain(){
  password.value='';confirm.value='';error.value='';login.value=intent.value?.username||'';
  void router.replace({path:'/login',query:{verify_upgrade:'1'}});
}

function adopt(value: AuthSession) {
  rememberAccount({ enabled: true, user: value.user, csrf: value.csrf });
  configureStorageUser(value.user.id);
}
const retrying=ref(false);
async function reconnect(){
  if(retrying.value)return;
  retrying.value=true;
  try{await check();}finally{retrying.value=false;}
}
async function check() {
  if (busy.value) return;
  const version=++checkVersion;
  try {
    const value = await accountRequest<AuthStatus>('/status');
    if(version!==checkVersion||busy.value)return;
    const previous=accountUser.value;
    if((ready.value||previous)&&previous?.id!==value.user?.id&&!intent.value){
      ready.value=false;clearPublicGoal();location.replace(value.user||route.path==='/'?'/':'/login');return;
    }
    if(previous&&value.user?.id!==previous.id)recovery.value='';
    rememberAccount(value); configureStorageUser(value.user?.id || '');
    // Acknowledging the recovery code in one tab also completes the other upgrade forms.
    const pending = intent.value;
    if (pending && !pending.ordinary && pending.id === value.user?.id && value.user.kind === 'user' && value.recovery_pending === false) {
      recovery.value = ''; setIntent(null);
      if (authPage.value) void router.replace(pending.returnTo);
    }
    if(!intent.value&&value.upgraded_guest_id)setIntent({id:value.upgraded_guest_id,returnTo:guestLocation('return',value.upgraded_guest_id),submitted:true,username:''});
    if(!intent.value&&value.recovery_pending&&value.user){
      setIntent({id:value.user.id,returnTo:guestLocation('return'),submitted:true,username:value.user.username});
    }
    enabled.value = value.enabled; upgraded.value=value.upgraded_guest_id||'';
    guestEnabled.value = !!value.guest_enabled; mailReady.value = !!value.mail_ready;
    identityChecked.value=true; ready.value = true; connectionError.value = '';
    rememberGuestForm();
  } catch { if(version===checkVersion){identityChecked.value=false;connectionError.value = '暂时无法连接学习空间，请恢复连接后核对身份。';} }
}

// AuthGate owns the public routes; the private workspace is never mounted for an anonymous visitor.
watch([ready, signedIn, guestSession, () => route.fullPath, busy, recovery, entryPending,intent], () => {
  if (!ready.value || busy.value || recovery.value || entryPending.value || actionPage.value||missingPage.value) return;
  if(orphanGuestForm.value)return;
  if(intent.value){
    if(reissue.value||reauthenticate.value){
      if(!authPage.value)void router.replace('/register');
      return;
    }
    if(authPage.value&&mode.value==='register')return;
    if(!authPage.value||!intent.value.submitted)setIntent(null);
  }
  if(guestSession.value&&mode.value==='register')rememberGuestForm();
  if(guestSession.value&&accountUser.value&&!authPage.value){
    guestLocation('return',accountUser.value.id,route.fullPath);
    if(route.path.startsWith('/sets/'))guestLocation('set',accountUser.value.id,route.fullPath);
  }
  if (signedIn.value && accountUser.value && (authPage.value&&!guestSession.value&&route.query.start==='1'||route.path==='/'&&hasOwnedPublicGoal())) void resumeEntry();
  else if (signedIn.value && authPage.value && !guestSession.value) void router.replace(safeReturnPath(route.query.next));
  else if (!signedIn.value && route.path !== '/' && !authPage.value) void router.replace({ path: '/login', query: { next: route.fullPath } });
}, { immediate: true });
watch(() => route.path, () => {
  password.value = ''; confirm.value = ''; recoveryInput.value = ''; otp.value = '';
  visiblePassword.value = false; otpExpanded.value = false; error.value = ''; notice.value = '';
  if (authPage.value) document.title = `${mode.value === 'register' ? '创建账号' : mode.value === 'recover' ? '找回密码' : '登录'} · 知序`;
  else document.title = '知序 · 智能学习规划';
  if(ready.value)rememberGuestForm();
}, { immediate: true });

async function switchMode(value: 'login' | 'register' | 'recover') {
  if (busy.value) return;
  const next = safeReturnPath(route.query.next);
  await router.push({ path: '/' + value, query: { ...(next !== '/' ? { next } : {}), ...(route.query.start === '1' ? { start: '1' } : {}), ...(route.query.guest_return ? { guest_return: guestBackPath.value } : {}) } });
}
async function enter(carryGoal = false, destination = safeReturnPath(route.query.next)) {
  let target = destination;
  if (carryGoal) { entryPending.value = true; target = await preparePublicGoal() || target; }
  else clearPublicGoal();
  password.value = ''; confirm.value = ''; recovery.value = '';
  announceAccountChange(); location.replace(target);
}
async function resumeEntry() {
  if (busy.value) return;
  busy.value = true; entryPending.value = true; error.value = '';
  try { await enter(true); }
  catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
async function guest(goal?: string) {
  if (busy.value || !ready.value || !guestEnabled.value) return;
  ++checkVersion; busy.value = true; error.value = '';
  try {
    if(guestSession.value&&goal===undefined){await router.push(guestBackPath.value);return;}
    if (goal !== undefined) rememberPublicGoal(goal);
    else if (route.query.start !== '1') clearPublicGoal();
    const value = await accountRequest<AuthSession>('/guest', {});
    entryFromLanding.value = route.path === '/'; entryPending.value = true; adopt(value);
    await enter(true,value.demo_set_id?`/sets/${encodeURIComponent(value.demo_set_id)}/daily`:'/');
  } catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
async function start(goal: string) {
  if (!ready.value || busy.value) return;
  if (guestEnabled.value) { await guest(goal); return; }
  try {
    rememberPublicGoal(goal);
    await router.push({ path: registration.value ? '/register' : '/login', query: { start: '1' } });
  } catch { error.value = '浏览器暂时无法保存目标，请稍后重试。'; }
}
async function submit() {
  if (busy.value) return;
  let focusOtp = false;
  error.value = ''; notice.value = '';
  if (!reissue.value&&mode.value !== 'login' && password.value !== confirm.value) { error.value = '两次输入的密码不一致。'; return; }
  ++checkVersion;
  busy.value = true;
  try {
    if(reissue.value){
      const result=await accountRequest<{recovery_code:string}>('/recovery-code',{current_password:password.value,otp:otp.value});
      recovery.value=result.recovery_code;saved.value=false;password.value='';otp.value='';
    } else if (mode.value === 'login') {
      const verify=reauthenticate.value&&route.query.verify_upgrade==='1';
      const switching=guestSession.value||!!route.query.guest_return;
      if (!entryPending.value || !accountUser.value) adopt(await accountRequest<AuthSession>('/login', { username: login.value, password: password.value, otp: otp.value, ...(verify?{expected_user_id:intent.value!.id}:{}) }));
      if(verify){announceAccountChange();password.value='';otp.value='';await router.replace('/register');}
      else{setIntent(null);await enter(!switching&&route.query.start === '1',switching?'/':safeReturnPath(route.query.next));}
    } else if (mode.value === 'register') {
      if(orphanGuestForm.value)throw Error('原游客会话无法确认，请返回登录验证身份。');
      rememberGuestForm();
      if(intent.value){
        if(!guestSession.value||accountUser.value?.id!==intent.value.id||!identityChecked.value)throw Error('请先核对原游客身份。');
        setIntent({...intent.value,submitted:true,username:login.value.trim()});
        identityChecked.value=false;
      }
      const value = await accountRequest<AuthSession & { recovery_code: string }>('/register', { username: login.value, password: password.value, name: login.value,...(intent.value?{guest_id:intent.value.id}:{}) });
      recovery.value = value.recovery_code; saved.value = false; password.value = ''; confirm.value = ''; adopt(value);
      if(!intent.value)setIntent({id:value.user.id,returnTo:safeReturnPath(route.query.next),submitted:true,username:value.user.username,ordinary:true});
      announceAccountChange();
    } else {
      const value = await accountRequest<{ recovery_code: string }>('/recover', { username: login.value, password: password.value, recovery_code: recoveryInput.value, otp: otp.value });
      recovery.value = value.recovery_code; saved.value = false; password.value = ''; confirm.value = ''; recoveryInput.value = '';
      rememberAccount({ enabled: true, user: null, csrf: null });
    }
  } catch (e) {
    error.value = (e as Error).message;
    if(mode.value==='register'&&intent.value?.submitted&&!reissue.value&&guestSession.value){
      if(e instanceof AccountError&&[409,422,403].includes(e.status)&&/已被使用|个字符|暂未开放/.test(e.message))setIntent({...intent.value,submitted:false});
      busy.value=false;await check();
    }
    if (/动态验证码|两步验证|备用码/.test(error.value)) { otpExpanded.value = true; focusOtp = true; }
  } finally { busy.value = false; if (focusOtp) { await nextTick(); otpInput.value?.focus(); } }
}
async function copyRecovery() {
  try { await navigator.clipboard.writeText(recovery.value); notice.value = '恢复码已复制，请保存到安全的位置。'; }
  catch { notice.value = '请选中恢复码，手动复制并保存。'; }
}
async function finishRecovery() {
  if (!saved.value || busy.value) return;
  if (!accountUser.value) { recovery.value = ''; await switchMode('login'); notice.value = '密码已重置，请使用新密码登录。'; return; }
  busy.value = true;
  try {
    const destination=intent.value?.returnTo||safeReturnPath(route.query.next);
    const carry=hasOwnedPublicGoal()||route.query.start==='1';
    if(intent.value)await accountRequest('/recovery-code/acknowledge',{});
    await enter(carry,destination);setIntent(null);
  }
  catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
function changed(event: StorageEvent) {
  if (event.key !== 'zhixu.auth.changed')return;
  if(!authPage.value&&accountUser.value&&event.newValue?.split(':')[0]!==accountUser.value.id)ready.value=false;
  void check();
}
function visible() { if (!document.hidden && enabled.value) void check(); }
function restored(event:PageTransitionEvent){if(event.persisted){ready.value=false;void check();}}
function expired() { if (enabled.value) void check(); }
function cancelGuest(){if(!busy.value&&guestSession.value)setIntent(null);}
onMounted(() => { void check(); window.addEventListener('storage', changed); window.addEventListener('focus', visible); window.addEventListener('online',check);window.addEventListener('pageshow',restored);document.addEventListener('visibilitychange', visible); window.addEventListener('zhixu.auth-required', expired); });
onUnmounted(() => { window.removeEventListener('storage', changed); window.removeEventListener('focus', visible); window.removeEventListener('online',check);window.removeEventListener('pageshow',restored);document.removeEventListener('visibilitychange', visible); window.removeEventListener('zhixu.auth-required', expired); });
</script>

<template>
  <AccountAction v-if="actionPage" />
  <NotFoundView v-else-if="missingPage"/>
  <App v-else-if="signedIn&&!authPage&&!recovery&&!entryPending&&!reissue&&!reauthenticate" />
  <LandingView v-else-if="landing" :ready="ready" :busy="busy" :guest-enabled="guestEnabled" :registration="registration" :error="error" :connection-error="connectionError" @start="start" @retry="check" />
  <div v-else class="account-gate">
    <PublicHeader compact>
      <template #actions>
        <RouterLink v-if="ready&&guestSession&&guestEnabled" :to="guestBackPath" class="public-back" @click="cancelGuest">返回游客体验</RouterLink>
        <button v-else-if="ready&&guestEnabled&&!accountUser&&!intent" type="button" class="public-back" :disabled="busy" @click="guest()">免注册体验演示 ↗</button>
      </template>
    </PublicHeader>
    <main :class="['account-main',{'account-split':splitView}]">
      <PublicStudyExample v-if="splitView" heading/>
      <div class="account-form-column">
      <section v-if="recovery" class="account-card account-recovery" aria-label="保存账号恢复码">
        <span class="account-symbol"><ShieldCheck :size="24" /></span><h1>{{ accountUser?'你的学习空间，准备好了。':'密码已重置' }}</h1>
        <p>请保存这份账号恢复码。忘记密码时，可以用它重新设置密码。</p>
        <code class="recovery-secret" data-testid="recovery-code">{{ recovery }}</code>
        <button type="button" class="button secondary" @click="copyRecovery">复制恢复码</button>
        <p class="account-recovery-note">恢复码只在这里显示一次。请保存在密码管理器或其他安全位置，新码生成后旧码即失效。</p>
        <p v-if="notice" role="status">{{ notice }}</p><p v-if="error" role="alert">{{ error }}</p>
        <label class="account-checkbox"><input v-model="saved" type="checkbox">我已妥善保存恢复码</label>
        <button class="button primary" :disabled="!saved||busy" @click="finishRecovery">{{ busy?'正在打开…':accountUser?'进入学习空间':'返回登录' }}<ArrowRight :size="16" /></button>
      </section>
      <section v-else-if="!ready" class="account-card account-connection" role="status"><BookOpen :size="28" /><h1>正在连接学习空间</h1><p>{{ connectionError||'你的计划和学习记录，会在这里等你。' }}</p><button data-action="load" v-action-pending="retrying" v-if="connectionError" class="button secondary action-control action-outline" :disabled="retrying" @click="reconnect"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新连接</button></section>
      <form v-else-if="reissue" class="account-card" aria-label="补领恢复码" @submit.prevent="submit">
        <h1>账号已创建</h1><p>学习记录已保留。验证密码可生成新恢复码，旧码随即失效。</p>
        <label>当前密码<input v-model="password" type="password" autocomplete="current-password" required minlength="6"></label>
        <label v-if="otpExpanded">动态验证码或备用码<input ref="otpInput" v-model="otp" autocomplete="one-time-code"></label>
        <p v-if="error" role="alert">{{error}}</p>
        <button class="button primary" :disabled="busy">验证并生成新恢复码</button>
        <button type="button" class="account-inline-link" :disabled="busy" @click="saved=true;finishRecovery()">稍后保存，进入学习空间</button>
      </form>
      <section v-else-if="orphanGuestForm" class="account-card"><h1>请重新验证原空间</h1><p>游客会话已过期或已切换，请登录核对原账号。</p><RouterLink to="/login" class="button primary">返回登录</RouterLink></section>
      <section v-else-if="reauthenticate&&!(mode==='login'&&route.query.verify_upgrade==='1')" class="account-card" aria-label="核对注册结果">
        <h1>{{ upgraded===intent?.id?'核对注册结果':'请重新验证原空间' }}</h1><strong v-if="upgraded===intent?.id">账号已创建，请登录</strong>
        <p>{{upgraded===intent?.id?'请用刚注册的账号和密码登录，即可进入原学习空间并补领恢复码。':'当前会话无法确认原游客身份。请验证原空间的账号，或返回当前登录的空间。'}}</p>
        <button class="button primary" @click="loginAgain">验证账号并登录</button>
        <button class="account-inline-link" type="button" @click="setIntent(null);clearPublicGoal();router.replace(accountUser?'/':'/login')">返回{{accountUser?'当前学习空间':'登录'}}</button>
      </section>
      <section v-else-if="mode==='register'&&!registration" class="account-card account-connection"><h1>暂未开放注册</h1><p>请使用已有账号登录，或联系管理员获取账号。</p><button class="button primary" @click="switchMode('login')">返回登录</button><RouterLink v-if="guestSession" :to="guestBackPath" @click="cancelGuest">返回游客空间</RouterLink></section>
      <section v-else-if="entryPending&&accountUser" class="account-card account-connection" aria-label="继续首页学习目标"><span class="account-symbol"><BookOpen :size="23" /></span><h1>接着刚才的目标，开始。</h1><p>正在准备你的学习空间。目标会放进聊天草稿，等你确认后发送。</p><p v-if="error" role="alert">{{ error }}</p><p v-else role="status">正在打开学习空间…</p><button class="button primary" :disabled="busy" @click="resumeEntry">{{ busy?'正在打开…':'重试进入学习空间' }}<ArrowRight :size="16" /></button><button class="account-inline-link" :disabled="busy" @click="enter(false,'/')">先进入工作台</button></section>
      <form v-else class="account-card" :aria-label="mode==='register'?'注册知序':mode==='recover'?'找回密码':'登录知序'" @submit.prevent="submit">
        <div class="account-heading"><h1>{{ title }}</h1>
          <p v-if="mode==='register'&&guestSession">注册后，这次体验中的计划和学习记录会留在你的账号里</p>
          <p v-if="mode==='recover'">用账号和已保存的恢复码，设置新的登录密码。</p>
          <p v-if="mode==='login'&&guestSession" class="account-guest-login-note">你将进入已有账号的学习空间，游客记录不会自动合并</p>
        </div>
        <p v-if="connectionError" role="alert">{{connectionError}} <button type="button" @click="check">重新核对</button></p>
        <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
        <label>账号<input v-model="login" autocomplete="username" autocapitalize="none" spellcheck="false" required :minlength="mode==='register'?3:1" maxlength="64" :pattern="mode==='register'?'[a-zA-Z0-9_.\\-]{3,64}':undefined" :placeholder="mode==='register'?'3–64 位字母、数字或 . _ -':'输入你的账号'" :disabled="busy"></label>
        <label v-if="mode==='recover'">账号恢复码<input v-model="recoveryInput" autocomplete="off" spellcheck="false" required maxlength="100" placeholder="SF- 开头的恢复码" :disabled="busy"></label>
        <div class="account-password-label"><label for="account-password">{{ mode==='recover'?'新密码':'密码' }}</label></div>
        <span class="account-password"><input id="account-password" v-model="password" :autocomplete="mode==='login'?'current-password':'new-password'" :type="visiblePassword?'text':'password'" required minlength="6" maxlength="256" :placeholder="mode==='login'?'输入登录密码':'至少 6 个字符'" :disabled="busy"><button type="button" :aria-label="visiblePassword?'隐藏密码':'显示密码'" :aria-pressed="visiblePassword" @click="visiblePassword=!visiblePassword"><EyeOff v-if="visiblePassword" :size="17" /><Eye v-else :size="17" /></button></span>
        <label v-if="mode!=='login'">确认密码<input v-model="confirm" autocomplete="new-password" :type="visiblePassword?'text':'password'" required minlength="6" maxlength="256" placeholder="再次输入密码" :disabled="busy"></label>
        <div v-if="mode!=='register'" class="account-mfa"><div class="account-auth-options"><button type="button" class="account-mfa-toggle" :aria-expanded="otpExpanded" aria-controls="account-mfa-input" :disabled="busy" @click="otpExpanded=!otpExpanded">使用两步验证<ChevronDown :size="13" :class="{'is-open':otpExpanded}" /></button><button v-if="mode==='login'" type="button" class="account-inline-link" :disabled="busy" @click="switchMode('recover')">忘记密码？</button></div><label v-if="otpExpanded" id="account-mfa-input">动态验证码或备用码<input ref="otpInput" v-model="otp" autocomplete="one-time-code" maxlength="100" placeholder="输入验证器动态码或备用码" :disabled="busy"></label></div>
        <button class="button primary account-submit" :disabled="busy||(mode==='register'&&!!intent&&!identityChecked)"><ArrowRight :size="15"/>{{ busy?'正在处理…':mode==='register'?(guestSession?'注册并保留学习记录':'创建账号'):mode==='recover'?'重置密码':'登录' }}</button>
        <div class="account-switch">
          <template v-if="mode==='login'&&registration&&!reauthenticate"><span>还没有账号？</span><RouterLink :to="{path:'/register',query:route.query}">创建账号</RouterLink></template>
          <template v-else-if="mode==='register'"><span>已经有账号？</span><RouterLink :to="{path:'/login',query:route.query}">登录</RouterLink></template>
          <button v-else-if="mode==='recover'" type="button" :disabled="busy" @click="switchMode('login')">返回登录</button>
          <span v-else-if="mode==='login'&&!registration">暂未开放注册</span>
        </div>
        <RouterLink v-if="guestSession" class="account-inline-link account-return" :to="guestBackPath" @click="cancelGuest">返回游客空间</RouterLink>
      </form></div>
    </main>
    <footer class="account-footer">知序 · StudyFlow
      <details data-disclosure="inline" v-fold class="account-help"><summary><CircleHelp :size="16" aria-hidden="true" class="disclosure-icon"/>账号帮助</summary><div><a v-if="mailReady" href="/account-action#kind=recover-email">通过已验证邮箱找回</a><a href="/account-action#kind=reset">使用管理员的一次性重置凭据</a><a href="/account-action#kind=cancel">撤回账号注销</a></div></details>
    </footer>
  </div>
</template>
