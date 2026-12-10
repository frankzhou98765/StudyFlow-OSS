<script setup lang="ts">
import ActionSurface from '../components/ActionSurface.vue';
import { ArrowRight } from 'lucide-vue-next';
import NumberStepper from '../components/NumberStepper.vue';
import FoldTransition from '../components/FoldTransition.vue';
import {SlidersHorizontal} from 'lucide-vue-next';
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue';
import {onBeforeRouteLeave,useRoute,useRouter} from 'vue-router';
import {ChevronLeft,ChevronRight,Plus,RefreshCw,X,ArrowUpRight} from 'lucide-vue-next';
import {workspaceApi,WorkspaceApiError} from '../workspaceApi';
import {accountUser} from '../accountState';
import {cachedDailyPage,dailySession,forgetDailySet,rememberDailyPage} from '../dailyCache';
import {addDays,beijingNow,dateLabel,weekStart} from '../calendar';
import {readTaskDetail,knownRevision,planScope,readRevision,storeSnapshot} from '../planCache';
import {completeTask,publishTaskActivity,taskStatus,UnverifiedCompletion,useTaskActivity} from '../taskActivity';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {useTaskFocus} from '../composables/useTaskFocus';
import {useFocusTrap} from '../composables/useFocusTrap';
import type {DailyTask,DailyPage,OverdueTask} from '../dailyTasks';
import TaskRescheduleHost from '../components/TaskRescheduleHost.vue';
import type {RescheduleTarget,ReschedulePreview} from '../taskReschedule';
import PlanTaskRow from '../components/PlanTaskRow.vue';
import PlanTableHead from '../components/PlanTableHead.vue';
import TaskContent from '../components/TaskContent.vue';
import {taskTitle} from '../taskSteps';
import type {Task} from '../types';
import SqliteExampleCard from '../components/SqliteExampleCard.vue';
import {isDailyDate as validDate,setDailyStatus} from '../dailyTasks';
import type {TaskDetail,PlanOverview} from '../planQueries';
const props=defineProps<{scopeSetId:string}>();
const route=useRoute(),router=useRouter(),focus=useTaskFocus(),taskActivity=useTaskActivity();
const {notify,activeSet,currentGoal,openCheckin}=useLearningWorkspace();
const session=dailySession(props.scopeSetId);
const saved=session.view;
// A bare sidebar entry resumes the tab. An explicit date in a new link opens its scheduled list.
const resume=saved&&(route.query.date===undefined||saved.day===route.query.date&&saved.position===router.options.history.state.position)?saved:null;
const overdueOffset=ref(resume?.overdueOffset??0),backlogOpen=ref(resume?.backlogOpen??false);
const catchupSelection=ref<OverdueTask[]>([]);
const catchupTouched=ref(false);
const catchupMinutes=computed(()=>catchupSelection.value.reduce((total,item)=>total+item.minutes,0));
const pageSelected=computed(()=>!!context.value?.overdue?.length&&context.value.overdue.every(item=>catchupSelection.value.some(s=>s.task_id===item.task_id)));
function targetFor(item:OverdueTask):RescheduleTarget{return {goalId:item.goal_id,taskId:item.task_id,title:item.title,today:context.value?.today||beijingNow().day,date:item.date,minutes:item.minutes,subject:item.subject};}
function selectCatchup(item:OverdueTask){
  catchupTouched.value=true;
  const selected=catchupSelection.value;
  if(selected.some(s=>s.task_id===item.task_id))catchupSelection.value=selected.filter(s=>s.task_id!==item.task_id);
  else if(selected.length<100)catchupSelection.value=[...selected,item];
  else notify('每次最多选择 100 项，可分批安排。');
}
function selectCatchupPage(){
  catchupTouched.value=true;
  const items=context.value?.overdue||[];
  if(pageSelected.value)catchupSelection.value=catchupSelection.value.filter(s=>!items.some(t=>t.task_id===s.task_id));
  else for(const item of items)if(!catchupSelection.value.some(s=>s.task_id===item.task_id))selectCatchup(item);
}
function previewNote(preview:ReschedulePreview|null,taskId:string){
  return preview?.changes.filter(c=>c.task_id===taskId).map(c=>'拟调整至 '+dateLabel(c.to_date)+(c.start_time?' '+c.start_time+'–'+c.end_time:'')).join('、');
}
function catchupApplied(date:string){catchupSelection.value=[];catchupTouched.value=false;selectDay(date);}
const day=ref(validDate(route.query.date)?route.query.date:resume?.day??beijingNow().day);
const unscheduled=ref(resume?.unscheduled??false),includePaused=ref(resume?.includePaused??false),offset=ref(resume?.offset??0);
const weekdays=['一','二','三','四','五','六','日'];
const weekDates=computed(()=>{
  const monday=weekStart(day.value);
  return weekdays.map((_,index)=>addDays(monday,index));
});
const weekRange=computed(()=>{
  const first=weekDates.value[0],last=weekDates.value[6];
  if(first.slice(0,4)!==last.slice(0,4))return first.slice(0,4)+'年'+dateLabel(first)+' — '+last.slice(0,4)+'年'+dateLabel(last);
  return dateLabel(first)+' — '+(first.slice(0,7)===last.slice(0,7)?Number(last.slice(8))+'日':dateLabel(last));
});
const data=ref<DailyPage|null>(null),loading=ref(false),error=ref(''),actionError=ref(''),saving=ref(false),adding=ref(false);
const weekPage=ref<DailyPage|null>(null),context=ref<DailyPage|null>(null);
const board=ref<HTMLElement|null>(null),boardHeight=ref(0),slowRead=ref(false);
watch(()=>loading.value&&!data.value,(waiting,_,cleanup)=>{
  slowRead.value=false;
  if(waiting){
    const timer=setTimeout(()=>{slowRead.value=true;},150);
    cleanup(()=>clearTimeout(timer));
  }
});
const pending=reactive(new Set<string>()),unverified=session.unverified;
const hasUnverified=computed(()=>data.value?.items.some(locked));
const actions=new Map<string,number>();
const taskList=ref<HTMLUListElement|null>(null);
const query=computed(()=>`/study-sets/${encodeURIComponent(props.scopeSetId)}/daily-tasks?day=${day.value}&unscheduled=${unscheduled.value}&include_paused=${includePaused.value}&offset=${offset.value}`+(overdueOffset.value?'&overdue_offset='+overdueOffset.value:''));
async function recordOverdue(row:OverdueTask){
  const scope=props.scopeSetId,goal=context.value?.goals.find(g=>g.id===row.goal_id);
  if(!goal)return;
  try{
    const result=await readTaskDetail(planScope(scope,goal.id),row.task_id,goal.revision);
    if(alive&&props.scopeSetId===scope&&currentGoal.value?.id===goal.id)await openCheckin(result.task);
  }catch(e){if(alive)notify((e as Error).message);}
}
const form=ref({goal_id:'',title:'',description:'',date:day.value,unscheduled:false,minutes:30,module_id:'',quantity:'' as number|string,unit:'题'});
const creationGoal=ref<PlanOverview|null>(null),formLoading=ref(false),formError=ref(''),createPanel=ref<HTMLElement|null>(null);
const detail=ref<TaskDetail|null>(null),detailRow=ref<DailyTask|null>(null),detailError=ref(''),detailLoading=ref(false),dialog=ref<HTMLElement|null>(null);
const detailOpen=computed(()=>!!detailRow.value),progress=computed(()=>weekPage.value?.week.total?weekPage.value.week.completed/weekPage.value.week.total*100:0);
let generation=0,formGeneration=0,detailGeneration=0,alive=true;
let displayedQuery='',source=Symbol(),refreshAfterSave=false;
function taskKey(row:DailyTask){return row.goal_id+'/'+row.task_id;}
function locked(row:DailyTask){return unverified.has(taskKey(row));}
function applyIntents(page:DailyPage){for(const row of page.items)setDailyStatus(page,row,taskStatus(row.set_id,row.goal_id,row.task_id,row.status));}
function showPages(page:DailyPage|null,summary:DailyPage|null,metadata:DailyPage|null){
  for(const snapshot of new Set([page,summary]))if(snapshot)applyIntents(snapshot);
  data.value=page;weekPage.value=summary;context.value=metadata;
  if(!catchupTouched.value)catchupSelection.value=[...(metadata?.overdue??[])];
}
function clearAccess(){
  forgetDailySet(props.scopeSetId);
  catchupTouched.value=false;
  showPages(null,null,null);
  closeDetail();adding.value=false;
}
function setDisplayedStatus(page:DailyPage,row:DailyTask,status:DailyTask['status']){
  if(weekPage.value&&weekPage.value!==page){
    const same=weekPage.value.items.find(item=>taskKey(item)===taskKey(row));
    setDailyStatus(weekPage.value,same??{...row},status);
  }
  setDailyStatus(page,row,status);
}
async function load(){
  const path=query.value;
  if(path!==displayedQuery){
    if(board.value&&data.value)boardHeight.value=board.value.getBoundingClientRect().height;
    const warm=cachedDailyPage(dailySession(props.scopeSetId),path,weekDates.value[0],includePaused.value,overdueOffset.value);
    showPages(warm.page,warm.summary,warm.context);
    displayedQuery=path;source=Symbol();actionError.value='';refreshAfterSave=false;
  }else if(data.value&&pending.size){
    refreshAfterSave=true;return;
  }
  const current=++generation,epoch=session.epoch;
  const here=()=>alive&&current===generation&&path===query.value&&route.name==='study-daily'&&route.params.setId===props.scopeSetId;
  const relevant=()=>here()&&epoch===session.epoch;
  loading.value=true;error.value='';
  try{
    const read=()=>workspaceApi<DailyPage>(path);
    let value=await read();
    if(!relevant())return;
    const stale=(result:DailyPage)=>result.goals.some(g=>g.revision<knownRevision(props.scopeSetId,g.id));
    if(stale(value)){value=await read();if(!relevant())return;}
    if(stale(value)||value.set_id!==props.scopeSetId||value.selected_date!==day.value||value.offset!==offset.value||(value.overdue_offset??0)!==overdueOffset.value)throw Error('任务查询范围或版本已变化，请重新读取。');
    if(overdueOffset.value>0&&overdueOffset.value>=(value.overdue_total??0)){overdueOffset.value=0;return;}
    if(offset.value>0&&offset.value>=value.total){offset.value=Math.max(0,Math.floor((value.total-1)/value.limit)*value.limit);return;}
    const focused=taskList.value?.querySelector<HTMLInputElement>('input:focus');
    const index=focused?Array.from(taskList.value!.querySelectorAll('input')).indexOf(focused):-1;
    rememberDailyPage(session,path,includePaused.value,value);
    showPages(value,value,value);
    if(focused){
      await nextTick();
      // The server's sorted page can replace the checked row with another task.
      if(relevant()&&document.activeElement===document.body){
        const boxes=taskList.value?.querySelectorAll('input');
        const next=focused.isConnected?focused:boxes?.[Math.min(index,boxes.length-1)];
        next?.focus({preventScroll:true});
      }
    }
  }catch(e){
    if(relevant()){
      if(e instanceof WorkspaceApiError&&[401,403,404].includes(e.status))clearAccess();
      error.value=(e as Error).message;
    }
  }finally{if(here())loading.value=false;}
}
function selectDay(value:string){
  if(!validDate(value))return;
  if(day.value!==value||route.query.date!==value)void router.replace({query:{...route.query,date:value}});
  day.value=value;
  unscheduled.value=false;
}
function changeDate(event:Event){
  const input=event.target as HTMLInputElement;
  if(validDate(input.value))selectDay(input.value);
  else input.value=day.value;
}
async function toggle(row:DailyTask,event:Event){
  const page=data.value,input=event.target as HTMLInputElement;
  if(!page||locked(row)){input.checked=row.status==='done';return;}
  const key=taskKey(row),origin=source,previous=row.status,done=input.checked,action=(actions.get(key)||0)+1;
  actions.set(key,action);
  const currentPage=()=>alive&&origin===source&&displayedQuery===query.value;
  pending.add(key);actionError.value='';
  // A read started before this click could replace the row while it is being saved.
  if(loading.value){++generation;loading.value=false;refreshAfterSave=true;}
  setDisplayedStatus(page,row,done?'done':'pending');
  try{
    const result=await completeTask(row,done,origin);
    if(!currentPage())return;
    setDisplayedStatus(page,row,taskStatus(row.set_id,row.goal_id,row.task_id,result.task.status));
    for(const task of page.items)if(task.goal_id===row.goal_id)task.goal_revision=result.goal_revision;
    const goal=page.goals.find(item=>item.id===row.goal_id);
    if(goal){
      if(result.goal_revision>goal.revision+1)refreshAfterSave=true;
      goal.revision=Math.max(goal.revision,result.goal_revision);
    }
    if(actions.get(key)===action){
      if((result.task.status==='done')===done)notify(done?'已确认完成，原累计用时保留。':'已取消完成，原学习记录保留。');
      else actionError.value='已核对服务端记录，这次更改未生效。';
    }
    if(page.offset||page.next_offset!==null||row.scheduled_dates.some(date=>date<(page.today??'')))refreshAfterSave=true;
  }catch(e){
    if(!currentPage()||actions.get(key)!==action)return;
    if(e instanceof UnverifiedCompletion){refreshAfterSave=true;}
    else{
      setDisplayedStatus(page,row,taskStatus(row.set_id,row.goal_id,row.task_id,previous));
      actionError.value=(e as Error).message;
      if(e instanceof WorkspaceApiError&&e.status===409)refreshAfterSave=true;
    }
  }finally{
    if(actions.get(key)===action)pending.delete(key);
    if(alive&&!pending.size&&refreshAfterSave){refreshAfterSave=false;void load();}
  }
}
async function loadCreationGoal(){
  const current=++formGeneration,gid=form.value.goal_id;creationGoal.value=null;formError.value='';form.value.module_id='';if(!gid)return;formLoading.value=true;
  try{const value=await workspaceApi<PlanOverview>(`/goals/${gid}/overview`);if(alive&&current===formGeneration){if(value.goal.study_set_id!==props.scopeSetId)throw new Error('目标所属学习集已变化。');creationGoal.value=value;}}
  catch(e){if(alive&&current===formGeneration)formError.value=(e as Error).message;}
  finally{if(alive&&current===formGeneration)formLoading.value=false;}
}
const officialGoal=computed(()=>{
 const group=activeSet.value;
 if(group?.id!==props.scopeSetId)return undefined;
 const gid=group.official_goal_id===undefined?group.primary_goal_id||currentGoal.value?.id:group.official_goal_id;
 return context.value?.goals.find(g=>g.id===gid);
});
function openCreate(){form.value={goal_id:officialGoal.value?.id||'',title:'',description:'',date:day.value,unscheduled:false,minutes:30,module_id:'',quantity:'',unit:'题'};adding.value=true;void loadCreationGoal();void nextTick(()=>createPanel.value?.querySelector<HTMLInputElement>('input[maxlength="120"]')?.focus());}
async function create(){
  if(saving.value||!creationGoal.value)return;saving.value=true;formError.value='';
  const value={set_id:props.scopeSetId,expected_revision:creationGoal.value.revision,title:form.value.title,description:form.value.description,
    date:form.value.unscheduled?null:form.value.date,unscheduled:form.value.unscheduled,minutes:form.value.minutes,module_id:form.value.module_id||null,
    quantity:typeof form.value.quantity==='number'?{value:form.value.quantity,unit:form.value.unit}:null};
  const gid=form.value.goal_id,key=crypto.randomUUID();
  try{
    const send=()=>workspaceApi<{warnings:{message:string}[];state:PlanOverview}>(`/goals/${gid}/tasks?compact=true`,'POST',value,key);
    let result;try{result=await send();}catch(e){if(!(e instanceof TypeError)&&!(e instanceof DOMException&&e.name==='AbortError'))throw e;result=await send();}
    storeSnapshot(planScope(value.set_id,gid),result.state);
    publishTaskActivity(value.set_id,source,{goalId:gid,revision:result.state.revision});
    if(alive){adding.value=false;if(form.value.unscheduled)unscheduled.value=true;else selectDay(form.value.date);notify('任务已添加。'+result.warnings.map(w=>w.message).join(' '));if(displayedQuery===query.value)await load();}
  }catch(e){if(alive)formError.value=(e as Error).message;}
  finally{if(alive)saving.value=false;}
}
const detailRaw=ref(false);
function rowTask(row:DailyTask):Task{return {...row,id:row.task_id,description:row.description_preview||'',actual_minutes:0,phase:1,kind:'learn',module_id:row.module_id||undefined};}
async function openDetail(row:DailyTask){
  detailRaw.value=false;
  detailRow.value=row;detail.value=null;detailError.value='';detailLoading.value=true;const current=++detailGeneration;
  try{const value=await readTaskDetail(planScope(row.set_id,row.goal_id),row.task_id,row.goal_revision);if(alive&&current===detailGeneration)detail.value=value;}
  catch(e){if(alive&&current===detailGeneration)detailError.value=(e as Error).message;}
  finally{if(alive&&current===detailGeneration)detailLoading.value=false;}
}
function closeDetail(){detailRow.value=null;detail.value=null;++detailGeneration;}
function closeCreate(){if(!saving.value){adding.value=false;++formGeneration;}}
useFocusTrap(adding,createPanel,closeCreate);
useFocusTrap(detailOpen,dialog,closeDetail);
watch([day,unscheduled,includePaused],()=>{offset.value=0;},{flush:'sync'});
watch(query,load,{immediate:true});
watch(()=>route.query.date,value=>{
  if(!alive||route.name!=='study-daily'||route.params.setId!==props.scopeSetId)return;
  const next=validDate(value)?value:(value===undefined&&session.view?.day)||beijingNow().day;
  if(next!==day.value){closeDetail();day.value=next;unscheduled.value=false;}
  if(value!==next)void router.replace({query:{...route.query,date:next}});
},{immediate:true});
watch(taskActivity,change=>{
  if(change.setId&&change.setId!==props.scopeSetId)return;
  if(change.intent){
    if(data.value)for(const row of data.value.items)setDisplayedStatus(data.value,row,taskStatus(row.set_id,row.goal_id,row.task_id,row.status));
    if(weekPage.value&&weekPage.value!==data.value)applyIntents(weekPage.value);
    if(!change.receipt&&change.intent.pending)return;
  }
  if(change.source!==source)void load();
},{flush:'sync'});
watch(focus.changeCount,load);
watch(()=>currentGoal.value?.id,()=>{catchupTouched.value=false;catchupSelection.value=[...(context.value?.overdue??[])];});
async function reconcile(){
  const before=data.value,path=query.value;if(!alive||!before||pending.size)return;
  if(hasUnverified.value){await load();return;}
  try{
    const changed=await Promise.all(before.goals.map(async g=>(await readRevision(planScope(props.scopeSetId,g.id))).revision!==g.revision));
    if(alive&&query.value===path&&changed.some(Boolean))await load();
  }catch(e){if(alive&&query.value===path){
    if(e instanceof WorkspaceApiError&&[401,403,404].includes(e.status))clearAccess();
    error.value='暂时无法核对最新任务。';
  }}
}
let main:HTMLElement|null=null,scrollReady=false;
watch([day,unscheduled,includePaused,offset,overdueOffset,backlogOpen],()=>{
  session.view={day:day.value,unscheduled:unscheduled.value,includePaused:includePaused.value,offset:offset.value,
    overdueOffset:overdueOffset.value,backlogOpen:backlogOpen.value,position:Number(router.options.history.state.position),
    scroll:scrollReady&&main?main.scrollTop:resume?.scroll??0};
},{immediate:true});
function rememberScroll(){
  if(session.view&&scrollReady&&main&&route.name==='study-daily'&&route.params.setId===props.scopeSetId)session.view.scroll=main.scrollTop;
}
function restoreScroll(){
  if(!scrollReady&&main&&data.value){main.scrollTop=session.view?.scroll??0;scrollReady=true;}
}
onBeforeRouteLeave(()=>{rememberScroll();});
watch(()=>!!data.value,restoreScroll,{flush:'post'});
onMounted(()=>{
  main=document.getElementById('workspace-content');restoreScroll();main?.addEventListener('scroll',rememberScroll,{passive:true});
  window.addEventListener('online',reconcile);window.addEventListener('focus',reconcile);
});
onUnmounted(()=>{alive=false;++generation;++formGeneration;++detailGeneration;main?.removeEventListener('scroll',rememberScroll);window.removeEventListener('online',reconcile);window.removeEventListener('focus',reconcile);});
</script>
<template>
 <TaskRescheduleHost :key="scopeSetId" :set-id="scopeSetId" mode="single" @applied="catchupApplied" v-slot="{open,openBatch,batchOpen,preview}">
  <div class="daily-view plan-redesign">
    <header class="daily-heading">
      <div><h1>{{ accountUser?.kind==='guest'?'游客学习空间':'每日任务' }}</h1><p>{{ context?.set_name || (activeSet?.id===scopeSetId ? activeSet.name : '') }}<template v-if="officialGoal?.expected_completion_date"> · 预计完成 {{ officialGoal.expected_completion_date }}</template></p></div>
      <button data-action="open" class="button primary daily-add action-control action-primary" :disabled="!officialGoal||saving" @click="openCreate"><Plus :size="16"/>添加任务</button>
    </header>
    <div class="daily-layout">
     <div class="daily-main">
      <section class="daily-board daily-week" aria-label="每周任务清单">
        <div class="daily-period">
          <label>学习日期<input type="date" lang="zh-CN" :value="day" @change="changeDate"></label>
          <div class="daily-period-buttons" role="group" aria-label="切换学习周">
            <button aria-label="上一周任务" @click="selectDay(addDays(day,-7))"><ChevronLeft :size="14"/>上一周</button>
            <button @click="selectDay(beijingNow().day)">今天</button>
            <button aria-label="下一周任务" @click="selectDay(addDays(day,7))"><ChevronRight :size="14"/>下一周</button>
          </div>
          <strong class="daily-range">{{ weekRange }}</strong>
          <div class="daily-week-summary" title="跨天任务本周只计一次">
            <span>本周已完成 <span v-if="weekPage" data-week-progress>{{ weekPage.week.completed }} / {{ weekPage.week.total }}</span><span v-else>—</span></span>
            <div class="daily-progress" role="progressbar" aria-label="本周任务完成比例" :aria-valuenow="weekPage?.week.completed" :aria-valuemin="0" :aria-valuemax="Math.max(1,weekPage?.week.total??0)"><span :style="{width:progress+'%'}"/></div>
          </div>
        </div>
        <nav class="daily-days" aria-label="本周日期">
          <button v-for="(date,index) in weekDates" :key="date" :aria-pressed="day===date" :aria-label="date+'任务'" @click="selectDay(date)">
            <span>{{ weekdays[index] }} <strong>{{ Number(date.slice(8)) }}</strong></span>
            <small>{{ weekPage ? weekPage.days[index].completed+'/'+weekPage.days[index].total : '—' }}</small>
          </button>
        </nav>
      </section>
      <section v-if="context?.overdue_total" class="daily-board overdue-board" aria-label="待处理任务">
       <div class="daily-list-heading"><h2>{{ context.overdue_total }} 项任务待处理</h2><button class="disclosure-control" :aria-expanded="backlogOpen" @click="backlogOpen=!backlogOpen">{{ backlogOpen?'收起':'查看并安排' }}</button></div>
       <FoldTransition><div class="disclosure-group" v-if="backlogOpen"><div class="catchup-toolbar"><label><input type="checkbox" :checked="pageSelected" :indeterminate="!pageSelected&&!!context.overdue?.some(item=>catchupSelection.some(s=>s.task_id===item.task_id))" @change="selectCatchupPage();if(batchOpen)openBatch(catchupSelection.map(targetFor))">{{ (context.overdue_total||0)>10?'选择本页':'全选' }}</label><span>已选 {{ catchupSelection.length }} 项 · {{ catchupMinutes }} 分钟<template v-if="catchupSelection.some(s=>s.estimate_known===false)">，含待估时任务</template></span><button class="button primary" :disabled="!catchupSelection.length" @click="openBatch(catchupSelection.map(targetFor))">补学并顺延</button></div>
       <div v-for="item in context.overdue" :key="item.goal_id+item.task_id" class="overdue-row" :class="{'catchup-selected':catchupSelection.some(s=>s.task_id===item.task_id)}">
        <input type="checkbox" :aria-label="'选择补学 '+item.title" :checked="catchupSelection.some(s=>s.task_id===item.task_id)" @change="selectCatchup(item);if(batchOpen)openBatch(catchupSelection.map(targetFor))">
        <div><strong>{{ item.title }}</strong><small>{{ dateLabel(item.date) }} · {{ item.estimate_known===false?'待估时':item.minutes+' 分钟' }}</small><small v-if="previewNote(preview,item.task_id)" class="catchup-note">{{ previewNote(preview,item.task_id) }}</small></div>
        <button v-if="currentGoal?.id===item.goal_id" class="text-link" @click="recordOverdue(item)">补记进度</button>
        <button class="button secondary" @click="open(targetFor(item))">只补这项</button>
       </div><div v-if="context.overdue_total>10" class="daily-pagination"><button :disabled="!overdueOffset" @click="overdueOffset-=10">上一页</button><span>{{ overdueOffset+1 }}–{{ Math.min(overdueOffset+10,context.overdue_total) }}</span><button :disabled="overdueOffset+10>=context.overdue_total" @click="overdueOffset+=10">下一页</button></div></div></FoldTransition>
      </section>
      <div class="daily-filters">
        <div class="daily-tabs" role="group" aria-label="任务日期筛选">
          <button :aria-pressed="!unscheduled" @click="unscheduled=false">已安排</button>
          <button :aria-pressed="unscheduled" :aria-label="context ? '待安排 '+context.unscheduled_count+' 项' : '待安排'" @click="unscheduled=true">待安排</button>
        </div>
        <label><input v-model="includePaused" type="checkbox">包含暂停的计划</label>
        <button class="icon-button" aria-label="刷新每日任务" :disabled="loading" @click="load"><RefreshCw :size="16"/></button>
      </div>
      <section ref="board" class="daily-board daily-tasks" aria-label="任务清单" :aria-busy="loading&&!data" :style="loading&&!data&&boardHeight?{minHeight:boardHeight+'px'}:undefined">
      <div class="daily-list-heading"><h2>{{ unscheduled?'待安排任务':dateLabel(day)+' 周'+weekdays[weekDates.indexOf(day)] }}</h2><span v-if="data">{{ data.total }} 项任务</span></div>
      <div v-if="slowRead&&!data" class="daily-placeholder" role="status"><span class="sr-only">正在读取任务…</span><i aria-hidden="true"/><i aria-hidden="true"/></div>
      <template v-if="data">
        <PlanTableHead v-if="data.items.length" daily/>
        <ul v-if="data.items.length" ref="taskList" class="daily-list">
          <li v-for="task in data.items" :key="taskKey(task)" :data-daily-task="task.task_id"><PlanTaskRow table :task="rowTask(task)" :date="task.date" :slots="task.slots" :quantity="task.quantity_label" :context="{setId:task.set_id,goalId:task.goal_id,revision:task.goal_revision,today:data.today||beijingNow().day}" :participates="data.goals.find(goal=>goal.id===task.goal_id)?.participates" lazy remember-expansion :has-details="task.has_details" :locked="locked(task)" :completion="event=>toggle(task,event)" :details="()=>openDetail(task)"/><p v-if="previewNote(preview,task.task_id)" class="catchup-note daily-shift-note">{{ previewNote(preview,task.task_id) }}</p></li>
        </ul>
        <div v-else class="daily-empty"><p>{{ data.goals.length?(unscheduled?'没有待安排任务。':'这一天还没有任务，可以添加一项。'):'这个学习集还没有参与安排的计划。' }}</p><RouterLink data-action="nav" class="action-control action-link" v-if="!data.goals.length" :to="`/sets/${scopeSetId}/chat`">从学习目标开始规划 <ArrowUpRight :size="13"/></RouterLink></div>
        <div v-if="offset||data.next_offset!==null" class="daily-pagination"><button class="button secondary" :disabled="!offset" @click="offset=Math.max(0,offset-data.limit)">上一页任务</button><span>{{ offset+1 }}–{{ Math.min(offset+data.limit,data.total) }} / {{ data.total }}</span><button class="button secondary" :disabled="data.next_offset===null" @click="offset=data.next_offset!">下一页任务</button></div>
      </template>
      <p v-if="actionError" role="alert" class="workspace-error">{{ actionError }}</p>
      <p v-if="hasUnverified" role="status">打卡结果待核对，恢复连接后会自动刷新。</p>
      <p v-if="error" role="alert" class="workspace-error">{{ error }} <button data-action="load" v-action-pending="loading" class="text-link action-control action-outline" @click="load"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取任务</button></p>
      </section>
     </div>
     <aside class="daily-board daily-summary" aria-labelledby="daily-summary-title">
       <h2 id="daily-summary-title">本周安排</h2>
       <dl>
         <div><dt>学习日</dt><dd>{{ weekPage ? weekPage.days.filter(item=>item.total>0).length+' 天' : '—' }}</dd></div>
         <div><dt>待完成</dt><dd>{{ weekPage ? (weekPage.week.total-weekPage.week.completed)+' 项' : '—' }}</dd></div>
         <div><dt>已完成</dt><dd>{{ weekPage ? weekPage.week.completed+' 项' : '—' }}</dd></div>
       </dl>
       <RouterLink data-action="nav" class="action-control action-link" :to="{name:'study-plan',params:{setId:scopeSetId}}">打开学习计划 <ChevronRight :size="14"/><ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink>
     </aside>
    </div>
    <Teleport to="body"><ActionSurface>
      <div v-if="adding" class="modal-backdrop" @click.self="closeCreate">
        <section ref="createPanel" class="modal daily-create" role="dialog" aria-modal="true" aria-label="添加每日任务">
          <h2>添加任务</h2>
          <button class="modal-close icon-button" aria-label="关闭添加任务" :disabled="saving" @click="closeCreate"><X :size="18"/></button>
          <form @submit.prevent="create">
            <fieldset :disabled="saving">
              <label>任务名称<input v-model="form.title" maxlength="120" placeholder="例如：整理 Python 报错笔记" required></label>
              <label v-if="!form.unscheduled">任务日期<input data-action="date" v-model="form.date" type="date" required></label>
              <label>预计用时（分钟）<NumberStepper><input data-action="number" v-model.number="form.minutes" type="number" min="1" step="1" required></NumberStepper></label>
              <label class="daily-check"><input data-action="check" v-model="form.unscheduled" type="checkbox">先放入待安排，不指定日期</label>
              <details data-disclosure="inline" v-fold><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>科目、数量与说明</summary>
                <p v-if="officialGoal">所属计划 · {{ officialGoal.title }}</p>
                <label>科目（可选）<select data-action="pick" v-select-menu v-model="form.module_id" :disabled="formLoading">
                  <option value="">暂不关联</option><option v-for="module in creationGoal?.modules||[]" :key="module.id" :value="module.id">{{ module.name }}</option>
                </select></label>
                <div class="form-row"><label>数量（可选）<NumberStepper><input data-action="number" v-model.number="form.quantity" type="number" min="1" step="1" placeholder="例如 12"></NumberStepper></label><label>单位<input v-model="form.unit" maxlength="8" required></label></div>
                <label>任务说明<textarea v-model="form.description" maxlength="2000" rows="3"/></label>
              </details>
              <p v-if="formError" class="workspace-error" role="alert">{{ formError }} <button data-action="load" v-action-pending="formLoading" type="button" class="text-link action-control action-outline" @click="loadCreationGoal"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取目标</button></p>
            </fieldset>
            <footer class="dialog-actions">
              <button type="button" class="button secondary" aria-label="取消添加任务" :disabled="saving" @click="closeCreate">取消</button>
              <button class="button primary" :disabled="saving||formLoading||!creationGoal"><Plus :size="15"/>{{ saving?'正在保存…':'保存任务' }}</button>
            </footer>
          </form>
        </section>
      </div>
    </ActionSurface></Teleport>
    <Teleport to="body"><ActionSurface><div v-if="detailOpen" class="modal-backdrop" @click.self="closeDetail"><section ref="dialog" class="modal daily-detail" role="dialog" aria-modal="true" aria-label="每日任务详情"><button data-action="close" class="modal-close icon-button action-control action-icon" aria-label="关闭任务详情" @click="closeDetail"><X :size="18"/></button><h2>{{ detail?taskTitle(detail.task):detailRow?taskTitle(detailRow):'' }}</h2><p v-if="detailLoading">正在读取完整任务…</p><p v-if="detailError" role="alert">{{ detailError }} <button data-action="load" v-action-pending="detailLoading" class="text-link action-control action-outline" @click="openDetail(detailRow!)"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试</button></p><template v-if="detail"><p v-if="detail.task.subject">{{ detail.task.subject }}</p><TaskContent :task="detail.task" v-model:raw="detailRaw"/>
      <SqliteExampleCard v-if="detail.task.exercise_example" :value="detail.task.exercise_example"/>
      <dl><dt>任务日期</dt><dd>{{ detail.allocations.map(a=>a.date).filter((d,i,all)=>all.indexOf(d)===i).join('、')||detail.task.date||'待安排' }}</dd><dt>已记录累计用时</dt><dd>{{ detail.task.actual_minutes }} 分钟</dd><dt>预计后续投入</dt><dd>{{ detail.task.estimate_known===false?'待估时':(detail.task.status==='done'?0:detail.task.minutes)+' 分钟 · 仅供参考' }}</dd></dl><p class="daily-footnote">预计后续投入与已记录累计用时分别保存，不相减。</p><RouterLink data-action="nav" class="action-control action-link" :to="{path:`/sets/${scopeSetId}/plan`,query:{goal:detailRow!.goal_id,task:detail.task.id}}" @click="closeDetail">打开完整计划 <ArrowUpRight :size="13"/></RouterLink></template></section></div></ActionSurface></Teleport>
  </div>
 </TaskRescheduleHost>
