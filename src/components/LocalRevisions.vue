<script setup lang="ts">
import { Plus, RefreshCw, Trash2 } from 'lucide-vue-next';
import {SquarePen, Info, List} from 'lucide-vue-next';
import ReadingDrawer from './ReadingDrawer.vue';
import {computed,ref,watch,onScopeDispose} from 'vue';
import {GitCompareArrows,LoaderCircle} from 'lucide-vue-next';
import {workspaceApi as api,type Session,type Stage} from '../workspaceApi';
import type {LocalRevision} from '../revisionTypes';
const props=defineProps<{session:Session;stages:Stage[];summaryDirty:boolean;stagesDirty:boolean;busy:boolean}>();
const emit=defineEmits<{applied:[session:Session];working:[value:boolean]}>();
const panel=ref<HTMLElement|null>(null);
const items=ref<LocalRevision[]>([]),selectedId=ref(''),loading=ref(false),working=ref(false),error=ref(''),notice=ref(''),acknowledge=ref(false);
const visibleChanges=ref(6),visibleDates=ref(8),manualInput=ref('');
const selected=computed(()=>items.value.find(r=>r.id===selectedId.value));
const published=computed(()=>!!props.session.goal_id||['completed','cancelled'].includes(props.session.status));
const dirtyBlocked=computed(()=>props.summaryDirty||props.stagesDirty&&!(selected.value?.origin==='manual'&&manualInput.value===JSON.stringify(props.stages)));
const canApply=computed(()=>!!selected.value?.can_apply&&!props.busy&&!working.value&&!loading.value&&!published.value&&!dirtyBlocked.value&&acknowledge.value);
let ticket=0;
function path(){return '/onboarding/'+encodeURIComponent(props.session.id)+'/local-revisions';}
async function load(){
 const current=++ticket,sid=props.session.id;loading.value=true;error.value='';acknowledge.value=false;
 try{const result=await api<LocalRevision[]>(path()+'?set_id='+encodeURIComponent(props.session.set_id));if(current!==ticket||sid!==props.session.id)return;items.value=result.reverse();if(!items.value.some(r=>r.id===selectedId.value))selectedId.value=items.value.find(r=>r.status==='pending')?.id||items.value[0]?.id||'';}
 catch(e){if(current===ticket)error.value=(e as Error).message;}
 finally{if(current===ticket)loading.value=false;}
}
watch(()=>[props.session.id,props.session.revision,props.session.outline?.content_hash],()=>{items.value=[];manualInput.value='';void load();},{immediate:true});
watch(selectedId,()=>{acknowledge.value=false;visibleChanges.value=6;visibleDates.value=8;});
watch(working,value=>emit('working',value),{flush:'sync'});
onScopeDispose(()=>{ticket++;emit('working',false);});
async function previewManual(){
 if(props.busy||working.value||props.summaryDirty||published.value)return;
 ticket++;loading.value=false;
 working.value=true;error.value='';notice.value='';
 const sid=props.session.id,revision=props.session.revision,input=JSON.stringify(props.stages);
 try{
  const previous=new Map((props.session.outline?.stages||[]).map(s=>[s.id,s]));
  const changes=props.stages.filter(s=>JSON.stringify(s)!==JSON.stringify(previous.get(s.id))).map(s=>({entity:'stage',id:s.id,op:'update',after:s,reason:'用户手动编辑任务后预览局部修改',basis_ids:['stage:'+s.id]}));
  if(!changes.length){notice.value='尚无任务修改。可以先展开下方任务编辑，修改名称、完成标准或预计投入。';return;}
  const data=await api<{context:{snapshot_id:string}}>('/onboarding/'+sid+'/revision-context?set_id='+encodeURIComponent(props.session.set_id));
  if(sid!==props.session.id||revision!==props.session.revision||input!==JSON.stringify(props.stages))throw Error('编辑内容已变化，请重新预览。');
  const item=await api<LocalRevision>(path(),'POST',{expected_revision:revision,set_id:props.session.set_id,snapshot_id:data.context.snapshot_id,origin:'manual',patch:{version:1,title:'手动任务修改',explanation:'预览当前编辑内容及可能连带改变的日期，确认后才更新待发布大纲。',changes}});
  if(sid!==props.session.id||revision!==props.session.revision)return;
  items.value=[item,...items.value.filter(r=>r.id!==item.id)];selectedId.value=item.id;manualInput.value=input;acknowledge.value=false;
  notice.value='预览已保存，尚未修改大纲。';
 }catch(e){error.value=(e as Error).message;}
 finally{working.value=false;panel.value?.scrollIntoView({block:'start',behavior:'smooth'});}
}
async function resolve(apply:boolean){
 const item=selected.value;if(!item||working.value||props.busy||apply&&!canApply.value)return;
 working.value=true;error.value='';notice.value='';const sid=props.session.id;
 try{
  const result=await api<Session>(path()+'/'+encodeURIComponent(item.id)+(apply?'/apply':'/reject'),'POST',{expected_revision:props.session.revision,set_id:props.session.set_id,preview_hash:item.preview_hash,acknowledge:true});
  if(sid!==props.session.id)return;
  if(apply){emit('applied',result);notice.value='修改已应用到新的大纲版本；确认发布后才进入学习计划与日历。';}
  else{notice.value='已放弃这条修订建议，原大纲保留。';await load();}
 }catch(e){error.value=(e as Error).message;}
 finally{working.value=false;acknowledge.value=false;}
}
const fieldLabels:Record<string,string>={name:'名称',title:'要求',outcome:'学习成果',acceptance:'完成标准',minutes:'预计分钟',kind:'活动类型',dependencies:'先修任务',dependency_gap_days:'先修完成后间隔（天）',module_id:'科目归属',course_node_id:'章节归属',requirement_ids:'关联要求',not_before:'最早开始日期',due_date:'最晚完成日期',parent_id:'上级目录',source_id:'资料来源',quote:'原文引用',current_stage_ids:'路线关联任务',estimated_minutes:'预计分钟合计',topics:'知识范围',requirements:'学习要求',baseline:'基础',priority:'优先级',start_date:'开始日期',end_date:'结束日期'};
function text(value:unknown){if(value===null||value===undefined||value==='')return '未设置';if(Array.isArray(value))return value.length?value.map(v=>typeof v==='object'?JSON.stringify(v):String(v)).join('、'):'无';if(typeof value==='object')return JSON.stringify(value);return ({learn:'知识学习',practice:'动手练习',review:'复习',normal:'普通',high:'优先',low:'稍后'} as Record<string,string>)[String(value)]||String(value);}
function dates(value:{date:string;minutes:number}[]){if(!value.length)return '暂无日期';return value.length===1?`${value[0].date} · ${value[0].minutes} 分钟`:`${value[0].date} — ${value[value.length-1].date} · ${value.length} 天 · ${value.reduce((n,d)=>n+d.minutes,0)} 分钟`;}
function status(value:string){return ({pending:'待核对',stale:'已失效',applied:'已应用到大纲',rejected:'已放弃'} as Record<string,string>)[value]||value;}
defineExpose({previewManual});
</script>
<template>
 <section ref="panel" class="panel local-revisions" aria-label="局部修正预览">
  <header><div><GitCompareArrows :size="19"/><h2>局部修正预览</h2></div><button data-action="load" v-action-pending="loading || working" class="text-link action-control action-outline" :disabled="loading||working||busy" @click="load"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>刷新修订建议</button></header>
  <p class="revision-muted">针对具体内容查看修改依据、工作量和连带改期，确认后生成新的待发布大纲版本。</p>
  <p v-if="published" class="revision-note">此计划已发布。需要改变正式安排时，可返回对话描述调整要求，由调整草案保留学习记录。</p>
  <p v-if="error" class="workspace-error" role="alert">{{ error }} <button data-action="load" v-action-pending="loading || working" class="text-link action-control action-outline" :disabled="loading||working" @click="load"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取</button></p>
  <p v-if="notice" role="status" class="revision-note">{{ notice }}</p>
  <p v-if="loading" role="status"><LoaderCircle class="spin" :size="15"/>正在读取修订建议…</p>
  <p v-else-if="!items.length" class="revision-muted">暂无局部修订建议。可在下方手动编辑任务，再点击「预览这些修改」。本页不会自动调用模型。</p>
  <template v-if="selected">
   <label class="revision-selector">修订记录<select data-action="pick" v-select-menu v-model="selectedId" :disabled="working"><option v-for="item in items" :key="item.id" :value="item.id">{{ item.patch.title }} · {{ status(item.status) }}</option></select></label>
   <div class="revision-title"><h3>{{ selected.patch.title }}</h3><span>{{ selected.origin==='simulation'?'模拟模型回复':'手动编辑' }} · {{ status(selected.status) }}</span></div>
   <p>{{ selected.patch.explanation }}</p>
   <p v-if="selected.origin==='simulation'" class="revision-note">以下为人工构造的模拟模型建议，不代表真实模型质量、官方要求或学习效果已经验证。</p>
   <p v-if="selected.status==='stale'" class="revision-note" role="status">目标、大纲、检查依据或日历已变化，旧预览不能应用，请根据当前内容重新准备修订。</p>
   <p v-if="dirtyBlocked" class="revision-note" role="status">有未保存或预览后又改变的编辑内容，请先核对，再重新预览。</p>
   <dl class="revision-totals"><div><dt>预计投入</dt><dd>{{ selected.before.period.total_minutes.toLocaleString() }} → {{ selected.after.period.total_minutes.toLocaleString() }} 分钟</dd></div><div><dt>任务数</dt><dd>{{ selected.before.period.task_count }} → {{ selected.after.period.task_count }} 项</dd></div><div><dt>建议时间缺口</dt><dd>{{ selected.before.period.shortage_minutes.toLocaleString() }} → {{ selected.after.period.shortage_minutes.toLocaleString() }} 分钟</dd></div></dl>
   <p v-if="!selected.after.period.can_schedule" class="revision-note">修订后仍不能完成排期：{{ selected.after.period.blocking_reason||'请核对日期与工作量' }}。应用只保存大纲，排期问题解决后才可发布。</p>
   <p v-else-if="selected.after.period.requires_overload" class="revision-note">修订后仍需占用缓冲或超出每日建议时间，单日最高 {{ selected.after.period.peak_daily_minutes }} 分钟。发布时仍需核对实际负荷。</p>
   <h3>内容差异（{{ selected.changes.length }} 项）</h3>
   <ol class="revision-changes"><li v-for="change in selected.changes.slice(0,visibleChanges)" :key="change.entity+change.id"><details data-disclosure="section" v-fold><summary><SquarePen :size="16" aria-hidden="true" class="disclosure-icon"/><span>{{ change.op==='add'?'新增':change.op==='remove'?'移除':'修改' }}{{ change.entity_label }}</span><strong>{{ change.label }}</strong><small v-if="change.derived">同步计算</small></summary><p>{{ change.reason }}</p><div class="revision-fields"><div v-for="field in change.fields" :key="field.field"><strong>{{ fieldLabels[field.field]||field.field }}</strong><div class="revision-field-values"><p><small>原来</small>{{ text(field.display_before??field.before) }}</p><p><small>修改后</small>{{ text(field.display_after??field.after) }}</p></div></div></div><details data-disclosure="inline" v-if="change.basis.length" class="revision-basis"><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/>查看修改依据（{{ change.basis.length }}）</summary><blockquote v-for="basis in change.basis" :key="basis.id"><strong>{{ basis.title }}</strong><small v-if="basis.origin==='simulation'">模拟评估</small><p>{{ basis.detail }}</p></blockquote></details></details></li></ol>
   <button data-action="more" v-if="selected.changes.length>visibleChanges" class="text-link action-control action-link" @click="visibleChanges+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看内容差异（{{ visibleChanges }} / {{ selected.changes.length }}）</button><small v-else-if="selected.changes.length>20" class="action-list-total" role="status">已显示全部 {{ selected.changes.length }} 项</small>
   <ReadingDrawer title="日期影响与连带改期" class="revision-dates"><template #trigger>日期影响（{{ selected.date_changes.length }} 项任务，含连带改期）</template><p class="revision-muted">以下根据当前日历重新计算。内容未修改的后续任务也可能改期。</p><ol><li v-for="entry in selected.date_changes.slice(0,visibleDates)" :key="entry.task_id"><strong>{{ entry.name }}</strong><small>{{ entry.direct?'本次修改任务':'连带改期' }}</small><p>原来：{{ dates(entry.before) }}</p><p>修改后：{{ dates(entry.after) }}</p><details data-disclosure="inline" v-fold><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>逐日分配依据</summary><p v-for="(days,label) in {原来:entry.before,修改后:entry.after}" :key="label">{{ label }}：{{ days.length?days.map(d=>`${d.date} ${d.minutes}分钟`).join('；'):'暂无安排' }}</p></details></li></ol><button data-action="more" v-if="selected.date_changes.length>visibleDates" class="text-link action-control action-link" @click="visibleDates+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看日期影响</button><small v-else-if="selected.date_changes.length>20" class="action-list-total" role="status">已显示全部 {{ selected.date_changes.length }} 项</small></ReadingDrawer>
   <p class="revision-muted">数值和结构校验不证明内容完整或预计投入合理。未涉及的目标、资料原文与时间设置保持原样，修改尚未写入正式计划。</p>
   <div v-if="selected.status==='pending'&&!published" class="revision-actions"><label><input data-action="check" v-model="acknowledge" type="checkbox" :disabled="busy||working||loading||dirtyBlocked">我已核对差异，确认将这些修改应用到待发布大纲</label><div><button data-action="save" v-action-pending="working || busy" class="button primary action-control action-primary" :disabled="!canApply" @click="resolve(true)"><LoaderCircle v-if="working" class="spin" :size="15"/>确认应用到大纲</button><button data-action="abandon" v-action-pending="working || busy" class="button secondary action-control action-caution" :disabled="working||busy" @click="resolve(false)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>放弃本次建议</button></div></div>
  </template>
 </section>
