<script setup lang="ts">
import { RefreshCw, Undo2 } from 'lucide-vue-next';
import {FileText, SquarePen} from 'lucide-vue-next';
import {useRouter} from 'vue-router';
import {CalendarRange,CalendarCheck,Layers,ListPlus,Check,Pencil,X,ArrowRight,Route,Maximize2} from 'lucide-vue-next';
import {beijingNow} from '../calendar';
import {availabilityAt} from '../availability';
import {useTaskFocus} from '../composables/useTaskFocus';
import WeekAgendaBar from './WeekAgendaBar.vue';
import '../styles/week-agenda.css';
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import {workspaceApi as api,WorkspaceApiError,type Session,type ModelUsage} from '../workspaceApi';
import {applyTaskEdits,changedWeeks,changeKey,proposalDays,proposalDate,proposalOffset,weekDates,type AgendaDay,type SavedWeekSummary,type ProposalChange,type ProposalRecord,type ProposalPreview,type LearningProposal,type TaskEdits} from '../learningProposal';
import {userStorage} from '../userStorage';
import {publishTaskActivity} from '../taskActivity';
import {useFocusTrap} from '../composables/useFocusTrap';
import LearningProposalView from './LearningProposalView.vue';
import DraftTeachingReview from './DraftTeachingReview.vue';
import LearningWeekCalendar from './LearningWeekCalendar.vue';
import SavedPlanExplorer from './SavedPlanExplorer.vue';
import ProposalTaskList from './ProposalTaskList.vue';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import ModelUsageSummary from './ModelUsageSummary.vue';
const props=defineProps<{proposal:ProposalRecord;sessionId:string;setId:string;busy?:boolean;collapseSaved?:boolean}>();
const emit=defineEmits<{updated:[session:Session]}>();
const workspace=useLearningWorkspace();
const router=useRouter(),focus=useTaskFocus();
const tailBusy=ref(false),tailMessage=ref('');
async function continueDates(){
 const tail=props.proposal.partial_range,gid=props.proposal.goal_id;
 if(!tail||!gid||tailBusy.value)return;
 tailBusy.value=true;tailMessage.value='';
 try{
  const goal=await api<{revision:number}>('/goals/'+gid+'/overview');
  const r=await api<{existing:boolean;session_id?:string}>('/onboarding/'+props.sessionId+'/learning-proposals/'+props.proposal.id+'/continue','POST',
    {expected_revision:goal.revision});
  if(r.existing)tailMessage.value='余下日期已有安排，可在计划中查看。';
  else {await reload();await router.push({path:'/sets/'+props.setId+'/chat',query:{session:r.session_id}});}
 }catch(e){tailMessage.value=(e as Error).message;}finally{tailBusy.value=false;}
}
const week=ref(1),routeWeek=ref(0),editing=ref(false),taskEdits=ref<TaskEdits>({});
const rangeLabels={week:'一周',month:'一个月',stage:'一个阶段',full:'全周期每日安排',custom:'自定义日期'};
const open=ref(false),root=ref<HTMLElement|null>(null),working=ref(false),error=ref(''),preview=ref<ProposalPreview|null>(null);
const publishing=ref(false),goalSyncNotice=ref('');
function syncPublishedGoals(){goalSyncNotice.value='';publishTaskActivity(props.setId);void workspace.refreshSets().catch(()=>{goalSyncNotice.value='计划已保存，目标列表暂未刷新；当前对话仍关联刚保存的目标。';});}
const copy=<T,>(v:T):T=>JSON.parse(JSON.stringify(v));
const draft=ref<LearningProposal>(copy(props.proposal.data));
const recordMode=()=>props.proposal.save_mode||(props.proposal.target_goal_id?'update_current':'new_plan');
const saveMode=ref<'new_plan'|'update_current'>(recordMode());
const studyDates=computed(()=>proposalDays(props.proposal.data).filter(d=>d.blocks.length).map(d=>proposalDate(props.proposal.data.window_start,d.day)));
const savedSummary=computed(()=>props.collapseSaved&&props.proposal.status==='saved');
const savedStatus=computed(()=>props.proposal.target_goal_id?'已更新计划':'已加入学习计划');
const savedWeek=computed(()=>props.proposal.status==='saved'&&(!props.proposal.data.granularity||props.proposal.data.granularity==='day'));
const explorer=ref<'route'|'week'|null>(null);
const routeWeeks=computed(()=>Math.ceil((proposalOffset(props.proposal.data.goal.start_date,props.proposal.data.goal.end_date)+1)/7));
const daily=computed(()=>props.proposal.data.granularity==='day'||!props.proposal.data.granularity&&(props.proposal.fill_gaps||studyDates.value.length>0));
const grouped=computed(()=>changedWeeks(preview.value));
const weeks=computed(()=>grouped.value.weeks);
const changeDates=computed(()=>Array.from(weeks.value.values()).flatMap(days=>Array.from(days.keys())));
const weekTasks=computed(()=>weeks.value.get(week.value)||new Map<string,ProposalChange[]>());
const picked=ref(''),editItem=ref('');
const today=computed(()=>workspace.currentPlan.value?.today||beijingNow().day);
const data=computed(()=>(preview.value?.proposal||props.proposal).data);
const windowEnd=computed(()=>proposalDate(data.value.window_start,data.value.window_days-1));
const availableWeeks=computed(()=>{
 if(!weeks.value.size||props.proposal.fill_gaps||props.proposal.target_goal_id)return [...weeks.value.keys()];
 const start=grouped.value.start,first=Math.min(Math.floor(proposalOffset(start,data.value.window_start)/7)+1,[...weeks.value.keys()][0]);
 const last=Math.max(Math.floor(proposalOffset(start,windowEnd.value)/7)+1,[...weeks.value.keys()].at(-1)!);
 return Array.from({length:last-first+1},(_,i)=>first+i);
});
const days=computed<AgendaDay[]>(()=>grouped.value.start?weekDates(grouped.value.start,week.value).map(date=>{
 const rows=weekTasks.value.get(date)||[],offset=proposalOffset(data.value.window_start,date);
 const original=data.value.days.find(d=>d.day===offset);
 const outside=!rows.length&&(offset<0||offset>=data.value.window_days);
 const weekday=new Date(date+'T00:00:00Z').getUTCDay()||7;
 const goal=data.value.goal,weekdays=goal.availability_history?.filter(p=>p.start<=date).at(-1)?.weekdays||goal.weekdays;
 const rest=original?.kind==='rest'||data.value.excluded_dates?.includes(date)||!weekdays.includes(weekday)||availabilityAt(goal,date)===0;
 const empty=outside?'范围外':original?.kind==='preserved'?'保留原安排':rest?'休息':props.proposal.fill_gaps||props.proposal.target_goal_id?'无变更':'暂无任务';
 return {date,count:rows.length,minutes:rows.some(r=>r.after.estimate_known===false||!r.after.minutes)?null:rows.reduce((sum,r)=>sum+r.after.minutes,0),empty,outside};
}):[]);
const selected=computed(()=>days.value.find(d=>d.date===picked.value&&!d.outside)?.date||days.value.find(d=>d.date===today.value&&!d.outside)?.date||weekTasks.value.keys().next().value||days.value.find(d=>!d.outside)?.date||'');
const savedView=computed(()=>open.value&&savedWeek.value&&!!props.proposal.goal_id);
const visibleDialog=computed(()=>open.value&&!(savedView.value&&(workspace.modal.value||focus.open.value)));
function pickWeek(n:number,date:string){
 week.value=n;picked.value=date;editItem.value='';
}
function chooseTask(row:ProposalChange){picked.value=row.after.date;editItem.value=changeKey(row);editing.value=true;}
function cancelEditing(){taskEdits.value={};editRequest.value=null;editing.value=false;error.value='';}
const summary=computed(()=>{
 const rows=preview.value?.impact||[],added=rows.filter(row=>!row.before).length,modified=rows.length-added;
 if(!rows.length)return '';
 return ['本次'+[added&&('新增 '+added+' 项'),modified&&('修改 '+modified+' 项')].filter(Boolean).join('，'),
   weeks.value.size>1&&('跨 '+weeks.value.size+' 周')].filter(Boolean).join('，');
});
const confirmationLabel=computed(()=>{
 if(!props.proposal.partial_range)return saveMode.value==='update_current'?'确认更新计划':'确认加入学习计划';
 return '仅确认这 '+changeDates.value.length+' 个学习日';
});
const editRequest=ref<{body:string;key:string}|null>(null);
const usage=ref<ModelUsage>(),usageStatus=ref(''),usageLoading=ref(false);
async function readUsage(){if(usageLoading.value)return;usageLoading.value=true;try{usage.value=(await api<{model_usage?:ModelUsage}>('/operations/'+props.proposal.operation_id)).model_usage;usageStatus.value=usage.value?'':'暂无接口用量记录，未按零消耗计算。';}catch(e){usageStatus.value=(e as Error).message;}finally{usageLoading.value=false;}}
const key=computed(()=>'zhixu.proposal.draft.'+props.sessionId+'.'+props.proposal.id);
const contentEdited=computed(()=>daily.value?Object.keys(taskEdits.value).length>0:JSON.stringify(draft.value)!==JSON.stringify(props.proposal.data));
const edited=computed(()=>saveMode.value!==recordMode()||contentEdited.value);
const reviewScope=computed(()=>contentEdited.value?undefined:props.proposal.teaching_review_scope);
const conflict=computed(()=>preview.value?.error&&typeof preview.value.error!=='string'?preview.value.error.details:null);
function restore(){
 draft.value=copy(props.proposal.data);saveMode.value=recordMode();taskEdits.value={};editRequest.value=null;
 try{
  const v=JSON.parse(userStorage.getItem(key.value)||'null');
  if(v?.revision!==props.proposal.revision)return;
  if(daily.value)taskEdits.value=v.taskEdits||{};
  else if(v.data)draft.value=v.data;
  if(['new_plan','update_current'].includes(v.save_mode))saveMode.value=v.save_mode;
  if(typeof v.request?.body==='string'&&typeof v.request?.key==='string')editRequest.value=v.request;
 }catch{}
}
const ready=ref(false);
let readNumber=0;
let knownRevision=props.proposal.revision;
onBeforeUnmount(()=>{++readNumber;});
watch([key,()=>props.proposal.revision,()=>props.proposal.status],([owner,rev],[previousOwner])=>{
 knownRevision=owner===previousOwner?Math.max(knownRevision,rev):rev;
 ready.value=false;preview.value=null;restore();
 if(open.value&&!working.value&&!savedView.value)void refreshPreview();
});
watch([draft,taskEdits,saveMode,editRequest],()=>{
 if(!open.value)return;
 if(!edited.value&&!editRequest.value){userStorage.removeItem(key.value);return;}
 userStorage.setItem(key.value,JSON.stringify({revision:props.proposal.revision,data:daily.value?undefined:draft.value,
  taskEdits:taskEdits.value,save_mode:saveMode.value,request:editRequest.value}));
},{deep:true});
function editTask(row:ProposalChange,patch:TaskEdits[string]){
 const id=changeKey(row),fields={...taskEdits.value[id],...patch};
 if(fields.content===row.after.description)delete fields.content;
 if(fields.completion_standard===row.after.completion_standard)delete fields.completion_standard;
 if(fields.topic===(row.after.learning_topic||''))delete fields.topic;
 if(fields.minutes===row.after.minutes)delete fields.minutes;
 if(Object.keys(fields).length)taskEdits.value[id]=fields;else delete taskEdits.value[id];
}
async function fetchPreview(){
 const serial=++readNumber,owner=key.value;
 ready.value=false;
 for(let attempt=0;attempt<2;attempt++){
  const next=await api<ProposalPreview>('/onboarding/'+props.sessionId+'/learning-proposals/'+props.proposal.id+'/preview');
  if(serial!==readNumber||owner!==key.value)return null;
  if(next.proposal.revision<knownRevision||props.proposal.status==='saved'&&next.proposal.status==='draft')continue;
  knownRevision=next.proposal.revision;
  if(next.proposal.revision>props.proposal.revision||next.proposal.status!==props.proposal.status)await reload();
  if(serial!==readNumber||owner!==key.value)return null;
  if(next.proposal.revision!==props.proposal.revision||next.proposal.status!==props.proposal.status)continue;
  preview.value=next;
  if(next.current_goal?.can_update)saveMode.value='update_current';
  if(!availableWeeks.value.includes(week.value))week.value=availableWeeks.value[0]??1;
  // A second window may have filled a row while this dialog was open.
  const pending=new Set(next.impact.map(changeKey));
  for(const id of Object.keys(taskEdits.value))if(!pending.has(id))delete taskEdits.value[id];
  ready.value=true;return next;
 }
 throw Error('草案已变化，请重新读取最新预览。');
}
async function refreshPreview(){if(working.value)return;working.value=true;error.value='';try{return await fetchPreview();}catch(e){ready.value=false;error.value=(e as Error).message;}finally{working.value=false;}}
async function begin(){
 restore();week.value=1;picked.value='';editItem.value='';editing.value=contentEdited.value;open.value=true;preview.value=null;const restored=await refreshPreview();
 if(editing.value){const row=restored?.impact.find(r=>taskEdits.value[changeKey(r)]);if(row){week.value=Math.floor(proposalOffset(grouped.value.start,row.after.date)/7)+1;chooseTask(row);}}
}
const savedFacts=ref<SavedWeekSummary>();
function openSaved(){
 if(savedSummary.value){explorer.value='week';return;}
 picked.value='';savedFacts.value=undefined;open.value=true;
}
watch(()=>router.currentRoute.value.fullPath,()=>{explorer.value=null;if(savedView.value)open.value=false;});
function close(){if(!working.value)open.value=false;}
useFocusTrap(visibleDialog,root,close);
async function reload(){emit('updated',await api<Session>('/onboarding/'+props.sessionId));await nextTick();}
async function saveEdits(){if(working.value||!preview.value)return;working.value=true;ready.value=false;error.value='';try{
 const base=preview.value;
 for(const row of base.impact){
  const edit=taskEdits.value[changeKey(row)];
  if(edit&&(edit.content!==undefined&&!edit.content.trim()||edit.completion_standard!==undefined&&!edit.completion_standard.trim()||edit.minutes!==undefined&&(!Number.isInteger(edit.minutes)||edit.minutes<1||edit.minutes>1440))){
   week.value=Math.floor(proposalOffset(grouped.value.start,row.after.date)/7)+1;chooseTask(row);throw Error('请填写任务内容和完成标准，预计用时须为 1 至 1440 的整数。');
  }
 }
 const data=daily.value?applyTaskEdits(base,taskEdits.value):draft.value;
 const body={expected_revision:base.proposal.revision,data,save_mode:saveMode.value},serialized=JSON.stringify(body);
 if(editRequest.value?.body!==serialized)editRequest.value={body:serialized,key:crypto.randomUUID()};
 const saved=await api<ProposalRecord>('/onboarding/'+props.sessionId+'/learning-proposals/'+props.proposal.id,'PATCH',body,editRequest.value.key);
 knownRevision=Math.max(knownRevision,saved.revision);
 await reload();draft.value=copy(props.proposal.data);taskEdits.value={};editing.value=false;saveMode.value=recordMode();editRequest.value=null;userStorage.removeItem(key.value);await fetchPreview();
}catch(e){
 error.value=(e as Error).message;
 if(e instanceof WorkspaceApiError&&e.status===409)await fetchPreview().catch(()=>null);
}finally{working.value=false;}}
const canConfirm=computed(()=>ready.value&&!working.value&&!edited.value&&!editing.value&&preview.value?.can_publish&&preview.value.proposal.revision===props.proposal.revision);
async function publish(){if(!canConfirm.value||!preview.value)return;working.value=true;publishing.value=true;error.value='';
 try{const result=await api<{session:Session}>('/onboarding/'+props.sessionId+'/learning-proposals/'+props.proposal.id+'/publish','POST',{expected_revision:props.proposal.revision,content_hash:preview.value.content_hash,preview_hash:preview.value.preview_hash,calendar_revision:preview.value.calendar_revision,confirmed:true,confirmed_partial:!!props.proposal.partial_range},'publish-'+props.proposal.id+'-'+(preview.value.preview_hash||props.proposal.revision)+'-'+preview.value.calendar_revision);const lastDate=selected.value;userStorage.removeItem(key.value);if(result.session.id===props.sessionId)emit('updated',result.session);else await reload();picked.value=lastDate;open.value=daily.value;syncPublishedGoals();}
 catch(e){error.value=(e as Error).message;preview.value=null;const latest=await fetchPreview().catch(()=>null);if(latest?.proposal.status==='saved'){await reload();open.value=daily.value;syncPublishedGoals();}}finally{working.value=false;publishing.value=false;}
}

