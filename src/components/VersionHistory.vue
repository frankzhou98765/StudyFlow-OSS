<script setup lang="ts">
import {computed,nextTick,ref,shallowRef,watch} from 'vue';
import {ArrowLeft,ArrowRight,CalendarDays,ChartNoAxesCombined,Check,MoveRight,Plus,RotateCcw,SlidersHorizontal} from 'lucide-vue-next';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import type {PlanOverview} from '../planQueries';
import type {Version} from '../types';
import type {SavedSchedule} from '../versionSchedule';
import {workspaceApi} from '../workspaceApi';
import {publishTaskActivity} from '../taskActivity';
import {dateChange,dateDelta,dateTicks,impact,writtenDate,type VersionComparison} from '../versionComparison';
import PlanSummary from './PlanSummary.vue';
import VersionSchedule from './VersionSchedule.vue';
import VersionSwitchDialog from './VersionSwitchDialog.vue';
import VersionTaskList from './VersionTaskList.vue';
import '../styles/version-history.css';
const w=useLearningWorkspace(),state=w.currentPlan;
const versions=computed(()=>state.value?.versions||[]);
const active=computed(()=>versions.value.find(v=>v.id===state.value?.active_version_id)||versions.value.at(-1));
const selectedId=ref(''),visible=ref(10),restoring=ref<Version|null>(null),successHeading=ref<HTMLElement|null>(null);
const viewed=computed(()=>versions.value.find(v=>v.id===selectedId.value)||active.value);
const historic=computed(()=>viewed.value?.id!==active.value?.id);
const restored=computed(()=>!!state.value?.active_version_id&&!historic.value);
const previous=computed(()=>{
  if(historic.value)return active.value;
  if(restored.value)return undefined;
  const i=versions.value.findIndex(v=>v.id===viewed.value?.id);
  return versions.value.find(v=>v.id===viewed.value?.parent_version_id)||(i>0?versions.value[i-1]:undefined);
});
const comparison=shallowRef<VersionComparison|null>(null),schedule=shallowRef<SavedSchedule|null>(null);
const reading=ref(false),readError=ref(''),retry=ref(0);
const summary=computed(()=>impact(comparison.value?.rows||[]));
const startDatesDiffer=computed(()=>comparison.value?.rows.length&&comparison.value.rows.every(r=>r.before?.date&&r.after?.date&&r.before.date!==r.after.date));
const ticks=computed(()=>previous.value?.end_date&&viewed.value?.end_date?dateTicks(previous.value.end_date,viewed.value.end_date):[]);
const stats=computed(()=>{
  const ledger=state.value;
  if(!ledger)return {done:0,total:0};
  return 'stats' in ledger?ledger.stats:{total:ledger.tasks.length,done:ledger.tasks.filter(t=>t.status==='done').length};
});
const shownDate=(stamp:string)=>new Date(stamp).toLocaleString('sv-SE',{timeZone:'Asia/Shanghai'}).replaceAll('-','.');
const budgetLabel=(n:number)=>n>=60&&n%60===0?'每日参考 '+n/60+' 小时':'每天 '+n+' 分钟';

