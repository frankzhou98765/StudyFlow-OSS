<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue';
import {ArrowUpRight,BookOpen,ChevronDown,ChevronRight,Pencil,X} from 'lucide-vue-next';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {useTaskFocus} from '../composables/useTaskFocus';
import {useReminders} from '../composables/useReminders';
import {bootstrap,workspaceApi as api,WorkspaceApiError} from '../workspaceApi';
import {availabilityAt} from '../availability';
import {addDays,weekStart,beijingNow} from '../calendar';
import type {PlanOverview} from '../planQueries';

const {sets,goals,activeSet}=useLearningWorkspace(),focus=useTaskFocus(),reminders=useReminders();
const {settings:timer,session}=focus,{preferences}=reminders;
const budget=ref(0),loadedBudget=ref<number|null>(null),today=ref(beijingNow().day);
const editor=ref<HTMLDialogElement|null>(null),saving=ref(false),error=ref(''),notice=ref('');
async function loadBudget(){
  error.value='';
  try{const current=await bootstrap(false);loadedBudget.value=current.daily_budget;today.value=current.today;}
  catch(e){error.value=(e as Error).message;}
}
function editBudget(){if(loadedBudget.value!==null){budget.value=loadedBudget.value;error.value='';notice.value='';editor.value?.showModal();}}
async function saveBudget(){
  const requested=budget.value;
  if(loadedBudget.value===null)return;
  if(saving.value)return;
  saving.value=true;error.value='';notice.value='';
  try{
    for(let attempt=0;attempt<2;attempt++){
      const current=await bootstrap(false);
      if(current.daily_budget!==loadedBudget.value){
        loadedBudget.value=current.daily_budget;
        throw new Error('当前参考时间已改为 '+current.daily_budget+' 分钟。请核对后再次保存。');
      }
      try{
        const result=await api<{daily_budget:number}>('/settings/budget','PATCH',{
          daily_budget:requested,calendar_revision:current.calendar_revision,
        });
        loadedBudget.value=result.daily_budget;
        notice.value='每日参考时间已保存。';
        editor.value?.close();
        return;
      }catch(e){
        if(attempt||!(e instanceof WorkspaceApiError)||e.status!==409)throw e;
      }
    }
  }catch(e){error.value=(e as Error).message;}finally{saving.value=false;}
}

