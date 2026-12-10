<script setup lang="ts">
import { ChevronLeft, ChevronRight } from 'lucide-vue-next';
import FoldTransition from './FoldTransition.vue';
import {ref,watch} from 'vue';
import {workspaceApi as api} from '../workspaceApi';
import TaskPreviewRow from './TaskPreviewRow.vue';
const props=defineProps<{operationId:string}>();
type Draft={total:number;complete:number;offset:number;days:{date:string;ready:boolean;note:string;errors:string[];tasks:{ref:string;topic:string;subject:string;minutes:number|null;daily_task:string;completion_standard:string;errors:string[]}[]}[]};
const opened=ref(false),busy=ref(false),error=ref(''),data=ref<Draft|null>(null);
let requestNumber=0;
async function load(id:string,offset=0){
 if(busy.value)return;
 const current=++requestNumber;
 busy.value=true;error.value='';
 try{
  const result=await api<Draft>(`/operations/${id}/generated-days?offset=${offset}&limit=7`);
  if(current===requestNumber)data.value=result;
 }catch(e){if(current===requestNumber)error.value=(e as Error).message;}
 finally{if(current===requestNumber)busy.value=false;}
}
function toggle(){
 opened.value=!opened.value;
 if(opened.value)void load(props.operationId);
}
watch(()=>props.operationId,()=>{requestNumber++;opened.value=false;busy.value=false;data.value=null;error.value='';});
</script>
<template>
 <section class="generated-plan-preview" aria-label="已生成内容预览">
  <button type="button" class="disclosure-control" :aria-expanded="opened" @click="toggle">{{opened?'收起已生成内容':'查看已生成内容'}}</button>
  <FoldTransition><div v-if="opened">
   <p v-if="error" role="alert">{{error}}</p>
   <template v-if="data">
    <p>{{data.complete}} / {{data.total}} 个日期已完整生成。这里只查看草稿，确认计划后才会加入每日任务。</p>
    <nav aria-label="已生成内容翻页"><button data-action="page" class="action-control action-outline" :disabled="busy||data.offset===0" @click="load(operationId,Math.max(0,data.offset-7))"><ChevronLeft class="action-symbol" :size="15" aria-hidden="true"/>上一段日期</button><span>第 {{data.offset+1}}–{{Math.min(data.offset+7,data.total)}} 天</span><button data-action="page" class="action-control action-outline" :disabled="busy||data.offset+7>=data.total" @click="load(operationId,data.offset+7)"><ChevronRight class="action-symbol" :size="15" aria-hidden="true"/>下一段日期</button></nav>
    <article v-for="day in data.days" :key="day.date">
     <h4>{{day.date}} · {{day.ready?'已完整生成':'待补齐或核对'}}</h4>
     <div v-for="task in day.tasks" :key="task.ref">
      <TaskPreviewRow :task="{title:task.topic,description:task.daily_task,completion_standard:task.completion_standard,minutes:task.minutes||0,proposal_block:true}" :context="task.subject"/>
      <p v-if="task.errors.length" class="draft-warning">{{task.errors.join(' ')}}</p>
     </div>
     <p v-if="day.note">{{day.note}}</p><p v-if="day.errors.length" class="draft-warning">{{day.errors.join(' ')}}</p>
     <p v-if="!day.ready&&!day.tasks.length">尚未收到当天完整安排。</p>
    </article>
   </template>
   <p v-if="busy" role="status">正在读取已保存内容…</p>
  </div></FoldTransition>
 </section>
</template>
<style scoped>
.generated-plan-preview{margin:12px 0}.generated-plan-preview nav{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.generated-plan-preview article{padding:12px 0;border-bottom:1px solid var(--border)}.generated-plan-preview h4{margin:0 0 10px}.draft-warning{color:var(--warning,#946519)}
</style>