</template>
<style scoped>
.overdue-board {padding:0 16px}.overdue-row {display:flex;align-items:center;gap:10px;padding:10px 0;border-top:1px solid var(--border)}.overdue-row>div {min-width:0;flex:1}.overdue-row strong,.overdue-row small{display:block;overflow-wrap:anywhere}.overdue-row small {color:var(--muted)}.overdue-row button{flex:none}
.catchup-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:10px;padding:10px 0;border-top:1px solid var(--border);font-size:13px}.catchup-toolbar label{display:flex;align-items:center;gap:7px;white-space:nowrap}.catchup-toolbar>span{flex:1;color:var(--muted)}.catchup-toolbar input,.overdue-row>input{width:17px;height:17px;flex:none;accent-color:var(--success)}.catchup-selected{background:color-mix(in srgb,var(--success) 5%,var(--surface))}.overdue-row .catchup-note,.catchup-note{color:var(--success);font-size:12px}.daily-shift-note{margin:0 14px 10px 48px}.batch-showing .overdue-row{flex-wrap:wrap}.batch-showing .overdue-row>div{flex-basis:55%}
.daily-view {container-type:inline-size}
.daily-heading {display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:24px}
.daily-heading h1 {margin:0;font-size:28px;line-height:1.35}
.daily-heading p {margin:5px 0 0;color:var(--muted);font-size:13px}
.daily-heading .daily-add {min-height:36px;padding:7px 13px;border-radius:8px;background:var(--success);color:var(--surface);white-space:nowrap}
.daily-layout {display:grid;grid-template-columns:minmax(0,1fr) clamp(180px,22%,264px);align-items:start;gap:18px}
.daily-main,.daily-board {min-width:0}
.daily-board {background:var(--surface);border:1px solid var(--border);border-radius:10px}
.daily-week {padding:16px 18px 24px}
.daily-period,.daily-period label,.daily-period-buttons,.daily-week-summary {display:flex;align-items:center}
.daily-period {gap:8px 10px;flex-wrap:wrap}
.daily-period label {gap:8px;margin:0;font-size:13px;font-weight:500;color:var(--text)}
.daily-period input {width:140px;max-width:100%;min-width:0;margin:0;padding:6px 9px;min-height:36px;border:1px solid var(--border);border-radius:6px;background:var(--surface);color:var(--text);font:inherit;font-variant-numeric:tabular-nums}
.daily-period input::-webkit-calendar-picker-indicator {cursor:pointer}
.daily-period-buttons {gap:5px;padding-left:10px;border-left:1px solid var(--border)}
.daily-period-buttons button {display:inline-flex;align-items:center;justify-content:center;gap:4px;min-height:32px;padding:4px 8px;background:var(--surface);border:1px solid var(--border);border-radius:6px;color:var(--text);font-size:12px;white-space:nowrap}
.daily-period-buttons button:hover,.daily-tabs button:not([aria-pressed=true]):hover {background:var(--surface-raised)}
.daily-range {font-size:13px;font-weight:600}
.daily-week-summary {gap:8px;margin-left:auto;color:var(--muted);font-size:12px;white-space:nowrap}
.daily-progress {width:clamp(42px,6cqw,100px);height:5px;overflow:hidden;background:var(--surface-raised);border-radius:4px}
.daily-progress span {display:block;height:100%;background:var(--success);border-radius:inherit}
.daily-days {display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:2px;margin-top:12px;padding:3px;background:var(--surface-muted);border:1px solid var(--border);border-radius:8px}
.daily-days button {min-width:0;min-height:50px;display:grid;align-content:center;justify-items:center;gap:1px;padding:3px 0;border-radius:5px;color:var(--text-secondary);font-size:12px}
.daily-days button strong {font-size:16px;font-weight:600;color:var(--text)}
.daily-days small {font-size:11px;font-variant-numeric:tabular-nums}
.daily-days button:hover {background:var(--surface-raised)}
.daily-days button[aria-pressed=true],.daily-tabs button[aria-pressed=true] {color:var(--surface);background:var(--success)}
.daily-days button[aria-pressed=true] strong {color:inherit}
.daily-filters {display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:12px 0}
.daily-tabs {display:inline-flex;padding:2px;gap:2px;background:var(--surface);border:1px solid var(--border);border-radius:7px}
.daily-tabs button {min-height:28px;padding:3px 9px;font-size:12px;border-radius:4px}
.daily-filters label,.daily-check {display:inline-flex;align-items:center;gap:5px;margin:0;color:var(--text-secondary);font-size:12px}
.daily-filters input,.daily-check input {width:16px;height:16px;margin:0}
.daily-filters>.icon-button {margin-left:auto}
.daily-tasks {padding:7px 16px 10px}
.daily-tasks[aria-busy=true] {min-height:100px}
.daily-placeholder {display:grid;gap:10px;padding:12px 0}
.daily-placeholder i {width:min(65%,28rem);height:8px;border-radius:4px;background:var(--surface-raised)}
.daily-placeholder i+i {width:min(40%,16rem)}
.daily-list-heading,.daily-pagination {display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12px;color:var(--muted)}
.daily-list-heading {min-height:30px}
.daily-list-heading h2,.daily-summary h2 {margin:0;font-size:16px;font-weight:600;color:var(--text)}
.daily-list {list-style:none;padding:0;margin:0}
.daily-list>li+li,.daily-list :deep(.plan-step) {border-top:1px solid var(--border)}
.daily-list :deep(.plan-step-list) {gap:0}
.daily-list :deep(.plan-step) {padding:5px 0}
.daily-list :deep(.date-task-body) {margin-bottom:0}
.daily-summary {padding:15px 18px}
.daily-summary dl {margin:12px 0;padding:0}
.daily-summary dl>div {display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid var(--border);font-size:13px}
.daily-summary dt,.daily-footnote {color:var(--muted)}
.daily-summary dd {margin:0}
.daily-summary a,.daily-empty a,.daily-detail>a {display:inline-flex;align-items:center;gap:5px;color:var(--success)}
.daily-summary a {width:100%;padding-top:8px;border-top:1px solid var(--border);font-size:13px;font-weight:500}
.daily-empty {padding:26px 0;text-align:center;font-size:13px;color:var(--muted);line-height:2}
.daily-pagination {margin-top:14px}
.daily-create {width:min(570px,100%);max-height:calc(100dvh - 28px);overflow:auto;padding:20px}
.daily-create h2 {font-size:17px;margin:0 36px 18px 0}
.daily-create fieldset>label {margin-bottom:12px}
.daily-create .daily-check {margin-bottom:0}
.daily-create fieldset {border:0;padding:0;min-width:0}
.daily-create details {margin:16px 0;font-size:12px}
.daily-create summary {cursor:pointer;margin-bottom:14px}
.daily-detail {max-width:600px;max-height:calc(100dvh - 30px);overflow:auto}
.daily-detail h2 {padding-right:25px;font-size:17px;overflow-wrap:anywhere}
.daily-detail>.task-content {margin:12px 0}
.daily-detail dl {display:grid;grid-template-columns:minmax(96px,140px) 1fr;gap:12px;font-size:12px}
.daily-detail dt {color:var(--muted)}
.daily-detail dd {margin:0;overflow-wrap:anywhere}
.daily-footnote,.daily-detail>a {margin-top:12px;font-size:12px}
@container (max-width:720px) {
  .daily-layout {grid-template-columns:minmax(0,1fr);gap:14px}
  .daily-summary dl {display:flex;flex-wrap:wrap;gap:10px 20px;margin:7px 0}
  .daily-summary dl>div {border:0}
}
@container (max-width:520px) {
  .daily-heading {margin-bottom:16px}
  .daily-heading h1 {font-size:24px}
  .daily-week,.daily-summary {padding:12px}
  .daily-period {gap:8px}
  .daily-period-buttons {padding:0;border:0}
  .daily-period-buttons button,.daily-tabs button {min-height:36px}
  .daily-days {gap:1px}
  .daily-tasks {padding:6px 10px 8px}
}
</style>
