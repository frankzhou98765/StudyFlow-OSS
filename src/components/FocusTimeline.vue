<script setup lang="ts">
import { computed, ref, watch, watchEffect } from 'vue';
import { ArrowUpRight, Clock3 } from 'lucide-vue-next';
import { clockTime, clockWindow, daySeconds, duration, subjectTone, timeLabels, weekday, type Statistics, type Span, type Range } from '../focusStatistics';

const props=defineProps<{data:Statistics; dates:string[]; effective:Range; title:string; bySubject?:boolean; horizontal?:boolean}>();
const emit=defineEmits<{detail:[date:string]}>();
const full=ref(false);
const dayPlot=ref<HTMLElement>();
const plotWidth=ref(500);
watchEffect(onCleanup=>{
  const el=dayPlot.value;
  if(!el)return;
  const measure=()=>{plotWidth.value=Math.max(1,el.clientWidth);};
  measure();
  const observer=new ResizeObserver(measure);
  observer.observe(el);
  onCleanup(()=>observer.disconnect());
});

const subjects=computed(()=>new Map(props.data.subjects.map((s,i)=>[s.id,{...s,tone:subjectTone(i)}])));
const visible=(date:string)=>date>=props.effective.start&&date<=props.effective.end;
const day=computed(()=>props.dates[0]);
const records=computed(()=>Object.fromEntries(Object.entries(props.data.days)
  .filter(([date])=>visible(date)&&(!props.bySubject||date===day.value))
  .map(([date,d])=>[date,[...d.spans].sort((a,b)=>a.start-b.start)])));
const clock=computed(()=>clockWindow(Object.values(records.value).flat(),full.value));
const hourHeight=38;
const gridHeight=computed(()=>(clock.value.last-clock.value.first)*hourHeight);
const hours=computed(()=>Array.from({length:clock.value.last-clock.value.first+1},(_,i)=>clock.value.first+i));
const ticks=computed(()=>{
  const {first,last}=clock.value;
  const step=[.5,1,2,3,4,6,12].find(n=>n*plotWidth.value/(last-first)>=48)??24;
  const ticks=[first];
  for(let h=Math.ceil((first+.01)/step)*step;h<last;h+=step) {
    if((last-h)*plotWidth.value/(last-first)>=40)ticks.push(h);
  }
  return [...ticks,last];
});
const percent=(seconds:number)=>(seconds/3600-clock.value.first)/(clock.value.last-clock.value.first)*100+'%';
const length=(span:Span)=>(span.end-span.start)/3600/(clock.value.last-clock.value.first)*100+'%';
const usedSubjects=computed(()=>{
  const ids=new Set(Object.values(records.value).flat().map(s=>s.subject));
  return [...subjects.value.values()].filter(s=>ids.has(s.id));
});
const dayRows=computed(()=>usedSubjects.value.map(subject=>{
  const spans=(records.value[day.value]||[]).filter(s=>s.subject===subject.id);
  return {subject,spans,labels:timeLabels(spans,clock.value,plotWidth.value,true)};
}));
const columns=computed(()=>props.dates.map(date=>{
  const spans=records.value[date]||[];
  return {date,spans,labels:timeLabels(spans,clock.value,gridHeight.value,false)};
}));
const hasSpans=computed(()=>columns.value.some(c=>c.spans.length));
function rangeText(s:{start:number;end:number}) {
  const seconds=s.end-s.start<60;
  return clockTime(s.start,seconds)+'–'+clockTime(s.end,seconds);
}
function describe(span:Span) {
  return (subjects.value.get(span.subject)?.name??'未归属')+' '+rangeText(span)+' · '+duration(span.end-span.start);
}
function gaps(spans:Span[]) {
  const empty:{start:number;end:number}[]=[];
  let end=spans[0]?.end;
  for(const next of spans.slice(1)) {
    if(next.start>end)empty.push({start:end,end:next.start});
    end=Math.max(end,next.end);
  }
  return empty;
}
const selection=ref<{date:string;spans:Span[]}|null>(null);
function select(date:string,spans:Span[]) {selection.value={date,spans};}
watch([()=>props.dates[0],()=>props.dates.at(-1),()=>props.effective.start,()=>props.effective.end,()=>props.data],()=>{selection.value=null;});
const shownGaps=computed(()=>{
  const selected=selection.value;
  if(selected && selected.spans.length<2)return [];
  if(!selected&&!props.bySubject)return [];
  const spans=records.value[selected?.date??day.value]||[];
  if(!selected)return gaps(spans).sort((a,b)=>(a.end-a.start)-(b.end-b.start)).slice(0,1);
  const start=selected.spans[0].start,end=Math.max(...selected.spans.map(s=>s.end));
  return gaps(spans).filter(g=>g.start>=start&&g.end<=end);
});
</script>

