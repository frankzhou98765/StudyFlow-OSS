<script setup lang="ts">
import { Check, Plus, RefreshCw, Square, Trash2 } from 'lucide-vue-next';
import NumberStepper from './NumberStepper.vue';
import {History, SquarePen, BookOpen} from 'lucide-vue-next';
import ModelUsageSummary from './ModelUsageSummary.vue';
import LearningProposalCard from './LearningProposalCard.vue';
import { computed, nextTick, onScopeDispose, useId, ref, watch, defineAsyncComponent } from 'vue';
import { Sparkles, LoaderCircle } from 'lucide-vue-next';
import { useConversation } from '../composables/useConversations';
import { workspaceApi as api } from '../workspaceApi';
import type { ScopePreview } from '../planningTypes';
import PlanningOverview from './PlanningOverview.vue';
const CourseDirectory=defineAsyncComponent(()=>import('./CourseDirectory.vue'));
const ContentQuality=defineAsyncComponent(()=>import('./ContentQuality.vue'));
const WorkloadReview=defineAsyncComponent(()=>import('./WorkloadReview.vue'));
const LocalRevisions=defineAsyncComponent(()=>import('./LocalRevisions.vue'));
const revisionsPanel=ref<{previewManual:()=>Promise<void>}|null>(null);
const revisionBusy=ref(false);
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { useRoute } from 'vue-router';
import type { State } from '../types';
import type { CourseMaterial } from '../courseTypes';
const props=defineProps<{scopeSetId:string}>();
const {session,summary,stages,instruction,busy:conversationBusy,currentDay,summaryDirty,confirmSummary,createOutline,saveOutline,confirmGenerate,operation,error,activeOperation,stop,resumePlanning,acceptRevision}=useConversation(props.scopeSetId);
const busy=computed(()=>conversationBusy.value||revisionBusy.value);
const w=useLearningWorkspace(),route=useRoute();
const realPlanning=computed(()=>w.runtimeMode.value==='llm');
const organizeCourses=ref(w.runtimeMode.value==='llm'||route.query.courses==='1'),materials=ref<CourseMaterial[]>([]),materialError=ref('');
const completePlan=ref(false),visibleStages=ref(20);
watch(()=>session.value?.id,()=>{if(session.value?.outline?.course_catalog||route.query.courses==='1')organizeCourses.value=true;materials.value=(session.value?.outline?.course_catalog?.sources||[]).map(({id,...value})=>value);},{immediate:true});
const coursePreview=computed<State|null>(()=>{const s=session.value,o=s?.outline;if(!s||!o?.course_catalog)return null;return {goal:{id:s.id,title:s.summary.outcome,subject:s.summary.subject,level:s.summary.baseline,start_date:s.summary.start_date,end_date:s.summary.deadline,daily_minutes:s.summary.daily_budget,is_sample:false,study_set_id:s.set_id},revision:s.revision,today:currentDay.value,mode:w.runtimeMode.value,versions:[],checkins:[],course_catalog:o.course_catalog,modules:o.modules,stages:o.stages,tasks:o.stages.map((t,i)=>({id:t.id,title:t.name,description:t.acceptance,minutes:t.minutes,kind:t.kind,phase:i+1,phase_id:t.id,module_id:t.module_id||undefined,course_node_id:t.course_node_id,requirement_ids:t.requirement_ids,status:'pending',actual_minutes:0,date:s.summary.start_date}))};});
const materialId=useId();
async function addMaterial(){
  const index=materials.value.length;
  materials.value.push({kind:'book',title:'',edition:'',url:'',content:''});
  await nextTick();document.getElementById(materialId+'-material-'+index)?.focus();
}
async function startOutline(){materialError.value='';if(materials.value.some(m=>!m.title.trim())){materialError.value='请填写资料名称，或移除这条空资料。';return;}await createOutline(realPlanning.value||completePlan.value||longRange.value,realPlanning.value||organizeCourses.value,materials.value);}