</script>
<template>
 <div class="learning-proposal-card" :class="{'proposal-saved-summary':savedSummary}">
  <p v-if="proposal.partial_range" role="note">已生成 {{proposal.partial_range.ready}} / {{proposal.partial_range.requested}} 天。余下日期为 {{proposal.partial_range.next_start}} 至 {{proposal.partial_range.requested_end}}。</p>
  <p v-else-if="!savedSummary&&proposal.planning_scope_request&&!proposal.data.undated_route" role="note" class="planning-scope-summary">{{ rangeLabels[proposal.planning_scope_request.scope] }} · {{ proposal.planning_scope_request.start_date }} 至 {{ proposal.planning_scope_request.end_date }} · {{ proposal.planning_scope_request.days }} 天。远期任务为预排；确认后保存本次范围。</p>
  <header v-if="proposal.status==='draft'||savedSummary" class="proposal-card-heading">
    <h3>{{ proposal.data.goal.title }}</h3>
    <span v-if="savedSummary" role="status">{{ savedStatus }}</span>
    <span v-else-if="!proposal.superseded_by">待确认</span>
  </header>
  <dl v-if="proposal.status==='draft'||savedSummary" class="proposal-card-facts">
    <div><dt>阶段路线</dt><dd>{{ proposal.data.stages.length }} 个阶段<span v-if="!proposal.data.undated_route"> · {{ proposal.data.goal.start_date }} — {{ proposal.data.goal.end_date }}</span></dd></div>
    <div v-if="studyDates.length"><dt>本次每日安排</dt><dd>{{ studyDates[0] }} — {{ studyDates.at(-1) }}</dd></div>
  </dl>
  <LearningProposalView v-if="proposal.status==='saved'&&!savedSummary" :data="proposal.data" :route-only="!proposal.data.granularity"/>
  <details data-disclosure="section" v-fold v-else-if="proposal.status!=='saved'" class="proposal-card-details"><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>查看完整草案</summary><LearningProposalView :data="proposal.data"/>
    <LearningWeekCalendar v-if="!proposal.data.granularity" :data="proposal.data" :set-id="setId" :goal-id="null"/>
  </details>
  <p v-if="reviewScope" class="form-hint" data-teaching-review-scope>本次内容复核覆盖 {{ reviewScope.start }} 至 {{ reviewScope.end }} 的近期安排。</p>
  <DraftTeachingReview v-if="proposal.status==='draft'&&!reviewScope" :proposal="proposal" :session-id="sessionId" @updated="reload"/>
  <LearningWeekCalendar v-if="savedWeek&&!savedSummary" :data="proposal.data" :set-id="setId" :goal-id="proposal.goal_id"/>
  <button v-if="proposal.operation_id&&!usage" class="text-link" :disabled="usageLoading" @click="readUsage">查看本次生成用量</button><ModelUsageSummary :usage="usage"/><p v-if="usageStatus" role="status">{{ usageStatus }}</p>
  <div v-show="!savedView" class="proposal-actions"><template v-if="proposal.status==='saved'"><button v-if="savedWeek&&proposal.goal_id" class="button secondary" @click="openSaved">查看每周任务</button><span v-if="!savedSummary" role="status">{{ savedStatus }}</span><RouterLink class="button primary" :to="{path:'/sets/'+setId+'/plan',query:{goal:proposal.goal_id}}">查看学习计划</RouterLink><RouterLink class="button secondary" :to="{path:'/sets/'+setId+'/daily',query:{goal:proposal.goal_id,date:studyDates[0]}}">查看每日任务</RouterLink><button data-action="load" v-action-pending="tailBusy" v-if="proposal.partial_range" class="text-link action-control action-primary" :disabled="tailBusy" @click="continueDates">继续生成余下日期</button><span v-if="tailMessage" role="status">{{tailMessage}}</span></template><span v-else-if="proposal.superseded_by" role="status">已被新版草案替代</span><template v-else><button class="button primary" :disabled="busy" @click="begin">查看计划</button><small>{{ proposal.target_goal_id?'更新原计划':'新建计划' }}</small></template></div>
  <div v-if="savedSummary" class="saved-route-entry">
    <button type="button" class="saved-route-trigger" aria-haspopup="dialog" @click="explorer='route'">
      <span class="saved-route-icon"><Route :size="19" aria-hidden="true"/></span><strong>{{savedWeek?'查看路线与周任务':'查看完整路线'}}</strong>
      <small>{{proposal.data.stages.length}} 个阶段<template v-if="!proposal.data.undated_route&&routeWeeks>0"> · {{routeWeeks}} 周</template></small><Maximize2 :size="15" aria-hidden="true"/>
    </button>
    <SavedPlanExplorer v-if="explorer" :data="proposal.data" :set-id="setId" :goal-id="proposal.goal_id" :initial-tab="explorer" :has-week="savedWeek" @close="explorer=null"/>
  </div>
  <p v-if="goalSyncNotice" role="status">{{ goalSyncNotice }}</p>
  <Teleport to="body"><div v-if="open" v-show="visibleDialog" class="proposal-backdrop" @click.self="close"><section ref="root" class="proposal-dialog" :class="{'week-agenda-dialog':daily||savedView}" role="dialog" aria-modal="true" :aria-label="savedView?'每周任务':daily?'确认学习任务':'保存学习方案预览'">
   <header v-if="daily||savedView" class="agenda-header"><span class="agenda-emblem"><CalendarCheck v-if="savedView"/><CalendarRange v-else/></span>
    <div class="agenda-heading"><div><h2>{{savedView?'每周任务':editing?'编辑学习任务':'确认学习任务'}}</h2><span class="agenda-badge" :class="{saved:savedView}">{{savedView?savedStatus:'待确认'}}</span></div><p>{{data.goal.title}}</p></div>
    <div class="agenda-period"><small>计划周期</small><span>{{data.goal.start_date}} — {{data.goal.end_date}}</span></div><button class="icon-button agenda-close" aria-label="关闭" title="关闭" :disabled="working" @click="close"><X :size="18"/></button>
   </header>
   <header v-else><div><h2>{{saveMode==='update_current'?'更新计划预览':'新建计划预览'}}</h2></div><button class="button secondary" :disabled="working" @click="close">关闭</button></header>
   <LearningWeekCalendar v-if="savedView" agenda :initial-date="picked" :data="proposal.data" :set-id="setId" :goal-id="proposal.goal_id" @summary="savedFacts=$event"/>
   <template v-else-if="daily">
    <p v-if="working&&!preview" class="agenda-notice" role="status">正在读取待保存任务…</p>
    <WeekAgendaBar v-if="availableWeeks.length" :start="grouped.start" :week="week" :weeks="availableWeeks" :days="days" :selected="selected" :today="today" :today-in-range="today>=data.window_start&&today<=windowEnd||changeDates.includes(today)" :editing="editing" :busy="working" :total="days.reduce((n,d)=>n+d.count,0)" @pick="pickWeek"/>
    <ProposalTaskList v-if="availableWeeks.length" :days="weekTasks" :selected="selected" :item="editItem" :editing="editing" :edits="taskEdits" :busy="working" :legacy="!proposal.data.granularity" @edit="editTask" @choose="chooseTask"/>
    <p v-if="!weekTasks.size&&preview?.can_publish&&!editing" class="agenda-notice" role="status">本周没有待保存的每日任务。</p>
   </template>
   <template v-else>
    <LearningProposalView :data="draft"/>
    <details data-disclosure="section" v-fold class="proposal-editor"><summary><SquarePen :size="16" aria-hidden="true" class="disclosure-icon"/>编辑学习内容</summary>
     <fieldset :disabled="working||!!proposal.target_goal_id"><legend>计划名称与阶段</legend>
      <label>计划名称<input v-model="draft.goal.title" maxlength="100"></label>
      <div v-for="(stage,i) in draft.stages" :key="i" class="proposal-edit-row"><label>阶段名称<input v-model="stage.name"></label><label>阶段重点<textarea v-model="stage.focus"/></label></div>
     </fieldset>
     <fieldset v-if="draft.granularity==='week'&&draft.week_themes?.length" :disabled="working"><legend>按周编辑</legend>
      <label>编辑周次<select v-model.number="routeWeek"><option v-for="(theme,i) in draft.week_themes" :key="theme.start" :value="i">第{{ i+1 }}周</option></select></label>
      <label v-if="draft.week_themes[routeWeek]">周主题<input v-model="draft.week_themes[routeWeek].theme" maxlength="120"></label>
     </fieldset>
     <button class="button secondary" :disabled="working||!edited" @click="saveEdits">保存预览修改</button>
    </details>
   </template>
   <div v-if="!savedView" class="proposal-notices"><p v-if="preview?.current_goal?.can_update&&saveMode!==recordMode()">此学习集已有正式计划。先查看更新差异，再确认保存。</p>
   <button data-action="load" v-action-pending="working" v-if="saveMode!==recordMode()" class="button secondary action-control action-outline" :disabled="working" @click="saveEdits">查看正式计划的更新预览</button>
   <p v-if="error" class="workspace-error" role="alert">{{ error }} <button data-action="load" v-action-pending="working" v-if="!ready" class="text-link action-control action-outline" :disabled="working" @click="refreshPreview"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取预览</button></p>
   <p v-if="preview?.error" :role="proposal.fill_gaps&&!preview.impact.length&&!preview.can_publish&&typeof preview.error==='string'&&preview.error.startsWith('已齐')?'status':'alert'">{{ typeof preview.error==='string'?preview.error:preview.error.message }}</p>
   <section v-if="conflict?.date" class="proposal-capacity" aria-label="时间冲突明细">
    <strong>{{ conflict.date }} · {{ conflict.scope==='goal'?'当前计划可用时间':'全日日历容量' }}</strong>
    <p>预计 {{ conflict.required }} 分钟，可用 {{ conflict.available }} 分钟。</p>
    <ul v-if="conflict.contributors?.length"><li v-for="(item,index) in conflict.contributors" :key="index">{{ item.title }}：{{ item.minutes }} 分钟</li></ul>
   </section>
   </div>
   <footer v-if="daily||savedView" class="agenda-footer"><div class="agenda-receipt"><span class="agenda-footer-icon"><Pencil v-if="editing&&!savedView" :size="17"/><Layers v-else :size="18"/></span><div>
    <small>{{savedView?'整份计划':editing?'草案修改':proposal.partial_range||proposal.target_goal_id?'本次确认范围':'本次将加入学习计划'}}</small>
    <span v-if="savedView">{{savedFacts?.total!=null?'共 '+savedFacts.total+' 项任务 · 跨 '+savedFacts.weeks+' 周':data.goal.title}}</span><span v-else-if="editing" role="status">{{Object.keys(taskEdits).length?'有 '+Object.keys(taskEdits).length+' 项任务修改待保存':'尚无修改'}}</span><span v-else role="status">{{summary}}</span></div></div>
    <template v-if="savedView"><RouterLink data-action="nav" class="button secondary action-control action-link" :to="{path:'/sets/'+setId+'/daily',query:{goal:proposal.goal_id,date:savedFacts?.date||picked||studyDates[0]}}" @click="close">查看每日任务<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink><RouterLink data-action="nav" class="button primary action-control action-link" :to="{path:'/sets/'+setId+'/plan',query:{goal:proposal.goal_id}}" @click="close">查看学习计划 <ArrowRight :size="15"/></RouterLink></template>
    <template v-else-if="editing"><button data-action="return" class="button secondary action-control action-outline" :disabled="working" @click="cancelEditing"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>取消编辑</button><button data-action="save" v-action-pending="working" class="button primary action-control action-primary" :disabled="working||!edited" @click="saveEdits"><Check :size="16"/>保存到草案</button></template>
    <button data-action="save" v-action-pending="working" v-else class="button primary action-control action-primary" :disabled="!canConfirm" @click="publish"><ListPlus :size="16"/>{{publishing?'正在保存…':confirmationLabel}}</button>
   </footer>
   <footer v-else><button data-action="save" v-action-pending="working" class="button primary action-control action-primary" :disabled="!canConfirm" @click="publish"><Check class="action-symbol" :size="15" aria-hidden="true"/>{{publishing?'正在保存…':confirmationLabel}}</button></footer>
  </section></div></Teleport>
 </div>
