<script setup lang="ts">
import {computed,ref,watch,onUnmounted} from 'vue';
import PlanTaskRow from './PlanTaskRow.vue';
import {subjectLabel} from '../taskSteps';
import WeekAgendaBar from './WeekAgendaBar.vue';
import {beijingNow} from '../calendar';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import TaskPreviewRow from './TaskPreviewRow.vue';
import {WorkspaceApiError} from '../workspaceApi';
import {proposalDate,proposalDays,proposalOffset,weekDates,weekDayName,type AgendaDay,type SavedWeekSummary,type LearningProposal,type LearningRoute} from '../learningProposal';
import {CalendarDays} from 'lucide-vue-next';
import {planScope,readPlan,readRevision,readTaskPage,type PlanSnapshot} from '../planCache';
import {availabilityAt} from '../availability';
import type {Task,PlanAllocation} from '../types';
import type {PlanOverview,TaskPage} from '../planQueries';
import {tasksByScheduledDate} from '../planQueries';
import {taskStatus,useTaskActivity} from '../taskActivity';
const props=defineProps<{data:LearningProposal|LearningRoute;calendar?:{start:string;end:string;themes:{start:string;theme:string}[]};goalId?:string|null;setId:string;ledger?:PlanSnapshot;agenda?:boolean;explorer?:boolean;initialDate?:string}>();
const emit=defineEmits<{summary:[facts:SavedWeekSummary]}>();
const activity=useTaskActivity(),workspace=useLearningWorkspace();
const week=ref(0),state=ref<PlanSnapshot|null>(null),weekTasks=ref<Task[]>([]),allocations=ref<PlanAllocation[]>([]),error=ref('');let load=0,displayed='';
const visibleTaskRevisions=new Map<string,number>();
const scope=computed(()=>props.goalId?planScope(props.setId,props.goalId):null);
const ledgerCalendar=ref<PlanOverview['learning_calendar']>();
const range=computed(()=>{
 const calendar=ledgerCalendar.value||props.calendar,goal=props.ledger?.goal||state.value?.goal;
 if(!props.goalId||!goal)return calendar;
 return {start:[goal.start_date,calendar?.start||goal.start_date].sort()[0],end:[goal.end_date,calendar?.end||goal.end_date].sort().at(-1)!};
});
const start=computed(()=>range.value?.start||(props.agenda?props.data.goal.start_date:props.data.window_start));
const count=computed(()=>range.value?Math.round((Date.parse(range.value.end)-Date.parse(range.value.start))/86400000)+1:props.agenda?proposalOffset(start.value,props.data.goal.end_date)+1:props.data.window_days);
const weeks=computed(()=>Math.ceil(count.value/7));
const days=computed(()=>proposalDays(props.goalId?{...props.data,window_start:start.value,window_days:count.value,days:[],recurring:[]}:'days' in props.data?props.data:{...props.data,days:[],recurring:[]},week.value*7,(week.value+1)*7));
const stageNames=computed(()=>new Map(state.value?.stages?.map(stage=>[stage.id,stage.name])));
const scheduledTasks=computed(()=>tasksByScheduledDate(weekTasks.value,allocations.value));
const dayMinutes=computed(()=>{
 const amounts=new Map<string,number>();
 for(const row of allocations.value){const key=row.date+'|'+row.task_id;amounts.set(key,(amounts.get(key)||0)+row.minutes);}
 return amounts;
});
function allotted(task:Task,offset:number){
 return task.estimate_known===false?0:dayMinutes.value.get(proposalDate(start.value,offset)+'|'+task.id)??(state.value?.planning_version===1?task.minutes:0);
}
const tasks=(offset:number)=>scheduledTasks.value.get(proposalDate(start.value,offset))||[];
const dayStages=(offset:number)=>[...new Set(tasks(offset).map(task=>stageNames.value?.get(task.phase_id||'')).filter(Boolean))].join(' · ');
function emptyDay(offset:number){
 const stamp=proposalDate(start.value,offset),goal=props.data.goal;
 const original='days' in props.data?props.data.days.find(d=>d.day===proposalOffset(props.data.window_start,stamp)):undefined;
 if(original?.kind==='rest')return original.note||'休息与回顾';
 const weekdays=goal.availability_history?.filter(p=>p.start<=stamp).at(-1)?.weekdays||goal.weekdays;
 const rest=!weekdays.includes(new Date(stamp+'T12:00:00Z').getUTCDay()||7)||availabilityAt(goal,stamp)===0||
   props.data.excluded_dates?.includes(stamp)||state.value?.planning_windows?.some(w=>w.rest_dates?.includes(stamp));
 return rest?'休息与回顾':'此日暂无正式任务';
}
const weeklyTasks=computed(()=>days.value.flatMap(d=>tasks(d.day)).filter((t,i,all)=>all.findIndex(x=>x.id===t.id)===i));
const complete=computed(()=>weeklyTasks.value.filter(t=>status(t)==='done').length);
const weekCalendar=ref<HTMLElement|null>(null),picked=ref('');
const selected=computed(()=>picked.value||days.value.map(d=>proposalDate(start.value,d.day)).find(d=>d===state.value?.today)||proposalDate(start.value,week.value*7));
const agendaDays=computed<AgendaDay[]>(()=>weekDates(start.value,week.value+1).map((date,i)=>{
 const offset=week.value*7+i,rows=tasks(offset),outside=offset>=count.value;
 const empty=outside?'计划外':!state.value?'读取中':emptyDay(offset)==='此日暂无正式任务'?'暂无任务':'休息';
 return {date,count:rows.length,minutes:rows.some(t=>t.estimate_known===false)?null:rows.reduce((sum,t)=>sum+allotted(t,offset),0),outside,empty,done:rows.filter(t=>status(t)==='done').length};
}));
const today=computed(()=>state.value?.today||beijingNow().day);
const selectedDay=computed(()=>agendaDays.value.find(d=>d.date===selected.value));
const selectedOffset=computed(()=>proposalOffset(start.value,selected.value));
const expandedTask=ref('');
watch(selected,()=>{expandedTask.value='';});
const weekNumbers=computed(()=>Array.from({length:weeks.value},(_,i)=>i+1));
watch([state,selected,weeks],([plan,date,count])=>{
 if(!props.agenda)return;
 const total=plan?('tasks' in plan?plan.tasks.length:plan.stats.total):null;
 emit('summary',{date,total,weeks:count});
},{immediate:true});
watch([selected,()=>!!state.value],([date])=>{
 if(props.agenda&&!props.explorer)weekCalendar.value?.querySelector<HTMLElement>(`[data-task-date="${date}"]`)?.scrollIntoView({block:'nearest'});
},{flush:'post'});
function pick(n:number,date:string){week.value=n-1;picked.value=date;}
function jump(date:string){
 picked.value=date;
 const target=weekCalendar.value?.querySelector<HTMLElement>(`[data-week-date="${date}"]`);
 if(!target)return;
 target.focus({preventScroll:true});
 const reducedMotion=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
 target.scrollIntoView({block:'start',behavior:reducedMotion?'instant':'smooth'});
}
function weekday(date:string){return new Intl.DateTimeFormat('zh-CN',{weekday:'short',timeZone:'UTC'}).format(new Date(date));}
async function refresh(check=false){
 const generation=++load,s=scope.value,key=s?JSON.stringify([s.setId,s.goalId,week.value]):'';
 if(displayed!==key){displayed=key;visibleTaskRevisions.clear();state.value=null;weekTasks.value=[];allocations.value=[];}
 error.value='';
 if(!s)return;
 try{
  if(check)await readRevision(s);
  if(generation!==load)return;
  const supplied=props.ledger;
  const current=supplied&&supplied.goal.id===s.goalId&&supplied.goal.study_set_id===s.setId?supplied:null;
  const value=current&&current.revision>=s.known?current:s.state?.revision===s.known?s.state:await readPlan(s,'overview');
  if(generation!==load||value.revision<s.known)return;
  ledgerCalendar.value=value.learning_calendar;
  const group=workspace.activeSet.value,official=group?.official_goal_id===undefined?group?.primary_goal_id:group.official_goal_id;
  if(props.agenda&&workspace.setId.value===s.setId&&(workspace.currentGoal.value?.id===s.goalId||!workspace.currentGoal.value&&official===s.goalId)){
   if('tasks' in value)workspace.receiveState(value);else workspace.receiveOverview(value);
  }
  if('tasks' in value){
   state.value=value;weekTasks.value=value.tasks;allocations.value=value.allocations||[];return;
  }
  const selected:Task[]=[],scheduled:PlanAllocation[]=[];let offset:number|null=0;
  while(offset!==null){
   const query=new URLSearchParams({start:proposalDate(start.value,week.value*7),end:proposalDate(start.value,Math.min((week.value+1)*7,count.value)-1),offset:String(offset),limit:'200'});
   const page:TaskPage=await readTaskPage(s,query,value.revision);
   if(generation!==load||value.revision<s.known)return;
   selected.push(...page.items);scheduled.push(...page.allocations);offset=page.next_offset;
  }
  weekTasks.value=selected;allocations.value=scheduled;state.value=value;
 }catch(e){
  if(generation!==load)return;
  if(!check&&e instanceof WorkspaceApiError&&e.status===409){await refresh(true);return;}
  error.value=(e as Error).message;
 }
}
watch([scope,()=>props.data.window_start,()=>props.data.window_days],()=>{
 ledgerCalendar.value=undefined;
 const date=props.agenda?props.initialDate:'';
 picked.value=date||'';
 week.value=Math.max(0,Math.min(date?Math.floor(proposalOffset(start.value,date)/7):scope.value?.week||0,weeks.value-1));
 void refresh();
},{immediate:true});
watch(week,()=>{if(picked.value&&Math.floor(proposalOffset(start.value,picked.value)/7)!==week.value)picked.value='';if(scope.value)scope.value.week=week.value;void refresh();});
watch(start,()=>{if(props.agenda&&picked.value){const next=Math.max(0,Math.min(weeks.value-1,Math.floor(proposalOffset(start.value,picked.value)/7)));if(week.value!==next)week.value=next;else void refresh();}});
watch(()=>props.ledger,()=>{void refresh();});
watch(activity,change=>{
 if(!scope.value||change.setId&&change.setId!==props.setId||change.receipt&&change.receipt.goalId!==scope.value.goalId)return;
 if(change.intent&&!change.receipt)return;
 const task=change.receipt?.task;
 if(task&&change.receipt&&change.receipt.revision>=(visibleTaskRevisions.get(task.id)??state.value?.revision??0)){
  visibleTaskRevisions.set(task.id,change.receipt.revision);
  weekTasks.value=weekTasks.value.map(t=>t.id===task.id?task:t);
  const moved=change.receipt?.allocations;
  if(moved){
   allocations.value=[...allocations.value.filter(a=>a.task_id!==task.id),...moved];
   if(!weekTasks.value.some(t=>t.id===task.id))weekTasks.value.push(task);
  }
 }
 void refresh(!change.receipt);
});
onUnmounted(()=>{++load;});
function status(task:Task){return taskStatus(props.setId,props.goalId||'',task.id,task.status);}
</script>
<template>
 <section ref="weekCalendar" :class="explorer?'explorer-week':agenda?'week-agenda-saved':'learning-week-calendar'" aria-label="每周任务日历">
  <template v-if="agenda">
   <WeekAgendaBar :compact="explorer" :start="start" :week="week+1" :weeks="weekNumbers" :days="agendaDays" :selected="selected" :today="today" :today-in-range="today>=start&&today<proposalDate(start,count)" :total="weeklyTasks.length" :complete="complete" @pick="pick"/>
   <div v-if="explorer&&selectedDay" class="explorer-day-heading"><h3>{{Number(selected.slice(5,7))}} 月 {{Number(selected.slice(8))}} 日　{{weekDayName(selected)}}</h3>
    <small v-if="state">{{selectedDay.count?selectedDay.count+' 项任务':selectedDay.empty}}<template v-if="selectedDay.count"> · {{selectedDay.minutes==null?'含待估时任务':selectedDay.minutes>0&&selectedDay.minutes%60===0?selectedDay.minutes/60+' 小时':selectedDay.minutes+' 分钟'}}</template></small>
    <RouterLink :to="{path:'/sets/'+setId+'/daily',query:{goal:goalId,date:selected}}" aria-label="查看每日任务" title="查看每日任务"><CalendarDays :size="16"/></RouterLink>
   </div>
   <div :class="explorer?'explorer-task-list':'week-agenda-body'" aria-label="本周正式任务">
    <p v-if="error" role="alert">{{error}} <button class="text-link" @click="refresh(true)">重新读取任务</button></p>
    <p v-else-if="!state" role="status">正在读取已保存任务…</p>
    <template v-else-if="explorer">
     <PlanTaskRow v-for="task in tasks(selectedOffset)" :key="task.id" :explorer-expanded="expandedTask===task.id" :task="task" :date="selected" :minutes="allotted(task,selectedOffset)" :slots="allocations.filter(a=>a.task_id===task.id&&a.date===selected&&a.start_time).map(a=>({start:a.start_time!,end:a.end_time!}))" :context="{setId,goalId:state.goal.id,revision:state.revision,today:state.today}" @expand="expandedTask=$event?task.id:''"/>
     <p v-if="!tasks(selectedOffset).length" class="explorer-note">{{emptyDay(selectedOffset)}}</p>
    </template>
    <template v-else><div class="agenda-column-head" aria-hidden="true"><span>日期</span><span>学习任务</span><span>完成标准</span><span>预计用时</span><span>操作</span></div>
     <template v-for="day in days" :key="day.day"><PlanTaskRow v-for="task in tasks(day.day)" :key="task.id" weekly date-list :class="{'agenda-current':selected===proposalDate(start,day.day)}" :task="task" :date="proposalDate(start,day.day)" :minutes="allotted(task,day.day)" :slots="allocations.filter(a=>a.task_id===task.id&&a.date===proposalDate(start,day.day)&&a.start_time).map(a=>({start:a.start_time!,end:a.end_time!}))" :context="{setId,goalId:state.goal.id,revision:state.revision,today:state.today}"/></template>
     <p v-if="!weeklyTasks.length" class="agenda-empty">本周没有已安排的任务。</p>
    </template>
   </div>
  </template>
  <template v-else>
  <header><h4>{{ ledger?'每周任务日历':weeks+'周每日任务日历' }}</h4><label>选择学习周次<select v-model.number="week"><option v-for="(_,i) in weeks" :key="i" :value="i">第{{ i+1 }}周 · {{ proposalDate(start,i*7) }}—{{ proposalDate(start,Math.min((i+1)*7,count)-1) }}</option></select></label></header>
  <div v-if="ledger" class="plan-week-strip" aria-label="定位本周日期">
   <button v-for="d in days" :key="d.day" type="button" :aria-current="selected===proposalDate(start,d.day)?'date':undefined" @click="jump(proposalDate(start,d.day))"><strong>{{ weekday(proposalDate(start,d.day)) }} {{ +proposalDate(start,d.day).slice(-2) }}</strong><small>{{ tasks(d.day).filter(t=>status(t)==='done').length }}/{{ tasks(d.day).length }}</small></button>
  </div>
  <div class="week-completion"><h5 v-if="!ledger">{{ state?.goal.title || data.goal.title }}</h5><span v-if="state">本周完成 {{ complete }}/{{ weeklyTasks.length }} 项</span><span v-else-if="!goalId">保存后可记录真实完成情况</span></div>
  <progress v-if="state&&weeklyTasks.length" :value="complete" :max="weeklyTasks.length" :aria-label="'本周已完成'+complete+'项'"/>
  <p v-if="error" role="alert">{{ error }} <button class="text-link" @click="refresh(true)">重新读取任务</button></p>
  <article v-for="day in days" :key="day.day" class="week-date-group" tabindex="-1" :data-week-date="proposalDate(start,day.day)">
   <h5>{{ proposalDate(start,day.day) }}<span v-if="state?.today===proposalDate(start,day.day)" class="today-chip">今天</span><small v-if="state">{{ dayStages(day.day) }}</small></h5>
   <template v-if="state"><PlanTaskRow v-for="task in tasks(day.day)" :key="task.id" date-list :task="task" :date="proposalDate(start,day.day)" :slots="allocations.filter(a=>a.task_id===task.id&&a.date===proposalDate(start,day.day)&&a.start_time).map(a=>({start:a.start_time!,end:a.end_time!}))" :context="{setId,goalId:state.goal.id,revision:state.revision,today:state.today}"/><p v-if="!tasks(day.day).length">{{ emptyDay(day.day) }}</p></template>
   <template v-else-if="!goalId"><div v-for="(block,i) in day.blocks" :key="block.plan_item_id||i" class="week-draft"><strong v-if="i===0||day.blocks[i-1].stage!==block.stage">{{ data.stages[block.stage]?.name }}</strong><TaskPreviewRow :task="{title:block.topic,description:block.content,completion_standard:block.completion_standard,minutes:block.minutes,steps:block.steps,learning_topic:block.topic,proposal_block:true}" :context="subjectLabel(block.module==null?undefined:data.modules[block.module]?.exam_subject,block.subject)"/></div><p v-if="!day.blocks.length">{{ day.kind==='preserved'?'保留原安排':day.kind==='rest'?'休息与回顾':'暂无任务' }}</p><small>{{ day.note }}</small></template>
   <p v-else>正在读取已保存任务…</p>
  </article>
  <nav aria-label="任务日历周次"><button class="button secondary" :disabled="week===0" @click="week--">上一周</button><span>{{ week+1 }} / {{ weeks }}</span><button class="button secondary" :disabled="week+1>=weeks" @click="week++">下一周</button></nav>
  <small>勾选只更新任务完成状态，不自动增加学习用时；具体反馈和用时可在计划页记录。</small>
  </template>
 </section>
