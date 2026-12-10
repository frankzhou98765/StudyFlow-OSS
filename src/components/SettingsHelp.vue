<script setup lang="ts">
import {nextTick,ref,watch} from 'vue';
import {ChevronDown,ChevronRight,Plus} from 'lucide-vue-next';
import {useRoute} from 'vue-router';
import {accountRequest,accountsEnabled} from '../accountState';
type Report={id:string;created:number;description:string;status:string;response:string;consent:number};
const route=useRoute(),reports=ref<Report[]>([]),busy=ref(false),loading=ref(false),error=ref(''),notice=ref(''),editing=ref(false);
const description=ref(''),sessionId=ref(''),consent=ref(false),reload=ref(0);
const statuses:Record<string,string>={open:'待处理',investigating:'处理中',resolved:'已处理'};
watch([()=>route.query.report,reload],async ([id],_,clean)=>{
  if(!accountsEnabled.value)return;
  let live=true;clean(()=>{live=false;});loading.value=true;error.value='';
  try{
    const items=await accountRequest<Report[]>('/reports');
    if(!live)return;
    reports.value=items;
    if(typeof id==='string'&&id){
      if(!items.some(r=>r.id===id)){const older=await accountRequest<Report>('/reports/'+encodeURIComponent(id));if(!live)return;reports.value=[older,...items];}
      await nextTick();if(live)document.getElementById('feedback-'+id)?.scrollIntoView({block:'nearest'});
    }
  }catch(e){if(live)error.value=(e as Error).message;}finally{if(live)loading.value=false;}
},{immediate:true});
async function submit(){
  if(busy.value)return;busy.value=true;error.value='';notice.value='';
  try{await accountRequest('/reports',{description:description.value,session_id:sessionId.value||null,consent:!!sessionId.value&&consent.value});editing.value=false;description.value='';sessionId.value='';consent.value=false;notice.value='反馈已提交。';reload.value++;}
  catch(e){error.value=(e as Error).message;}finally{busy.value=false;}
}
async function revoke(item:Report){
  if(busy.value)return;busy.value=true;error.value='';notice.value='';
  try{await accountRequest('/reports/'+encodeURIComponent(item.id)+'/consent',undefined,'DELETE');item.consent=0;notice.value='诊断授权已撤回，相关详细内容已清理。';}
  catch(e){error.value=(e as Error).message;}finally{busy.value=false;}
}
</script>
<template>
  <section v-if="accountsEnabled" class="settings-card"><div class="pref-heading"><h3>我的反馈</h3><button class="settings-link" :aria-expanded="editing" @click="editing=!editing">提交反馈<Plus :size="14"/></button></div>
    <form v-if="editing" class="settings-form" aria-label="反馈问题" @submit.prevent="submit"><label>问题描述<textarea v-model.trim="description" required minlength="2" maxlength="2000" rows="3"/></label><label>会话编号（可选）<input v-model.trim="sessionId" maxlength="64"></label><label v-if="sessionId" class="consent"><input v-model="consent" type="checkbox">允许附上此会话最近 8 条消息，并记录接下来 15 分钟的脱敏调用，最多保留 7 天。</label><button class="button primary" :disabled="busy">确认提交</button></form>
    <p v-if="error" role="alert">{{ error }} <button class="text-link" @click="reload++">重新读取</button></p><p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="loading">正在读取反馈…</p><p v-else-if="!reports.length&&!error" class="settings-empty">还没有反馈。遇到问题时，可以在这里提交并查看回复。</p>
    <article v-for="item in reports" :id="'feedback-'+item.id" :key="item.id" class="settings-report"><header><span>{{ statuses[item.status]||item.status }}</span><time>{{ new Date(item.created*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'}) }}</time></header><b>{{ item.description }}</b><p>{{ item.response?'处理回复 · '+item.response:'等待处理回复。' }}</p><button v-if="item.consent" class="settings-link" :disabled="busy" @click="revoke(item)">撤回诊断授权<ChevronRight :size="14"/></button></article>
  </section>
  <section class="settings-card settings-faq"><h3>使用帮助</h3><details><summary>每日参考时间怎么用？<ChevronDown :size="14"/></summary><p>用于比较不同学习目标的投入。实际排期取决于所选计划每天的可用时间。</p></details><details><summary>关闭网页后如何收到提醒？<ChevronDown :size="14"/></summary><p>从日历导出安排，导入系统日历后开启日历通知。</p></details></section>
</template>
