<script setup lang="ts">
import FoldTransition from './FoldTransition.vue';
import {computed,inject,onUnmounted,ref,useId,watch} from 'vue';
import {weekDayName} from '../learningProposal';
import {courseReschedule} from '../taskReschedule';
import {CalendarDays,Check,ChevronDown,ChevronUp,Clock3,Ellipsis,Pencil,Timer,NotebookPen} from 'lucide-vue-next';
import type {Task} from '../types';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {useTaskFocus} from '../composables/useTaskFocus';
import {planScope,readTaskDetail} from '../planCache';
import {taskPresentation,taskTitle,taskHasDetails,subjectLabel} from '../taskSteps';
import {completeTask,taskStatus} from '../taskActivity';
import TaskContent from './TaskContent.vue';
import TaskRecordsDialog from './TaskRecordsDialog.vue';
import SqliteExampleCard from './SqliteExampleCard.vue';
const props=withDefaults(defineProps<{task:Task;weekly?:boolean;table?:boolean;dateList?:boolean;explorerExpanded?:boolean;date?:string|null;minutes?:number;dates?:string[];slots?:{start:string;end:string}[];allocationCount?:number;context?:{setId:string;goalId:string;revision:number;today?:string};participates?:boolean;lazy?:boolean;rememberExpansion?:boolean;hasDetails?:boolean;locked?:boolean;completion?:(event:Event)=>unknown;details?:()=>void;quantity?:string|null}>(),{participates:undefined,explorerExpanded:undefined});
const emit=defineEmits<{expand:[value:boolean]}>();
const w=useLearningWorkspace(),focus=useTaskFocus(),menu=ref<HTMLElement|null>(null),menuButton=ref<HTMLButtonElement|null>(null),info=ref<'detail'|'records'|null>(null),raw=ref(false),error=ref(''),reading=ref(false);
const menuId=useId()+'-task-menu',menuPosition=ref({left:'12px',top:'12px'});
const openCourse=inject(courseReschedule,null);
const identity=computed(()=>props.context||(w.currentPlan.value?{setId:w.currentPlan.value.goal.study_set_id,goalId:w.currentPlan.value.goal.id,revision:w.currentPlan.value.revision,today:w.currentPlan.value.today}:null));
const scope=computed(()=>identity.value?planScope(identity.value.setId,identity.value.goalId):null);
const rowDate=computed(()=>props.date!==undefined?props.date||'':props.dates?.[0]??props.task.date??'');
const rowKey=computed(()=>JSON.stringify([props.task.id,rowDate.value]));
const tabKey=computed(()=>props.rememberExpansion&&scope.value
 ? 'zhixu.daily.row.'+JSON.stringify([scope.value.owner,scope.value.setId,scope.value.goalId,props.task.id,rowDate.value]) : '');
