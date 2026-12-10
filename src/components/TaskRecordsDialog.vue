<script setup lang="ts">
import {ref,onMounted,onUnmounted} from 'vue';
import {X} from 'lucide-vue-next';
import {workspaceApi} from '../workspaceApi';
import TaskContent from './TaskContent.vue';
import SqliteExampleCard from './SqliteExampleCard.vue';
import {taskTitle} from '../taskSteps';
import type {TaskDetail} from '../planQueries';
const props=withDefaults(defineProps<{goalId:string;taskId:string;allowRecord?:boolean;detailView?:boolean}>(),{allowRecord:true}),emit=defineEmits<{close:[];record:[]}>();
const dialog=ref<HTMLDialogElement|null>(null),detail=ref<TaskDetail|null>(null),error=ref(''),busy=ref(false);
const raw=ref(false);
let alive=true;
async function read(){busy.value=true;error.value='';try{const value=await workspaceApi<TaskDetail>(`/goals/${props.goalId}/tasks/${props.taskId}${props.detailView?'':'?history=true'}`);if(alive)detail.value=value;}catch(e){if(alive)error.value=(e as Error).message;}finally{if(alive)busy.value=false;}}
onMounted(()=>{dialog.value?.showModal();void read();});onUnmounted(()=>{alive=false;});
</script>
<template>
 <dialog ref="dialog" class="task-record-dialog" aria-labelledby="task-record-heading" @close="emit('close')">
  <header><h2 id="task-record-heading">{{detailView?'任务详情':'打卡记录'}}</h2><button class="icon-button" :aria-label="detailView?'关闭任务详情':'关闭打卡记录'" @click="dialog?.close()"><X :size="18"/></button></header>
  <p v-if="busy" role="status">正在读取记录…</p><p v-if="error" role="alert">{{ error }} <button @click="read">重新读取</button></p>
  <template v-if="detail"><h3>{{ taskTitle(detail.task) }}</h3><p v-if="detail.task.subject||detail.allocations.length">{{ detail.task.subject }}<template v-for="a in detail.allocations" :key="a.id"> · {{ a.date }}<template v-if="a.start_time&&a.end_time"> {{ a.start_time }}–{{ a.end_time }}</template></template></p><p>当前累计 {{ detail.task.actual_minutes }} 分钟 · {{ {done:'已完成',partial:'部分完成',pending:'未完成'}[detail.task.status] }}</p>
   <template v-if="detailView"><TaskContent :task="detail.task" v-model:raw="raw"/><SqliteExampleCard v-if="detail.task.exercise_example" :value="detail.task.exercise_example"/></template><template v-else><ul><li v-for="row in detail.checkins" :key="row.id"><span>{{ row.recorded_on||row.date }} · {{ {done:'已完成',partial:'部分完成',pending:'未完成'}[row.status] }} · 累计 {{ row.actual_minutes }} 分钟<template v-if="row.difficulty!=null"> · 当时评分 {{ row.difficulty }}/5</template></span><p>{{ row.note||'未填写文字反馈' }}</p></li></ul><p v-if="!detail.checkins?.length">还没有打卡记录。</p></template>
  </template>
  <button v-if="allowRecord" class="button primary" @click="dialog?.close();emit('record')">记录学习进度</button>
 </dialog>
</template>
<style scoped>
.task-record-dialog{width:min(560px,calc(100vw - 32px));max-height:85vh;padding:24px;border:1px solid var(--border);border-radius:18px;background:var(--surface);color:var(--text);margin:auto;overflow:auto}.task-record-dialog::backdrop{background:#0006}.task-record-dialog header{display:flex;align-items:center;justify-content:space-between;gap:12px}.task-record-dialog h2{font-size:20px}.task-record-dialog h3{font-size:16px;margin:16px 0}.task-record-dialog p,.task-record-dialog li{line-height:1.8;white-space:pre-wrap;overflow-wrap:anywhere}.task-record-dialog ul{padding:0;list-style:none;margin:20px 0}.task-record-dialog li{padding:12px 0;border-top:1px solid var(--border)}.task-record-dialog li>span{color:var(--muted);font-size:12px}
</style>