watch(()=>state.value?.goal.id,()=>{selectedId.value='';restoring.value=null;visible.value=10;});
watch([()=>state.value?.goal.id,()=>viewed.value?.id,()=>previous.value?.id,restored,()=>state.value?.revision,retry],async(_,__,onCleanup)=>{
  let valid=true;onCleanup(()=>{valid=false;});
  comparison.value=null;schedule.value=null;readError.value='';reading.value=false;
  const gid=state.value?.goal.id,vid=viewed.value?.id;
  if(!gid||!vid||(!restored.value&&!previous.value))return;
  reading.value=true;
  const path='/goals/'+gid+'/versions/'+vid;
  try{
    if(restored.value){const value=await workspaceApi<SavedSchedule>(path+'/schedule');if(valid)schedule.value=value;}
    else{const value=await workspaceApi<VersionComparison>(path+'?compact=true'+(historic.value?'&against='+active.value!.id:''));if(valid)comparison.value=value;}
  }catch(e){if(valid)readError.value=(e as Error).message;}
  finally{if(valid)reading.value=false;}
},{immediate:true});
function select(v:Version){selectedId.value=v.id;restoring.value=null;}
function prepare(v:Version){select(v);restoring.value=v;}
async function applied(value:PlanOverview){
  if(value.goal.id!==state.value?.goal.id)return;
  restoring.value=null;selectedId.value='';w.receiveOverview(value);
  publishTaskActivity(value.goal.study_set_id,undefined,{goalId:value.goal.id,revision:value.revision,scheduleChanged:true});
  await nextTick();successHeading.value?.focus({preventScroll:true});
}
</script>
<template>
  <section v-if="state" class="version-history" aria-label="计划版本与恢复">
    <header class="page-heading vh-heading"><div><div class="vh-page-title"><h1>计划版本</h1><span v-if="active" class="vh-marker">当前使用 <b>V{{ active.number }}</b></span></div><p class="page-subtitle">{{ state.goal.title }}</p></div>
      <button class="button secondary" @click="w.navigate('plan')"><ArrowLeft :size="15"/>返回学习计划</button></header>
    <section v-if="viewed&&restored" class="vh-success" role="status"><span class="vh-seal"><Check :size="24"/></span>
      <div><h2 ref="successHeading" tabindex="-1">V{{ viewed.number }} 已设为当前计划</h2><p>学习计划和日历已切换到 V{{ viewed.number }} 保存的日程。</p></div>
      <dl><div><dt>计划截止日</dt><dd>{{ writtenDate(viewed.end_date) }}</dd></div><div><dt>每日参考时间</dt><dd>{{ viewed.daily_minutes%60===0?viewed.daily_minutes/60+' 小时':viewed.daily_minutes+' 分钟' }}</dd></div></dl></section>
    <div v-else-if="viewed" class="vh-impact">
      <div class="vh-impact-copy">
        <div class="vh-comparing"><template v-if="previous"><b class="vh-ver">V{{ previous.number }}</b> {{ historic?'当前使用':'上一版' }} <ArrowRight :size="15"/></template>
          <b class="vh-ver current">V{{ viewed.number }}</b> {{ historic?'恢复目标':'当前使用' }}</div>
        <h2 v-if="comparison?.rows.length"><strong>{{ comparison.rows.length }}</strong>{{ historic&&startDatesDiffer?'项任务的开始日不同':summary.label }}</h2>
        <h2 v-else class="vh-plain-impact">{{ !previous?'初始版本':reading?'正在比较版本…':readError?'暂时无法读取差异':previous.daily_minutes!==viewed.daily_minutes||previous.end_date!==viewed.end_date?'计划设置已调整':'任务安排相同' }}</h2>
        <p v-if="comparison?.rows.length">{{ historic?'按当前 V'+active?.number+' 与所选 V'+viewed.number+' 的原日程对照':summary.text }}</p><p v-else-if="!previous">这是此计划的第一份版本记录</p>
        <p v-else-if="readError" role="alert">{{ readError }} <button class="vh-retry" @click="retry++">重新读取</button></p>
        <p v-else-if="reading" role="status">正在读取两个版本的任务和日程</p>
        <p v-else>学习任务、内容和预计用时均相同</p>
        <p v-if="previous && previous.daily_minutes!==viewed.daily_minutes">每日参考 {{ previous.daily_minutes }} → {{ viewed.daily_minutes }} 分钟</p>
      </div>
      <div class="vh-deadline">
        <h3><CalendarDays :size="17"/>计划截止日
          <span v-if="previous" class="vh-delay"><MoveRight :size="14"/>{{ dateDelta(previous.end_date,viewed.end_date)===0?'日期相同':dateChange(previous.end_date,viewed.end_date) }}</span></h3>
        <div class="vh-dates"><div v-if="previous"><small>V{{ previous.number }} {{ historic?'当前日期':'原定' }}</small><time>{{ writtenDate(previous.end_date) }}</time></div>
          <div class="vh-end"><small>V{{ viewed.number }} {{ historic?'原定日期':'当前' }}</small><time>{{ writtenDate(viewed.end_date) }}</time></div></div>
        <div v-if="previous&&previous.end_date&&viewed.end_date&&previous.end_date!==viewed.end_date" class="vh-axis" aria-hidden="true"><i/>
          <span v-for="tick in ticks" :key="tick.at" :style="{left:tick.at+'%'}"><em>{{ tick.text }}</em></span><i/></div>
      </div>
    </div>
    <div class="vh-columns">
      <div class="vh-main">
        <VersionSchedule v-if="restored&&schedule&&viewed" :key="viewed.id" :schedule="schedule" :number="viewed.number"/>
        <div v-else-if="restored" class="panel vh-initial"><p v-if="readError" role="alert">{{ readError }} <button class="text-link" @click="retry++">重新读取</button></p><p v-else role="status">正在读取原日程…</p></div>
        <VersionTaskList v-else-if="comparison" :key="comparison.version.id" :comparison="comparison" :summary="summary" :latest="!historic" :restoring="historic" :set-id="state.goal.study_set_id"/>
        <section v-else-if="viewed&&!previous" class="panel vh-initial"><h2>初始计划</h2><p>{{ viewed.reason }}</p>
          <p>{{ budgetLabel(viewed.daily_minutes) }} · 目标日期 {{ writtenDate(viewed.end_date) }}</p></section>
        <p v-else-if="!viewed" class="panel vh-initial">暂无版本记录。</p>
      </div>
      <aside class="vh-side" aria-label="版本资料">
        <section class="panel vh-history"><header><h2>版本记录</h2><small>共 {{ versions.length }} 版</small></header>
          <ol class="vh-records"><li v-for="v in versions.slice().reverse().slice(0,visible)" :key="v.id" class="version-row" :class="{selected:v.id===viewed?.id}">
            <button class="vh-record" :aria-label="'查看 V'+v.number+' 版本'" :aria-pressed="v.id===viewed?.id" @click="select(v)">
              <span><b>V{{ v.number }}</b><small>{{ v.id===active?.id?'当前使用':v.id===viewed?.id?'正在查看':v.id===versions[0]?.id?'初始版':'历史版' }}</small></span>
              <span>{{ v.reason }}</span><time>{{ shownDate(v.created_at) }}</time></button>
            <button v-if="v.id!==active?.id" class="vh-restore-button" :class="{'vh-primary':v.id===viewed?.id}" @click="prepare(v)"><RotateCcw :size="16"/>恢复 V{{ v.number }}</button>
            <small v-if="historic&&v.id===viewed?.id" class="vh-entry-hint">确认后设为当前计划</small>
          </li></ol>
          <button v-if="versions.length>visible" data-action="more" class="text-link" @click="visible+=20"><Plus :size="14"/>继续查看历史版本</button>
        </section>
        <div class="panel vh-info">
          <details v-if="viewed" v-fold data-disclosure="section"><summary><SlidersHorizontal :size="17"/><span>本版计划设置<small>{{ budgetLabel(viewed.daily_minutes) }}</small></span></summary>
            <div class="vh-settings"><p>目标日期 {{ writtenDate(viewed.end_date) }}</p><p>{{ viewed.reason }}</p></div></details>
          <details v-fold data-disclosure="section"><summary><ChartNoAxesCombined :size="17"/><span>当前学习进度<small>已完成 {{ stats.done }} / {{ stats.total.toLocaleString('zh-CN') }} 项</small></span></summary>
            <PlanSummary :ledger="state" version-page/></details>
        </div>
      </aside>
    </div>
    <VersionSwitchDialog v-if="restoring&&active" :key="state.goal.id+restoring.id" :current="active" :target="restoring" :gid="state.goal.id" :set-id="state.goal.study_set_id" @close="restoring=null" @applied="applied"/>
  </section>
</template>