</template>
<style scoped>
.local-revisions .revision-selector,.local-revisions .revision-actions>label{flex-direction:row}.local-revisions .revision-actions input[type=checkbox]{flex-shrink:0}
.local-revisions{min-width:0;font-size:13px;line-height:1.8}.local-revisions header,.local-revisions header>div{display:flex;align-items:center;gap:10px}.local-revisions header{justify-content:space-between;flex-wrap:wrap}.local-revisions h2{font-size:18px;margin:0}.local-revisions h3{font-size:15px;margin:20px 0 10px}.revision-muted{color:var(--muted);overflow-wrap:anywhere}.revision-note{border-left:3px solid var(--accent-mint);padding-left:12px;color:var(--text-secondary);overflow-wrap:anywhere}.revision-selector{display:flex;align-items:center;gap:12px;margin:18px 0;flex-wrap:wrap}.revision-selector select{max-width:100%;flex:1;min-width:0;border:1px solid var(--border);border-radius:10px;padding:9px;background:var(--surface);color:var(--text)}.revision-title{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.revision-title h3{margin:0}.revision-title>span,.revision-changes summary>span{font-size:11px;background:var(--surface-muted);color:var(--muted);padding:2px 7px;border-radius:6px}.revision-totals{display:flex;flex-wrap:wrap;gap:18px 32px;margin:20px 0}.revision-totals dt{color:var(--muted);font-size:12px}.revision-totals dd{margin:4px 0 0;font-weight:600}.revision-changes,.revision-dates ol{list-style:none;padding:0;display:grid;gap:12px}.revision-changes>li,.revision-dates li{padding:14px;border:1px solid var(--border);border-radius:14px;min-width:0;overflow-wrap:anywhere}.local-revisions summary{cursor:pointer}.revision-changes summary>strong{margin-left:8px}.local-revisions small{color:var(--muted);font-size:11px;margin-left:8px}.revision-fields{display:grid;gap:12px;margin:14px 0}.revision-field-values{display:grid;grid-template-columns:1fr 1fr;gap:10px}.revision-field-values p{background:var(--surface-muted);border-radius:10px;padding:10px;margin:5px 0;white-space:pre-wrap;overflow-wrap:anywhere}.revision-field-values small{display:block;margin:0 0 4px}.revision-basis blockquote{margin:10px 0;padding-left:12px;border-left:3px solid var(--border)}.revision-basis p,.revision-dates p{margin:7px 0}.revision-dates{margin:24px 0}.revision-actions{border-top:1px solid var(--border);margin-top:22px;padding-top:18px}.revision-actions label{display:flex;align-items:flex-start;gap:8px}.revision-actions input{margin-top:6px;accent-color:var(--text)}.revision-actions>div{display:flex;gap:12px;flex-wrap:wrap;margin-top:14px}@media(max-width:600px){.revision-field-values{grid-template-columns:1fr}.local-revisions h2{font-size:16px}.revision-changes>li,.revision-dates li{padding:12px}}
</style>
