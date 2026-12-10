<script setup lang="ts">
import {computed, nextTick, onMounted, ref, shallowRef, watch} from 'vue';
import {CalendarClock, CalendarRange, Check, ChevronRight, Clock3, Globe2, LockKeyhole, Repeat2, X} from 'lucide-vue-next';
import ActionSurface from './ActionSurface.vue';
import CalendarTimePreview from './CalendarTimePreview.vue';
import WeeklyTimeEditor from './WeeklyTimeEditor.vue';
import {useFocusTrap} from '../composables/useFocusTrap';
import {addDays, dateLabel, weekStart} from '../calendar';
import {blankRow, changedCount, dayLabel, draftError, toDraft, toPreferences, type PreferenceRecord, type TimeDraft, type TimePreview} from '../calendarTime';
import {userStorage} from '../userStorage';
import {publishTaskActivity} from '../taskActivity';
import {workspaceApi as api, WorkspaceApiError} from '../workspaceApi';
import '../styles/calendar-time.css';

const props=defineProps<{setId:string;start:string;end:string;today:string;singleDay?:boolean}>();
const emit=defineEmits<{close:[];saved:[]}>();
type Tab='tasks'|'week';
type RangeChoice='today'|'week'|'custom';
const weekEnd=addDays(weekStart(props.today),6);
const first=ref(props.start<props.today?props.today:props.start);
const last=ref(props.end<first.value?first.value:props.end);
function identifyRange():RangeChoice {
  if(first.value===props.today&&last.value===props.today)return 'today';
  if(first.value===props.today&&last.value===weekEnd)return 'week';
  return 'custom';
}
const choice=ref<RangeChoice>(identifyRange());
const choices=[{id:'today',label:'今天',detail:dateLabel(props.today,true)},{id:'week',label:'本周剩余',detail:dateLabel(props.today)+'至'+dateLabel(weekEnd)},{id:'custom',label:'自选日期',detail:'选择一天或连续几天'}] as const;
function selectRange(id:RangeChoice){
  choice.value=id;
  if(id!=='custom'){first.value=props.today;last.value=id==='week'?weekEnd:props.today;}
  error.value='';
}
const modal=ref<HTMLElement|null>(null),panel=ref<HTMLElement|null>(null),heading=ref<HTMLElement|null>(null);
const editor=ref<InstanceType<typeof WeeklyTimeEditor>|null>(null);
const open=ref(true),tab=ref<Tab>('tasks'),loading=ref(true),writing=ref(false),reading=ref(false);
const remote=shallowRef<PreferenceRecord|null>(null);
const draft=ref<TimeDraft>({rows:[],block:90,gap:10,reserve:'',automatic:false});
const editRevision=ref(0),suggested=ref(false),conflict=ref(false),error=ref(''),notice=ref('');
const result=shallowRef<TimePreview|null>(null),readError=ref(''),retry=ref(0);
const savedRows=computed(()=>remote.value?toDraft(remote.value.preferences).rows:[]);
const invalid=computed(()=>draftError(draft.value));
const badDate=computed(()=>!first.value||!last.value||first.value<props.today||last.value<first.value);
const count=computed(()=>result.value?changedCount(result.value.changes):0);
const saveLabel=computed(()=>!draft.value.automatic?'保存空闲时间':remote.value?.preferences.auto_schedule?'保存并更新自动安排':'保存并开启自动安排');
const draftKey='zhixu.calendar.time-draft.'+props.setId+(props.singleDay?'.'+props.start:'');
let applyKey='', lastSaveBody='', saveKey='';

