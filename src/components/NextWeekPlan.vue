<script setup lang="ts">
import {selectionForSend} from '../personalModels';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
const workspace=useLearningWorkspace();
import {availabilityLabel} from '../availability';
import {computed,ref,watch,onScopeDispose} from 'vue';
import {useRouter} from 'vue-router';
import {workspaceApi as api} from '../workspaceApi';
import {proposalDate} from '../learningProposal';
import type {State} from '../types';
import type {LearningRoute} from '../learningProposal';
const props=defineProps<{state:Pick<State,'goal'|'revision'|'today'>&{learning_proposal?:LearningRoute;allocations?:State['allocations'];stages?:State['stages']};lastDate?:string}>(),router=useRouter(),busy=ref(false),error=ref(''),notice=ref('');
type Scope='week'|'month'|'stage'|'full'|'custom';
const scope=ref<Scope>('week'),monthMode=ref('rolling'),stageId=ref(''),end=ref(''),preview=ref<{start_date:string;end_date:string;days:number;clipped_to_deadline:boolean}|null>(null),previewBusy=ref(false);
const start=ref(''),days=ref(7),minutes=ref(props.state.goal.daily_minutes),replace=ref(false);
const defaultStart=computed(()=>{const p=props.state.learning_proposal;return [props.state.today,proposalDate(props.lastDate||(props.state.allocations||[]).map(a=>a.date).sort().at(-1)||props.state.goal.start_date,1),p?proposalDate(p.window_start,p.window_days):props.state.today].sort().at(-1)!;});
const body=computed(()=>({expected_revision:props.state.revision,scope:scope.value,start_date:start.value||null,end_date:scope.value==='custom'&&end.value?end.value:null,days:days.value,month_mode:monthMode.value,stage_id:stageId.value||null,daily_minutes:props.state.goal.weekday_minutes?null:minutes.value,replace_existing:replace.value}));
let revision=0,disposed=false;
watch(body,async value=>{const seq=++revision;preview.value=null;previewBusy.value=true;error.value='';try{const data=await api<NonNullable<typeof preview.value>>('/goals/'+props.state.goal.id+'/schedule-preview','POST',value);if(seq===revision&&!disposed)preview.value=data;}catch(e){if(seq===revision&&!disposed)error.value=(e as Error).message;}finally{if(seq===revision)previewBusy.value=false;}},{immediate:true});
onScopeDispose(()=>{disposed=true;revision++;});
async function generate(){if(busy.value||!preview.value||previewBusy.value)return;busy.value=true;error.value='';notice.value='';try{
 const request={...body.value,...(workspace.runtimeMode.value==='llm'?{model_selection:await selectionForSend()}:{})};
 const r=await api<{existing:boolean;session_id?:string;task_count?:number;start_date?:string;end_date?:string}>('/goals/'+props.state.goal.id+'/schedule','POST',request);
 if(r.existing)notice.value=r.start_date+' 至 '+r.end_date+' 已有 '+r.task_count+' 项安排，可以直接执行；需要更改时勾选替换预览。';
 else await router.push({path:'/sets/'+props.state.goal.study_set_id+'/chat',query:{session:r.session_id}});
}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
</script>
<template><section class="next-week-plan panel" aria-label="后续学习安排"><div><h3>按实际进度继续</h3><p>沿用完整路线，读取最近的任务与反馈。仅在点击时生成，确认后才保存。</p></div><label>规划范围<select v-model="scope" aria-label="规划范围"><option value="week">一周（推荐）</option><option value="month">一个月</option><option value="stage">一个阶段</option><option value="full">全周期每日安排</option><option value="custom">自定义日期</option></select></label><p v-if="preview" class="planning-range-preview" aria-label="生成范围">{{ preview.start_date }} 至 {{ preview.end_date }} · {{ preview.days }} 天<template v-if="scope!=='week'"> · 远期任务为预排，确认后整个范围进入日历</template><template v-if="preview.clipped_to_deadline"> · 已按目标期限确定结束日期</template></p><p v-else-if="previewBusy">正在核对范围…</p><details><summary>调整安排范围与可用时间</summary><label v-if="scope==='month'">月份方式<select v-model="monthMode" aria-label="月份方式"><option value="rolling">从开始日期起一个月</option><option value="calendar">开始日期所在自然月</option></select></label><label v-if="scope==='stage'">选择阶段<select v-model="stageId" aria-label="选择阶段"><option value="">按接续日期选择阶段</option><option v-for="phase in state.stages||[]" :key="phase.id" :value="phase.id">{{ phase.name }}</option></select></label><div class="proposal-edit-grid"><label>开始日期<input v-model="start" type="date" :min="state.today" :placeholder="defaultStart"></label><label v-if="scope==='custom'">安排天数<input v-model.number="days" type="number" min="1"></label><label v-if="scope==='custom'">结束日期（可选）<input v-model="end" type="date" :min="start||defaultStart"></label><p v-if="state.goal.weekday_minutes">{{ availabilityLabel(state.goal) }}。需要更改时请在对话中说明。</p><label v-else>每日分钟<input v-model.number="minutes" type="number" min="1" max="1440"></label></div><p>较长范围按日期分段准备，保留已完成进度；停止或失败后可从断点继续，完整方案统一确认。</p><label><input v-model="replace" type="checkbox">已有安排时生成替换预览（保留学习记录）</label></details><p v-if="notice" role="status">{{ notice }}</p><p v-if="error" role="alert" class="workspace-error">{{ error }}</p><button class="button primary" :disabled="busy||previewBusy||!preview" @click="generate">{{ busy?'正在准备…':scope==='week'?'制定下一周计划':'制定这段时间的计划' }}</button></section></template>
<style scoped>.next-week-plan{padding:24px;margin:20px 0;display:grid;gap:12px}.next-week-plan h3,.next-week-plan p{margin:0}.next-week-plan p{color:var(--muted)}.next-week-plan select,.next-week-plan input:not([type=checkbox]){display:block;padding:10px;background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:8px;width:100%}.next-week-plan label{display:block;margin:12px 0}.next-week-plan button{justify-self:start}.next-week-plan summary{cursor:pointer}</style>
