<script setup lang="ts">
import ActionSurface from './ActionSurface.vue';
import { Check, Trash2, Undo2 } from 'lucide-vue-next';
import { computed, ref, watch } from 'vue';
import { Bell, Plus, RefreshCw, Volume2, X } from 'lucide-vue-next';
import { useReminders } from '../composables/useReminders';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { useFocusTrap } from '../composables/useFocusTrap';
import { workspaceApi } from '../workspaceApi';
import { reminderDate, type ReminderFields, type ReminderRule, type ReminderSource, type ReminderList } from '../reminders';
const r=useReminders(),{open,preferences,audioReady,syncError}=r;
const {sets}=useLearningWorkspace();
const modal=ref<HTMLElement|null>(null),rules=ref<ReminderRule[]>([]),sources=ref<ReminderSource[]>([]);
const loading=ref(false),readFailed=ref(false),busy=ref(false),error=ref(''),notice=ref(''),editing=ref(false),editId=ref(''),editRevision=ref(1),cancelId=ref('');
const fields=ref<ReminderFields>(blank()),selected=ref(''),category=ref<'weekly'|'calendar'>('weekly');
const days=['一','二','三','四','五','六','日'];
const activeSets=computed(()=>sets.value.filter(s=>!s.archived));
const selectedSource=computed(()=>sources.value.find(s=>sourceKey(s)===selected.value));
let epoch=0;
function blank():ReminderFields{return {kind:'weekly',source_id:null,goal_id:null,set_id:null,title:'晚间学习',weekdays:[1,2,3,4,5],at_time:'19:00',advance_minutes:0,enabled:true};}
function sourceKey(s:ReminderSource){return s.kind+':'+(s.goal_id||'')+':'+s.source_id;}
function close(){if(!busy.value){open.value=false;++epoch;editing.value=false;}}
useFocusTrap(open,modal,close);
async function load(includeSources=true){
  const ticket=++epoch;loading.value=true;readFailed.value=false;error.value='';
  try{
    const [data,items]=await Promise.all([workspaceApi<ReminderList>('/reminders'),includeSources?workspaceApi<ReminderSource[]>('/reminder-sources'):Promise.resolve(sources.value)]);
    if(ticket!==epoch||!open.value)return;
    rules.value=data.rules;preferences.value=data.settings;sources.value=items;
    if(r.seed.value){newReminder(r.seed.value);r.seed.value=null;}
  }catch(e){if(ticket===epoch){readFailed.value=true;error.value=(e as Error).message;}}
  finally{if(ticket===epoch)loading.value=false;}
}
function newReminder(source?:ReminderSource){
  notice.value='';error.value='';cancelId.value='';editId.value='';editing.value=true;fields.value=blank();
  category.value=source?'calendar':'weekly';
  if(source){
    if(!sources.value.some(s=>sourceKey(s)===sourceKey(source)))sources.value.push(source);
    selected.value=sourceKey(source);chooseSource();
  }else selected.value='';
}
function chooseCategory(){
  const kind=category.value;fields.value=blank();selected.value='';
  if(kind==='calendar'){fields.value.kind='allocation';fields.value.title='';fields.value.advance_minutes=10;}
}
function chooseSource(){
  const s=selectedSource.value;if(!s)return;
  fields.value={...fields.value,kind:s.kind,source_id:s.source_id,goal_id:s.goal_id,set_id:s.set_id,title:s.title,
    weekdays:[],at_time:'09:00',advance_minutes:s.event_type==='exam'?1440:10};
}
function edit(rule:ReminderRule){
  category.value=rule.kind==='weekly'?'weekly':'calendar';editId.value=rule.id;editRevision.value=rule.revision;editing.value=true;error.value='';notice.value='';
  fields.value={kind:rule.kind,source_id:rule.source_id,goal_id:rule.goal_id,set_id:rule.set_id,title:rule.title,weekdays:[...rule.weekdays],at_time:rule.at_time,advance_minutes:rule.advance_minutes,enabled:rule.enabled};
  selected.value=rule.kind+':'+(rule.goal_id||'')+':'+rule.source_id;
}
async function mutate(action:()=>Promise<void>){
  if(busy.value)return;busy.value=true;error.value='';notice.value='';
  try{await action();r.notify();await load(false);}
  catch(e){error.value=(e as Error).message;}
  finally{busy.value=false;}
}
async function save(){
  await mutate(async()=>{
    if(category.value==='calendar'&&!fields.value.source_id)throw new Error('请先选择日历安排。');
    await workspaceApi('/reminders'+(editId.value?'/'+editId.value:''),editId.value?'PATCH':'POST',{...fields.value,...(editId.value?{expected_revision:editRevision.value}:{})});
    editing.value=false;notice.value='提醒已保存。网页保持打开时会检查到时提醒。';
  });
}
async function toggle(rule:ReminderRule){
  edit(rule);fields.value.enabled=!rule.enabled;
  await save();
}
async function cancel(rule:ReminderRule){
  await mutate(async()=>{await workspaceApi('/reminders/'+rule.id+'/cancel','POST',{expected_revision:rule.revision});cancelId.value='';notice.value='提醒已取消，日历安排保留。';});
}
async function setPreference(key:'enabled'|'sound',value:boolean){
  await mutate(async()=>{
    if(key==='sound'&&value)await r.activateSound();
    await r.savePreference(key,value);
    notice.value=key==='sound'?'声音偏好已保存；每次重新打开网页需点击试音以启用本页声音。':'提醒开关已保存。';
  });
}
function preferenceChange(key:'enabled'|'sound',event:Event){
  const input=event.target as HTMLInputElement,value=input.checked;
  input.checked=preferences.value[key];
  void setPreference(key,value);
}
async function trial(){try{error.value='';await r.activateSound();}catch(e){error.value=(e as Error).message||'当前浏览器无法播放声音。';}}
function ruleDescription(rule:ReminderRule){
  if(rule.kind==='weekly')return '每周'+rule.weekdays.map(d=>days[d-1]).join('、')+' · '+rule.at_time;
  return (rule.kind==='allocation'?'任务':'日历事件')+' · '+(rule.advance_minutes?'提前 '+rule.advance_minutes+' 分钟':'准时提醒');
}
watch(open,value=>{if(value){editing.value=false;cancelId.value='';notice.value='';void load();}else ++epoch;});
</script>
<template>
  <Teleport to="body"><ActionSurface><div v-if="open" class="modal-backdrop" @click.self="close"><section ref="modal" class="modal reminder-center" role="dialog" aria-modal="true" aria-label="学习提醒">
    <button data-action="close" class="modal-close icon-button action-control action-icon" aria-label="关闭学习提醒" :disabled="busy" @click="close"><X :size="18"/></button>
    <div class="reminder-heading"><h2>学习提醒</h2></div>
    <p class="reminder-boundary">网页保持打开时提醒 · 北京时间。关闭网页后，请导出到系统日历并开启日历通知。</p>
    <div class="reminder-list-heading"><h3>网页内提醒</h3><span v-if="!loading&&!readFailed" :class="['reminder-status',{'enabled':preferences.enabled}]">{{ preferences.enabled?'已启用':'已关闭' }}</span></div>
    <div class="reminder-preferences">
      <label><input data-action="switch" type="checkbox" :checked="preferences.enabled" :disabled="busy||loading||readFailed" @change="preferenceChange('enabled',$event)">启用网页提醒</label>
      <label><input data-action="switch" type="checkbox" :checked="preferences.sound" :disabled="busy||loading||readFailed" @change="preferenceChange('sound',$event)">提示音</label>
      <button data-action="hear" v-action-pending="busy" class="action-control action-outline" :disabled="busy" @click="trial"><Volume2 :size="14"/>{{ audioReady?'再次试音':'试音 / 启用本页声音' }}</button>
    </div>
    <p v-if="preferences.sound&&!audioReady" class="reminder-hint">声音偏好已保存，点击试音后才能在本页播放。页面提示仍然有效。</p>
    <p v-if="syncError" class="reminder-hint">{{ syncError }}</p>
    <p v-if="notice" role="status" class="calendar-notice">{{ notice }}</p>
    <div v-if="error" class="workspace-error" role="alert">{{ error }} <button data-action="load" v-action-pending="loading" class="action-control action-outline" :disabled="busy" @click="load()"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新读取提醒</button></div>
    <p v-if="loading" role="status">正在读取提醒…</p>
    <template v-else-if="!readFailed">
      <form v-if="editing" class="reminder-editor" @submit.prevent="save">
        <h3>{{ editId?'编辑提醒':'添加提醒' }}</h3>
        <label>提醒类型<select data-action="pick" v-select-menu v-model="category" :disabled="!!editId||busy" @change="chooseCategory"><option value="weekly">每周固定学习时间</option><option value="calendar">任务、考试或学习时段</option></select></label>
        <template v-if="category==='weekly'">
          <label>提醒名称<input v-model="fields.title" maxlength="100" required :disabled="busy" placeholder="例如：晚间英语复习"></label>
          <label>关联学习集<select data-action="pick" v-select-menu v-model="fields.set_id" :disabled="busy"><option :value="null">不关联，打开当日日历</option><option v-for="set in activeSets" :key="set.id" :value="set.id">{{ set.name }}</option><option v-if="fields.set_id&&!activeSets.some(s=>s.id===fields.set_id)" :value="fields.set_id">原学习集已不可用</option></select></label>
          <fieldset class="reminder-weekdays" :disabled="busy"><legend>重复星期</legend><label v-for="(day,i) in days" :key="day"><input data-action="check" v-model="fields.weekdays" type="checkbox" :value="i+1"><span>{{ day }}</span></label></fieldset>
          <label>提醒时刻（北京时间）<input data-action="time" v-model="fields.at_time" type="time" required :disabled="busy"></label>
        </template>
        <template v-else>
          <label>日历安排<select data-action="pick" v-select-menu v-model="selected" required :disabled="busy||!!editId" @change="chooseSource"><option value="" disabled>选择有时刻的任务，或已确认日期的考试</option><option v-if="editId&&!selectedSource" :value="selected">{{ fields.title }} · 原安排</option><option v-for="source in sources" :key="sourceKey(source)" :value="sourceKey(source)">{{ source.date }} {{ source.start_time||'全天考试' }} · {{ source.title }} · {{ source.set_name }}</option></select></label>
          <p class="reminder-hint">没有时刻的任务，请先在日历中选择「移动安排」并填写起止时间。</p>
          <label>提前多久提醒<select data-action="pick" v-select-menu v-model.number="fields.advance_minutes" :disabled="busy"><option :value="0">准时</option><option :value="5">5 分钟</option><option :value="10">10 分钟</option><option :value="30">30 分钟</option><option :value="60">1 小时</option><option :value="1440">1 天</option><option :value="4320">3 天</option><option :value="10080">7 天</option></select></label>
          <template v-if="selectedSource&&!selectedSource.start_time&&selectedSource.event_type==='exam'"><label>考试当天提醒基准时刻<input data-action="time" v-model="fields.at_time" type="time" required :disabled="busy"></label><p class="reminder-hint">仅用于计算提醒时间，不修改考试时刻。例如基准 09:00、提前 1 天，即前一天 09:00 提醒。</p></template>
        </template>
        <label class="reminder-check"><input data-action="check" v-model="fields.enabled" type="checkbox" :disabled="busy">启用这条提醒</label>
        <div class="calendar-dialog-actions"><button data-action="return" class="button secondary action-control action-outline" type="button" :disabled="busy" @click="editing=false;error=''"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>返回列表</button><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="busy"><Check class="action-symbol" :size="15" aria-hidden="true"/>{{ busy?'正在保存…':'保存提醒' }}</button></div>
      </form>
      <template v-else>
        <div class="reminder-list-heading"><h3>我的提醒 <small>{{ rules.length }}</small></h3><div><button data-action="load" v-action-pending="loading" class="icon-button action-control action-icon" aria-label="刷新提醒列表" :disabled="busy" @click="load()"><RefreshCw :size="14"/></button><button data-action="form" class="button primary action-control action-outline" :disabled="busy" @click="newReminder()"><Plus :size="14"/>添加提醒</button></div></div>
        <div v-if="!rules.length" class="reminder-empty"><Bell :size="25"/><p>还没有提醒。</p><span>设置固定学习时间，或从日历安排中添加。</span></div>
        <article v-for="rule in rules" :key="rule.id" class="reminder-rule" :data-reminder-id="rule.id">
          <div><h3>{{ rule.title }} <small>{{ !rule.enabled?'已暂停':!rule.available?'安排已不可用':rule.next_at?'已启用':'暂无后续提醒' }}</small></h3><p>{{ ruleDescription(rule) }}</p><p v-if="rule.enabled&&rule.available&&rule.next_at">下次 {{ reminderDate(rule.next_at) }}</p><p v-else-if="!rule.available">原安排可能已完成、暂停或取消；提醒不会触发。</p></div>
          <div v-if="cancelId!==rule.id" class="reminder-row-actions"><button data-action="form" class="action-control action-outline" :disabled="busy" @click="edit(rule)">编辑</button><button data-action="switch" :aria-pressed="rule.enabled" class="action-control action-toggle" :disabled="busy" @click="toggle(rule)">{{ rule.enabled?'暂停':'启用' }}</button><button data-action="confirm" class="action-control action-caution" :disabled="busy" @click="cancelId=rule.id"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>取消</button></div>
          <div v-else class="reminder-row-actions"><span>确认取消？</span><button data-action="dismiss" class="action-control action-link" :disabled="busy" @click="cancelId=''"><X class="action-symbol" :size="15" aria-hidden="true"/>保留</button><button data-action="danger" v-action-pending="busy" class="action-control action-danger" :disabled="busy" @click="cancel(rule)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>确认取消</button></div>
        </article>
      </template>
    </template>
    <footer v-if="!editing" class="dialog-actions"><button class="button primary" :disabled="busy" @click="close">完成</button></footer>
  </section></div></ActionSurface></Teleport>
</template>
