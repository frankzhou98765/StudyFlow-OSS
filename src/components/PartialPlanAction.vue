<script setup lang="ts">
import {ref} from 'vue';
import {workspaceApi as api,type Processing,type Session} from '../workspaceApi';
import type {ProposalRecord} from '../learningProposal';
const props=defineProps<{job:Processing;sessionId:string}>();
const emit=defineEmits<{updated:[session:Session]}>();
const busy=ref(false),error=ref('');
async function open(){
  if(busy.value)return;
  busy.value=true;error.value='';
  try{
    const current=await api<Processing>('/operations/'+props.job.id);
    await api<ProposalRecord>('/operations/'+current.id+'/partial-plan','POST',{expected_revision:current.revision});
    emit('updated',await api<Session>('/onboarding/'+props.sessionId));
  }catch(e){error.value=(e as Error).message;}finally{busy.value=false;}
}
</script>
<template><div v-if="job.partial_plan">
  <button data-action="load" v-action-pending="busy" class="text-link action-control action-primary" :disabled="busy" @click="open">{{['queued','running'].includes(job.status)?'停止生成并预览':'预览'}}已完成的 {{job.partial_plan.ready}} / {{job.partial_plan.requested}} 天</button>
  <p v-if="error" role="alert">{{error}}</p>
</div></template>