</template>
<style>
.proposal-actions,.proposal-dialog>header,.proposal-dialog>footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.proposal-actions{margin-top:16px}.proposal-backdrop{position:fixed;inset:0;background:rgb(24 34 28 / .35);z-index:160;display:grid;place-items:center;padding:20px}
.proposal-dialog{width:min(700px,100%);max-height:min(80dvh,730px);overflow:auto;overscroll-behavior:contain;background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:12px;padding:20px;box-shadow:0 20px 56px #15241e2d}
.proposal-dialog>header{justify-content:space-between;align-items:flex-start}.proposal-dialog>header>div{flex:1;min-width:0;overflow-wrap:anywhere}
.proposal-dialog>header h2{margin:0}.proposal-dialog>header h3{margin:10px 0 2px}.proposal-dialog>header p{margin:0;color:var(--muted)}
.proposal-dialog>footer{position:sticky;bottom:-20px;background:var(--surface);padding:14px 0;margin-top:16px;border-top:1px solid var(--border);justify-content:flex-end}
.proposal-dialog>footer>span{flex:1;min-width:10em}
.proposal-editor input,.proposal-editor textarea,.proposal-editor select{padding:10px;background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:9px}
.proposal-editor{margin:18px 0}.proposal-editor summary{cursor:pointer;font-weight:600}.proposal-editor fieldset,.proposal-capacity{padding:14px;border:1px solid var(--border);border-radius:12px;margin:14px 0}
.proposal-editor label{display:grid;gap:6px;margin:10px 0}
.proposal-card-heading,.proposal-card-facts>div{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.proposal-card-heading h3{font-size:17px}
.proposal-card-heading>span{font-size:11px;border-radius:4px;padding:3px 6px;background:var(--success-soft);color:var(--success);white-space:nowrap}
.proposal-card-facts{margin:8px 0}
.proposal-card-facts>div{font-size:12px;border-top:1px solid var(--border);padding:6px 0}
.proposal-card-facts dt,.proposal-card-details>summary{color:var(--muted)}
.proposal-card-facts dd{text-align:right;margin:0}
.proposal-card-details>summary{font-size:12px;cursor:pointer}
.proposal-dialog h2{font-size:17px}
.proposal-dialog h3{font-size:14px}
@media(max-width:650px){.proposal-backdrop{padding:6px}.proposal-dialog{padding:14px;max-height:98dvh}.proposal-dialog>footer{bottom:-14px}.proposal-dialog>footer>span{flex-basis:100%}}
</style>