</template>
<style scoped>
.learning-week-calendar{border:1px solid var(--border);border-radius:18px;padding:20px;margin:18px 0;background:var(--card,var(--surface));min-width:0}.learning-week-calendar header,.week-completion,.learning-week-calendar nav{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}.learning-week-calendar h4{font-size:20px;margin:0}.learning-week-calendar h5{font-size:16px;margin:12px 0}.learning-week-calendar header>span,.learning-week-calendar small{color:var(--muted);font-size:12px}.learning-week-calendar>label{display:grid;gap:8px;margin:18px 0}.learning-week-calendar select{width:100%;padding:12px;border:1px solid var(--border);border-radius:12px;background:var(--surface);color:var(--text)}.learning-week-calendar progress{width:100%;height:8px}.learning-week-calendar .week-date-group{padding:8px 0;border-bottom:1px solid var(--border);overflow-wrap:anywhere}.week-task{display:flex;align-items:flex-start;gap:12px;padding:10px 0}.week-task input{width:20px;height:20px;flex:none;margin-top:3px}.week-task>span{display:grid;gap:6px}.week-task:has(input:checked)>span>span{text-decoration:line-through;color:var(--muted)}.learning-week-calendar p,.week-task span{line-height:1.7;white-space:normal}.learning-week-calendar nav{margin:18px 0}.week-draft{margin:10px 0}@media(max-width:650px){.learning-week-calendar{padding:14px}}
</style>

