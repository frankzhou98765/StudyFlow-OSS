<script setup lang="ts">
import {computed} from 'vue';
import {Check, ChevronRight, CircleAlert, LockKeyhole} from 'lucide-vue-next';
import {clockMinutes, dateLabel} from '../calendar';
import {previewDays, type PendingTask, type TimePreview, type Window} from '../calendarTime';

const props=defineProps<{preview:TimePreview; windows:Window[]; multi:boolean}>();
defineEmits<{edit:[reserve:boolean]}>();
const days=computed(()=>previewDays(props.preview).map(day=>{
  const weekday=new Date(day.date+'T12:00:00Z').getUTCDay()||7;
  const windows=props.windows.filter(w=>w.weekday===weekday).sort((a,b)=>a.start.localeCompare(b.start));
  const first=windows[0]?.start,last=windows.at(-1)?.end;
  const left=first?clockMinutes(first):0, span=last?clockMinutes(last)-left:0;
  const meter=day.entries.flatMap(e=>{
    const start=Math.max(0,clockMinutes(e.start_time)-left),end=Math.min(span,clockMinutes(e.end_time)-left);
    return start<end?[{id:e.id,existing:e.kind!=='new',left:start/span*100,width:(end-start)/span*100}]:[];
  });
  return {...day,first,last,meter,weekday:'星期'+'一二三四五六日'[weekday-1]};
}));
const groups=computed(()=>{
  const pending=props.preview.unplaced;
  return [
    {items:pending.filter(p=>p.reason_code==='unknown_duration'),action:'设置预留时长',reserve:true},
    {items:pending.filter(p=>p.reason_code==='no_window'||p.reason_code==='insufficient_time'),action:'调整空闲时间',reserve:false},
    {items:pending.filter(p=>!['unknown_duration','no_window','insufficient_time'].includes(p.reason_code||'')),action:'',reserve:false},
  ].filter(g=>g.items.length);
});
function reason(p:PendingTask) {
  if(p.reason_code==='unknown_duration')return '还没填写预计用时';
  if(p.reason_code==='insufficient_time')return '当天还缺 '+p.missing_minutes+' 分钟空闲时间';
  return p.reason;
}
function count(items:PendingTask[]){return new Set(items.map(p=>p.goal_id+'/'+p.task_id)).size;}
</script>
<template>
  <section aria-label="安排预览" class="ct-agenda"><h3>安排预览</h3>
    <p v-if="!days.length" class="ct-state">{{preview.unplaced.length||preview.skipped.length?'暂时没有可写入的任务':'所选日期没有待排任务，可试试其他日期。'}}</p>
    <article v-for="d in days" :key="d.date" class="ct-day-card" :aria-label="d.date+' 日程'">
      <header><time :datetime="d.date" class="ct-date-tile"><small>{{Number(d.date.slice(5,7))}} 月</small><b>{{d.date.slice(8)}}</b></time>
        <div><h4>{{d.weekday}}</h4><p>{{d.tasks.size?d.tasks.size+' 项待确认 · 共 '+d.minutes+' 分钟':'已有日程'}}</p></div>
        <div v-if="d.first" class="ct-meter"><div><span>{{d.first}}</span><span>{{d.last}}</span></div><div class="ct-meter-track"><i v-for="b in d.meter" :key="b.id" :class="{existing:b.existing}" :style="{left:b.left+'%',width:b.width+'%'}"/></div></div>
      </header>
      <ol>
        <li v-for="e in d.entries" :key="e.id" :class="{existing:e.kind!=='new'}">
          <span class="ct-clock"><b>{{e.start_time}}</b><small>{{e.end_time}}</small></span><i class="ct-axis" aria-hidden="true"/>
          <span class="ct-entry-title">{{e.title}}<small v-if="e.kind!=='new'" class="ct-kind"><component :is="e.kind==='fixed'?LockKeyhole:Check" :size="11"/>{{e.kind==='fixed'?'已固定':'已安排'}}</small></span>
          <span class="ct-length">{{e.reserved?'预留 ':''}}{{clockMinutes(e.end_time)-clockMinutes(e.start_time)}} 分钟</span>
        </li>
      </ol>
    </article>
    <aside v-for="group in groups" :key="group.action" class="ct-pending"><CircleAlert :size="16"/><div>
      <div class="ct-pending-head"><strong>{{count(group.items)}} 项暂未安排</strong><button v-if="group.action" type="button" @click="$emit('edit',group.reserve)">{{group.action}}<ChevronRight :size="13"/></button></div>
      <p v-for="p in group.items" :key="p.allocation_id">{{multi?dateLabel(p.date)+' · ':''}}{{p.title}} · {{reason(p)}}</p></div>
    </aside>
    <details v-if="preview.skipped.length" class="ct-skipped"><summary>{{count(preview.skipped)}} 项保留原安排</summary><p v-for="p in preview.skipped" :key="p.allocation_id">{{dateLabel(p.date)}} · {{p.title}} · {{p.reason}}</p></details>
  </section>
</template>
