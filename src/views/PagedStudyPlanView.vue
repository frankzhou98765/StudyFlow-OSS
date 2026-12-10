<script setup lang="ts">
import { ExternalLink, Plus, RefreshCw, X } from 'lucide-vue-next';
import {focusPlanDay, usePlanScroll} from '../composables/usePlanScroll';
import PlanSummary from '../components/PlanSummary.vue';
import PlanDateNavigator from '../components/PlanDateNavigator.vue';
import PlanTableHead from '../components/PlanTableHead.vue';
import PlanPageHeader from '../components/PlanPageHeader.vue';
import PlanRoutePanels from '../components/PlanRoutePanels.vue';
import {LocateFixed, Search} from 'lucide-vue-next';
import {computed,nextTick,onUnmounted,ref,watch} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {workspaceApi,WorkspaceApiError} from '../workspaceApi';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {useTaskActivity} from '../taskActivity';
import {planScope,readTaskPage,readRevision,readPlan} from '../planCache';
import {buildStudyPlan} from '../studyPlan';
import type {State,Task,PlanAllocation,PlanStage} from '../types';
import PlanTaskRow from '../components/PlanTaskRow.vue';
const activity=useTaskActivity();
const w=useLearningWorkspace(),route=useRoute(),router=useRouter(),overview=computed(()=>w.planOverview.value);
const query=ref(''),from=ref(''),to=ref(''),module=ref('all'),stage=ref('all'),status=ref('all');
const stageDetail=ref<PlanStage|null>(null),moduleDetail=computed(()=>overview.value?.modules?.find(m=>m.id===module.value));
const items=ref<Task[]>([]),allocations=ref<PlanAllocation[]>([]),total=ref(0),next=ref<number|null>(null),busy=ref(false),error=ref(''),notice=ref(''),root=ref<HTMLElement|null>(null);
let locateTodayGoal='';
let lastRange='',generation=0,timer:ReturnType<typeof setTimeout>|undefined,alive=true;
// This local shape is used only to group the current batch. Global progress
// always comes from the server's full-ledger statistics, never this array.
const groups=computed(()=>{const o=overview.value;if(!o)return null;return buildStudyPlan({...o,tasks:items.value,allocations:allocations.value,checkins:[]} as State);});
const firstDate=computed(()=>overview.value?.available_dates[0]),lastDate=computed(()=>overview.value?.available_dates.at(-1));
async function read(more=false){
 const o=overview.value;if(!o||more&&busy.value)return;const seq=++generation,gid=o.goal.id,s=planScope(o.goal.study_set_id,gid);
 const target=typeof route.query.task==='string'?route.query.task:'';
 const locateToday=locateTodayGoal===gid && !target && from.value===o.today && to.value===o.today;
 const rangeKey=JSON.stringify([o.goal.study_set_id,gid,target,query.value,from.value,to.value,module.value,stage.value,status.value]);
 const same=rangeKey===lastRange,desired=Math.max(60,s.pageSizes.get(rangeKey)||60,same?items.value.length:0)+(more?60:0);
 s.pageSizes.set(rangeKey,desired);
 busy.value=true;error.value='';notice.value='';stageDetail.value=null;if(!more)next.value=null;
 if(!same){lastRange=rangeKey;items.value=[];allocations.value=[];total.value=0;}
 const selected=more&&same?[...items.value]:[],scheduled=more&&same?[...allocations.value]:[];
 let offset:number|null=selected.length,page;
 try{
  while(offset!==null&&selected.length<desired){
   const params=new URLSearchParams({limit:'60',offset:String(offset)});
   if(target)params.set('task_id',target);
   else {if(query.value.trim())params.set('q',query.value.trim());if(from.value)params.set('start',from.value);if(to.value)params.set('end',to.value);if(module.value!=='all')params.set('module_id',module.value);if(stage.value!=='all')params.set('stage',stage.value);params.set('status',status.value);}
   page=await readTaskPage(s,params,o.revision);
   if(!alive||seq!==generation||overview.value?.goal.id!==gid||w.page.value!=='plan')return;
   if(page.goal_revision<s.known){await refresh();return;}
   selected.push(...page.items);scheduled.push(...page.allocations);offset=page.next_offset;
  }
  if(!page)return;
  items.value=selected;allocations.value=[...new Map(scheduled.map(a=>[a.id,a])).values()];total.value=page.total;next.value=offset;
  if(!target&&stage.value!=='all'&&stage.value!=='unclassified'){const detail=await workspaceApi<{stage:PlanStage;goal_revision:number}>(`/goals/${gid}/stages/${encodeURIComponent(stage.value)}`);if(seq!==generation)return;if(detail.goal_revision!==o.revision)throw new Error('阶段版本已变化，请刷新计划后继续。');stageDetail.value=detail.stage;}
  if(target){if(!page.items.length)notice.value='这个目标中没有链接对应的任务，请查看当前计划。';else{const day=typeof route.query.date==='string'?route.query.date:'';if(day&&!page.allocations.some(a=>a.date===day))notice.value='该任务的日期安排已更新，已定位到当前安排。';await nextTick();if(seq===generation){const all=Array.from(root.value?.querySelectorAll<HTMLElement>('[data-task-id]')||[]),node=all.find(el=>el.dataset.taskDate===day)||all[0];node?.classList.add('calendar-task-target');node?.focus({preventScroll:true});node?.scrollIntoView({block:'center'});}}}
 }catch(e){
  if(seq===generation&&alive){error.value=(e as Error).message;if(e instanceof WorkspaceApiError&&e.status===409)await refresh();}
 }finally{if(seq===generation)busy.value=false;}
 if(locateToday && seq===generation && !error.value){
   await nextTick();
   if(alive && seq===generation && locateTodayGoal===gid){
     locateTodayGoal='';
     focusPlanDay(root.value,o.today);
   }
 }
}
async function applyFilters(locateToday=false){
 locateTodayGoal=locateToday ? overview.value?.goal.id || '' : '';
 const q={...route.query};for(const key of ['task','date','search','from','to','module','stage','status'])delete q[key];
 for(const [key,value] of [['search',query.value.trim()],['from',from.value],['to',to.value],['module',module.value],['stage',stage.value],['status',status.value]])if(value&&value!=='all')q[key]=value;
 const o=overview.value;
 if(o)planScope(o.goal.study_set_id,o.goal.id).filters=Object.fromEntries(Object.entries(q).filter(([k])=>['search','from','to','module','stage','status'].includes(k)).map(([k,v])=>[k,String(v)]));
 const previous=route.fullPath;await router.replace({query:q});if(previous===route.fullPath)void read();
}
async function refresh(){const o=overview.value;if(!o)return;try{const scope=planScope(o.goal.study_set_id,o.goal.id);await readRevision(scope);const value=await readPlan(scope,'overview');if(overview.value?.goal.id===o.goal.id)w.receiveOverview(value);}catch(e){error.value=(e as Error).message;}}
async function selectDateRange(start:string,end:string){from.value=start;to.value=end;await applyFilters();}
async function today(){from.value=to.value=overview.value!.today;query.value='';module.value=stage.value=status.value='all';await applyFilters(true);}
async function clear(){query.value=from.value=to.value='';module.value=stage.value=status.value='all';await applyFilters();}
watch(()=>[route.query.search,route.query.from,route.query.to,route.query.module,route.query.stage,route.query.status,route.query.task,route.query.date,overview.value,w.page.value],()=>{
 const o=overview.value;
 const saved=o&&!['search','from','to','module','stage','status','task'].some(k=>route.query[k])?planScope(o.goal.study_set_id,o.goal.id).filters:{};
 const text=(key:string)=>typeof route.query[key]==='string'?String(route.query[key]):saved[key]||'';
 query.value=text('search');from.value=text('from');to.value=text('to');module.value=text('module')||'all';stage.value=text('stage')||'all';status.value=text('status')||'all';
 clearTimeout(timer);if(w.page.value==='plan')timer=setTimeout(()=>void read(),0);
},{immediate:true});
watch(activity,change=>{
 const o=overview.value,r=change.receipt;
 if(!r?.task||!o||change.setId!==o.goal.study_set_id||r.goalId!==o.goal.id||o.revision>r.revision)return;
 const task=r.task,s=planScope(o.goal.study_set_id,o.goal.id);
 if(s.taskVersions.get(task.id)!==r.revision)return;
 items.value=items.value.map(t=>t.id===task.id?task:t);
 if(r.allocations&&items.value.some(t=>t.id===task.id)){
  const visible=r.allocations.filter(a=>(!from.value||a.date>=from.value)&&(!to.value||a.date<=to.value));
  allocations.value=[...allocations.value.filter(a=>a.task_id!==task.id),...visible];
  if(!visible.length&&(from.value||to.value))items.value=items.value.filter(t=>t.id!==task.id);
 }
});
onUnmounted(()=>{alive=false;++generation;clearTimeout(timer);});
usePlanScroll(()=>overview.value?.goal,()=>!!items.value.length||overview.value?.stats.total===0);
</script>
<template>
 <div v-if="overview" ref="root" class="study-plan-view paged-plan-view date-plan-mode plan-redesign">
    <template v-if="!overview.stats.total && overview.learning_proposal && (overview.learning_proposal.granularity==='route'||overview.learning_proposal.granularity==='week')">
      <PlanPageHeader :ledger="overview"/>
      <div class="plan-layout"><PlanSummary :ledger="overview"/><section class="plan-content">
      <PlanRoutePanels :key="overview.goal.id" :ledger="overview" route-only/>
      </section></div>
    </template><template v-else>
  <PlanPageHeader :ledger="overview"/>
  <div class="plan-layout"><PlanSummary :ledger="overview"/><section class="plan-content">
  <PlanRoutePanels v-if="overview.learning_proposal" :key="overview.goal.id" :ledger="overview"/>
  <p v-if="overview.goal.participates===false" class="plan-view-hint">此计划已停止参与后续排期，原有任务、打卡和历史记录仍可查看。</p>
   <form class="compact-plan-query" aria-label="查询完整计划" @submit.prevent="applyFilters()"><div class="plan-view-toolbar"><div class="plan-view-switch" role="group" aria-label="学习计划视图"><button type="button" @click="w.loadCompleteState('courses')">按课程</button><button type="button" @click="w.loadCompleteState('stages')">按阶段</button><button type="button" aria-pressed="true" @click="read()">按日期</button></div><label class="plan-task-search"><Search :size="14" aria-hidden="true"/><input v-model="query" type="search" aria-label="查找学习任务" maxlength="200" placeholder="搜索全部任务"></label><label class="plan-status-label"><select v-model="status" aria-label="任务状态"><option value="all">全部任务</option><option value="unfinished">待完成</option><option value="partial">部分完成</option><option value="done">已完成</option></select></label><button class="button secondary" :disabled="busy">查询任务</button><button type="button" class="button primary plan-today-link" @click="today"><LocateFixed :size="16" aria-hidden="true"/>定位今日任务</button></div><div class="plan-query-secondary"><label>学习阶段<select data-action="pick" v-select-menu v-model="stage" aria-label="学习阶段"><option value="all">全部阶段</option><option v-for="s in overview.stages" :key="s.id" :value="s.id">{{ s.name }}（{{ overview.stage_stats[s.id]?.total||0 }} 项）</option><option v-if="overview.stage_stats.unclassified" value="unclassified">未分类任务</option></select></label><label>科目或模块<select data-action="pick" v-select-menu v-model="module" aria-label="科目或模块"><option value="all">全部模块</option><option v-for="m in overview.modules" :key="m.id" :value="m.id">{{ m.name }}</option></select></label><label>开始日期<input data-action="date" v-model="from" type="date"></label><label>结束日期<input data-action="date" v-model="to" type="date" :min="from||undefined"></label><button data-action="clear" type="button" class="text-link action-control action-outline" @click="clear"><X class="action-symbol" :size="15" aria-hidden="true"/>查看全部任务</button><button data-action="load" v-action-pending="busy" type="button" class="text-link action-control action-outline" :disabled="busy" @click="refresh"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>刷新计划</button></div></form>
   <section v-if="moduleDetail" class="panel query-detail"><h3>{{ moduleDetail.name }}</h3><p>学习要求：{{ moduleDetail.requirements }}</p><p>当前基础：{{ moduleDetail.baseline }}</p><p v-for="source in moduleDetail.sources" :key="source.id"><a data-action="external" class="action-control action-link" v-if="/^https?:\/\//.test(source.url)" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}<ExternalLink class="action-symbol" :size="13" aria-hidden="true"/></a><span v-else>{{ source.title }}</span> · 用户提供，未自动核验</p></section>
   <section v-if="stageDetail" class="panel query-detail"><h3>{{ stageDetail.name }}</h3><p v-if="stageDetail.outcome">阶段目标：{{ stageDetail.outcome }}</p><p v-if="stageDetail.acceptance">完成标准：{{ stageDetail.acceptance }}</p></section>
   <p class="plan-view-hint">{{ firstDate?`已有日期安排：${firstDate} — ${lastDate}。`:'' }}按需读取任务，搜索覆盖完整计划。</p>
   <p v-if="error" role="alert" class="workspace-error">{{ error }} <button data-action="load" v-action-pending="busy" class="text-link action-control action-outline" @click="read()"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试读取</button></p><p v-if="notice" role="status">{{ notice }}</p>
   <p v-if="busy" role="status">正在读取任务…</p><p v-else class="plan-view-hint">符合条件 {{ total }} 项，已读取 {{ items.length }} 项。以下日期投入按本批已读取任务显示。</p>
   <PlanDateNavigator :ledger="overview" :from="from" :to="to" @range="selectDateRange"/>
   <div v-if="groups?.days.length" class="plan-date-list panel" :class="{'plan-today-list':from===overview.today && to===overview.today && groups.days.length===1 && groups.days[0][0]===overview.today}"><PlanTableHead/><section tabindex="-1" v-for="[day,rows] in groups?.days||[]" :key="day" class="plan-day-section" :data-plan-day="day"><div class="plan-day-heading"><h2>{{ day?w.displayDate(day,true):'待安排日期' }}<span v-if="day===overview.today" class="today-chip">今天</span></h2><span>本批 {{ rows.length }} 项{{ day?' · '+(rows.some(r=>r.task.estimate_known===false)?'有任务未估时':rows.reduce((n,r)=>n+r.minutes,0)+' 分钟'):'' }}</span></div><PlanTaskRow table date-list v-for="row in rows" :key="row.key" :task="row.task" :date="row.date" :dates="row.date?undefined:[]" :minutes="row.date?row.minutes:undefined" :slots="row.slots" :allocation-count="row.allocationCount"/></section></div>
   <button data-action="more" v-if="next!==null" class="button secondary action-control action-link" :disabled="busy" @click="read(true)"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续读取任务（{{ items.length }} / {{ total }}）</button><small v-else-if="items.length>60" class="action-list-total" role="status">已显示全部 {{ items.length }} 项</small><div v-if="!busy&&!error&&!items.length" class="plan-section-empty panel" data-plan-empty tabindex="-1" role="status">{{ from===overview.today && to===overview.today ? '今天没有符合筛选的学习安排。' : '没有符合条件的任务。可更改日期或筛选条件。' }}</div>
  </section></div>
 </template></div>
</template>
<style scoped>.query-detail{padding:20px;margin:16px 0}.query-filters{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;padding:22px}.query-filters label{display:grid;gap:8px;min-width:0}.query-filters input,.query-filters select{width:100%;min-width:0;padding:11px;background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:10px}.wide{grid-column:1/-1}.query-buttons{display:flex;flex-wrap:wrap;gap:12px}.paged-plan-view{min-width:0}.plan-overview{justify-content:space-between}@media(max-width:700px){.query-filters{grid-template-columns:repeat(2,minmax(0,1fr));padding:16px;gap:12px}.plan-overview{flex-wrap:wrap}.query-buttons .button{flex:1}}@media(max-width:360px){.query-filters{grid-template-columns:minmax(0,1fr)}}
</style>
