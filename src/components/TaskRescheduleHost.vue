<script setup lang="ts">

import {computed,nextTick,onMounted,onUnmounted,provide,ref,watch} from 'vue';
import {ArrowRight,CalendarClock,Check,Clock3,LockKeyhole,X} from 'lucide-vue-next';
import {accountUser} from '../accountState';
import {addDays,dateLabel} from '../calendar';
import {isDailyDate} from '../dailyTasks';
import {useFocusTrap} from '../composables/useFocusTrap';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {publishTaskActivity} from '../taskActivity';
import {courseReschedule,type RescheduleTarget,type ReschedulePreview} from '../taskReschedule';
import {workspaceApi,WorkspaceApiError,WorkspaceTimeout} from '../workspaceApi';
import BatchCatchupPanel from './BatchCatchupPanel.vue';
import CatchupDurationEditor from './CatchupDurationEditor.vue';
import RescheduleScopePicker from './RescheduleScopePicker.vue';
import RescheduleSetChanges from './RescheduleSetChanges.vue';

const props=defineProps<{setId:string;mode:'single'|'course'}>();
const emit=defineEmits<{applied:[date:string]}>();
const {notify}=useLearningWorkspace();
const host=ref<HTMLElement|null>(null),panel=ref<HTMLElement|null>(null),wide=ref(false);
const availableHeight=ref('calc(100dvh - 90px)');
const target=ref<RescheduleTarget|null>(null),opened=computed(()=>!!target.value);
const activeMode=ref(props.mode);
const batchTargets=ref<RescheduleTarget[]>([]),batch=computed(()=>batchTargets.value.length>0);
const useRest=ref(false),extraEnabled=ref(false),extraCap=ref(30),estimates=ref<Record<string,number|''>>({});
const editingDuration=ref(false),extraPending=ref(false),batchPanel=ref<InstanceType<typeof BatchCatchupPanel>|null>(null);
const start=ref(''),remaining=ref<number|''>(''),count=ref<number|''>(''),rangeOpen=ref(false),scopeCount=ref(0);
const preview=ref<ReschedulePreview|null>(null),error=ref(''),loading=ref(false),saving=ref(false);
const joint=ref(false),additionalSets=ref<string[]>([]);
function changeScope(ids:string[]){additionalSets.value=ids;preview.value=null;}
function toggleScope(){joint.value=!joint.value;changeScope([]);}
function resetScope(){joint.value=false;changeScope([]);}
const single=computed(()=>activeMode.value==='single'&&!batch.value),title=computed(()=>batch.value?'补学安排':single.value?'只补这项':'从这节课开始顺延');
const temporary=computed(()=>useRest.value||extraEnabled.value);
const batchConfirmLabel=computed(()=>preview.value?.can_apply&&preview.value?.unscheduled?.length?'仅确认已排入的 '+(preview.value.subjects||[]).filter(s=>s.scheduled).length+' 科':temporary.value&&preview.value?.recovery?.remaining_minutes?'补学并顺延剩余':!temporary.value&&preview.value?.completion?.delta_days?'确认补学并顺延':'确认补学安排');
const batchFooter=computed(()=>{
  const p=preview.value;
  if(!p?.can_apply)return '确认前先核对安排';
  if(p.unscheduled?.length)return '另有 '+p.unscheduled.length+' 项待处理';
  if(temporary.value&&p.recovery?.remaining_minutes)return '还有 '+p.recovery.remaining_minutes+' 分钟待追上';
  if(temporary.value)return '追上后恢复原节奏';
  return p.completion?.delta_days?'计划延后 '+p.completion.delta_days+' 天':'完成日期不变';
});
const selection=computed(()=>{
  const t=target.value;
  if(!t||!isDailyDate(start.value)||start.value<t.today||joint.value&&!additionalSets.value.length)return null;
  const scope={set_id:props.setId,...(joint.value?{additional_set_ids:[...additionalSets.value].sort()}:{})};
  if(batch.value){
    if(extraEnabled.value&&(!Number.isInteger(extraCap.value)||extraCap.value<1||extraCap.value>1440))return null;
    const tasks=batchTargets.value.map(item=>({task_id:item.taskId,...(estimates.value[item.taskId]!==undefined&&estimates.value[item.taskId]!==''?{remaining_minutes:Number(estimates.value[item.taskId])}:{})}));
    if(tasks.some(item=>item.remaining_minutes!==undefined&&(!Number.isInteger(item.remaining_minutes)||item.remaining_minutes<1||item.remaining_minutes>1440)))return null;
    return {...scope,start:start.value,strategy:'reflow',use_rest_days:useRest.value,extra_minutes:extraEnabled.value?extraCap.value:0,tasks};
  }
  const data:{set_id:string;mode:string;start:string;additional_set_ids?:string[];count?:number;remaining_minutes?:number}={...scope,mode:activeMode.value,start:start.value};
  if(rangeOpen.value&&!single.value){if(!Number.isInteger(count.value)||Number(count.value)<1||Number(count.value)>scopeCount.value)return null;data.count=Number(count.value);}
  if(single.value&&remaining.value!==''){if(!Number.isInteger(remaining.value)||remaining.value<1||remaining.value>1440)return null;data.remaining_minutes=remaining.value;}
  return data;
});
const path=computed(()=>target.value?`/goals/${encodeURIComponent(target.value.goalId)}`+(batch.value?'/reschedule':`/tasks/${encodeURIComponent(target.value.taskId)}/reschedule`):'');
const signature=computed(()=>JSON.stringify([path.value,selection.value]));
let loaded='',generation=0,key='',observer:ResizeObserver|undefined;
let previewTimer:ReturnType<typeof setTimeout>|undefined,batchRunning=false,batchQueued=false;
function open(t:RescheduleTarget,mode=props.mode){
  if(saving.value)return;
  if(!batch.value&&activeMode.value===mode&&target.value?.goalId===t.goalId&&target.value?.taskId===t.taskId)return;
  activeMode.value=mode;
  resetScope();
  editingDuration.value=false;extraPending.value=false;
  batchTargets.value=[];
  scopeCount.value=0;rangeOpen.value=false;count.value='';remaining.value='';
  start.value=!single.value&&t.date&&t.date>=t.today?addDays(t.date,1):t.today;
  preview.value=null;error.value='';target.value=t;
}
function openBatch(items:RescheduleTarget[]){
  if(saving.value)return;
  if(!items.length){close();return;}
  if(items.length>100||items.some(t=>t.goalId!==items[0].goalId)){notify('每次可选择同一计划的 1–100 项任务。');return;}
  if(!batch.value||target.value?.goalId!==items[0].goalId){start.value=items[0].today;useRest.value=false;extraEnabled.value=false;extraCap.value=30;estimates.value={};resetScope();}
  target.value=items[0];batchTargets.value=items;
  editingDuration.value=false;
}
provide(courseReschedule,target=>open(target,'course'));
function close(){if(!saving.value){target.value=null;batchTargets.value=[];editingDuration.value=false;extraPending.value=false;}}
async function finishDuration(value?:Record<string,number|''>){
  if(value)estimates.value=value;
  editingDuration.value=false;
  await nextTick();panel.value?.querySelector<HTMLButtonElement>('.batch-duration-edit')?.focus({preventScroll:true});
}
function escape(){if(editingDuration.value)void finishDuration();else if(!batchPanel.value?.dismissExtraInput())close();}
function toggleRange(){if(!rangeOpen.value)count.value=1;rangeOpen.value=!rangeOpen.value;}
function refresh(immediate=true){
  const id=++generation;
  clearTimeout(previewTimer);
  batchQueued=false;
  if(!batch.value)preview.value=null;
  error.value='';loaded='';loading.value=false;
  if(!selection.value||!target.value){preview.value=null;return;}
  loading.value=true;
  if(!batch.value&&!joint.value){void readPreview(id);return;}
  previewTimer=setTimeout(()=>{batchQueued=true;void readLatestBatch();},immediate?0:300);
}
async function readLatestBatch(){
  if(batchRunning||!batchQueued)return;
  batchQueued=false;batchRunning=true;
  try{await readPreview(generation);}
  finally{batchRunning=false;if(batchQueued)void readLatestBatch();}
}
async function readPreview(id:number){
  const body=selection.value,sig=signature.value;
  if(!body||!target.value)return;
  try{
    let result:ReschedulePreview;
    if(batch.value)result=await workspaceApi<ReschedulePreview>(path.value+'/preview','POST',body);
    else{
      const query=new URLSearchParams();
      for(const [field,value] of Object.entries(body)){
        if(Array.isArray(value))for(const id of value)query.append(field,String(id));
        else query.set(field,String(value));
      }
      result=await workspaceApi<ReschedulePreview>(path.value+'?'+query);
    }
    if(id!==generation||sig!==signature.value)return;
    preview.value=result;scopeCount.value=result.scope_count;loaded=sig;key=crypto.randomUUID();
  }catch(e){if(id===generation&&sig===signature.value){
    preview.value=null;
    error.value=e instanceof WorkspaceTimeout?'预览暂未完成，已保留你的选择。可以重新预览。':(e as Error).message;
  }}
  finally{if(id===generation)loading.value=false;}
}
async function confirm(){
  const t=target.value,p=preview.value,scope=props.setId;
  if(!t||!p?.can_apply||!selection.value||saving.value||editingDuration.value||extraPending.value||loaded!==signature.value)return;
  saving.value=true;error.value='';
  try{
    type Saved={revision:number;first_date:string;updated_sets?:{set_id:string;goal_id:string;revision:number}[]};
    const endpoint=path.value,operation=key;
    let result:Saved;
    try{result=await workspaceApi<Saved>(endpoint,'POST',{...selection.value,preview_hash:p.preview_hash},operation);}
    catch(e){
      if(!(e instanceof WorkspaceTimeout||e instanceof TypeError))throw e;
      const receipt=await workspaceApi<{result:Saved|null}>(endpoint+'/receipts/'+encodeURIComponent(operation)).catch(()=>null);
      if(!receipt?.result)throw Error('暂未取得保存回执，可再次点击确认核对本次安排。');
      result=receipt.result;
    }
    if(t!==target.value||scope!==props.setId)return;
    for(const s of result.updated_sets||[{set_id:scope,goal_id:t.goalId,revision:result.revision}]){
      publishTaskActivity(s.set_id,undefined,{goalId:s.goal_id,revision:s.revision,scheduleChanged:true});
      await nextTick();
    }
    const message=batch.value?'已安排 '+p.scheduled_count+' 项补学'+(p.unscheduled?.length?'，其余任务仍在待处理中':''):single.value?'已安排补学 · '+dateLabel(result.first_date):'已确认 '+p.selected_count+' 项课程任务的安排';
    target.value=null;batchTargets.value=[];emit('applied',result.first_date);
    notify(joint.value?'已更新 '+(result.updated_sets?.length||1)+' 个学习集的排期':message);
  }catch(e){
    if(t!==target.value)return;
    if(e instanceof WorkspaceApiError&&e.status===409){preview.value=null;loaded='';}
    error.value=(e as Error).message;
  }finally{saving.value=false;}
}
const first=computed(()=>preview.value?.changes[0]);
const shownLoads=computed(()=>preview.value?.loads.filter(d=>d.date>=start.value||d.before<d.after)||[]);
function label(day:string){return dateLabel(day)+' 周'+'日一二三四五六'[new Date(day+'T12:00:00Z').getUTCDay()];}
const modalOpen=computed(()=>opened.value&&!wide.value);
useFocusTrap(opened,panel,escape,undefined,modalOpen);
watch(signature,()=>refresh(false));
watch([()=>props.setId,()=>accountUser.value?.id],()=>{target.value=null;batchTargets.value=[];editingDuration.value=false;extraPending.value=false;});
onMounted(()=>{if(host.value){
  const scroller=host.value.closest<HTMLElement>('.v2-content');
  observer=new ResizeObserver(()=>{
    wide.value=!!host.value&&host.value.getBoundingClientRect().width>=1000;
    if(scroller){const style=getComputedStyle(scroller);availableHeight.value=Math.max(0,scroller.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom))+'px';}
  });
  observer.observe(host.value);if(scroller)observer.observe(scroller);
}});
onUnmounted(()=>{++generation;clearTimeout(previewTimer);batchQueued=false;observer?.disconnect();target.value=null;});
</script>
<template>
 <div ref="host" class="reschedule-host" :style="{'--shift-height':availableHeight}" :class="{'shift-wide':wide,'shift-showing':opened,'batch-showing':batch}">
  <div class="shift-content" :inert="saving||opened&&!wide||undefined"><slot :open="open" :open-batch="openBatch" :batch-open="batch" :preview="batch?preview:null"/></div>
  <Teleport to="body" :disabled="wide">
   <Transition name="study-shift">
    <aside v-if="target" ref="panel" class="reschedule-drawer" :class="{'shift-overlay':!wide,'batch-drawer':batch}" role="dialog" :aria-modal="!wide" :aria-label="editingDuration?'调整补学时长':title">
     <CatchupDurationEditor v-if="batch&&editingDuration" :targets="batchTargets" :estimates="estimates" @cancel="finishDuration()" @save="finishDuration"/>
     <template v-else>
     <header><strong><CalendarClock :size="18"/>{{ batch?'补学安排预览':'顺延预览' }}</strong><button class="icon-button" aria-label="关闭顺延预览" :disabled="saving" @click="close"><X :size="19"/></button></header>
     <div class="shift-body">
      <BatchCatchupPanel v-if="batch" ref="batchPanel" :targets="batchTargets" v-model:start="start" v-model:rest="useRest" v-model:extra="extraEnabled" v-model:cap="extraCap" :estimates="estimates" :preview="preview" :loading="loading" :saving="saving" @select="close" @edit="editingDuration=true" @pending="extraPending=$event">
       <template #scope><RescheduleScopePicker :set-id="setId" :joint="joint" :selected="additionalSets" :disabled="saving" @toggle="toggleScope" @select="changeScope"/></template>
       <template #sets><RescheduleSetChanges v-if="joint&&preview?.can_apply" :preview="preview"/></template>
      </BatchCatchupPanel>
      <template v-else><h2>{{ title }}</h2><p class="shift-subject">{{ target.title }}<template v-if="target.subject"> · {{ target.subject }}</template></p>
      <fieldset :disabled="saving"><label for="reschedule-start">{{ single?'从哪天开始找空档':'恢复学习日期' }}</label>
       <div class="shift-date"><input id="reschedule-start" v-model="start" type="date" required :min="target.today"><button class="button secondary" :aria-pressed="start===target.today" @click="start=target.today">今天</button><button class="button secondary" :aria-pressed="start===addDays(target.today,1)" @click="start=addDays(target.today,1)">明天</button></div>
       <RescheduleScopePicker :set-id="setId" :joint="joint" :selected="additionalSets" :disabled="saving" @toggle="toggleScope" @select="changeScope"/>
       <details data-disclosure="inline" v-if="single" class="shift-options"><summary><Clock3 :size="16" aria-hidden="true" class="disclosure-icon"/>调整本次补学时长</summary><label>预计还需（分钟）<input v-model.number="remaining" type="number" min="1" max="1440" :placeholder="target.minutes?String(target.minutes):'填写分钟数'"></label></details>
       <div v-else-if="scopeCount>1" class="shift-options"><button type="button" class="disclosure-control" :aria-expanded="rangeOpen" @click="toggleRange">{{ rangeOpen?'恢复全部课程':'调整本次复习范围' }}</button><label v-if="rangeOpen">从这节课起安排前几项<input v-model.number="count" type="number" min="1" :max="scopeCount"></label><small>本段共 {{ scopeCount }} 项，所选范围以外的课程保留原日期。</small></div>
      </fieldset></template>
      <p v-if="!selection" role="status">{{ joint&&!additionalSets.length?'选择至少一个其他学习集，或关闭开关仅顺延当前学习集。':'请选择今天或以后的日期，并填写有效的范围或时长。' }}</p>
      <p v-if="loading&&!batch" role="status">正在核对空档和学习量…</p>
      <p v-if="error" class="workspace-error" role="alert">{{ error }} <button v-if="!loaded" class="text-link" :disabled="saving" @click="refresh()">重新预览</button></p>
      <template v-if="preview&&!batch">
       <RescheduleSetChanges v-if="preview.can_apply" :preview="preview"/>
       <div v-if="preview.reason" class="shift-conflict" role="status"><strong v-if="preview.available_minutes!==null && preview.needed_minutes>preview.available_minutes">还差 {{ preview.needed_minutes-preview.available_minutes }} 分钟</strong><p>{{ preview.reason }}</p><small v-if="preview.available_minutes!==null">所选任务需要 {{ preview.needed_minutes }} 分钟 · 期限前可用 {{ preview.available_minutes }} 分钟</small></div>
       <div v-if="single&&first" class="shift-result"><div><span><small>原安排</small><b>{{ first.from_dates.map(label).join('、') }}</b></span><ArrowRight :size="18"/><span><small>补到</small><b>{{ label(first.to_date) }}</b></span></div><p><Clock3 :size="15"/>{{ first.start_time?first.start_time+' 开始 · 连续 '+first.minutes+' 分钟':'当日预留 '+first.minutes+' 分钟 · 具体时刻待定' }}</p></div>
       <section v-if="!single&&!batch&&preview.changes.length"><h3>课程日期变化</h3><div v-for="(c,i) in preview.changes" :key="i" class="shift-change"><strong>{{ c.title }}</strong><span>{{ c.from_dates.map(label).join('、') }} → {{ label(c.to_date) }}<template v-if="c.start_time"> · {{ c.start_time }}</template></span></div></section>
       <section v-if="shownLoads.length"><h3>每天的学习量</h3><div v-for="d in shownLoads" :key="d.date" class="shift-load"><div><span>{{ label(d.date) }}</span><b>{{ d.before }}<template v-if="d.after!==d.before"> → {{ d.after }}</template> 分钟</b></div><progress v-if="d.budget" :max="Math.max(d.budget,d.after)" :value="d.after" :aria-label="label(d.date)+' 学习量'"/><small v-if="d.budget!=null">{{ batch?'每日参考':'当日上限' }} {{ d.budget }} 分钟</small></div></section>
       <p class="shift-boundary"><template v-if="preview.boundary.date==='9999-12-31'"><CalendarClock :size="15"/>按原学习日顺延，时间不足时延后预计完成日期</template><template v-else><LockKeyhole :size="15"/>{{ preview.boundary.label }} · {{ label(preview.boundary.date) }} {{ preview.boundary.time==='00:00'?'全天':preview.boundary.time }}</template></p>
      </template>
     </div>
     <footer><small><strong>{{ joint?(additionalSets.length?'本次参与 '+(1+additionalSets.length)+' 个学习集':'等待选择学习集'):'只更新当前学习集' }}</strong><span>{{ batch?batchFooter:'确认后同步到每日任务和学习计划' }}</span></small><button class="button secondary" :disabled="saving" @click="close">取消</button><button class="button primary" :disabled="!preview?.can_apply||loaded!==signature||loading||saving||extraPending" @click="confirm"><Check :size="15"/>{{ saving?'正在保存…':joint&&additionalSets.length?'确认顺延 '+(1+additionalSets.length)+' 个学习集':batch?batchConfirmLabel:'确认顺延' }}</button></footer>
     </template>
    </aside>
   </Transition>
  </Teleport>
 </div>
</template>
<style src="../styles/task-reschedule.css"></style>