const plans=computed(()=>sets.value.filter(s=>!s.archived).flatMap(s=>{
  const id=s.official_goal_id===undefined?s.primary_goal_id:s.official_goal_id;
  return id?[{id,set:s.id,title:goals.value.find(g=>g.id===id)?.title||s.primary_goal_title||s.name}]:[];
}));
const chosen=ref(''),plan=computed(()=>plans.value.find(p=>p.id===chosen.value));
function planLabel(title:string) {
  const suffix = title.trim().match(/^(.+?)(?:（([^（）()]+)）|\(([^（）()]+)\))$/u);
  if (!suffix) return {name:title,detail:''};
  const detail = (suffix[2] || suffix[3]).trim().replace(/\s*·\s*/g,' · ')
    .replace(/(\d)年(\d+)月/g,'$1 年 $2 月').replace(/工作日(\d+)小时/g,'工作日 $1 小时');
  return {name:suffix[1].trim(),detail};
}
const selectedLabel=computed(()=>planLabel(plan.value?.title||''));
watch(plans,items=>{if(!items.some(p=>p.id===chosen.value))chosen.value=(items.find(p=>p.set===activeSet.value?.id)||items[0])?.id||'';},{immediate:true});
const overview=ref<PlanOverview|null>(null),planError=ref(''),retry=ref(0);
watch([chosen,retry],async ([id],_,cleanup)=>{
  let valid=true;cleanup(()=>{valid=false;});overview.value=null;planError.value='';
  if(!id||!plan.value)return;
  try{const result=await api<PlanOverview>('/goals/'+encodeURIComponent(id)+'/overview?set_id='+encodeURIComponent(plan.value.set));if(valid)overview.value=result;}
  catch(e){if(valid)planError.value=(e as Error).message;}
},{immediate:true});
const first=computed(()=>weekStart(today.value));
const week=computed(()=>Array.from('一二三四五六日',(label,i)=>{
  const date=addDays(first.value,i),minutes=overview.value?availabilityAt(overview.value.goal,date):null;
  return {date,label,minutes,value:minutes===null?'待定':minutes===0?'休息':String(minutes)};
}));
const shortDate=(date:string)=>Number(date.slice(5,7))+' 月 '+Number(date.slice(8))+' 日';
const reminderBusy=ref(false),reminderError=ref('');
async function toggleReminder(){
  if(reminderBusy.value)return;reminderBusy.value=true;reminderError.value='';
  try{await reminders.savePreference('enabled',!preferences.value.enabled);reminders.notify();}
  catch(e){reminderError.value=(e as Error).message;await reminders.sync();}
  finally{reminderBusy.value=false;}
}
onMounted(loadBudget);
</script>
<template>
  <section class="settings-card"><h3>计划与时间</h3>
    <div class="pref-row"><div><b>每日参考时间</b><p>用于比较不同学习目标的每日投入。</p></div><button class="button primary budget-value" :disabled="loadedBudget===null" aria-label="修改每日参考时间" @click="editBudget">{{ loadedBudget===null?'读取中':loadedBudget+' 分钟' }}<Pencil :size="14"/></button></div>
    <p v-if="error&&!editor?.open" role="alert">{{ error }} <button class="text-link" @click="loadBudget">重试</button></p><p v-if="notice" role="status">{{ notice }}</p>
    <div class="pref-row plan-choice">
      <div><b>计划可用时间</b><p>这份计划按下方时长安排任务。</p></div>
      <div v-if="plans.length" class="settings-plan-picker">
        <span class="plan-picker-face" aria-hidden="true">
          <BookOpen :size="16"/><span class="plan-picker-value">{{ selectedLabel.name }}<small v-if="selectedLabel.detail">{{ selectedLabel.detail }}</small></span><ChevronDown :size="14"/>
        </span>
        <select v-model="chosen" v-select-menu="planLabel" aria-label="选择学习计划" :title="plan?.title">
          <option v-for="item in plans" :key="item.id" :value="item.id">{{ item.title }}</option>
        </select>
      </div>
    </div>
    <p v-if="!plan" class="settings-empty">当前空间还没有可用的学习计划。<RouterLink to="/sets">选择学习集</RouterLink></p>
    <p v-else-if="planError" role="alert">{{ planError }} <button class="text-link" @click="retry++">重试</button></p>
    <p v-else-if="!overview" role="status">正在读取计划可用时间…</p>
    <div v-else class="settings-week"><div class="week-grid"><div v-for="day in week" :key="day.date" :aria-current="day.date===today?'date':undefined"><small>周{{ day.label }}</small><strong :class="{rest:!day.minutes}">{{ day.value }}</strong></div></div>
      <div class="week-footer"><span>{{ shortDate(first) }} – {{ shortDate(addDays(first,6)) }} · 分钟</span><RouterLink :to="{path:'/sets/'+plan.set+'/plan',query:{goal:plan.id,adjust:'1'}}">去计划调整<ArrowUpRight :size="13"/></RouterLink></div></div>
  </section>
  <section class="settings-card"><h3>专注与提醒</h3>
    <button class="pref-row pref-action" @click="focus.showPreferences"><b>专注计时器</b><span>{{ session?'查看当前计时':timer.mode==='pomodoro'?'专注 '+timer.focus_minutes+' 分钟 · 休息 '+timer.break_minutes+' 分钟':'计时器 · '+timer.focus_minutes+' 分钟' }}<ChevronRight :size="14"/></span></button>
    <div class="pref-row"><div><b>网页学习提醒</b><p>保持知序网页打开时生效。</p></div><button class="settings-switch" role="switch" aria-label="网页学习提醒" :aria-checked="preferences.enabled" :disabled="reminderBusy||!!reminders.syncError.value" @click="toggleReminder"><span/></button></div>
    <p v-if="reminderError||reminders.syncError.value" role="alert">{{ reminderError||reminders.syncError.value }}</p>
    <button class="settings-link" @click="reminders.show()">管理提醒规则<ChevronRight :size="14"/></button>
  </section>
  <dialog ref="editor" class="reference-editor" aria-labelledby="budget-title" @cancel="saving&&$event.preventDefault()"><form @submit.prevent="saveBudget">
    <header><h3 id="budget-title">每日参考时间</h3><button type="button" class="settings-glyph" aria-label="关闭参考时间" :disabled="saving" @click="editor?.close()"><X :size="18"/></button></header>
    <label>跨学习目标每日参考（分钟）<input v-model.number="budget" required type="number" min="1" max="1440" :disabled="saving"></label>
    <p>用于比较学习投入，计划按各日可用时间排期。</p><p v-if="error" role="alert">{{ error }}</p>
    <footer><button type="button" class="button secondary" :disabled="saving" @click="editor?.close()">取消</button><button class="button primary" :disabled="saving">保存参考时间</button></footer>
  </form></dialog>
</template>
