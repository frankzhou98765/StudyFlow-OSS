<script setup lang="ts">
import { Check, ChevronLeft, Trash2, Undo2, X } from 'lucide-vue-next';
import NumberStepper from '../components/NumberStepper.vue';
import {ShieldCheck, UserRoundPlus, SlidersHorizontal, FileText} from 'lucide-vue-next';
import {computed,onMounted,onUnmounted,ref} from 'vue';
import {accountUser,adminRequest} from '../accountState';
import {ChevronRight,RefreshCw,Search} from 'lucide-vue-next';
type User={id:string;username:string;name:string;active:number;role:string;kind:string;created:number;last_seen:number|null;deletion_at:number|null};
type Report={id:string;user_id:string;created:number;description:string;status:string;response:string;consent:number};
type Call={id:string;user_id:string;operation_id:string;started:number;status:string;model:string;elapsed_ms:number;bytes:number;error?:string;operation_status?:string};
type Audit={id:string;created:number;actor:string;action:string;target:string;reason:string};
type Policy={registration_open:boolean;guest_enabled:boolean;detail_success:number;detail_failed:number;detail_days:number;detail_mb:number};
type Overview={role:string;verified_until:number;users:number;active_users:number;new_users:number;guests:number;mail_ready:boolean;model:{model:string;ready:boolean};diagnostics:{requests:number;failed:number;detail_count:number;detail_bytes:number;mean_ms:number|null};settings:Policy};
const modelChoice=ref('deepseek-flash'),modelKey=ref('');
async function saveModel(){await run(async()=>{try{await adminRequest('/model',{model:modelChoice.value,api_key:modelKey.value},'PUT');await load();notice.value='模型设置已保存；密钥不提供回显。';}finally{modelKey.value='';}});}
const tabs=['概览','用户管理','反馈与诊断','系统设置','操作记录'];const tab=ref('概览'),busy=ref(false),error=ref(''),notice=ref(''),overview=ref<Overview|null>(null),users=ref<User[]>([]),reports=ref<Report[]>([]),calls=ref<Call[]>([]),audit=ref<Audit[]>([]);
const password=ref(''),otp=ref(''),q=ref(''),userStatus=ref('all'),offset=ref(0),callOffset=ref(0),selected=ref<User|null>(null),role=ref('user'),active=ref(true),reason=ref(''),newName=ref(''),newLogin=ref(''),setupLink=ref(''),detail=ref<unknown>(null),selectedReport=ref<Report|null>(null),reply=ref('');
const clock=ref(Date.now()/1000);const tick=setInterval(()=>clock.value=Date.now()/1000,5000);onUnmounted(()=>clearInterval(tick));
const owner=computed(()=>overview.value?.role==='owner'),verified=computed(()=>!!overview.value&&overview.value.verified_until>clock.value);
function date(value:number|null){return value?new Date(value*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'—';}
const auditActions:Record<string,string>={'admin.verify':'验证管理身份','user.create':'创建账号','user.update':'更新账号状态','user.reset':'签发重置凭据','model.update':'更新模型配置','settings.update':'更新系统设置','report.view':'查看反馈','diagnostic.view':'查看诊断详情'};
function canManage(user:User){return owner.value||user.role==='user';}
function readUsers(){return adminRequest<User[]>(`/users?q=${encodeURIComponent(q.value)}&status=${userStatus.value}&offset=${offset.value}`);}
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await fn();}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
async function load(){overview.value=await adminRequest('/overview');modelChoice.value=overview.value!.model.model;}
async function refresh(){await run(async()=>{await load();if(tab.value==='用户管理')users.value=await readUsers();if(tab.value==='反馈与诊断'){reports.value=await adminRequest('/reports');calls.value=await adminRequest(`/diagnostics?offset=${callOffset.value}`);}if(tab.value==='操作记录'&&verified.value)audit.value=await adminRequest('/audit');});}
async function choose(value:string){if(busy.value)return;tab.value=value;detail.value=null;selectedReport.value=null;selected.value=null;setupLink.value='';await refresh();}
async function verify(){await run(async()=>{try{await adminRequest('/verify',{password:password.value,otp:otp.value});await load();notice.value='管理身份已验证，10分钟内有效。';}finally{password.value='';otp.value='';}});}
function select(user:User){selected.value=user;role.value=user.role;active.value=!!user.active;reason.value='';}
async function saveUser(){await run(async()=>{const user=selected.value!;await adminRequest('/users/'+user.id,{active:active.value,...(owner.value&&role.value!==user.role?{role:role.value}:{}),reason:reason.value},'PATCH');selected.value=null;users.value=await readUsers();notice.value='账号状态已更新，旧登录已退出。';});}
function showToken(token:string){setupLink.value=location.origin+'/account-action#kind=reset&token='+encodeURIComponent(token);}
async function create(){await run(async()=>{const result=await adminRequest<{setup_token:string}>('/users',{username:newLogin.value,name:newName.value});showToken(result.setup_token);newLogin.value='';newName.value='';users.value=await readUsers();});}
async function reset(user:User){await run(async()=>{const result=await adminRequest<{setup_token:string}>('/users/'+user.id+'/reset',{});showToken(result.setup_token);});}
async function viewCall(call:Call){await run(async()=>{detail.value=await adminRequest('/diagnostics/'+call.id);});}
async function viewReport(report:Report){await run(async()=>{selectedReport.value=report;reply.value=report.response;detail.value=await adminRequest('/reports/'+report.id);});}
async function respond(){await run(async()=>{await adminRequest('/reports/'+selectedReport.value!.id,{response:reply.value,status:'resolved'},'PATCH');selectedReport.value=null;detail.value=null;reports.value=await adminRequest('/reports');notice.value='处理结果已反馈给用户。';});}
async function savePolicy(){await run(async()=>{await adminRequest('/settings',overview.value!.settings,'PUT');notice.value='设置已保存，日志限额已生效。';});}
async function clearDetails(){await run(async()=>{await adminRequest('/diagnostics',undefined,'DELETE');await load();notice.value='调试正文已清理，学习历史保留。';});}
onMounted(refresh);
</script>
<template>
  <section class="admin-center" aria-label="管理中心">
    <header class="page-heading"><div><h1>管理后台</h1><p class="page-subtitle">{{ owner?'站点所有者':'管理员' }}</p></div>
      <button class="button secondary" :disabled="busy" @click="refresh"><RefreshCw :size="15"/>刷新</button>
    </header>
    <p v-if="error" role="alert" class="admin-error">{{ error }} <RouterLink v-if="error.includes('两步验证')" to="/settings?section=security#account-mfa">前往账号与安全</RouterLink></p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <template v-if="overview">
      <nav class="admin-tabs" aria-label="管理导航"><button v-for="item in tabs" :key="item" :aria-pressed="tab===item" :disabled="busy" @click="choose(item)">{{ item }}</button></nav>
      <details data-disclosure="section" v-fold v-if="!verified" class="admin-proof">
        <summary><ShieldCheck :size="16" aria-hidden="true" class="disclosure-icon"/>验证管理身份</summary>
        <form aria-label="验证管理身份" class="admin-verification panel" @submit.prevent="verify">
          <label>当前密码<input v-model="password" type="password" required autocomplete="current-password"></label>
          <label>动态验证码或备用码<input v-model="otp" autocomplete="one-time-code" placeholder="已启用两步验证时填写"></label>
          <button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="busy"><Check class="action-symbol" :size="15" aria-hidden="true"/>验证身份</button>
          <p>验证有效期 10 分钟。</p>
        </form>
      </details>

      <template v-if="tab==='概览'">
        <div class="admin-grid">
          <article class="panel"><small>账号总数</small><strong class="admin-number">{{ overview.users }} <small>个</small></strong></article>
          <article class="panel"><small>近 24 小时新增</small><strong class="admin-number">{{ overview.new_users }} <small>个</small></strong></article>
          <article class="panel"><small>游客空间</small><strong class="admin-number">{{ overview.guests }} <small>个</small></strong></article>
        </div>
        <div class="workspace-columns">
          <div>
            <article class="panel"><h2>账号活动</h2>
              <div class="admin-table"><table><thead><tr><th>类别</th><th>数量</th><th>状态</th></tr></thead><tbody>
                <tr><td>正式账号</td><td>{{ overview.active_users }}</td><td><span class="admin-status healthy">正常</span></td></tr>
                <tr><td>游客空间</td><td>{{ overview.guests }}</td><td>体验中</td></tr>
                <tr><td>停用账号</td><td>{{ overview.users-overview.active_users }}</td><td>—</td></tr>
              </tbody></table></div>
            </article>
            <article class="panel"><h2>反馈与诊断</h2><p>近 24 小时模型调用 {{ overview.diagnostics.requests }} 次 · 失败 {{ overview.diagnostics.failed }} 次</p><button class="text-link" @click="choose('反馈与诊断')">查看反馈与诊断 <ChevronRight :size="14"/></button></article>
          </div>
          <aside class="panel"><h2>站点状态</h2><dl class="plan-facts">
            <div><dt>开放注册</dt><dd>{{ overview.settings.registration_open?'已启用':'已关闭' }}</dd></div>
            <div><dt>游客体验</dt><dd>{{ overview.settings.guest_enabled?'已启用':'已关闭' }}</dd></div>
            <div><dt>邮件服务</dt><dd>{{ overview.mail_ready?'已配置':'未配置' }}</dd></div>
            <div><dt>模型</dt><dd>{{ overview.model.model }} · {{ overview.model.ready?'已配置':'未配置' }}</dd></div>
          </dl></aside>
        </div>
      </template>

      <template v-else-if="tab==='用户管理'">
        <article class="panel">
          <h2>用户管理</h2>
          <form class="admin-toolbar" @submit.prevent="offset=0;refresh()">
            <label class="admin-search"><Search :size="15"/><input v-model="q" maxlength="100" aria-label="搜索账号或名称" placeholder="搜索账号或名称"></label>
            <select v-model="userStatus" aria-label="账号状态"><option value="all">全部状态</option><option value="active">正常</option><option value="disabled">已禁用</option><option value="deleting">注销处理中</option></select>
            <button data-action="load" v-action-pending="busy" class="button secondary action-control action-outline" :disabled="busy">搜索</button>
          </form>
          <div class="admin-table"><table><thead><tr><th>账号 / 名称</th><th>角色</th><th>状态</th><th>最近活动</th><th>操作</th></tr></thead>
            <tbody><tr v-for="user in users" :key="user.id">
              <td>{{ user.username }}<small>{{ user.name }}</small></td>
              <td>{{ user.kind==='guest'?'游客':({owner:'所有者',admin:'管理员',user:'普通用户'} as Record<string,string>)[user.role] }}</td>
              <td><span :class="['admin-status',{'healthy':!!user.active&&!user.deletion_at}]">{{ user.deletion_at?'注销处理中':user.active?'正常':'已禁用' }}</span></td>
              <td>{{ date(user.last_seen) }}</td>
              <td><button v-if="canManage(user)" class="text-link" :disabled="!verified||busy" @click="select(user)">管理</button>
                <button v-if="user.active&&user.role==='user'&&user.kind!=='guest'" class="text-link" :disabled="!verified||busy" @click="reset(user)">协助找回</button></td>
            </tr><tr v-if="!busy&&!users.length"><td colspan="5">没有匹配的账号。</td></tr></tbody>
          </table></div>
          <div class="admin-pagination"><button data-action="page" class="button secondary action-control action-outline" :disabled="offset===0||busy" @click="offset=Math.max(0,offset-30);refresh()"><ChevronLeft class="action-symbol" :size="15" aria-hidden="true"/>上一页</button><button data-action="page" class="button secondary action-control action-outline" :disabled="users.length<30||busy" @click="offset+=30;refresh()"><ChevronRight class="action-symbol" :size="15" aria-hidden="true"/>下一页</button></div>
        </article>
        <form v-if="selected" class="panel" aria-label="编辑账号权限" @submit.prevent="saveUser">
          <h2>管理 {{ selected.name }}</h2><label class="admin-check"><input data-action="check" v-model="active" type="checkbox">启用账号</label>
          <label v-if="owner&&selected.kind!=='guest'">角色<select data-action="pick" v-select-menu v-model="role"><option value="user">普通用户</option><option value="admin">日常管理员</option><option value="owner">站点所有者</option></select></label>
          <label>操作原因<input v-model="reason" required minlength="2" maxlength="500"></label><p>保存后该账号原有登录失效，学习数据保留。</p>
          <footer class="dialog-actions"><button data-action="return" type="button" class="button secondary action-control action-outline" @click="selected=null"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>取消</button><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="busy||!verified"><Check class="action-symbol" :size="15" aria-hidden="true"/>保存变更</button></footer>
        </form>
        <details data-disclosure="section" v-fold class="admin-tools"><summary><UserRoundPlus :size="16" aria-hidden="true" class="disclosure-icon"/>创建普通账号</summary>
          <form class="panel" aria-label="创建普通账号" @submit.prevent="create">
            <label>新账号<input v-model="newLogin" required pattern="[a-zA-Z0-9_.\-]{3,64}"></label><label>显示名称<input v-model="newName" required maxlength="80"></label>
            <button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="busy||!verified"><Check class="action-symbol" :size="15" aria-hidden="true"/>创建账号</button>
          </form>
        </details>
        <article v-if="setupLink" class="panel" aria-label="一次性设置链接"><h2>一次性设置链接</h2><p>仅显示在当前页面，1 小时内有效。</p><code class="admin-secret">{{ setupLink }}</code><button data-action="dismiss" class="button secondary action-control action-link" @click="setupLink=''"><X class="action-symbol" :size="15" aria-hidden="true"/>已交付，隐藏链接</button></article>
      </template>

      <div v-else-if="tab==='反馈与诊断'" class="workspace-columns">
        <div>
          <article class="panel"><header class="admin-call-heading"><h2>用户反馈</h2><button class="button secondary" :disabled="busy" @click="refresh">刷新反馈</button></header>
            <p v-if="!reports.length">暂无反馈。</p>
            <button data-action="choice" :aria-pressed="selectedReport?.id===report.id" v-for="report in reports" :key="report.id" class="admin-list-button action-embedded" :disabled="!verified||busy" @click="viewReport(report)">
              <span>{{ report.description }}<small>{{ date(report.created) }} · {{ report.consent?'已授权':'未授权正文' }}</small></span>
              <span :class="['admin-status',{'healthy':report.status==='resolved'}]">{{ report.status==='resolved'?'已处理':'待处理' }}</span>
            </button>
          </article>
          <article class="panel"><header class="admin-call-heading"><h2>模型调用记录</h2><button data-action="load" v-action-pending="busy" class="button secondary action-control action-outline" :disabled="busy" @click="callOffset=0;refresh()"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>刷新记录</button></header>
            <div class="admin-table"><table><thead><tr><th>开始时间</th><th>状态</th><th>耗时</th><th>详情</th></tr></thead><tbody>
              <tr v-for="call in calls" :key="call.id"><td>{{ date(call.started) }}<small>{{ call.model }}</small></td><td>{{ call.status }}</td><td>{{ call.elapsed_ms==null?'—':(call.elapsed_ms/1000).toFixed(2)+' 秒' }}</td>
                <td><button class="text-link" :disabled="!verified||busy" @click="viewCall(call)">{{ call.bytes?'查看记录':'基础统计' }}</button></td></tr>
              <tr v-if="!calls.length&&!busy"><td colspan="4">暂无调用记录。</td></tr>
            </tbody></table></div>
            <div class="admin-pagination"><button data-action="page" class="button secondary action-control action-outline" :disabled="callOffset===0||busy" @click="callOffset=Math.max(0,callOffset-50);refresh()"><ChevronLeft class="action-symbol" :size="15" aria-hidden="true"/>上一批</button><button data-action="page" class="button secondary action-control action-outline" :disabled="calls.length<50||busy" @click="callOffset+=50;refresh()"><ChevronRight class="action-symbol" :size="15" aria-hidden="true"/>下一批</button></div>
          </article>
        </div>
        <aside class="panel admin-details"><h2>诊断详情</h2>
          <p v-if="!detail">选择一条反馈或模型调用查看。诊断正文遵循账号权限和用户授权。</p>
          <template v-else><pre class="admin-json">{{ JSON.stringify(detail,null,2) }}</pre><button class="button secondary" @click="detail=null;selectedReport=null">收起详情</button></template>
          <form v-if="selectedReport&&detail" @submit.prevent="respond"><label>处理结果<textarea v-model="reply" required maxlength="2000" rows="3"/></label><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="busy||!verified"><Check class="action-symbol" :size="15" aria-hidden="true"/>回复并标记已处理</button></form>
        </aside>
      </div>

      <div v-else-if="tab==='系统设置'" class="workspace-columns">
        <div>
          <form v-if="owner" class="panel" aria-label="模型配置" @submit.prevent="saveModel">
            <h2>模型配置</h2><label>模型<select data-action="pick" v-select-menu v-model="modelChoice" :disabled="!verified||busy"><option value="deepseek-flash">DeepSeek Flash</option><option value="deepseek-v4-pro">DeepSeek V4 Pro</option></select></label>
            <label>替换 API Key（可选）<input v-model="modelKey" type="password" autocomplete="off" maxlength="256" placeholder="留空保留现有密钥" :disabled="!verified||busy"></label>
            <div class="admin-pagination"><button class="button primary" :disabled="!verified||busy">保存模型配置</button></div>
          </form>
          <form class="panel" aria-label="系统设置" @submit.prevent="savePolicy"><h2>注册与数据保留</h2>
            <p v-if="!owner">站点所有者可修改这些设置。</p>
            <fieldset :disabled="!owner||!verified||busy">
              <label class="admin-toggle"><span>允许自主注册<small>允许创建新的正式学习空间。</small></span><input data-action="check" v-model="overview.settings.registration_open" type="checkbox"></label>
              <label class="admin-toggle"><span>允许游客体验<small>使用演示 AI，24 小时未使用后清理。</small></span><input data-action="check" v-model="overview.settings.guest_enabled" type="checkbox"></label>
              <details data-disclosure="section" v-fold class="admin-tools"><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>诊断保留期限与限额</summary>
                <label>成功调用详细记录数量<NumberStepper><input data-action="number" v-model.number="overview.settings.detail_success" type="number" min="0" max="1000" required></NumberStepper></label>
                <label>失败调用详细记录数量<NumberStepper><input data-action="number" v-model.number="overview.settings.detail_failed" type="number" min="0" max="200" required></NumberStepper></label>
                <label>详细内容保存天数<NumberStepper><input data-action="number" v-model.number="overview.settings.detail_days" type="number" min="1" max="30" required></NumberStepper></label>
                <label>全站详细内容上限（MB）<NumberStepper><input data-action="number" v-model.number="overview.settings.detail_mb" type="number" min="1" max="100" required></NumberStepper></label>
              </details>
              <div class="admin-pagination"><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary"><Check class="action-symbol" :size="15" aria-hidden="true"/>保存设置</button></div>
            </fieldset>
            <details data-disclosure="danger" v-if="owner" class="admin-tools"><summary><ShieldCheck :size="16" aria-hidden="true" class="disclosure-icon"/>清理调试正文</summary><p>此操作删除已保存的诊断正文。</p><button data-action="danger" v-action-pending="busy" type="button" class="button secondary action-control action-danger" :disabled="!verified||busy" @click="clearDetails"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>确认清理调试正文</button></details>
          </form>
        </div>
        <aside class="panel"><h2>管理权限</h2><dl class="plan-facts">
          <div><dt>当前角色</dt><dd>{{ owner?'站点所有者':'日常管理员' }}</dd></div>
          <div><dt>身份状态</dt><dd>{{ verified?'已验证':'待验证' }}</dd></div>
        </dl></aside>
      </div>

      <article v-else class="panel"><h2>管理操作记录</h2>
        <p v-if="!verified">验证管理身份后可查看操作记录。</p>
        <div v-else class="admin-table"><table><thead><tr><th>时间</th><th>执行人</th><th>操作</th><th>记录详情</th></tr></thead><tbody>
          <tr v-for="entry in audit" :key="entry.id"><td>{{ date(entry.created) }}</td><td>{{ entry.actor===accountUser?.id?accountUser?.name:entry.actor.slice(0,8) }}</td><td>{{ auditActions[entry.action]||entry.action }}</td>
            <td><details data-disclosure="inline" v-if="entry.reason||entry.target" class="admin-tools"><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>查看详情</summary><p v-if="entry.target">对象 {{ entry.target }}</p><p v-if="entry.reason">{{ entry.reason }}</p></details><span v-else class="admin-status healthy">已记录</span></td></tr>
          <tr v-if="!audit.length&&!busy"><td colspan="4">暂无操作记录。</td></tr>
        </tbody></table></div>
      </article>
    </template>
  </section>
