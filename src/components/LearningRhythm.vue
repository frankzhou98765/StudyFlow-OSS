<script setup lang="ts">
import { ArrowRight } from 'lucide-vue-next';
import {ChartColumn} from 'lucide-vue-next';
import {taskTitle} from '../taskSteps';
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref, watch } from 'vue';
import { ArrowUpRight, CalendarDays, RefreshCw, Timer } from 'lucide-vue-next';
import { workspaceApi, WorkspaceApiError } from '../workspaceApi';
import { accountUser } from '../accountState';
import { useTaskFocus } from '../composables/useTaskFocus';
import { beijingNow, dateLabel } from '../calendar';
import { calendarRhythmLink, rhythmMinutes, type LearningRhythm, type RhythmTask } from '../rhythm';
import {completeTask,taskStatus,UnverifiedCompletion,useTaskActivity} from '../taskActivity';
const props=withDefaults(defineProps<{setId?:string;setName?:string;compact?:boolean}>(),{setId:'',setName:'',compact:false});
const emit=defineEmits<{today:[day:string];beforeDisplay:[]}>();
const focus=useTaskFocus();
const taskActivity=useTaskActivity(),saving=ref<string|null>(null),saveError=ref('');
const data=ref<LearningRhythm|null>(null),error=ref(''),loading=ref(false),active=ref(false);
const body=ref<HTMLElement|null>(null), reservedHeight=ref(0), reviewOpen=ref(false);
const reading=computed(()=>loading.value&&!data.value), slowRead=ref(false);
const placeholderRows=computed(()=>reservedHeight.value?Math.max(1,Math.min(3,Math.floor((reservedHeight.value-85)/60))):3);
const freshFor=60_000;
const snapshots=new Map<string,{overview:LearningRhythm;received:number}>();
const requests=new Map<string,Promise<LearningRhythm>>();
let cacheScope='';
let generation=0,interval:ReturnType<typeof setInterval>|undefined;
const max=computed(()=>Math.max(1500,...(data.value?.focus.days.map(day=>day.seconds)||[])));
const id=computed(()=>props.compact?'calendar-rhythm-heading':'home-rhythm-heading');
const taskGroups=computed(()=>{
  if(data.value?.tasks.groups)return data.value.tasks.groups;
  const groups=new Map<string,{set_id:string;set_name:string;total:number;completed:number;items:RhythmTask[];has_more:boolean}>();
  for(const task of data.value?.tasks.items||[]){const group=groups.get(task.set_id)||{set_id:task.set_id,set_name:task.set_name,total:0,completed:0,items:[],has_more:false};group.items.push(task);group.total++;group.completed+=Number(task.status==='done');groups.set(task.set_id,group);}
  return [...groups.values()];
});
const displayed=computed(()=>{
  let completed=data.value?.tasks.completed??0;
  const groups=taskGroups.value.map(group=>{
    let delta=0;
    const items=group.items.map(task=>{
      const status=taskStatus(task.set_id,task.goal_id,task.task_id,task.status);
      delta+=Number(status==='done')-Number(task.status==='done');
      return status===task.status?task:{...task,status};
    });
    completed+=delta;
    return {...group,items,completed:group.completed+delta};
  });
  return {groups,completed};
});
function applyCompletion(change:typeof taskActivity.value){
  const tasks=data.value?.tasks,receipt=change.receipt;
  if(!tasks||!receipt?.task)return false;
  const {goalId,revision,task}=receipt;
  const matches=(row:RhythmTask)=>row.set_id===change.setId&&row.goal_id===goalId&&row.task_id===task.id;
  const group=tasks.groups?.find(group=>group.set_id===change.setId);
  const listed=group?.items.find(matches),summary=tasks.items.find(matches),row=listed??summary;
  if(!row)return false;
  if(revision<(row.goal_revision??0))return true;
  const delta=Number(task.status==='done')-Number(row.status==='done');
  tasks.completed+=delta;
  if(group)group.completed+=delta;
  for(const item of [listed,summary])if(item){item.status=task.status;item.goal_revision=revision;}
  // The server prioritizes unfinished tasks. Keep the visible rows on completion.
  ++generation;loading.value=false;
  return true;
}
async function toggle(task:RhythmTask,event:Event){
  const input=event.target as HTMLInputElement,done=input.checked;input.checked=task.status==='done';
  if(saving.value!==null)return;
  const sid=props.setId;saving.value=sid;saveError.value='';
  requests.delete(sid);
  ++generation;loading.value=false;
  let recheck=false;
  try{await completeTask(task,done);}
  catch(e){
    if(active.value&&props.setId===sid){
      saveError.value=(e as Error).message;
      recheck=e instanceof UnverifiedCompletion;
    }
  }finally{saving.value=null;}
  if(recheck)void load();
}
function invalidate(sid?:string){
  if(sid){snapshots.delete(sid);requests.delete(sid);}
  else{snapshots.clear();requests.clear();}
}
async function load(useSnapshot=false){
  const sid=props.setId;
  if(!active.value)return;
  const day=beijingNow().day, scope=JSON.stringify([accountUser.value?.id,day]);
  if(cacheScope!==scope){invalidate();cacheScope=scope;data.value=null;}
  const current=++generation;
  error.value='';
  if(useSnapshot){
    const saved=snapshots.get(sid);
    data.value=saved?.overview??null;
    if(saved&&Date.now()-saved.received<freshFor){loading.value=false;return;}
  }
  if(saving.value===sid&&data.value){loading.value=false;return;}
  loading.value=true;
  let request=requests.get(sid);
  if(!request){
    request=workspaceApi<LearningRhythm>('/learning-rhythm'+(sid?'?set_id='+encodeURIComponent(sid):''));
    requests.set(sid,request);
  }
  try{
    const overview=await request;
    if(current!==generation||!active.value||props.setId!==sid)return;
    if(!data.value)emit('beforeDisplay');
    data.value=overview;
    if(overview.today===day)snapshots.set(sid,{overview,received:Date.now()});
  }
  catch(e){
    if(current===generation&&active.value){
      if(e instanceof WorkspaceApiError&&[401,403,404,409].includes(e.status)){invalidate(sid);data.value=null;}
      error.value=(e as Error).message;
    }
  }
  finally{
    if(requests.get(sid)===request)requests.delete(sid);
    if(current===generation&&active.value)loading.value=false;
  }
}
function activate(){if(active.value)return;active.value=true;void load();interval=setInterval(()=>{if(!document.hidden)void load();},freshFor);}
function deactivate(){active.value=false;++generation;clearInterval(interval);invalidate();}
function visible(){if(!document.hidden&&active.value)void load();}
function taskLink(task:RhythmTask){return{path:`/sets/${task.set_id}/plan`,query:{goal:task.goal_id,task:task.task_id,date:task.date}};}
function start(task:RhythmTask){void focus.requestStart({goal_id:task.goal_id,task_id:task.task_id,title:taskTitle(task),context:[task.date,task.slots.map(s=>s.start+'–'+s.end).join('、')].filter(Boolean).join(' · '),set_name:task.set_name});}
watch([()=>props.setId,()=>accountUser.value?.id],()=>{
  reservedHeight.value=body.value?.getBoundingClientRect().height??0;
  saveError.value='';
  void load(true);
});
watch([reading,()=>props.setId,active],([waiting,,visible],_,onCleanup)=>{
  slowRead.value=false;
  if(waiting&&visible){
    const timer=setTimeout(()=>{slowRead.value=true;},4000);
    onCleanup(()=>clearTimeout(timer));
  }
});
watch(focus.changeCount,()=>{invalidate();void load();});
watch(taskActivity,change=>{
  if(!active.value||change.intent&&!change.receipt)return;
  if(props.setId&&change.setId&&props.setId!==change.setId){invalidate(change.setId);return;}
  if(change.intent&&applyCompletion(change)){requests.delete(props.setId);return;}
  invalidate(change.setId);
  void load();
},{flush:'sync'});
onMounted(()=>{activate();document.addEventListener('visibilitychange',visible);window.addEventListener('online',visible);});onActivated(activate);onDeactivated(deactivate);
onUnmounted(()=>{deactivate();document.removeEventListener('visibilitychange',visible);window.removeEventListener('online',visible);});
</script>
<template>
  <span v-if="$slots.selection" class="sr-only" role="status" aria-atomic="true">{{ reading?'正在读取 '+setName+' 的今日任务。'+(slowRead?'读取时间较长，你可以继续切换学习集。':''):'' }}</span>
  <section :class="['learning-rhythm',{'rhythm-compact':compact}]" :aria-labelledby="id" :aria-busy="loading">
    <div class="rhythm-heading"><div><h2 :id="id">{{ compact?'今日执行':'今天的学习节奏' }}</h2><p>{{ dateLabel(data?.today||beijingNow().day,true) }} · 北京时间{{ compact&&setId?' · 当前学习集':'' }}</p></div><button data-action="load" v-action-pending="loading" class="icon-button action-control action-icon" aria-label="刷新学习节奏" :disabled="loading||saving===setId" @click="load()"><RefreshCw :size="15"/></button></div>
    <slot name="selection" :reading="reading"/>
    <p v-if="setName&&!$slots.selection" class="rhythm-scope">当前学习集：<strong>{{ setName }}</strong></p>
    <div ref="body" :style="!data&&reservedHeight?{minHeight:reservedHeight+'px'}:undefined">
    <p v-if="error" class="rhythm-error" role="alert">{{ error }} <button data-action="load" v-action-pending="loading" class="text-link action-control action-outline" @click="load()"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试</button></p>
    <div v-else-if="reading&&$slots.selection" class="rhythm-placeholders">
      <div class="rhythm-subheading"><h3>今日任务</h3></div>
      <div class="rhythm-placeholder-group" aria-hidden="true"></div>
      <div v-for="row in placeholderRows" :key="row" class="rhythm-placeholder-row" aria-hidden="true"><i></i><span></span></div>
      <p v-if="slowRead" role="status">读取时间较长，你可以继续切换学习集。</p>
    </div>
    <p v-else-if="reading" class="rhythm-loading" role="status">正在读取今日任务和专注记录…</p>
    <template v-if="data">
      <div v-if="compact" class="rhythm-compact-metrics"><span>今日任务<strong>{{ displayed.completed }} / {{ data.tasks.total }}</strong></span><span>今日已确认专注<strong>{{ rhythmMinutes(data.focus.today_seconds) }}</strong></span><span>近七天专注<strong>{{ rhythmMinutes(data.focus.week_seconds) }}</strong></span><button class="rhythm-calendar-link" @click="emit('today',data.today)">回到今日 <ArrowUpRight :size="13"/></button></div>
      <div v-else class="rhythm-grid">
        <div class="rhythm-today"><div class="rhythm-subheading"><h3>今日任务 <span>{{ displayed.completed }} / {{ data.tasks.total }}</span></h3><span>计划 {{ data.tasks.planned_minutes }} 分钟</span></div>
          <p v-if="saveError" class="rhythm-error" role="alert">{{ saveError }}</p>
          <div v-if="displayed.groups.length" class="rhythm-group-list"><section v-for="group in displayed.groups" :key="group.set_id" class="rhythm-task-group" :aria-label="group.set_name+'今日任务'" :data-rhythm-set="group.set_id"><header><h4 :class="{'sr-only':$slots.selection&&displayed.groups.length===1}">{{ group.set_name }}</h4><RouterLink data-action="nav" class="action-control action-link" :to="{path:`/sets/${group.set_id}/daily`,query:{date:data.today}}">{{ group.completed }} / {{ group.total }} · 查看任务 <ArrowUpRight :size="12"/></RouterLink></header><div class="rhythm-task-list"><article v-for="task in group.items" :key="task.goal_id+task.task_id" :data-rhythm-task="task.task_id" :class="{'rhythm-task-done':task.status==='done'}"><input type="checkbox" :aria-label="'完成任务：'+taskTitle(task)" :checked="task.status==='done'" :aria-disabled="saving!==null||undefined" @change="toggle(task,$event)"><div><RouterLink data-action="nav" class="action-control action-link" :to="taskLink(task)" :title="taskTitle(task)" :aria-label="'打开今日任务：'+taskTitle(task)">{{ taskTitle(task) }}<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink><p>{{ task.estimate_known===false?'待估时':task.minutes+' 分钟参考' }} · {{ task.status==='done'?'已完成':task.status==='partial'?'部分完成':task.slots.length?task.slots.map(slot=>slot.start+'–'+slot.end).join('、'):'时刻待安排' }}</p></div><button data-action="open" v-if="task.status!=='done'" class="focus-launch action-control action-outline" :aria-label="'专注学习：'+taskTitle(task)" @click="start(task)"><Timer :size="14"/><span>专注</span></button></article></div><RouterLink data-action="nav" v-if="group.has_more" class="rhythm-calendar-link action-control action-link" :to="{path:`/sets/${group.set_id}/daily`,query:{date:data.today}}">查看这个学习集的全部今日任务<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink></section></div>
          <p v-else class="rhythm-empty">{{ data.scheduled_goal_count?'今天没有安排任务，按自己的节奏来。':'目前没有参与排期的计划，可以先建立计划或启用已有目标。' }}</p>
          <RouterLink data-action="nav" v-if="setId" class="rhythm-calendar-link action-control action-link" :to="{path:`/sets/${setId}/daily`,query:{date:data.today}}">查看此学习集的每日任务 <ArrowUpRight :size="13"/></RouterLink>
          <RouterLink data-action="nav" class="rhythm-calendar-link action-control action-link" :to="calendarRhythmLink(data.today,setId)"><CalendarDays :size="14"/>{{ data.tasks.has_more?'查看其余今日任务':'查看今日安排' }}<ArrowUpRight :size="13"/></RouterLink>
        </div>
        <details data-disclosure="section" v-fold class="rhythm-review" :open="reviewOpen" @toggle="reviewOpen=($event.currentTarget as HTMLDetailsElement).open"><summary><ChartColumn :size="16" aria-hidden="true" class="disclosure-icon"/>专注与节点</summary><div class="rhythm-focus-totals"><span>今日已确认专注<strong>{{ rhythmMinutes(data.focus.today_seconds) }}</strong></span><span>近七天专注<strong>{{ rhythmMinutes(data.focus.week_seconds) }}</strong></span></div>
          <div class="rhythm-week" aria-label="最近七天专注节奏"><div v-for="day in data.focus.days" :key="day.date" :title="`${day.date} · ${rhythmMinutes(day.seconds)} · ${day.rounds} 轮结束`"><span class="rhythm-bar-track"><i :style="{height:Math.max(2,day.seconds/max*100)+'%'}"/></span><small>{{ Number(day.date.slice(5,7)) }}/{{ Number(day.date.slice(8)) }}</small></div></div>
          <p class="rhythm-accounting">七天内 {{ data.focus.active_days }} 天有专注记录，{{ data.focus.week_rounds }} 轮结束。仅计已确认专注，和任务累计用时分开显示。</p>
          <div class="rhythm-milestones"><h3>接下来的节点</h3><RouterLink data-action="nav" class="action-embedded" v-for="item in data.milestones" :key="item.type+item.id" :to="calendarRhythmLink(item.date,item.set_id)"><div><span>{{ item.type==='exam'?'考试':'目标' }} · {{ item.title }}</span><small>{{ item.date }} · {{ item.set_name }}</small></div><strong>{{ item.days===0?'今天':item.days+' 天' }}</strong></RouterLink><p v-if="!data.milestones.length" class="rhythm-empty">还没有即将到来的考试或目标日期。</p></div>
        </details>
      </div>
    </template>
    </div>
  </section>
</template>
