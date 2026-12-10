<script setup lang="ts">
import { ExternalLink, Plus, RefreshCw, X } from 'lucide-vue-next';
import {focusPlanDay, usePlanScroll} from '../composables/usePlanScroll';
import {availabilityAt} from '../availability';
import PlanSummary from '../components/PlanSummary.vue';
import PlanDateNavigator from '../components/PlanDateNavigator.vue';
import PlanTableHead from '../components/PlanTableHead.vue';
import {inPlanDateRange} from '../planWeek';
import PlanPageHeader from '../components/PlanPageHeader.vue';
import PlanRoutePanels from '../components/PlanRoutePanels.vue';
import {planScope} from '../planCache';
import {userStorage} from '../userStorage';
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { BookOpen, CalendarDays, Check, ChevronDown, CircleCheck, ListTree, LocateFixed, Search } from 'lucide-vue-next';
import PlanTaskRow from '../components/PlanTaskRow.vue';
import PlanningOverview from '../components/PlanningOverview.vue';
const CourseDirectory=defineAsyncComponent(()=>import('../components/CourseDirectory.vue'));
import { workspaceApi } from '../workspaceApi';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { buildStudyPlan, matchesPlanStatus, tasksByFirstDate, type PlanSection } from '../studyPlan';
const props=defineProps<{scopeSetId:string}>();
const route=useRoute();
const router=useRouter(),draftBusy=ref(false);
const w=useLearningWorkspace(),{state,filter,displayDate}=w;
const scoped=computed(()=>state.value?.goal.study_set_id===props.scopeSetId&&w.setId.value===props.scopeSetId?state.value:null);
const plan=computed(()=>scoped.value?buildStudyPlan(scoped.value):null);
const mode=ref<'courses'|'stages'|'dates'>('stages'),selectedStage=ref('all'),onlyToday=ref(false),expanded=ref<string[]>([]);
const selectedModule=ref('all'),dateFrom=ref(''),dateTo=ref('');
function selectDateRange(from:string,to:string){dateFrom.value=from;dateTo.value=to;onlyToday.value=false;visibleDays.value=30;taskLimits.value={};}
watch(onlyToday,value=>{if(value){dateFrom.value='';dateTo.value='';}});
const visibleSections=ref(20),visibleDays=ref(30),taskQuery=ref('');
const taskLimits=ref<Record<string,number>>({});
function taskMatches(task:{title:string;description:string},context=''){return [task.title,task.description,context].join(' ').toLowerCase().includes(taskQuery.value.trim().toLowerCase());}
const moduleDetail=computed(()=>plan.value?.modules.find(m=>m.module.id===selectedModule.value));
const root=ref<HTMLElement|null>(null),notice=ref('');
const currentSection=computed(()=>plan.value?.sections.find(s=>s.tasks.some(t=>t.status!=='done')));
function moduleMatches(s:PlanSection){if(selectedModule.value==='all')return true;const state=scoped.value,p=state?.learning_proposal;if(p&&s.stage){const i=state!.stages!.findIndex(v=>v.id===s.stage!.id),m=state!.modules!.findIndex(v=>v.id===selectedModule.value);return p.stages[i]?.modules.includes(m)||false;}return s.stage?.module_id===selectedModule.value;}
const sections=computed(()=>plan.value?.sections.filter(s=>moduleMatches(s)&&(selectedStage.value==='all'||s.key===selectedStage.value)&&(!taskQuery.value.trim()||s.tasks.some(t=>taskMatches(t,s.name))))||[]);
const dayGroups=computed(()=>plan.value?.days.map(([day,rows])=>({day,rows:rows.filter(row=>matchesPlanStatus(row.task,filter.value)&&taskMatches(row.task)&&(selectedModule.value==='all'||row.task.module_id===selectedModule.value)&&(selectedStage.value==='all'||plan.value!.taskSections.get(row.task.id)===selectedStage.value))})).filter(group=>group.rows.length&&(!onlyToday.value||group.day===scoped.value?.today)&&inPlanDateRange(group.day,dateFrom.value,dateTo.value))||[]);
const stageChoices=computed(()=>plan.value?.sections.filter(moduleMatches)||[]);
const overload=computed(()=>{
 const totals=plan.value?.days.filter(([day])=>day>=scoped.value!.today).map(([day,rows])=>({minutes:rows.reduce((n,row)=>n+row.minutes,0),reference:availabilityAt(scoped.value!.goal,day)}))||[];
 return {days:totals.filter(row=>row.reference!==null&&row.minutes>row.reference).length,peak:totals.reduce((maximum,row)=>Math.max(maximum,row.minutes),0)};
});
let alive=true,locates=0;
function visibleTasks(section:PlanSection){return section.tasks.filter(t=>matchesPlanStatus(t,filter.value)&&taskMatches(t,section.name)&&(selectedModule.value==='all'||t.module_id===selectedModule.value));}
watch([taskQuery,filter],()=>{visibleSections.value=20;visibleDays.value=30;taskLimits.value={};},{flush:'sync'});
function chooseMode(value:'courses'|'stages'|'dates'){
  mode.value=value;notice.value='';
  if(scoped.value)try{userStorage.setItem('zhixu.plan.view.'+scoped.value.goal.id,value);}catch{}
}
async function createCourseDraft(){
 const state=scoped.value;if(!state||draftBusy.value)return;draftBusy.value=true;notice.value='';
 try{const s=await workspaceApi<{id:string}>('/goals/'+state.goal.id+'/course-draft','POST',{expected_revision:state.revision});await router.push({path:'/sets/'+props.scopeSetId+'/chat',query:{...(route.query.goal?{goal:route.query.goal}:{}),session:s.id,review:'1',courses:'1'}});}
 catch(e){notice.value=(e as Error).message;}finally{draftBusy.value=false;}
}
function selectStage(key:string){selectedStage.value=key;if(key!=='all'&&!expanded.value.includes(key))expanded.value=[...expanded.value,key];}
function toggle(key:string){expanded.value=expanded.value.includes(key)?expanded.value.filter(id=>id!==key):[...expanded.value,key];}
function selectModule(id:string){selectedModule.value=selectedModule.value===id?'all':id;selectedStage.value='all';}
async function locateTask(){
  const ticket=++locates,s=scoped.value,id=typeof route.query.task==='string'?route.query.task:'';
  root.value?.querySelectorAll('.calendar-task-target').forEach(el=>el.classList.remove('calendar-task-target'));
  notice.value='';
  if(!alive||!s||!id)return;
  if(!s.tasks.some(t=>t.id===id)){notice.value='这个目标中没有链接对应的任务，请查看当前计划。';return;}
  const goal=s.goal.id,date=typeof route.query.date==='string'?route.query.date:'';
  mode.value='dates';selectedModule.value='all';selectedStage.value='all';onlyToday.value=false;dateFrom.value='';dateTo.value='';filter.value='all';taskQuery.value='';
  const dayIndex=dayGroups.value.findIndex(group=>group.rows.some(row=>row.task.id===id&&(!date||row.date===date)));
  if(dayIndex>=0){visibleDays.value=Math.max(visibleDays.value,dayIndex+1);const group=dayGroups.value[dayIndex];taskLimits.value['day:'+group.day]=Math.max(30,group.rows.findIndex(row=>row.task.id===id)+1);}
  await nextTick();
  if(!alive||ticket!==locates||scoped.value?.goal.id!==goal||route.query.task!==id||!root.value?.isConnected)return;
  root.value.querySelectorAll('.calendar-task-target').forEach(el=>el.classList.remove('calendar-task-target'));
  const candidates=Array.from(root.value.querySelectorAll<HTMLElement>('[data-task-id]')).filter(el=>el.dataset.taskId===id);
  const target=candidates.find(el=>!date||el.dataset.taskDate===date)||candidates[0];
  if(target){
    if(date&&target.dataset.taskDate!==date)notice.value='该任务的日期安排已更新，已定位到当前安排。';
    target.classList.add('calendar-task-target');target.focus({preventScroll:true});target.scrollIntoView({block:'center'});
  }
}
async function today(){
  const ledger=scoped.value;if(!ledger)return;
  ++locates;
  mode.value='dates';selectedModule.value='all';selectedStage.value='all';filter.value='all';taskQuery.value='';dateFrom.value='';dateTo.value='';onlyToday.value=true;notice.value='';
  await nextTick();
  if(scoped.value?.goal.id===ledger.goal.id && onlyToday.value) focusPlanDay(root.value,ledger.today);
}
watch(()=>scoped.value?.goal.id,id=>{
  if(!id)return;
  selectedModule.value='all';selectedStage.value='all';filter.value='all';onlyToday.value=false;dateFrom.value='';dateTo.value='';notice.value='';
  visibleSections.value=20;visibleDays.value=30;taskQuery.value='';taskLimits.value={};
  const initial=currentSection.value||plan.value?.sections.find(s=>s.tasks.length)||plan.value?.sections[0];
  expanded.value=initial?[initial.key]:[];
  mode.value=scoped.value?.course_catalog||(scoped.value?.modules?.length&&scoped.value?.outline_ref?.planning_scope)?'courses':'stages';try{const saved=userStorage.getItem('zhixu.plan.view.'+id);if(saved==='dates'||saved==='courses')mode.value=saved;}catch{}
  const saved=planScope(props.scopeSetId,id).fullView;
  if(saved){mode.value=saved.mode;selectedStage.value=saved.stage;selectedModule.value=saved.module;filter.value=saved.status;taskQuery.value=saved.query;onlyToday.value=saved.today;expanded.value=saved.expanded;visibleDays.value=saved.days;visibleSections.value=saved.sections;dateFrom.value=saved.dateFrom||'';dateTo.value=saved.dateTo||'';}
},{immediate:true});
watch([mode,selectedStage,selectedModule,filter,taskQuery,onlyToday,expanded,visibleDays,visibleSections,dateFrom,dateTo],()=>{
 const s=scoped.value;if(!s)return;
 planScope(props.scopeSetId,s.goal.id).fullView={mode:mode.value,stage:selectedStage.value,module:selectedModule.value,status:filter.value,query:taskQuery.value,today:onlyToday.value,expanded:[...expanded.value],days:visibleDays.value,sections:visibleSections.value,dateFrom:dateFrom.value,dateTo:dateTo.value};
});
watch([()=>route.query.task,()=>route.query.date,()=>scoped.value?.goal.id],()=>{void locateTask();},{flush:'post'});
onMounted(()=>{void locateTask();});
onUnmounted(()=>{alive=false;++locates;});
usePlanScroll(()=>scoped.value?.goal,()=>!!plan.value);
</script>
<template>
  <div v-if="scoped&&plan" ref="root" :class="['study-plan-view','plan-redesign',{'date-plan-mode':mode==='dates'}]">
    <template v-if="!scoped.tasks.length && scoped.learning_proposal && (scoped.learning_proposal.granularity==='route'||scoped.learning_proposal.granularity==='week')">
      <PlanPageHeader :ledger="scoped"/>
      <div class="plan-layout"><PlanSummary :ledger="scoped"/><div class="plan-content">
      <PlanRoutePanels :key="scoped.goal.id" :ledger="scoped" route-only/>
      </div></div>
    </template><template v-else>
    <PlanPageHeader :ledger="scoped"/>
    <div class="plan-layout"><PlanSummary :ledger="scoped"/><div class="plan-content">
    <PlanRoutePanels v-if="scoped.learning_proposal" :key="scoped.goal.id" :ledger="scoped"/>
    <PlanningOverview v-else-if="scoped.outline_ref?.planning_scope&&scoped.outline_ref.target_context" :target="scoped.outline_ref.target_context" :scope="scoped.outline_ref.planning_scope" :start-date="scoped.goal.start_date" :end-date="scoped.goal.expected_completion_date||scoped.goal.end_date" :minutes="plan.plannedMinutes" scheduled/>
    <p v-if="scoped.goal.participates===false" class="plan-view-hint">此计划已停止参与后续排期，原有任务、打卡和历史记录仍可查看。</p>
    <div v-if="plan.modules.length&&mode!=='courses'" class="curriculum-module-cards" role="group" aria-label="科目与模块筛选"><button data-action="choice" v-for="item in plan.modules" :key="item.module.id" class="curriculum-module-card action-embedded" :aria-pressed="selectedModule===item.module.id" @click="selectModule(item.module.id)"><span class="curriculum-module-label">{{ scoped.learning_proposal?'学习模块':item.module.kind==='technology'?'技术模块':'学习科目' }} · {{ {high:'优先',normal:'普通',low:'稍后'}[item.module.priority] }}</span><strong>{{ item.module.name }}</strong><small>{{ item.done }} / {{ item.total }} 项已完成 · {{ item.minutes }} 分钟 · 累计学习 {{ item.actualMinutes }} 分钟</small><div class="plan-progress-track"><span :style="{width:item.percent+'%'}"/></div></button></div>
    <section v-if="moduleDetail&&mode!=='courses'" class="panel curriculum-module-detail" aria-label="科目要求与来源"><h3>{{ moduleDetail.module.name }} <button data-action="clear" class="text-link action-control action-outline" @click="selectedModule='all';selectedStage='all'"><X class="action-symbol" :size="15" aria-hidden="true"/>查看全部科目</button></h3><p>学习要求：{{ moduleDetail.module.requirements }}</p><p>当前基础：{{ moduleDetail.module.baseline }}</p><div v-for="source in moduleDetail.module.sources" :key="source.id"><p><a data-action="external" class="action-control action-link" v-if="/^https?:\/\//.test(source.url)" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}<ExternalLink class="action-symbol" :size="13" aria-hidden="true"/></a><span v-else>{{ source.title }}</span> · 用户提供，未自动核验</p><p v-if="source.excerpt">{{ source.excerpt }}</p></div></section>
    <p v-if="scoped.goal.summary?.fixed_deadline" class="plan-location-notice">{{ scoped.goal.summary.fixed_deadline_label||'考试／面试' }}：{{ scoped.goal.summary.fixed_deadline }} · 固定节点，不随学习预算自动顺延。</p>
    <p v-if="scoped.goal.allow_overload&&overload.days" class="plan-overload-note workspace-notice">当前计划有 {{ overload.days }} 天超过各自日期的可用时间参考，单日最高预计 {{ overload.peak }} 分钟。可以通过知序 AI 调整节奏，任务工作量和学习记录会保留。</p>
        <div class="plan-view-toolbar">          <div class="plan-view-switch" role="group" aria-label="学习计划视图"><button :aria-pressed="mode==='courses'" @click="chooseMode('courses')"><BookOpen :size="14"/>按课程</button><button :aria-pressed="mode==='stages'" @click="chooseMode('stages')"><ListTree :size="14"/>按阶段</button><button :aria-pressed="mode==='dates'" @click="chooseMode('dates')"><CalendarDays :size="14"/>按日期</button></div><label class="plan-task-search"><Search :size="14" aria-hidden="true"/><input v-model="taskQuery" type="search" :aria-label="mode==='courses'?'搜索课程目录':'查找学习任务'" placeholder="搜索任务"></label><label class="plan-status-label"><select v-model="filter" aria-label="任务状态筛选"><option value="all">全部任务</option><option value="pending">待完成</option><option value="done">已完成</option></select></label><label v-if="mode==='dates'" class="plan-only-today"><input v-model="onlyToday" type="checkbox">仅看今天</label><button class="button primary plan-today-link" type="button" @click="today"><LocateFixed :size="16" aria-hidden="true"/>定位今日任务</button></div>
        <nav v-if="mode!=='courses'&&stageChoices.length<=20" class="plan-stage-filter" aria-label="学习阶段筛选"><button :aria-pressed="selectedStage==='all'" @click="selectStage('all')">全部阶段</button><button v-for="(section,i) in stageChoices" :key="section.key" :title="section.name" :aria-pressed="selectedStage===section.key" @click="selectStage(section.key)"><small>{{ section.stage?String(i+1).padStart(2,'0'):'·' }}</small>{{ section.name }}</button></nav>
        <label v-else-if="mode!=='courses'" class="plan-status-label plan-stage-picker">学习阶段（{{ stageChoices.length }}）<select aria-label="选择学习阶段" :value="selectedStage" @change="selectStage(($event.target as HTMLSelectElement).value)"><option value="all">全部阶段</option><option v-for="(section,i) in stageChoices" :key="section.key" :value="section.key">{{ i+1 }} · {{ section.name }}</option></select></label>
        <p v-if="notice" class="plan-location-notice" role="status">{{ notice }}</p>
        <template v-if="mode==='courses'">
          <div v-if="!scoped.course_catalog" class="course-regenerate"><p>当前计划保留了原有学习主题。可以沿用目标与时间，生成分科、教材、章节的完整课程草案。</p><button data-action="load" v-action-pending="draftBusy" class="button secondary action-control action-primary" :disabled="draftBusy" @click="createCourseDraft"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>{{ draftBusy?'正在准备草案…':'按课程目录重新规划' }}</button></div>
          <CourseDirectory :state="scoped" :filter="filter" :query="taskQuery"/>
        </template>
        <template v-else-if="mode==='stages'">
          <section v-for="section in sections.slice(0,visibleSections)" :key="section.key" class="plan-stage-section panel" :data-stage-id="section.stage?.id||'unclassified'">
            <button class="plan-stage-toggle" :aria-label="(expanded.includes(section.key)?'收起阶段：':'展开阶段：')+section.name" :aria-expanded="expanded.includes(section.key)" @click="toggle(section.key)"><span :class="['plan-stage-number',{'stage-finished':!scoped.learning_proposal&&section.tasks.length&&section.done===section.tasks.length}]"><Check v-if="!scoped.learning_proposal&&section.tasks.length&&section.done===section.tasks.length" :size="17"/><template v-else>{{ section.stage?String(plan.sections.indexOf(section)+1).padStart(2,'0'):'·' }}</template></span><span class="plan-stage-caption"><strong>{{ section.name }}</strong><small>{{ section.done }} / {{ section.tasks.length }} 项已完成 · {{ section.minutes }} 分钟</small></span><span class="plan-fold-action" aria-hidden="true">{{ expanded.includes(section.key)?'收起':'展开' }}<ChevronDown :size="15"/></span></button>
            <Transition name="plan-stage-fold" @before-leave="el => el.setAttribute('inert','')" @before-enter="el => el.removeAttribute('inert')">
            <div v-if="expanded.includes(section.key)" class="plan-stage-reveal"><div class="plan-stage-body">
              <div class="plan-stage-objectives"><template v-if="section.stage?.outcome"><span>阶段目标</span><p>{{ section.stage.outcome }}</p></template><template v-if="section.stage?.acceptance"><span>完成标准</span><p>{{ section.stage.acceptance }}</p></template><p v-if="!section.stage?.outcome&&!section.stage?.acceptance">{{ section.stage?'本阶段的学习内容与完成要求见下方任务。':'暂未归入阶段，可按任务内容继续学习。' }}</p></div>
              <section v-for="[date,tasks] in tasksByFirstDate(visibleTasks(section).slice(0,taskLimits[section.key]||30),t=>plan?.schedules.get(t.id)?.dates[0]||'')" :key="date" class="plan-group-date">
                <h4>{{ date?displayDate(date,true):'待安排日期' }}</h4>
                <PlanTableHead/><PlanTaskRow v-for="task in tasks" :key="task.id" table date-list :task="task" :date="date" :dates="plan.schedules.get(task.id)?.dates"/>
              </section>
              <button data-action="more" v-if="visibleTasks(section).length>(taskLimits[section.key]||30)" class="button secondary course-load-more action-control action-link" @click="taskLimits[section.key]=(taskLimits[section.key]||30)+30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看本阶段任务（{{ taskLimits[section.key]||30 }} / {{ visibleTasks(section).length }}）</button><small v-else-if="visibleTasks(section).length>30" class="action-list-total" role="status">已显示全部 {{ visibleTasks(section).length }} 项</small>
              <div v-if="!visibleTasks(section).length" class="plan-section-empty">{{ section.tasks.length?'本阶段没有符合筛选的任务。':scoped.learning_proposal?'这个阶段尚未细化具体任务。':'这个阶段暂时没有任务。' }}</div>
            </div></div>
            </Transition>
          </section>
          <button data-action="more" v-if="sections.length>visibleSections" class="button secondary action-control action-link" @click="visibleSections+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看阶段（{{ visibleSections }} / {{ sections.length }}）</button><small v-else-if="sections.length>20" class="action-list-total" role="status">已显示全部 {{ sections.length }} 项</small>
          <div v-if="!sections.length" class="plan-section-empty panel"><CircleCheck :size="25"/><p>还没有阶段或任务，可以从右侧助手建立学习计划。</p></div>
        </template>
        <template v-else>

        <PlanDateNavigator v-if="mode==='dates'" :ledger="scoped" :from="onlyToday?scoped.today:dateFrom" :to="onlyToday?scoped.today:dateTo" @range="selectDateRange"/>
          <div v-if="dayGroups.length" class="plan-date-list panel" :class="{'plan-today-list':onlyToday}"><PlanTableHead/><section tabindex="-1" v-for="group in dayGroups.slice(0,visibleDays)" :key="group.day" class="plan-day-section" :data-plan-day="group.day">
            <div class="plan-day-heading"><h2>{{ group.day?displayDate(group.day,true):'待安排日期' }}<span v-if="group.day===scoped.today" class="today-chip">今天</span></h2><span>{{ group.rows.length }} 项{{ group.day?' · '+(group.rows.some(r=>r.task.estimate_known===false)?'有任务未估时':group.rows.reduce((n,row)=>n+row.minutes,0)+' 分钟'):'' }}</span></div>
            <PlanTaskRow table date-list v-for="row in group.rows.slice(0,taskLimits['day:'+group.day]||30)" :key="row.key" :task="row.task" :date="row.date" :dates="row.date?undefined:[]" :minutes="row.date?row.minutes:undefined" :slots="row.slots" :allocation-count="row.allocationCount"/>
            <button data-action="more" v-if="group.rows.length>(taskLimits['day:'+group.day]||30)" class="button secondary course-load-more action-control action-link" @click="taskLimits['day:'+group.day]=(taskLimits['day:'+group.day]||30)+30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看当天任务（{{ taskLimits['day:'+group.day]||30 }} / {{ group.rows.length }}）</button><small v-else-if="group.rows.length>30" class="action-list-total" role="status">已显示全部 {{ group.rows.length }} 项</small>
          </section></div>
          <button data-action="more" v-if="dayGroups.length>visibleDays" class="button secondary action-control action-link" @click="visibleDays+=30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看日期（{{ visibleDays }} / {{ dayGroups.length }}）</button><small v-else-if="dayGroups.length>30" class="action-list-total" role="status">已显示全部 {{ dayGroups.length }} 项</small>
          <div v-if="!dayGroups.length" class="plan-section-empty panel" data-plan-empty tabindex="-1" role="status"><CircleCheck :size="25"/><p>{{ onlyToday?'今天没有符合筛选的学习安排。':'没有符合筛选的任务安排。' }}</p><button data-action="clear" class="action-control action-outline" @click="selectDateRange('','');selectedModule='all';selectedStage='all';filter='all';taskQuery=''"><X class="action-symbol" :size="15" aria-hidden="true"/>查看全部任务</button></div>
        </template>
      </div>
    </div>
  </template></div>
</template>
