<script setup lang="ts">
import {List} from 'lucide-vue-next';
import {computed,ref,watch} from 'vue';
import {ArrowRight,CalendarCheck2,Info,LockKeyhole,PencilLine} from 'lucide-vue-next';
import {addDays,dateLabel} from '../calendar';
import {isDailyDate} from '../dailyTasks';
import {studyDuration,type ReschedulePreview,type RescheduleTarget} from '../taskReschedule';
import CatchupMinutesInput from './CatchupMinutesInput.vue';

const props=defineProps<{targets:RescheduleTarget[];start:string;rest:boolean;extra:boolean;cap:number;estimates:Record<string,number|''>;preview:ReschedulePreview|null;loading:boolean;saving:boolean}>();
const emit=defineEmits<{'update:start':[value:string];'update:rest':[value:boolean];'update:extra':[value:boolean];'update:cap':[value:number];edit:[];select:[];pending:[value:boolean]} >();
const capInput=ref<InstanceType<typeof CatchupMinutesInput>|null>(null);
defineExpose({dismissExtraInput:()=>capInput.value?.dismiss()||false});
const selectedDay=ref(''),allSubjects=ref(false),openSubjects=ref(new Set<string>());
const today=computed(()=>props.targets[0]?.today||'');
const total=computed(()=>props.targets.reduce((sum,t)=>sum+(props.estimates[t.taskId]!==undefined&&props.estimates[t.taskId]!==''?Number(props.estimates[t.taskId]):t.minutes||0),0));
const unknown=computed(()=>props.targets.filter(t=>!(props.estimates[t.taskId]||t.minutes)).length);
const temporary=computed(()=>props.rest||props.extra);
const range=computed(()=>isDailyDate(props.start)?dateLabel(props.start)+' — '+dateLabel(addDays(props.start,6)):'请选择开始日期');
const gap=computed(()=>temporary.value&&!!props.preview?.recovery?.remaining_minutes);
const activeDay=computed(()=>props.preview?.week?.find(d=>d.date===selectedDay.value)||props.preview?.week?.[0]);
const changesBySubject=computed(()=>{
  type Item={id:string;title:string;from:Set<string>;slots:ReschedulePreview['changes']};
  const subjects=new Map<string,Map<string,Item>>();
  for(const c of props.preview?.changes||[]){
    const key=c.subject_key||'';
    const tasks=subjects.get(key)??new Map<string,Item>();
    const item=tasks.get(c.task_id)??{id:c.task_id,title:c.title,from:new Set<string>(),slots:[]};
    for(const slot of c.from_slots||[])item.from.add(dayLabel(slot.date)+(slot.start_time?' '+slot.start_time+'–'+slot.end_time:''));
    item.slots.push(c);tasks.set(c.task_id,item);subjects.set(key,tasks);
  }
  return subjects;
});
const subjectRows=computed(()=>allSubjects.value?props.preview?.subjects:props.preview?.subjects?.slice(0,3));
function toggleSubject(key:string,event:Event){
  if((event.currentTarget as HTMLDetailsElement).open)openSubjects.value.add(key);
  else openSubjects.value.delete(key);
}
function dayLabel(day:string){return (day.slice(0,4)!==today.value.slice(0,4)?day.slice(0,4)+'年':'')+dateLabel(day);}
function label(day:string){return dayLabel(day)+' 周'+'日一二三四五六'[new Date(day+'T12:00:00Z').getUTCDay()];}
watch(()=>props.preview?.week,days=>{if(days&&!days.some(d=>d.date===selectedDay.value))selectedDay.value=days[0]?.date||'';});
</script>
<template>
 <div class="batch-catchup">
  <div class="batch-title"><h2>补上这 {{ targets.length }} 项</h2></div>
  <div class="batch-duration"><span>{{ unknown?'已知补学用时':'预计补学用时' }}</span><strong>{{ studyDuration(total) }}</strong><button class="text-link batch-duration-edit" :disabled="saving" @click="emit('edit')"><PencilLine :size="14"/>调整时长</button></div>
  <p v-if="unknown" class="batch-duration-missing">还有 {{ unknown }} 项未估时，请在“调整时长”中填写。</p>
  <fieldset :disabled="saving">
   <div class="batch-start-edit"><label for="catchup-start">从哪天开始补学</label><div class="shift-date"><input id="catchup-start" type="date" :min="today" :value="start" @input="emit('update:start',($event.target as HTMLInputElement).value)"><button class="button secondary" :aria-pressed="start===today" @click="emit('update:start',today)">今天</button><button class="button secondary" :aria-pressed="start===addDays(today,1)" @click="emit('update:start',addDays(today,1))">明天</button></div></div>
   <slot name="scope"/>
   <div class="batch-section-heading"><h3>这一周怎么补</h3><span>{{ range }}</span></div>
   <div class="batch-preferences">
    <label class="batch-preference" :class="{chosen:rest}"><input type="checkbox" :checked="rest" @change="emit('update:rest',($event.target as HTMLInputElement).checked)"><span><strong>利用休息日补学</strong><small>仅这一周，按需使用原计划中的休息日</small></span></label>
    <div class="batch-preference batch-extra" :class="{chosen:extra}"><label><input type="checkbox" :checked="extra" @change="emit('update:extra',($event.target as HTMLInputElement).checked)"><span><strong>临时增加每天的学习时长</strong><small>仅未来 7 天，正常学习日每天最多加时</small></span></label><CatchupMinutesInput ref="capInput" :model-value="cap" :disabled="!extra||saving" @update:model-value="emit('update:cap',$event)" @pending="emit('pending',$event)"/></div>
   </div>
   <p class="batch-rule"><Info :size="14"/>{{ temporary?'只用实际可用时段。追上进度或满 7 天后，恢复原学习节奏。':'保留原学习日和每日时长。时间不足时，相关科目按原顺序顺延，预计完成日可能推迟。' }}</p>
  </fieldset>
  <p v-if="loading" class="batch-preview-status" role="status">正在核对各科安排…</p>
  <p v-if="preview?.scope_error" class="batch-block-detail" role="status">{{ preview.scope_error }}</p>
  <div v-else-if="preview" :aria-busy="loading" :class="{'batch-updating':loading}">
   <slot name="sets"/>
   <div class="batch-summary" :class="{'batch-gap':gap||preview.unscheduled?.length}" aria-live="polite">
    <small><CalendarCheck2 :size="15"/>{{ preview.subjects?.length }} 个科目 · 补学 {{ preview.scheduled_count }} 项 · 后续顺延 {{ preview.shifted_count }} 项</small>
    <strong v-if="preview.unscheduled?.length">仍有 {{ preview.unscheduled.length }} 项待安排</strong>
    <strong v-else-if="preview.completion">预计完成　<template v-if="preview.completion.delta_days">{{ dayLabel(preview.completion.before) }} → </template>{{ dayLabel(preview.completion.after) }}</strong>
    <p v-if="preview.completion">{{ preview.unscheduled?.length?'已排部分至 '+dayLabel(preview.completion.after):preview.completion.delta_days>0?'计划延后 '+preview.completion.delta_days+' 天':'计划完成日期不变' }}</p>
    <p v-if="temporary&&preview.recovery"><template v-if="preview.recovery.extra_days">加时 {{ preview.recovery.extra_days }} 天 · </template><template v-if="preview.recovery.rest_days">使用 {{ preview.recovery.rest_days }} 个休息日 · </template>{{ gap?'一周内还差 '+preview.recovery.remaining_minutes+' 分钟':preview.recovery.caught_up_on?label(preview.recovery.caught_up_on)+'追上进度':'' }}</p>
    <button v-if="gap&&!rest" class="text-link batch-rest-suggestion" :disabled="saving||loading" @click="emit('update:rest',true)">试试用休息日补齐 <ArrowRight :size="14"/></button>
    <p v-if="preview.recovery?.unselected_overdue_count">仅预览所选范围，还有 {{ preview.recovery.unselected_overdue_count }} 项逾期任务未选。</p>
   </div>
   <section class="batch-subjects" aria-label="各科安排">
    <details data-disclosure="inline" v-fold v-for="group in subjectRows" :key="group.key" class="batch-all-changes" :data-subject="group.key" :open="openSubjects.has(group.key)" @toggle="toggleSubject(group.key,$event)">
     <summary><List :size="16" aria-hidden="true" class="disclosure-icon"/><strong>{{ group.name }}</strong><span>{{ group.pending?group.pending+' 项待安排':'补学 '+group.scheduled+' 项 · 顺延 '+group.shifted+' 项' }}</span>
      <small v-if="group.after">{{ group.before&&group.before!==group.after?dayLabel(group.before)+' → ':'' }}{{ dayLabel(group.after) }}完成</small>
      <small v-else class="batch-block-reason">{{ group.reason }}</small>
     </summary>
     <template v-if="openSubjects.has(group.key)">
     <div v-if="group.pending" class="batch-block-detail"><button v-if="group.action==='duration'" class="text-link" @click="emit('edit')">调整时长</button><button v-else-if="group.action==='selection'" class="text-link" @click="emit('select')">返回选择任务</button><RouterLink v-else to="/calendar">调整可用时段</RouterLink><p v-for="item in preview.unscheduled?.filter(item=>item.subject_key===group.key)" :key="item.task_id">{{ item.title }}</p></div>
     <div v-for="task in changesBySubject.get(group.key)?.values()" :key="task.id" class="batch-change" :data-rescheduled-task="task.id">
      <div><strong>{{ task.title }}</strong><small>原定 {{ [...task.from].join('、') }}</small></div><ArrowRight :size="14"/><div><div v-for="(slot,i) in task.slots" :key="i"><strong>{{ label(slot.to_date) }}</strong><small>{{ slot.start_time?slot.start_time+'–'+slot.end_time:'具体时刻待定' }} · {{ slot.minutes }} 分钟</small></div></div>
     </div>
     </template>
    </details>
    <button v-if="(preview.subjects?.length||0)>3" class="text-link" @click="allSubjects=!allSubjects">{{ allSubjects?'收起科目':'查看全部 '+preview.subjects?.length+' 个科目' }}</button>
   </section>
   <p v-if="preview.availability_note" class="batch-availability">{{ preview.availability_note }} <RouterLink to="/calendar">设置可学习时段</RouterLink></p>
   <section v-if="preview.week?.length" class="batch-week-section">
    <div class="batch-section-heading"><h3>具体补到哪天</h3><span>点日期，看当天任务</span></div>
    <div class="batch-week" role="group" aria-label="查看每天的补学安排"><button v-for="d in preview.week" :key="d.date" :aria-label="label(d.date)+'，'+(d.after?d.after+' 分钟':d.rest?'休息':'本计划无安排')" :aria-pressed="activeDay?.date===d.date" :class="{caught:temporary&&preview.recovery?.caught_up_on===d.date}" @click="selectedDay=d.date"><small>{{ d.date===today?'今天':'周'+'日一二三四五六'[new Date(d.date+'T12:00:00Z').getUTCDay()] }}</small><b>{{ Number(d.date.slice(8)) }}</b><span>{{ d.after?d.after+' 分':d.rest?'休息':'无安排' }}</span><em>{{ temporary&&preview.recovery?.caught_up_on===d.date?'追上进度':d.rest?(d.after?'休息日补学':'原休息日'):d.added_minutes?'加 '+d.added_minutes+' 分钟':'原时长' }}</em></button></div>
    <div v-if="activeDay" class="batch-day-detail" aria-live="polite"><div class="batch-section-heading"><strong>{{ label(activeDay.date) }}</strong><span>{{ activeDay.rest?(activeDay.after?'休息日补学':'保留休息'):activeDay.added_minutes?'原 '+activeDay.budget+' + 加时 '+activeDay.added_minutes+' 分钟':activeDay.after+' 分钟' }}</span></div><div v-for="(t,i) in activeDay.tasks" :key="t.task_id+i" class="batch-session"><time>{{ t.start_time?t.start_time+'–'+t.end_time:'具体时刻待定' }}</time><span>{{ t.title }}<small>{{ t.kind==='catchup'?'本次补学':t.kind==='shift'?'后续任务调整':'原安排' }}</small></span><span>{{ t.minutes??'待估时' }}<template v-if="t.minutes!==null"> 分钟</template></span></div><p v-if="!activeDay.tasks.length" class="batch-rest-day">{{ activeDay.rest?'按原计划休息。':'这天没有排入本计划的任务。' }}</p></div>
   </section>
   <p v-if="preview.boundary.fixed" class="shift-boundary"><LockKeyhole :size="15"/>{{ preview.boundary.label }}保持不变 <strong>{{ label(preview.boundary.date) }} {{ preview.boundary.time==='00:00'?'全天':preview.boundary.time }}</strong></p>
  </div>
 </div>
</template>