const expanded=computed(()=>{
 if(props.explorerExpanded!==undefined)return props.explorerExpanded;
 const choice=scope.value?.rowExpansion.get(rowKey.value);
 if(choice!==undefined)return choice;
 if(tabKey.value)try{
   const saved=sessionStorage.getItem(tabKey.value);
   if(saved!==null)return saved==='true';
 }catch{/* Storage can be unavailable in a restricted browser. */}
 return !!props.dateList&&!!rowDate.value&&rowDate.value===identity.value?.today;
});
const cachedTask=computed(()=>scope.value?.taskDetails.get(props.task.id)?.task||scope.value?.state?.tasks.find(t=>t.id===props.task.id));
const full=computed(()=>!props.lazy||!!cachedTask.value),task=computed(()=>props.lazy?cachedTask.value||props.task:props.task);
const p=computed(()=>full.value||props.hasDetails===false?taskPresentation(task.value):{title:taskTitle(props.task),steps:null,original:''});
const hasContent=computed(()=>!full.value&&props.hasDetails!==false||taskHasDetails(task.value,p.value)||!!task.value.exercise_example);
const status=computed(()=>identity.value?taskStatus(identity.value.setId,identity.value.goalId,props.task.id,props.task.status):props.task.status);
const isCurrent=computed(()=>identity.value?.goalId===w.currentGoal.value?.id);
const times=computed(()=>props.slots?.map(s=>s.start+'–'+s.end)||w.state.value?.allocations?.filter(a=>a.task_id===task.value.id&&a.start_time&&a.end_time&&a.date===rowDate.value).map(a=>a.start_time+'–'+a.end_time));
const contextLabel=computed(()=>[subjectLabel(task.value.exam_subject,task.value.subject)||w.currentPlan.value?.modules?.find(m=>m.id===task.value.module_id)?.name,times.value?.join('、'),props.quantity,status.value==='partial'?'部分完成':''].filter(Boolean).join(' · '));
let alive=true;
async function ensure(){
 const s=scope.value,id=props.task.id;if(!s)return task.value;
 if(!props.lazy)return props.task;
 reading.value=true;error.value='';
 try{return(await readTaskDetail(s,id,identity.value?.revision)).task;}
 catch(e){if(alive)error.value=(e as Error).message;throw e;}
 finally{if(alive)reading.value=false;}
}
function setExpanded(value:boolean){
 if(props.explorerExpanded!==undefined){emit('expand',value);return;}
 scope.value?.rowExpansion.set(rowKey.value,value);
 if(tabKey.value)try{sessionStorage.setItem(tabKey.value,String(value));}catch{/* The in-memory choice still applies. */}
}
watch([expanded,()=>props.task.id,()=>identity.value?.revision],()=>{if(expanded.value&&props.lazy&&!props.task.completion_standard)void ensure().catch(()=>{});},{immediate:true});
async function complete(event:Event){
 if(props.completion){props.completion(event);return;}
 const s=scope.value,current=identity.value;if(!s||!current)return;error.value='';
 try{await completeTask({set_id:s.setId,goal_id:s.goalId,task_id:props.task.id,goal_revision:Math.max(current.revision,s.known)},(event.target as HTMLInputElement).checked);}
 catch(e){error.value=(e as Error).message;w.reconcile();}
}
function closeMenu(restore=false){if(menu.value?.matches(':popover-open'))menu.value.hidePopover();if(restore)menuButton.value?.focus();}
function placeMenu(){
 const panel=menu.value,button=menuButton.value;if(!panel?.matches(':popover-open')||!button)return;
 const a=button.getBoundingClientRect();panel.style.maxHeight=Math.max(0,a.top-20,innerHeight-a.bottom-20)+'px';const b=panel.getBoundingClientRect();
 const top=a.bottom+b.height+8<=innerHeight-12?a.bottom+8:a.top-b.height-8;
 menuPosition.value={left:Math.max(12,Math.min(a.right-b.width,innerWidth-b.width-12))+'px',top:Math.max(12,Math.min(top,innerHeight-b.height-12))+'px'};
}
function onMenuToggle(){const open=menu.value?.matches(':popover-open');if(open){placeMenu();menu.value?.querySelector<HTMLElement>('a,button')?.focus();window.addEventListener('resize',placeMenu);window.addEventListener('scroll',placeMenu,true);}else{window.removeEventListener('resize',placeMenu);window.removeEventListener('scroll',placeMenu,true);}}
async function action(kind:'edit'|'record'|'raw'){
 closeMenu();try{const t=await ensure();if(!alive)return;if(kind==='raw'){raw.value=true;setExpanded(true);}else if(isCurrent.value){if(kind==='edit')w.openEdit(t,scope.value?.known);else void w.openCheckin(t);}}catch{}
}
function start(){closeMenu(true);const i=identity.value;if(i)void focus.requestStart({goal_id:i.goalId,set_id:i.setId,task_id:props.task.id,title:p.value.title,context:[contextLabel.value,rowDate.value].filter(Boolean).join(' · '),set_name:w.activeSet.value?.name||w.currentPlan.value?.goal.title||''});}
const canShift=computed(()=>!!openCourse&&!!identity.value?.today&&!!rowDate.value&&status.value!=='done'&&(props.participates??w.currentGoal.value?.participates)!==false);
function shiftCourse(){closeMenu(true);const i=identity.value;if(canShift.value&&i?.today)openCourse?.({goalId:i.goalId,taskId:props.task.id,title:p.value.title,today:i.today,date:rowDate.value,subject:task.value.subject});}
onUnmounted(()=>{alive=false;closeMenu();window.removeEventListener('resize',placeMenu);window.removeEventListener('scroll',placeMenu,true);});
</script>
<template>
 <article :class="['plan-task-row','date-task-row',{'agenda-ledger-row':weekly,'plan-table-row':table,'table-today':table&&rowDate===identity?.today,'is-expanded':expanded,completed:status==='done','short-study-card':!!task.completion_standard}]" :data-task-id="task.id" :data-task-date="rowDate" tabindex="-1">
  <template v-if="explorerExpanded!==undefined">
   <button type="button" class="explorer-task-toggle" :aria-expanded="expanded" :aria-label="(expanded?'收起：':'展开：')+p.title" @click="setExpanded(!expanded)">
    <strong><Check v-if="status==='done'" :size="14"/>{{p.title}}</strong><span class="explorer-task-subject">{{task.subject||contextLabel}}</span><span class="explorer-task-time"><Clock3 :size="13"/>{{task.estimate_known===false?'待估时':(minutes??task.minutes)+' 分钟'}}</span><ChevronUp v-if="expanded" :size="14"/><ChevronDown v-else :size="14"/>
   </button>
   <FoldTransition><div v-if="expanded" class="explorer-task-detail">
    <TaskContent :task="task" v-model:raw="raw"/><SqliteExampleCard v-if="task.exercise_example" :value="task.exercise_example"/>
    <div class="explorer-task-actions"><label><input type="checkbox" :aria-label="'完成任务：'+p.title" :checked="status==='done'" @change="complete">已完成</label>
     <button ref="menuButton" type="button" class="task-more icon-button" :aria-label="'更多：'+p.title" :popovertarget="menuId" aria-haspopup="menu"><Ellipsis :size="17"/></button></div>
   </div></FoldTransition>
  </template>
  <div v-else class="date-task-heading">
   <input class="date-task-check" type="checkbox" :aria-label="'完成任务：'+p.title" :checked="status==='done'" :aria-disabled="locked||undefined" @change="complete">
   <time v-if="(weekly||table)&&rowDate" :datetime="rowDate" class="agenda-stamp"><b>{{rowDate.slice(5).replace('-','.')}}</b><small>{{weekDayName(rowDate)}}</small></time>
   <span v-else-if="table" class="agenda-stamp"><small>待安排</small></span>
   <div class="date-task-caption"><h3 class="date-task-title">{{ p.title }}</h3><small v-if="contextLabel" class="task-context">{{ contextLabel }}</small><p v-if="table&&(task.daily_task||task.description)" class="table-task-description">{{task.daily_task||task.description}}</p><small v-if="!weekly&&!table&&task.completion_standard&&task.minutes>0" class="card-time"><Clock3 :size="14"/>{{ minutes||task.minutes }} 分钟</small><button v-if="hasContent&&!task.completion_standard||table&&task.exercise_example" type="button" class="date-step-toggle task-expand" :aria-label="(expanded?'收起：':'展开：')+p.title" :aria-expanded="expanded" @click="setExpanded(!expanded)">{{ p.steps?p.steps.length+' 个步骤':full?'查看详情':'展开' }}<ChevronUp v-if="expanded" :size="14"/><ChevronDown v-else :size="14"/></button></div>
   <div v-if="table" class="plan-table-standard"><span class="table-field-label">完成标准</span>{{task.completion_standard||'见任务详情'}}</div>
   <span v-if="weekly||table" class="agenda-time"><Clock3 v-if="table" :size="14" aria-hidden="true"/>{{task.estimate_known===false?'待估时':(minutes??task.minutes)+' 分钟'}}</span>
   <div class="date-task-actions"><span v-if="table&&status==='done'" class="table-completed"><Check :size="13"/>已完成</span><button ref="menuButton" class="task-more icon-button" :aria-label="'更多：'+p.title" :popovertarget="menuId" aria-haspopup="menu"><Ellipsis :size="18"/></button></div>
  </div>
  <div v-if="explorerExpanded===undefined&&!table&&task.completion_standard" class="date-task-body"><TaskContent :task="task"/><SqliteExampleCard v-if="task.exercise_example" :value="task.exercise_example"/></div>
  <FoldTransition><div v-if="(table||!task.completion_standard)&&explorerExpanded===undefined&&expanded&&(hasContent&&!task.completion_standard||task.exercise_example)" class="date-task-body"><p v-if="reading&&!full" role="status">正在读取步骤…</p><TaskContent v-if="full&&!task.completion_standard" :task="task" v-model:raw="raw"/><SqliteExampleCard v-if="full&&task.exercise_example" :value="task.exercise_example"/></div></FoldTransition>
  <p v-if="error" class="workspace-error" role="alert">{{ error }} <button class="text-link" @click="ensure().catch(()=>{})">重新读取任务</button></p>
  <div :id="menuId" ref="menu" popover="auto" class="task-more-menu" :style="menuPosition" @toggle="onMenuToggle" @keydown.esc.stop.prevent="closeMenu(true)">
   <button v-if="status!=='done'&&identity" :aria-label="'开始专注：'+p.title" @click="start"><Timer :size="14"/>开始专注</button>
   <button v-if="canShift" @click="shiftCourse"><CalendarDays :size="14"/>从这里顺延</button>
   <button v-if="details||weekly||table||explorerExpanded!==undefined" @click="closeMenu();details?details():info='detail'">任务详情</button><RouterLink v-if="identity" :to="{path:'/sets/'+identity.setId+'/notes',query:{goal:identity.goalId,task:task.id}}" @click="closeMenu"><NotebookPen :size="14"/>笔记</RouterLink>
   <button v-if="isCurrent" :disabled="status==='done'" @click="action('edit')"><Pencil :size="14"/>编辑</button><RouterLink v-else-if="identity" :to="{path:'/sets/'+identity.setId+'/plan',query:{goal:identity.goalId,task:task.id}}" @click="closeMenu">打开学习计划</RouterLink>
   <button @click="closeMenu();info='records'">打卡记录</button><button v-if="isCurrent" @click="action('record')">记录学习进度</button><button v-if="hasContent&&!task.completion_standard" @click="action('raw')">查看原文</button>
  </div>
  <TaskRecordsDialog v-if="info&&identity" :detail-view="info==='detail'" :goal-id="identity.goalId" :task-id="task.id" :allow-record="isCurrent" @close="info=null;menuButton?.focus()" @record="action('record')"/>
 </article>