function editFrom(record:PreferenceRecord){
  const windows=record.suggested_windows?.length?record.suggested_windows:record.preferences.windows;
  suggested.value=!!record.suggested_windows?.length;
  draft.value=toDraft({...record.preferences,windows});
  if(!windows.length)draft.value.rows.push(blankRow());
  editRevision.value=record.revision;
}
function restoreDraft(record:PreferenceRecord){
  // Read the old preference-only draft too. Browser storage can be unavailable or incomplete.
  try{
    const raw=userStorage.getItem(draftKey);if(!raw)return;
    const item=JSON.parse(raw);
    if(item.revision!==record.revision)return;
    const restored:TimeDraft=item.editor??toDraft(item.preferences);
    if(!Array.isArray(restored.rows)||!restored.rows.every(r=>Array.isArray(r.days)&&r.days.every(n=>Number.isInteger(n)&&n>=1&&n<=7)&&typeof r.start==='string'&&typeof r.end==='string'))return;
    if((item.origin===props.start+'/'+props.end||!item.origin)&&item.start>=props.today&&item.end>=item.start){
      first.value=item.start;last.value=item.end;
      choice.value=item.choice==='custom'?'custom':identifyRange();
    }
    draft.value=restored;
    tab.value=item.tab==='tasks'&&record.preferences.windows.length?'tasks':'week';
    suggested.value=!!item.suggested;
  }catch{ /* Use the server preferences when a local draft cannot be read. */ }
}
watch([first,last,choice,tab,draft],()=>{
  if(loading.value||writing.value||!open.value||!editRevision.value)return;
  try{userStorage.setItem(draftKey,JSON.stringify({revision:editRevision.value,origin:props.start+'/'+props.end,start:first.value,end:last.value,
    choice:choice.value,tab:tab.value,editor:draft.value,suggested:suggested.value}));}catch{ /* Editing also works without browser storage. */ }
},{deep:true,flush:'sync'});
function clearDraft(){try{userStorage.removeItem(draftKey);}catch{ /* Storage is optional. */ }}
function close(){if(!writing.value){open.value=false;clearDraft();}}
const restoreFocus=useFocusTrap(open,modal,close,()=>heading.value);
function closed(){emit('close');void nextTick(restoreFocus);}
async function load(restore=true){
  loading.value=true;error.value='';conflict.value=false;
  try{
    const record=await api<PreferenceRecord>('/calendar/time-preferences');
    if(!open.value)return;
    remote.value=record;editFrom(record);tab.value=record.preferences.windows.length&&restore?'tasks':'week';
    if(restore)restoreDraft(record);else clearDraft();
  }catch(e){error.value=(e as Error).message;}
  finally{loading.value=false;}
}
onMounted(()=>load());
function selectTab(next:Tab){
  if(tab.value===next)return;
  tab.value=next;error.value='';notice.value='';
}
watch(tab,async next=>{await nextTick();if(panel.value)panel.value.scrollTop=0;modal.value?.querySelector<HTMLElement>('#clock-tab-'+next)?.focus({preventScroll:true});});
async function editWeek(reserve=false){selectTab('week');await nextTick();if(reserve)await editor.value?.focusReserve();}
function tabKeys(e:KeyboardEvent){
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
  e.preventDefault();selectTab(e.key==='Home'?'tasks':e.key==='End'?'week':tab.value==='tasks'?'week':'tasks');
}

// A response may arrive after the user picked another date or left the dialog.
watch([open,loading,first,last,tab,retry],(_,__,onCleanup)=>{
  let current=true;
  result.value=null;readError.value='';reading.value=false;
  if(!open.value||loading.value||!remote.value||tab.value!=='tasks'||badDate.value||!savedRows.value.length)return;
  const query=new URLSearchParams({start:first.value,end:last.value});
  if(props.setId)query.set('set_id',props.setId);
  reading.value=true;
  const timer=setTimeout(async()=>{
    try{
      const data=await api<PreferenceRecord & {preview:TimePreview|null}>('/calendar/times/preview?'+query);
      if(!current)return;
      if(data.revision!==remote.value?.revision){
        const clean=remote.value&&JSON.stringify(draft.value)===JSON.stringify(toDraft(remote.value.preferences));
        remote.value={preferences:data.preferences,revision:data.revision};
        if(clean)editFrom(data);
        notice.value='空闲时间已更新，请核对最新预览。';
      }
      result.value=data.preview;applyKey=crypto.randomUUID();
    }catch(e){if(current)readError.value=(e as Error).message;}
    finally{if(current)reading.value=false;}
  },100);
  onCleanup(()=>{current=false;clearTimeout(timer);});
},{flush:'sync'});