<template>
  <section :class="['stats-timeline',{'stats-card':!horizontal,'stats-detail':horizontal}]" :aria-label="title">
    <header class="stats-card-head"><h2>{{ title }}</h2><slot name="tools"/><small v-if="!$slots.tools" class="stats-push"><Clock3 :size="13"/> 北京时间</small></header>
    <p v-if="!hasSpans" class="stats-empty">这个时段没有可核对起止时间的专注记录。</p>
    <div v-if="bySubject && hasSpans" class="stats-day-detail">
      <small class="stats-session-count">{{ data.days[day]?.rounds??0 }} 轮 · {{ records[day].length }} 个时段</small>
      <div ref="dayPlot">
        <div class="stats-horizontal-axis"><span v-for="tick in ticks" :key="tick" :style="{left:percent(tick*3600)}">{{ clockTime(tick*3600) }}</span></div>
        <div v-for="row in dayRows" :key="row.subject.id" class="stats-detail-row" :class="row.subject.tone">
          <div class="stats-lane-title"><i class="stats-dot"/>{{ row.subject.name }}</div>
          <div class="stats-day-track">
            <i v-for="tick in ticks" :key="tick" class="stats-day-tick" :style="{left:percent(tick*3600)}"/>
            <button v-for="(span,i) in row.spans" :key="i" type="button" tabindex="-1" class="stats-time-block stats-detail-block" :style="{left:percent(span.start),width:length(span)}" :title="describe(span)" :aria-label="describe(span)" @click="select(day,[span])"/>
            <button v-for="(label,i) in row.labels" :key="i" type="button" class="stats-day-label" :class="{below:label.row===1}" :style="{left:label.position+'px'}" :aria-label="row.subject.name+' '+rangeText(label)+' · '+duration(label.seconds)" @click="select(day,label.spans)">
              <b>{{ rangeText(label) }}</b><small>{{ label.spans.length>1?label.spans.length+' 段 · ':'' }}{{ duration(label.seconds) }}</small>
            </button>
          </div>
        </div>
      </div>
    </div>
    <template v-else-if="!bySubject">
      <div v-if="usedSubjects.length" class="stats-timeline-legend stats-legend">
        <span v-for="s in usedSubjects" :key="s.id" :class="s.tone"><i class="stats-dot"/>{{ s.name }}</span>
        <span v-if="dates.some(d=>d>data.today)" class="stats-push"><i class="stats-unavailable-key"/>未到日期</span>
      </div>
      <div class="stats-time-scroll" :style="{'--cols':columns.length,'--hours':hours.length-1}">
        <div class="stats-time-inner" :style="{minWidth:columns.length*96+48+'px'}">
          <div class="stats-time-head"><span/>
            <button v-for="col in columns" :key="col.date" :class="{current:col.date===data.today}" :disabled="!visible(col.date)" :aria-label="col.date+' 查看当天'" @click="emit('detail',col.date)">
              <span><strong>{{ weekday(col.date) }}</strong> {{ col.date.slice(5).replace('-','/') }}</span>
              <small>{{ visible(col.date)?duration(daySeconds(data.days[col.date])):'—' }}</small>
            </button>
          </div>
          <div class="stats-time-body" :style="{height:gridHeight+'px'}">
            <div class="stats-hours"><span v-for="hour in hours" :key="hour" :style="{top:percent(hour*3600)}">{{ clockTime(hour*3600) }}</span></div>
            <div v-for="col in columns" :key="col.date" class="stats-time-lane" :class="{current:col.date===data.today,unavailable:!visible(col.date)}">
              <button v-for="(span,i) in col.spans" :key="i" type="button" tabindex="-1" class="stats-time-block stats-week-mark" :class="subjects.get(span.subject)?.tone" :style="{top:percent(span.start),height:length(span)}" :title="describe(span)" :aria-label="describe(span)" @click="select(col.date,[span])"/>
              <button v-for="(label,i) in col.labels" :key="i" type="button" class="stats-week-label" :class="{grouped:label.spans.length>1}" :style="{top:label.position+'px'}" :aria-label="col.date+' '+label.spans.map(describe).join('，')" @click="select(col.date,label.spans)">
                {{ label.end-label.start<60?clockTime(label.start,true):rangeText(label) }}
                <small v-if="label.spans.length>1">{{ label.spans.length }} 段 · {{ duration(label.seconds) }}</small>
                <small v-else-if="label.end-label.start<60">{{ duration(label.seconds) }}</small>
                <small v-else-if="usedSubjects.length>1" class="stats-label-subject">{{ subjects.get(label.spans[0].subject)?.name }}</small>
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>
    <footer v-if="!horizontal || selection" class="stats-time-footer" :class="{'stats-selected-reading':selection}">
      <div class="stats-time-reading" aria-live="polite">
        <template v-if="selection">
          <b>{{ weekday(selection.date) }} {{ selection.date.slice(5).replace('-','/') }}</b>
          <span v-for="(span,i) in selection.spans" :key="i" :class="subjects.get(span.subject)?.tone"><i class="stats-dot"/>{{ describe(span) }}</span>
        </template>
        <span v-for="gap in shownGaps" :key="gap.start">{{ rangeText(gap) }} · 空档 {{ duration(gap.end-gap.start) }}</span>
        <slot v-if="!selection && !shownGaps.length" name="caption"/>
      </div>
      <button v-if="!horizontal" type="button" class="stats-text" :aria-pressed="full" @click="full=!full">{{ full?'收起全天':'查看全天' }}<ArrowUpRight :size="14"/></button>
    </footer>
  </section>
</template>