</template>
<style>
.date-task-row{min-width:0;padding:0;border-top:1px solid var(--border)}.date-task-row:first-child{border-top:0}.date-task-heading{display:grid;grid-template-columns:20px minmax(0,1fr) auto;gap:10px;align-items:center;min-height:48px;padding:4px 0}.date-task-check{width:20px;height:20px;margin:0;accent-color:var(--success);cursor:pointer}.date-task-check[aria-disabled=true]{opacity:.5}.date-task-caption{min-width:0;line-height:1.5}.date-task-title{display:inline;font-size:15.5px;line-height:1.5;font-weight:550;margin:0;overflow-wrap:anywhere}.date-task-row.completed .date-task-title{color:var(--muted);text-decoration:line-through}.task-context{color:var(--muted);font-size:12px;font-weight:400;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}.date-task-caption>.task-context{margin-left:8px}.date-step-toggle{margin-left:10px}.date-task-actions{display:flex;align-items:center;gap:6px}.date-task-actions .focus-launch{min-height:32px;padding:4px 8px;font-size:12px;gap:5px}.date-task-actions .task-more{width:32px;height:32px}.date-task-body{margin:0 0 8px 30px;min-width:0}.date-task-notice{font-size:12px;color:var(--warning);margin:0 0 7px 30px;white-space:pre-wrap}.task-more-menu{position:fixed;inset:auto;margin:0;width:180px;max-width:calc(100vw - 24px);max-height:calc(100dvh - 24px);overflow-y:auto;padding:5px;border:1px solid var(--border);border-radius:10px;background:var(--surface);color:var(--text);box-shadow:0 8px 28px #0002}.task-more-menu>button,.task-more-menu>a{display:flex;align-items:center;gap:7px;width:100%;padding:8px;text-align:left;border-radius:6px;font-size:13px;min-height:34px}.task-more-menu>button:hover,.task-more-menu>a:hover{background:var(--surface-raised)}@media(max-width:600px){.date-task-heading{gap:8px}.date-task-title{font-size:15px}.date-task-actions{gap:2px}.date-task-actions .focus-launch{padding:4px 5px}.date-task-body{margin-left:28px}.date-task-caption>.task-context{margin-left:5px}.date-step-toggle{margin-left:6px}}
 .short-study-card .date-task-title{font-weight:650;font-size:18px}.short-study-card .date-task-heading{padding-block:7px}.short-study-card .date-task-body{padding-bottom:3px}
</style>