</template>
<style scoped>
.admin-center {max-width:1200px;margin:auto;color:var(--text);overflow-wrap:anywhere}
.admin-center .page-heading {margin-bottom:15px}
.admin-center h2 {font-size:16px;margin:0 0 9px}
.admin-center p,.admin-center small {color:var(--muted);font-size:12px}
.admin-tabs,.admin-toolbar,.admin-pagination,.admin-call-heading {display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.admin-tabs {border-bottom:1px solid var(--border);margin-bottom:14px;gap:16px}
.admin-tabs button {padding:9px 2px;border-bottom:2px solid transparent;font-size:13px}
.admin-tabs button[aria-pressed=true] {font-weight:600;color:var(--success);border-color:var(--success)}
.admin-grid {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.admin-center .panel {padding:15px 18px;margin-bottom:14px;min-width:0}
.admin-number {display:block;font-size:25px;line-height:1.35;margin:3px 0}
.admin-number small {font-weight:400}
.admin-center label {display:grid;gap:6px;margin:9px 0;font-size:13px;min-width:0}
.admin-center :is(input:not([type=checkbox]),select,textarea) {padding:7px 9px;border:1px solid var(--border);border-radius:7px;background:var(--surface);color:var(--text);font:inherit;max-width:100%;min-width:0}
.admin-center fieldset {border:0;padding:0;margin:0;min-width:0}
.admin-center .admin-search,.admin-center .admin-check,.admin-center .admin-toggle {display:flex;align-items:center;gap:8px}
.admin-center .admin-search {max-width:100%;color:var(--muted)}
.admin-search input {width:280px}
.admin-verification {display:flex;align-items:end;flex-wrap:wrap;gap:12px}
.admin-verification p {width:100%}
.admin-proof,.admin-tools {font-size:12px;margin:8px 0;color:var(--muted)}
.admin-proof summary,.admin-tools summary {cursor:pointer;color:var(--success)}
.admin-table {overflow:auto}
.admin-table table {border-collapse:collapse;width:100%;font-size:13px;text-align:left}
.admin-table th {background:var(--surface-muted);font-weight:500;color:var(--muted)}
.admin-table th,.admin-table td {padding:9px 8px;border-bottom:1px solid var(--border)}
.admin-table td small {display:block}
.admin-table td button {margin-right:8px}
.admin-status {padding:3px 5px;border-radius:4px;background:var(--warning-soft);color:var(--warning);font-size:11px;white-space:nowrap}
.admin-status.healthy {background:var(--success-soft);color:var(--success)}
.admin-pagination {justify-content:flex-end;margin-top:10px}
.admin-call-heading {justify-content:space-between;margin-bottom:6px}
.admin-call-heading h2 {margin:0}
.admin-list-button {width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px;text-align:left;border-bottom:1px solid var(--border);padding:10px 0}
.admin-list-button small,.admin-toggle small {display:block}
.admin-toggle {justify-content:space-between;padding-bottom:8px;border-bottom:1px solid var(--border)}
.admin-secret,.admin-json {display:block;overflow-wrap:anywhere;white-space:pre-wrap;font-size:12px;max-height:400px;overflow:auto;padding:10px;background:var(--surface-muted);border-radius:7px}
.admin-center .admin-error {color:var(--danger)}
@media(max-width:700px){.admin-center .panel {padding:12px}.admin-grid {gap:7px}.admin-table table {min-width:470px}.admin-tabs {gap:10px}}
</style>
