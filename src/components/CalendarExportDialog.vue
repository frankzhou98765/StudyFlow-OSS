<script setup lang="ts">
import ActionSurface from './ActionSurface.vue';
import {SlidersHorizontal} from 'lucide-vue-next';
import {accountHeaders} from '../accountState';
import { nextTick, ref } from 'vue';
import { Download, X } from 'lucide-vue-next';
import { useFocusTrap } from '../composables/useFocusTrap';
import { addDays } from '../calendar';
const props=defineProps<{setId:string;today:string;setName:string}>();
const emit=defineEmits<{close:[]}>();
const modal=ref<HTMLElement|null>(null),busy=ref(false),error=ref(''),notice=ref('');
const start=ref(props.today),end=ref(addDays(props.today,30)),tasks=ref(true),exams=ref(true),blocks=ref(true),alarm=ref(10);
const open=ref(true),scope=ref(props.setId?'set':'all');
function close(){if(!busy.value)open.value=false;}
const restoreFocus=useFocusTrap(open,modal,close);
function closed(){emit('close');void nextTick(restoreFocus);}
async function download(){
  if(busy.value)return;busy.value=true;error.value='';notice.value='';
  try{
    const query=new URLSearchParams({start:start.value,end:end.value,include_tasks:String(tasks.value),include_exams:String(exams.value),include_blocks:String(blocks.value),alarm_minutes:String(alarm.value)});
    if(props.setId&&scope.value==='set')query.set('set_id',props.setId);
    const response=await fetch('/api/v1/calendar/export?'+query,{headers:accountHeaders()});
    if(!response.ok){const body=await response.json();throw new Error(body.error?.message||'导出失败，请重试。');}
    const count=Number(response.headers.get('X-Event-Count'));
    if(!count){notice.value='所选范围没有可导出的考试或固定时段安排，请调整日期或学习集。';return;}
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download='知序学习安排-'+start.value+'.ics';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    notice.value='已导出 '+count+' 项安排。请导入系统日历，并检查通知设置和原有条目。';
  }catch(e){error.value=(e as Error).message;}
  finally{busy.value=false;}
}
</script>
<template>
  <Teleport to="body"><ActionSurface @after-leave="closed"><div v-if="open" class="modal-backdrop" @click.self="close"><section ref="modal" class="modal calendar-export-dialog" role="dialog" aria-modal="true" aria-label="导出学习日历">
    <button data-action="close" class="modal-close icon-button action-control action-icon" aria-label="关闭日历导出" :disabled="busy" @click="close"><X :size="18"/></button>
    <h2>导出日历</h2>
    <form @submit.prevent="download">
      <label>导出范围<select v-model="scope" :disabled="busy"><option v-if="setId" value="set">当前学习集 · {{ setName }}</option><option value="all">全部未归档学习集与个人安排</option></select></label>
      <label>文件格式<input value="iCalendar (.ics)" readonly></label>
      <details data-disclosure="section" v-fold class="dialog-options"><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>日期、内容与日历提示</summary>
      <div class="form-row"><label>导出开始日期<input data-action="date" v-model="start" type="date" required :disabled="busy"></label><label>导出结束日期<input data-action="date" v-model="end" type="date" :min="start" required :disabled="busy"></label></div>
      <fieldset class="reminder-export-types" :disabled="busy"><legend>导出内容</legend><label><input data-action="check" v-model="tasks" type="checkbox">有明确起止时间的未完成任务</label><label><input data-action="check" v-model="exams" type="checkbox">已确认日期的考试</label><label><input data-action="check" v-model="blocks" type="checkbox">有明确时段的学习安排</label></fieldset>
      <label>固定时段的日历提示<select data-action="pick" v-select-menu v-model.number="alarm" :disabled="busy"><option :value="-1">不附加提示</option><option :value="0">开始时</option><option :value="10">提前 10 分钟</option><option :value="30">提前 30 分钟</option><option :value="60">提前 1 小时</option></select></label></details>
      <p class="reminder-boundary">这是手动导出，不会自动同步。改期或取消后，请重新导出并检查、移除系统日历中的旧条目。全天考试的提醒时刻、提示音和实际通知由系统日历设置决定。</p>
      <p v-if="error" class="workspace-error" role="alert">{{ error }}</p><p v-if="notice" class="calendar-notice" role="status">{{ notice }}</p>
      <footer class="dialog-actions"><button type="button" class="button secondary" :disabled="busy" @click="close">取消</button><button class="button primary" :disabled="busy||(!tasks&&!exams&&!blocks)"><Download :size="15"/>{{ busy?'正在导出…':'下载 .ics 文件' }}</button></footer>
    </form>
  </section></div></ActionSurface></Teleport>
</template>
