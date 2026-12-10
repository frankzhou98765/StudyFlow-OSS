<script setup lang="ts">
import {computed,onScopeDispose,ref,watch} from 'vue';
import {workspaceApi as api,type Operation} from '../workspaceApi';
import type {ProposalRecord} from '../learningProposal';

const props=defineProps<{sessionId:string;proposal:ProposalRecord}>();
const emit=defineEmits<{updated:[]}>();
const state=computed(()=>props.proposal.draft_review);
const busy=ref(false), error=ref('');
let timer:ReturnType<typeof setTimeout>|undefined, generation=0;
async function observe(id:string,token:number){
  try {
    const job=await api<Operation>('/operations/'+id);
    if(token!==generation)return;
    if(['queued','running'].includes(job.status)){
      timer=setTimeout(()=>void observe(id,token),1200);
    } else {
      busy.value=false;
      if(job.status!=='succeeded')error.value='这次复核已中断，可以继续查看草案。';
      emit('updated');
    }
  } catch(e){if(token===generation){busy.value=false;error.value=(e as Error).message;}}
}
watch(()=>[state.value?.operation_id,state.value?.status] as const,([id,status])=>{
  generation++;clearTimeout(timer);busy.value=false;
  if(id&&status==='running'){busy.value=true;void observe(id,generation);}
},{immediate:true});
onScopeDispose(()=>{generation++;clearTimeout(timer);});
async function review(){
  if(busy.value)return;
  busy.value=true;error.value='';
  try{
    const job=await api<Operation>('/onboarding/'+props.sessionId+'/learning-proposals/'+props.proposal.id+'/review',
      'POST',{expected_revision:props.proposal.revision});
    await observe(job.id,++generation);
  }catch(e){busy.value=false;error.value=(e as Error).message;}
}
</script>
<template>
  <div class="form-hint" aria-label="任务内容复核">
    <span v-if="busy" role="status">正在复核任务内容，可继续查看草案。</span>
    <span v-else-if="state?.total!==undefined" role="status">已复核 {{state.checked||0}} / {{state.total}} 项文字。{{state.status==='interrupted'?'本次复核中断。':''}}</span>
    <button data-action="load" v-action-pending="busy" v-if="!busy&&state?.status!=='complete'" class="text-link action-control action-primary" @click="review">{{state?'继续复核任务内容':'复核任务内容（可选）'}}</button>
    <p v-if="error" role="status">{{error}}</p>
    <ul v-if="state?.issues?.length"><li v-for="item in state.issues" :key="item.location+item.reason">{{item.location}} · {{item.needs_evidence?'需补充依据':'请修改'}} · {{item.reason}}<span v-if="item.suggestion">。建议改为「{{item.suggestion}}」</span></li></ul>
  </div>
</template>