const longRange=computed(()=>!!summary.value&&(Date.parse(summary.value.deadline)-Date.parse(summary.value.start_date))/86400000>=180);
watch(longRange,value=>{if(value)completePlan.value=true;},{immediate:true});
const fullPlan=computed(()=>!!session.value?.outline?.planning_scope?.full_plan);
const jobProgress=computed(()=>operation.value?.progress);
watch(operation,op=>{if(op&&op.entity===session.value?.id&&op.kind==='outline'&&op.inputs?.organize_courses){organizeCourses.value=true;if(!materials.value.length)materials.value=JSON.parse(JSON.stringify(op.inputs.materials||[]));}},{immediate:true});
const preview=ref<ScopePreview|null>(null),previewLoading=ref(false),previewError=ref(''),acknowledge=ref(false);
const stagesDirty=computed(()=>JSON.stringify(stages.value)!==JSON.stringify(session.value?.outline?.stages||[]));
const ended=computed(()=>['completed','cancelled'].includes(session.value?.status||''));
let ticket=0;
async function refreshPreview(){
 const s=session.value;if(!s||s.intent==='adjust_plan'||s.learning_proposals?.length)return;
 const current=++ticket;previewLoading.value=true;previewError.value='';
 try{
  const value=await api<ScopePreview>('/onboarding/'+encodeURIComponent(s.id)+'/scope-preview?set_id='+encodeURIComponent(props.scopeSetId));
  if(current!==ticket||session.value?.id!==s.id||session.value.revision!==s.revision)return;
  if(preview.value?.calendar_revision!==value.calendar_revision)acknowledge.value=false;
  preview.value=value;
 }catch(e){if(current===ticket){preview.value=null;previewError.value=(e as Error).message;}}
 finally{if(current===ticket)previewLoading.value=false;}
}
watch(()=>[session.value?.id,session.value?.revision,session.value?.outline?.content_hash],()=>{preview.value=null;acknowledge.value=false;void refreshPreview();},{immediate:true});
onScopeDispose(()=>{ticket++;});
const previewCurrent=computed(()=>!!preview.value&&preview.value.session_id===session.value?.id&&preview.value.session_revision===session.value?.revision&&preview.value.outline_id===session.value?.outline?.id);
const canGenerate=computed(()=>!busy.value&&!ended.value&&!summaryDirty.value&&!stagesDirty.value&&!previewLoading.value&&previewCurrent.value&&preview.value!.period.can_schedule&&(!session.value?.outline?.planning_scope||acknowledge.value));
const blocker=computed(()=>{
 if(busy.value)return jobProgress.value?.label||'正在处理生成任务…';
 if(ended.value)return session.value?.goal_id?'计划已生成，可返回对话打开计划。':'本次规划已结束。';
 if(summaryDirty.value)return '目标摘要有未保存的修改，请先确认并保存摘要。';
 if(stagesDirty.value)return '大纲有未保存的修改，请先保存大纲修改。';
 if(previewLoading.value)return '正在核对日期和任务安排…';
 if(previewError.value)return '排期预览读取失败，请点击刷新排期预览重试。';
 if(!previewCurrent.value)return '需要先读取当前大纲的排期预览。';
 if(!preview.value!.period.can_schedule&&preview.value!.period.blocking_reason)return preview.value!.period.blocking_reason;
 if(!preview.value!.period.can_schedule)return preview.value!.period.shortage_minutes?`按你确认的每日时间，还差 ${preview.value!.period.shortage_minutes} 分钟。草案已保留，请增加时间、调整任务或延长日期。`:(preview.value!.period.blocking_reason||'部分阶段没有足够学习日，请查看上方排期提示并调整。');
 if(!acknowledge.value&&session.value?.outline?.planning_scope)return '请勾选上方确认框，再将草案加入学习计划。';
 return preview.value!.period.requires_overload?'将按上方预计负荷生成，保留全部任务和每日建议时间。':'已具备生成条件，确认后写入学习计划与日历。';
});
async function generate(){if(canGenerate.value&&preview.value)await confirmGenerate({calendarRevision:preview.value.calendar_revision,acknowledgePeriod:acknowledge.value,scheduleStart:preview.value.period.start_date,allowOverload:preview.value.period.requires_overload});}
</script>
<template>
 <div v-if="session?.learning_proposals?.length" class="workspace-v2 plan-review"><LearningProposalCard v-for="p in session.learning_proposals" :key="p.id" :proposal="p" :session-id="session.id" :set-id="scopeSetId" :busy="busy" @updated="acceptRevision"/></div>
 <div v-else-if="session&&summary" class="workspace-v2 plan-review">
  <p v-if="error" class="workspace-error" role="alert">{{ error }}</p>
  <section v-if="operation&&['outline','generate'].includes(operation.kind||'')" class="panel planning-job" aria-label="计划生成进度">
   <p role="status"><LoaderCircle v-if="busy" class="spin" :size="16"/>{{ jobProgress?.label||(busy?(operation.kind==='generate'?'正在写入学习计划与日历…':'正在生成学习大纲…'):operation.status==='succeeded'?'大纲已生成':'生成尚未完成，已保存前面的进度') }}</p>
   <template v-if="jobProgress"><progress :value="jobProgress.done" :max="jobProgress.total"></progress><span>{{ jobProgress.done }} / {{ jobProgress.total }} 段</span></template>
   <ModelUsageSummary :usage="operation?.model_usage"/>
   <button data-action="stop" v-action-pending="busy" v-if="activeOperation" class="text-link action-control action-outline" @click="stop"><Square class="action-symbol" :size="15" aria-hidden="true"/>停止生成</button>
   <button data-action="load" v-action-pending="busy" v-if="!busy&&['queued','running','failed','cancelled'].includes(operation.status)" class="button secondary action-control action-outline" @click="resumePlanning">{{ activeOperation?'继续查看进度':'从已保存进度重试' }}</button>
  </section>
  <p v-if="session.memory?.clarifications?.daily_budget" class="workspace-notice" role="status">每日学习时间仍待确认。你提出的安排：{{ session.memory.clarifications.daily_budget.text }}。下方显示当前保存的预算，请在对话中明确时间，或修改后确认摘要。</p>
  <p v-if="session.replacement_goal_id" class="workspace-notice">确认后将更新本学习集的正式计划。已保存的任务时段及打卡记录会保留。</p>
  <section v-if="preview?.changed_tasks?.length" aria-label="本次课程任务变更">
   <article v-for="row in preview.changed_tasks" :key="row.task_id"><strong>{{ row.after.title }}</strong><p>{{ row.after.description }} · {{ row.after.minutes }} 分钟</p>
    <details data-disclosure="inline"><summary><History :size="16" aria-hidden="true" class="disclosure-icon"/>原任务</summary><p>{{ row.before.title }} · {{ row.before.description }} · {{ row.before.minutes }} 分钟</p></details>
   </article>
  </section>
  <PlanningOverview v-if="preview" :target="preview.target" :scope="preview.planning_scope" :preview="preview" :start-date="preview.period.start_date" :end-date="preview.period.end_date" :minutes="preview.period.total_minutes" :scheduled="preview.already_scheduled"/>
  <div class="planning-preview-actions"><span v-if="previewLoading" role="status">正在核对本期范围与实际可排时间…</span><span v-else-if="summaryDirty||stagesDirty">预览基于已保存内容，修改后请先保存。</span><span v-else>预览只读，确认后才创建本期任务。</span><button data-action="load" v-action-pending="busy || previewLoading" class="text-link action-control action-outline" :disabled="busy||previewLoading" @click="refreshPreview"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>刷新排期预览</button></div>
  <p v-if="previewError" class="workspace-error" role="alert">无法核对本期排期：{{ previewError }}。请重试预览，当前内容已保留。</p>
  <ContentQuality v-if="preview?.content_quality" :report="preview.content_quality" :stale="summaryDirty||stagesDirty"/>
  <WorkloadReview v-if="preview?.workload_review" :report="preview.workload_review" :stale="summaryDirty||stagesDirty"/>
  <LocalRevisions v-if="session.outline" ref="revisionsPanel" :session="session" :stages="stages" :summary-dirty="summaryDirty" :stages-dirty="stagesDirty" :busy="conversationBusy" @applied="acceptRevision" @working="revisionBusy=$event"/>
  <section v-if="session.details&&Object.keys(session.details).length" class="panel"><h3>对话补充</h3><p v-for="(value,key) in session.details" :key="key">{{ key==='framework'?'技术框架':key==='project_topic'?'项目主题':key==='study_time_request'?'时间安排原话':key==='period_focus'?'本期学习重点':key }}：{{ value }}</p></section>
  <div class="planning-details">
   <form class="panel summary-form" @submit.prevent="confirmSummary"><div class="section-heading"><div><h2>1. 确认目标摘要</h2><p>保留最终目标，下方日期限定本期排期窗口；标注“默认”的内容是建议。</p></div><span class="count-badge">{{ session.summary_confirmed?'已确认':'待确认' }}</span></div>
    <fieldset :disabled="busy||ended">
     <div class="form-row"><label>学习方向 <small>{{ session.sources.subject==='default'?'默认':'' }}</small><input v-model="summary.subject" required maxlength="80"></label><label>学习基础<input v-model="summary.baseline" required placeholder="零基础 / 了解基础" maxlength="100"></label></div>
     <label>希望完成的成果<textarea v-model="summary.outcome" required rows="2" maxlength="300"></textarea></label>
     <div class="form-row"><label>本期开始日期 <small>{{ session.sources.start_date==='default'?'默认':'' }}</small><input data-action="date" v-model="summary.start_date" type="date" :min="currentDay" required></label><label>本期结束日期 <small>{{ session.sources.deadline==='default'?'默认':'' }}</small><input data-action="date" v-model="summary.deadline" type="date" :min="summary.start_date" required></label></div>
     <div class="form-row"><label>每天预计学习时间（分钟）<NumberStepper><input data-action="number" v-model.number="summary.daily_budget" type="number" min="1" max="1440" required></NumberStepper></label><label>预留缓冲（%）<NumberStepper><input data-action="number" v-model.number="summary.buffer_percent" type="number" min="0" max="30" required></NumberStepper></label></div>
     <label>可学习日期 <small>{{ session.sources.available_weekdays==='default'?'默认':'' }}</small></label><div class="weekday-options"><label v-for="(name,i) in ['一','二','三','四','五','六','日']" :key="i"><input data-action="check" v-model="summary.available_weekdays" type="checkbox" :value="i+1">周{{ name }}</label></div>
     <p class="form-hint">支持跨年和多年规划，按你确认的每天学习时间安排。生成进度会自动保存，考试日期以你确认的时间为准。</p><button data-action="save" v-action-pending="busy" class="button secondary action-control action-primary"><Check class="action-symbol" :size="15" aria-hidden="true"/>确认并保存摘要</button>
    </fieldset>
   </form>
   <section class="panel outline-editor"><div class="section-heading"><div><h2>2. 本期学习大纲</h2><p>{{ session.outline?`版本 ${session.outline.version} · 预计 ${session.outline.total_minutes} 分钟`:'先确认摘要，再生成路线概览和本期大纲。' }}</p></div></div>
    <div v-if="coursePreview" class="course-preview-directory"><p v-if="preview?.course_coverage" class="course-coverage-note">课程目录 {{ preview.course_coverage.chapters }} 章 · {{ preview.course_coverage.linked_requirements }} / {{ preview.course_coverage.requirements }} 个知识点已关联任务 · {{ preview.course_coverage.sourced_requirements }} 个有提供的原文引用。关联检查不代表官方考纲完整性已核验。</p><CourseDirectory :state="coursePreview" preview/></div>
    <details data-disclosure="section" v-fold v-if="session.outline?.course_catalog" class="course-materials"><summary><SquarePen :size="16" aria-hidden="true" class="disclosure-icon"/>编辑具体任务名称与预计投入</summary>
     <div><article v-for="(stage,i) in stages.slice(0,visibleStages)" :key="stage.id" class="stage-editor"><span class="count-badge">{{ i+1 }}</span><div><label>任务名称<input v-model="stage.name" :disabled="busy||ended" required></label><label>成果与完成标准<textarea v-model="stage.acceptance" :disabled="busy||ended" rows="2"></textarea></label><label>预计投入（分钟）<NumberStepper><input data-action="number" v-model.number="stage.minutes" type="number" min="1" :disabled="busy||ended"></NumberStepper></label></div></article><button data-action="more" v-if="stages.length>visibleStages" class="button secondary action-control action-link" @click="visibleStages+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看任务（已显示 {{ visibleStages }} / {{ stages.length }}）</button><small v-else-if="stages.length>20" class="action-list-total" role="status">已显示全部 {{ stages.length }} 项</small><button data-action="save" v-action-pending="busy" class="button secondary action-control action-primary" :disabled="busy||ended" @click="saveOutline"><Check class="action-symbol" :size="15" aria-hidden="true"/>保存大纲修改</button></div>
    </details>
    <div v-else-if="session.outline"><article v-for="(stage,i) in stages.slice(0,visibleStages)" :key="stage.id" class="stage-editor"><span class="count-badge">{{ i+1 }}</span><div><label>阶段名称<input v-model="stage.name" :disabled="busy||ended" required></label><small v-if="stage.not_before">{{ stage.not_before }} — {{ stage.due_date }}</small><label>成果与完成标准<textarea v-model="stage.acceptance" :disabled="busy||ended" rows="2"></textarea></label><label>预计投入（分钟）<NumberStepper><input data-action="number" v-model.number="stage.minutes" type="number" min="1" :disabled="busy||ended"></NumberStepper></label></div></article><button data-action="more" v-if="stages.length>visibleStages" class="button secondary action-control action-link" @click="visibleStages+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看任务（已显示 {{ visibleStages }} / {{ stages.length }}）</button><small v-else-if="stages.length>20" class="action-list-total" role="status">已显示全部 {{ stages.length }} 项</small><button data-action="save" v-action-pending="busy" class="button secondary action-control action-primary" :disabled="busy||ended" @click="saveOutline"><Check class="action-symbol" :size="15" aria-hidden="true"/>保存大纲修改</button></div>
    <div v-if="session.outline&&!ended" class="local-edit-preview"><button data-action="load" v-action-pending="busy || revisionBusy" class="button secondary action-control action-outline" :disabled="busy||summaryDirty||!stagesDirty" @click="revisionsPanel?.previewManual()">预览这些修改</button><p class="form-hint">可先核对任务差异和连带改期，再确认应用到大纲；这里不调用模型。</p></div>
    <label v-if="!realPlanning" class="period-confirm-label"><input data-action="check" v-model="organizeCourses" type="checkbox" :disabled="busy||ended||!!session.outline?.course_catalog">按科目 → 分支 → 教材 → 章节生成完整课程</label>
    <p v-if="realPlanning||organizeCourses" class="form-hint">由模型组织完整课程、选择活动与预计投入，目录和活动可分批继续生成。先核对目标、内容与实际负荷，再确认发布；未提供资料依据的内容属于模型建议。</p>
    <details data-disclosure="section" v-fold v-if="realPlanning||organizeCourses" class="course-materials"><summary><BookOpen :size="16" aria-hidden="true" class="disclosure-icon"/>添加教材或考纲资料（可选）</summary><p class="form-hint">粘贴目录或相关原文可让AI据此组织章节。这里保存原文和来源链接；需要搜索或读取网页时，可返回对话开启联网。</p><article v-for="(material,i) in materials" :key="i" class="course-material-editor"><label>资料类型<select data-action="pick" v-select-menu v-model="material.kind" :disabled="busy||ended"><option value="book">教材</option><option value="syllabus">考试大纲</option><option value="notes">其他资料</option></select></label><label>资料名称<input :id="materialId+'-material-'+i" v-model="material.title" maxlength="200" :disabled="busy||ended"></label><div class="form-row"><label>教材版本<input v-model="material.edition" maxlength="100" :disabled="busy||ended"></label><label>来源链接<input v-model="material.url" type="url" maxlength="2000" :disabled="busy||ended"></label></div><label>目录或考纲原文<textarea v-model="material.content" rows="4" maxlength="30000" :disabled="busy||ended"></textarea></label><button data-action="remove" class="text-link action-control action-caution" :disabled="busy||ended" @click="materials.splice(i,1)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>移除资料</button></article><button data-action="add" class="button secondary action-control action-outline" :disabled="busy||ended" @click="addMaterial"><Plus class="action-symbol" :size="15" aria-hidden="true"/>添加资料</button></details>
    <p v-if="materialError" class="workspace-error" role="alert">{{ materialError }}</p>
    <label>对大纲的想法<input v-model="instruction" placeholder="例如：说明需要覆盖的内容或想调整的安排" :disabled="busy||ended"></label><label v-if="!realPlanning" class="period-confirm-label"><input data-action="check" v-model="completePlan" type="checkbox" :disabled="busy||ended||longRange">{{ longRange?'跨年长计划会自动分段细化整个日期范围':'细化整个日期范围（后台分段生成）' }}</label><button data-action="load" v-action-pending="busy" class="button secondary action-control action-primary" :disabled="busy||!session.summary_confirmed||summaryDirty||ended" @click="startOutline"><Sparkles :size="16"/>{{ session.outline?'按想法更新大纲':'生成学习大纲' }}</button>
    <div v-if="session.outline" class="outline-confirm"><p>{{ fullPlan?'整个规划范围的各段任务均已生成，确认后一起加入计划与日历；远期安排可按反馈调整。':'确认后将当前草案中的具体任务写入日历，路线中尚未细化的内容仍可继续生成。' }}</p><label v-if="session.outline.planning_scope" class="period-confirm-label"><input data-action="check" v-model="acknowledge" type="checkbox" :disabled="busy||ended||previewLoading">{{ fullPlan?'我确认将整个规划范围内已生成的任务加入学习计划':'我确认只将本期任务加入计划，后续路线尚未排期' }}</label><p v-if="preview?.period.requires_overload" class="workspace-notice">当前安排需要占用缓冲或超出每日建议时间，单日最高预计 {{ preview.period.peak_daily_minutes }} 分钟。确认即按此负荷加入计划；也可先调整任务或每日时间。</p><p class="form-hint" role="status" aria-label="生成条件">{{ blocker }}</p><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="!canGenerate" @click="generate"><LoaderCircle v-if="busy" class="spin" :size="16"/>{{ busy?'正在处理，请稍候…':'确认大纲并生成计划' }}</button></div>
   </section>
  </div>
 </div>
</template>

<style scoped>
.planning-job{display:flex;flex-wrap:wrap;align-items:center;gap:12px}.planning-job p{display:flex;align-items:center;gap:8px;flex:1 1 100%;margin:0}.planning-job progress{flex:1 1 160px;height:8px;accent-color:var(--text,#181818)}.planning-job span{font-size:13px;color:var(--muted,#777)}
</style>