async function save(){
  if(writing.value||invalid.value||!remote.value)return;
  const body={expected_revision:editRevision.value,preferences:toPreferences(draft.value)};
  const signature=JSON.stringify(body);
  if(signature!==lastSaveBody){lastSaveBody=signature;saveKey=crypto.randomUUID();}
  writing.value=true;error.value='';conflict.value=false;
  try{
    const latest=await api<PreferenceRecord>('/calendar/time-preferences','PATCH',body,saveKey);
    remote.value=latest;editFrom(latest);clearDraft();
    tab.value='tasks';notice.value=latest.preferences.auto_schedule?'已保存空闲时间并启用自动安排':'空闲时间已保存';
    publishTaskActivity();emit('saved');
  }catch(e){error.value=(e as Error).message;conflict.value=e instanceof WorkspaceApiError&&e.status===409;}
  finally{writing.value=false;}
}
async function apply(){
  const p=result.value;
  if(!p?.can_apply||!remote.value||writing.value||reading.value)return;
  writing.value=true;error.value='';notice.value='';
  try{
    await api('/calendar/times/apply','POST',{start:first.value,end:last.value,set_id:props.setId||null,preferences:remote.value.preferences,
      content_hash:p.content_hash,calendar_revision:p.calendar_revision,preference_revision:p.preference_revision,confirmed:true},applyKey);
    open.value=false;clearDraft();publishTaskActivity();emit('saved');
  }catch(e){
    if(e instanceof WorkspaceApiError&&e.status===409){notice.value='日历或空闲时间已变化，请核对更新后的预览再确认。';retry.value++;}
    else error.value=(e as Error).message;
  }finally{writing.value=false;}
}
</script>
<template>
  <Teleport to="body"><ActionSurface @after-leave="closed"><div v-if="open" class="modal-backdrop ct-backdrop" @click.self="close">
    <section ref="modal" class="modal time-scheduler" role="dialog" aria-modal="true" aria-labelledby="clock-title">
      <header class="ct-heading"><div><span class="ct-mark"><CalendarClock :size="24"/></span><h2 id="clock-title" ref="heading" tabindex="-1">安排学习时间</h2></div>
        <div><span class="ct-zone"><Globe2 :size="15"/>北京时间</span><button data-action="close" class="ct-close" aria-label="关闭安排学习时间" :disabled="writing" @click="close"><X :size="18"/></button></div>
      </header>
      <nav class="ct-tabs" role="tablist" aria-label="安排学习时间" @keydown="tabKeys">
        <button id="clock-tab-tasks" role="tab" aria-controls="clock-panel" :aria-selected="tab==='tasks'" :tabindex="tab==='tasks'?0:-1" :disabled="loading||writing" @click="selectTab('tasks')"><CalendarRange :size="16"/>安排任务</button>
        <button id="clock-tab-week" role="tab" aria-controls="clock-panel" :aria-selected="tab==='week'" :tabindex="tab==='week'?0:-1" :disabled="loading||writing" @click="selectTab('week')"><Repeat2 :size="16"/>每周空闲时间</button>
      </nav>
      <div id="clock-panel" ref="panel" class="ct-panel" role="tabpanel" :aria-labelledby="'clock-tab-'+tab">
        <p v-if="loading" class="ct-state" role="status">正在读取空闲时间…</p>
        <fieldset v-else-if="remote" :disabled="writing">
          <WeeklyTimeEditor v-if="tab==='week'" ref="editor" v-model="draft" :first-use="!savedRows.length" :error="invalid" :suggested="suggested"/>
          <div v-else class="ct-schedule">
            <section class="ct-range"><h3>安排日期</h3>
              <div class="ct-choices"><button v-for="c in choices" :key="c.id" :aria-pressed="choice===c.id" @click="selectRange(c.id)"><i/><span><strong>{{c.label}}</strong><small>{{c.detail}}</small></span></button></div>
              <div v-if="choice==='custom'" class="ct-date-fields"><label>开始日期<input v-model="first" type="date" data-action="date" :min="today"></label><label>结束日期<input v-model="last" type="date" data-action="date" :min="first||today"></label></div>
              <div class="ct-saved"><div><h4>使用的空闲时间</h4><button class="ct-link" @click="editWeek()">修改<ChevronRight :size="14"/></button></div>
                <p v-if="!savedRows.length">尚未设置</p><p v-for="r in savedRows" :key="r.start+'-'+r.end"><span><Clock3 :size="13"/>{{dayLabel(r.days)}}</span><b>{{r.start}}–{{r.end}}</b></p>
              </div>
            </section>
            <CalendarTimePreview v-if="result" :preview="result" :windows="remote.preferences.windows" :multi="first!==last" @edit="editWeek"/>
            <section v-else class="ct-agenda"><h3>安排预览</h3><div class="ct-state" role="status">
              <template v-if="badDate">请选择今天起的有效日期，结束日期须在开始日期当天或之后。</template>
              <template v-else-if="!savedRows.length">先选一个空闲时段，就能查看任务安排。<button class="ct-link" @click="editWeek()">设置每周空闲时间</button></template>
              <template v-else-if="readError">{{readError}}<button class="ct-link" @click="retry++">重新预览</button></template>
              <template v-else>正在读取安排预览…</template>
            </div></section>
          </div>
        </fieldset>
        <div v-if="error" class="ct-error" role="alert">{{error}} <button v-if="!remote||conflict" class="ct-link" @click="load(!conflict)">读取最新设置</button></div>
      </div>
      <footer class="ct-footer"><p role="status"><component :is="tab==='week'?Repeat2:LockKeyhole" :size="15"/>{{tab==='week'?(draft.automatic?'保存后会自动安排今天起已有和新增的待排任务':'空闲时间按周重复，可随时修改'):(notice||'确认后写入日历，已固定时刻会保留')}}</p>
        <div><button class="button secondary" data-action="close" :disabled="writing" @click="close">取消</button>
          <button v-if="tab==='week'" key="save" data-action="save" v-action-pending="writing" class="button primary action-control action-primary" :disabled="loading||writing||!remote||!!invalid||(!savedRows.length&&!draft.rows.length)||conflict" @click="save"><Check :size="16"/>{{saveLabel}}</button>
          <button v-else key="apply" data-action="save" v-action-pending="writing" class="button primary action-control action-primary" :disabled="loading||writing||reading||!result?.can_apply" @click="apply"><Check :size="16"/>{{count?'确认安排 '+count+' 项任务':reading||loading?'正在预览':'暂无可确认的安排'}}</button>
        </div>
      </footer>
    </section>
  </div></ActionSurface></Teleport>
</template>
