<script setup lang="ts">
import {Layers3} from 'lucide-vue-next';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {LoaderCircle,Check,ChevronDown} from 'lucide-vue-next';
import type {Processing} from '../workspaceApi';
import GeneratedPlanPreview from './GeneratedPlanPreview.vue';
const props=defineProps<{value:Processing;historical?:boolean;attemptNumber?:number}>();
const now=ref(Date.now()/1000);let timer:ReturnType<typeof setInterval>|undefined;
const active=computed(()=>!props.historical&&['queued','running'].includes(props.value.status));
watch(active,v=>{if(timer)clearInterval(timer);now.value=Date.now()/1000;if(v)timer=setInterval(()=>now.value=Date.now()/1000,1000);},{immediate:true});
onBeforeUnmount(()=>{if(timer)clearInterval(timer);});
const events=computed(()=>props.value.processing_events||[]);
const current=computed(()=>[...events.value].reverse().find(e=>e.status==='running'));
const label=computed(()=>props.historical?'历史尝试'+(props.attemptNumber?' '+props.attemptNumber:'')+' · '+({failed:'未完成',cancelled:'已停止',succeeded:'已完成',queued:'当时等待处理',running:'当时处理中'}[props.value.status]||props.value.status):active.value?current.value?.title||'等待处理':props.value.processing_outcome==='waiting_user'?'等待你补充信息':props.value.processing_outcome==='awaiting_confirmation'?'方案已就绪，等待确认':props.value.status==='succeeded'?'处理完成':props.value.status==='cancelled'?'已停止，内容已保留':'处理未完成，可重试');
const duration=(start:number,end:number)=>{const seconds=Math.max(0,Math.floor(end-start));return seconds>=60?`${Math.floor(seconds/60)}分${seconds%60}秒`:`${seconds}秒`;};
const elapsed=computed(()=>props.value.processing_started_at?duration(props.value.processing_started_at,props.value.processing_finished_at||now.value):'');
const status=(s:string)=>({running:'进行中',succeeded:'已完成',failed:'未通过',cancelled:'已停止'}[s]||s);
</script>
<template>
 <details data-disclosure="section" v-fold class="ai-processing-card" :data-operation="value.id" :data-status="value.status" :data-historical="historical?'true':undefined">
  <summary><LoaderCircle v-if="active" class="processing-spinner" :size="14"/><Check v-else-if="value.status==='succeeded'" :size="14"/><span class="processing-label" :role="active?'status':undefined">{{ label }}<template v-if="value.progress"> · {{ value.progress.label }}</template></span><span v-if="elapsed" class="processing-time">{{ elapsed }}</span><ChevronDown :size="13" class="processing-chevron"/></summary>
  <p v-if="historical" class="processing-history-note">保留当时的处理步骤与用量。</p>
  <ol aria-label="实际处理步骤"><li v-for="event in events" :key="event.id" :data-state="event.status"><span>{{ event.title }}</span><small>{{ status(event.status) }} · {{ duration(event.started_at,event.ended_at||value.processing_finished_at||now) }}</small></li></ol>
  <ol v-if="value.validation_failures?.length" aria-label="方案校验详情" class="processing-validation"><li v-for="(failure,index) in value.validation_failures" :key="index"><strong>第 {{ failure.attempt }} 次校验</strong><small v-if="failure.window_start">{{ failure.window_start }} 起 {{ failure.window_days }} 天</small><p>{{ failure.message }}</p></li></ol>
  <p v-if="value.model_usage" class="processing-usage">模型请求 {{ value.model_usage.requests }} 次<span v-if="value.model_usage.usage_known"> · 已知输入 {{ value.model_usage.prompt_tokens }} / 输出 {{ value.model_usage.completion_tokens }} token</span><span v-if="value.model_usage.unknown_usage"> · {{ value.model_usage.unknown_usage }} 次用量待核对</span></p>
 </details>
 <GeneratedPlanPreview v-if="value.generated_plan&&!historical&&value.status!=='succeeded'" :operation-id="value.id"/>
 <details data-disclosure="section" v-fold v-if="value.planning_route && !historical" class="ai-processing-card">
   <summary><Layers3 :size="16" aria-hidden="true" class="disclosure-icon"/>全周期学习路线 · {{ value.planning_route.stages.length }} 个阶段</summary>
   <p class="processing-history-note">{{ value.planning_route.title }} · {{ value.planning_route.start }} 至 {{ value.planning_route.end }}</p>
   <ol aria-label="学习路线阶段"><li v-for="(stage,i) in value.planning_route.stages" :key="i"><strong>{{ stage.name }}</strong><p>{{ stage.focus }}</p></li></ol>
 </details>
</template>
<style scoped>
.processing-history-note{margin:0;padding:0 12px 8px;font-size:11px}
.ai-processing-card{max-width:100%;min-width:0;border:1px solid var(--border);border-radius:12px;color:var(--muted);font-size:12px;margin:10px 0 16px;background:var(--surface)}summary{display:flex;align-items:center;gap:8px;padding:10px 12px;cursor:pointer;list-style:none}summary::-webkit-details-marker{display:none}.processing-label{flex:1;overflow-wrap:anywhere}.processing-time{white-space:nowrap;font-variant-numeric:tabular-nums}.processing-chevron{flex-shrink:0}details[open] .processing-chevron{transform:rotate(180deg)}ol{margin:0;padding:0 14px 12px 32px;max-height:260px;overflow-y:auto}li{padding:5px 0;overflow-wrap:anywhere}li small{display:block;font-size:11px}li[data-state=running]{color:var(--text)}li[data-state=failed]{color:var(--danger,#b63232)}.processing-usage{font-size:11px;border-top:1px solid var(--border);padding:8px 12px;margin:0;overflow-wrap:anywhere}.processing-spinner{animation:processing-spin 1.2s linear infinite;flex-shrink:0}summary:focus-visible{outline:2px solid var(--accent,#4161eb);outline-offset:2px;border-radius:12px}@keyframes processing-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.processing-spinner{animation:none}}
</style>