<style scoped>
.learning-week-calendar header label{display:flex;align-items:center;gap:8px;font-size:12px}
.plan-week-strip{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;background:var(--surface-raised);border-radius:8px;padding:4px;margin:8px 0}
.plan-week-strip button{display:grid;justify-items:center;gap:2px;padding:5px 0;border-radius:6px;font-size:12px;min-height:42px}
.plan-week-strip button[aria-current=date]{background:var(--accent);color:var(--button-primary-text,#fff)}
.plan-week-strip button[aria-current=date] small{color:inherit}
.week-date-group{scroll-margin-block:16px}
.week-date-group:focus{animation:week-date-arrival 1.2s ease-out}
@keyframes week-date-arrival{0%,35%{background-color:color-mix(in srgb,var(--accent) 10%,transparent)}100%{background-color:transparent}}
@media(prefers-reduced-motion:reduce){.week-date-group:focus{animation:none}}
@media(max-width:450px){.plan-week-strip button strong{font-size:10px}}
.learning-week-calendar{padding:12px 16px;margin:10px 0}.learning-week-calendar h4{font-size:16px}.learning-week-calendar>label{margin:8px 0;display:flex;align-items:center;gap:10px;font-size:12px}.learning-week-calendar select{width:auto;max-width:100%;padding:6px 9px;font-size:12px}.week-completion h5{font-size:14px;margin:6px 0}.week-date-group{padding:6px 0 0!important}.week-date-group>h5{font-size:15px;margin:0;min-height:28px;display:flex;align-items:center;gap:8px}.week-date-group:deep(.date-task-row){border-top:0}.week-draft{margin:0}.week-draft>strong{font-size:12px;color:var(--muted);font-weight:500}.learning-week-calendar nav{margin:8px 0}.learning-week-calendar>small{font-size:11px}</style>
