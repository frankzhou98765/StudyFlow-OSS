<script setup lang="ts">
import { RefreshCw, Square } from 'lucide-vue-next';
import FoldTransition from './FoldTransition.vue';
import {onMounted,onScopeDispose,ref} from 'vue';
import {LoaderCircle,ArrowUpRight} from 'lucide-vue-next';
import {workspaceApi as api,type Operation,type Session} from '../workspaceApi';
import PartialPlanAction from './PartialPlanAction.vue';
import LearningProposalCard from './LearningProposalCard.vue';
import ModelUsageSummary from './ModelUsageSummary.vue';
import AiProcessingCard from './AiProcessingCard.vue';
const props=defineProps<{sessionId:string;operationId:string;setId:string}>();
const emit=defineEmits<{open:[id:string];published:[]}>();
const child=ref<Session|null>(null),expanded=ref(false),readingDraft=ref(false);
async function showDraft(){
 if(expanded.value){expanded.value=false;return;}
 if(readingDraft.value)return;
 readingDraft.value=true;
 try{
  const value=await api<Session>('/onboarding/'+props.sessionId+'?set_id='+props.setId);
  if(disposed)return;
  child.value=value;
  if(value.learning_proposals?.length)expanded.value=true;
  else if(job.value?.status==='succeeded')emit('open',props.sessionId);
 }catch(e){if(!disposed)error.value=(e as Error).message;}
 finally{readingDraft.value=false;}
}
function updated(value:Session){child.value=value;emit('published');}
const job=ref<Operation|null>(null),error=ref(''),acting=ref(false);let disposed=false,timer:ReturnType<typeof setTimeout>|undefined;
const retrying=ref(false);
async function retryStatus(){
  if(retrying.value)return;
  retrying.value=true;
  clearTimeout(timer);
  try{await poll();}finally{retrying.value=false;}
}
async function poll(){
 try{const value=await api<Operation>('/operations/'+(job.value?.id||props.operationId));if(disposed)return;const finished=value.status==='succeeded'&&job.value?.status!=='succeeded';job.value=value;error.value='';if(finished)emit('published');if(['queued','running'].includes(value.status))timer=setTimeout(()=>void poll(),1000);}
 catch(e){if(!disposed)error.value=(e as Error).message;}
}
async function action(retry:boolean){
 if(!job.value||acting.value)return;acting.value=true;clearTimeout(timer);
 try{job.value=await api<Operation>('/operations/'+job.value.id+(retry?'/retry':'/cancel'),'POST',{expected_revision:job.value.revision});error.value='';if(retry)void poll();}
 catch(e){error.value=(e as Error).message;}
 finally{acting.value=false;}
}
onMounted(()=>void poll());onScopeDispose(()=>{disposed=true;clearTimeout(timer);});
</script>
<template>
 <section class="conversation-planning-request" aria-label="完整规划任务">
  <strong>完整学习规划草案</strong>
  <AiProcessingCard v-if="job?.processing_events?.length" :value="job"/>
  <p v-else role="status"><LoaderCircle v-if="job&&['queued','running'].includes(job.status)" class="chat-spinner" :size="14"/>{{ job?.status==='succeeded'?'草案已生成，核对内容后确认发布。':job?.status==='failed'?'生成未完成，成功部分已保存。':job?.status==='cancelled'?'生成已停止，原计划保留。':job?.progress?.label||'正在后台准备完整课程，当前对话可以继续使用。' }}</p>
  <PartialPlanAction v-if="job?.partial_plan&&!expanded" :job="job" :session-id="sessionId" @updated="value=>{updated(value);expanded=true;void poll();}"/>
  <progress v-if="job?.progress" :value="job.progress.done" :max="job.progress.total"></progress>
  <ModelUsageSummary v-if="!job?.processing_events?.length" :usage="job?.model_usage"/>
  <p v-if="job?.error||error" class="planning-request-error">{{ error||(typeof job?.error==='string'?job.error:job?.error?.message) }}</p>
  <div><button class="disclosure-control" :aria-expanded="expanded" :aria-busy="readingDraft" @click="showDraft">{{ expanded?'收起草案':readingDraft?'正在读取草案…':'查看进度与草案' }} <ArrowUpRight :size="13"/></button><button data-action="stop" v-action-pending="acting" v-if="job&&['queued','running'].includes(job.status)" class="text-link action-control action-outline" :disabled="acting" @click="action(false)"><Square class="action-symbol" :size="15" aria-hidden="true"/>停止生成</button><button data-action="load" v-action-pending="acting" v-if="job&&['failed','cancelled'].includes(job.status)" class="text-link action-control action-outline" :disabled="acting" @click="action(true)"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>从保存进度重试</button><button data-action="load" v-action-pending="retrying" v-if="error" class="text-link action-control action-outline" :disabled="retrying" @click="retryStatus"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取状态</button></div>
  <FoldTransition><div v-if="expanded&&child" class="origin-chat-draft"><LearningProposalCard v-for="proposal in child.learning_proposals||[]" :key="proposal.id" :proposal="proposal" :session-id="child.id" :set-id="setId" @updated="updated"/></div></FoldTransition>
 </section>
</template>
