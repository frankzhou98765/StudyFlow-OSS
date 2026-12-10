<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue';
import {ArrowRight,Clock3,RotateCcw,ShieldCheck,X} from 'lucide-vue-next';
import {dismissSurface,showSurface} from '../disclosureMotion';
import type {Version} from '../types';
import type {PlanOverview} from '../planQueries';
import {workspaceApi} from '../workspaceApi';
import {writtenDate} from '../versionComparison';
import {slotLabel,effortLabel,type SavedSchedule} from '../versionSchedule';
const props=defineProps<{current:Version;target:Version;gid:string;setId:string}>();
const emit=defineEmits<{close:[];applied:[value:PlanOverview]}>();
const dialog=ref<HTMLDialogElement|null>(null),cancel=ref<HTMLButtonElement|null>(null);
const preview=shallowRef<SavedSchedule|null>(null),busy=ref(false),reading=ref(false),error=ref('');
const path='/goals/'+props.gid+'/versions/'+props.target.id;
const from=computed(()=>preview.value?.current||props.current);
let alive=true,opener:HTMLElement|null=null;
const samples=computed(()=>{
  const rows=preview.value?.rows||[];
  const simple=rows.find(t=>t.date&&!t.slots.some(s=>s.start_time));
  const timed=rows.find(t=>t.slots.length>1&&t.slots.some(s=>s.start_time))||rows.find(t=>t.slots.some(s=>s.start_time));
  const examples=[...new Set([simple,timed,...rows].filter(t=>t!=null))];
  return examples.slice(0,2);
});
async function read(){
  reading.value=true;error.value='';preview.value=null;
  try{const result=await workspaceApi<SavedSchedule>(path+'/schedule');if(alive)preview.value=result;}
  catch(e){if(alive)error.value=(e as Error).message;}
  finally{if(alive)reading.value=false;}
}
function close(){if(!busy.value)dismissSurface(dialog.value,()=>emit('close'),false);}
async function confirm(){
  if(!preview.value||busy.value)return;
  busy.value=true;error.value='';
  try {
    const value=await workspaceApi<PlanOverview>(path+'/switch','POST',{set_id:props.setId,expected_revision:preview.value.revision});
    if(alive)emit('applied',value);
  } catch(e){if(alive){error.value=(e as Error).message;preview.value=null;}}
  finally{if(alive)busy.value=false;}
}
onMounted(()=>{opener=document.activeElement as HTMLElement;showSurface(dialog.value!,false);cancel.value?.focus();void read();});
onBeforeUnmount(()=>{alive=false;dialog.value?.close();if(opener?.isConnected)opener.focus({preventScroll:true});});
</script>
<template>
  <dialog ref="dialog" class="vh-dialog vh-switch" aria-labelledby="vh-switch-title" aria-describedby="vh-switch-description" @cancel.prevent="close">
    <header class="vh-switch-head"><span class="vh-switch-icon"><RotateCcw :size="22"/></span><div>
      <h2 id="vh-switch-title">恢复到 V{{ target.number }}？</h2><p id="vh-switch-description">学习计划和日历将使用 V{{ target.number }} 保存的任务、日期和时段。</p></div>
      <button class="icon-button" aria-label="关闭确认框" :disabled="busy" @click="close"><X :size="18"/></button></header>
    <div class="vh-switch-body">
      <div class="vh-pair"><div><small>当前使用</small><b>V{{ from.number }}</b><span>截止 {{ writtenDate(from.end_date) }}</span></div>
        <ArrowRight :size="20"/><div><small>恢复后使用</small><b>V{{ target.number }}</b><span>截止 {{ writtenDate(target.end_date) }}</span></div></div>
      <p v-if="reading" role="status">正在读取原日程…</p>
      <p v-if="error" role="alert" class="workspace-error">{{ error }} <button class="text-link" @click="read">重新读取原日程</button></p>
      <template v-if="preview">
        <section class="vh-examples"><header><h3>V{{ target.number }} 的原日程示例</h3><small>共 {{ preview.rows.length }} 项任务</small></header>
          <div v-for="row in samples" :key="row.id" class="vh-example"><div><b>{{ row.title }}</b><small>{{ row.subject }}</small></div>
            <div><span v-for="(s,i) in row.slots" :key="i"><time>{{ writtenDate(s.date) }}</time> {{ slotLabel(s) }} · {{ effortLabel(s.minutes) }}</span>
              <span v-if="!row.slots.length">{{ row.date?writtenDate(row.date):'待安排' }} · {{ effortLabel(row.minutes) }}</span></div></div></section>
        <div v-if="preview.overdue" class="vh-past"><Clock3 :size="18"/><div><b>{{ preview.overdue }} 项未完成任务的原日期已过</b><p>这些任务会回到各自的原定日期，标记为「逾期」。</p></div></div>
        <p class="vh-facts"><ShieldCheck :size="17"/>保留你的打卡记录和实际学习时长。</p>
      </template>
    </div>
    <footer><button ref="cancel" class="button secondary" :disabled="busy" @click="close">取消</button>
      <button class="button vh-primary" :disabled="busy||!preview" @click="confirm"><RotateCcw :size="16"/>{{ busy?'正在恢复…':'恢复 V'+target.number+' 并设为当前计划' }}</button></footer>
  </dialog>
</template>
