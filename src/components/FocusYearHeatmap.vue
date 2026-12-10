<script setup lang="ts">
import FoldTransition from './FoldTransition.vue';
import { computed, nextTick, ref } from 'vue';
import { ChevronDown, ChevronUp, ArrowUpRight } from 'lucide-vue-next';
import { addDays, dateLabel, daysBetween, weekStart } from '../calendar';
import { cellTone, dates, dayHint, duration, intersection, totals, weekdays, type Statistics, type Range } from '../focusStatistics';
import FocusHeatLegend from './FocusHeatLegend.vue';
const props=defineProps<{year:number; data:Statistics; chosen:Range; selection:string; multi:boolean; initialOpen:boolean}>();
const emit=defineEmits<{select:[day:string];detail:[day:string]}>();
const open=ref(props.initialOpen),grid=ref<HTMLElement>();
const first=computed(()=>props.year+'-01-01'),last=computed(()=>props.year+'-12-31');
const origin=computed(()=>weekStart(first.value));
const weeks=computed(()=>Math.floor(daysBetween(last.value,origin.value)/7)+1);
const effective=computed(()=>intersection(intersection(props.chosen,{start:first.value,end:last.value}),{start:props.data.start_date,end:props.data.today}));
const sum=computed(()=>totals(props.data.days,effective.value));
const monthColumn=(date:string)=>Math.floor(daysBetween(date,origin.value)/7)+1;
const cells=computed(()=>dates(first.value,daysBetween(last.value,first.value)+1).map(date=>{
  const i=daysBetween(date,origin.value),tone=cellTone(date,props.chosen,props.data);
  return {date,tone,label:dayHint(date,tone,props.data.days[date]),row:i%7+1,col:Math.floor(i/7)+1};
}));
const hasSelection=computed(()=>props.selection>=effective.value.start && props.selection<=effective.value.end);
const tabDay=computed(()=>hasSelection.value? props.selection:effective.value.start);
function move(e:KeyboardEvent,date:string) {
  const step:Record<string,number>={ArrowUp:-1,ArrowDown:1,ArrowLeft:-7,ArrowRight:7};
  if (!(e.key in step)) return;
  e.preventDefault();
  const next=addDays(date,step[e.key]);
  if (next<effective.value.start||next>effective.value.end) return;
  emit('select',next);
  nextTick(()=>grid.value?.querySelector<HTMLButtonElement>('[data-day="'+next+'"]')?.focus());
}
</script>
<template>
  <section class="stats-card stats-year" :aria-label="year+' 年专注热力图'">
    <header class="stats-card-head">
      <h2>{{ multi ? year+' 年专注热力图' : '年度专注热力图' }}</h2>
      <span v-if="multi" class="stats-year-sum">{{ duration(sum.seconds) }} · 专注 {{ sum.activeDays }} 天</span>
      <small class="stats-push">{{ effective.start<=effective.end ? '计入区间 '+effective.start.replaceAll('-','.')+' — '+effective.end.slice(5).replace('-','.') : '无计入日期' }}</small>
      <button v-if="multi" class="stats-text disclosure-control" :aria-expanded="open" :aria-label="(open?'收起':'展开')+year+'年热力图'" @click="open=!open">{{ open?'收起':'展开' }}<component :is="open?ChevronUp:ChevronDown" :size="13"/></button>
    </header>
    <FoldTransition><div class="disclosure-group" v-if="open">
      <div class="stats-heat-scroll"><div class="stats-heat-plot" :style="{'--weeks':weeks}">
        <div class="stats-heat-months"><span v-for="m in 12" :key="m" :style="{gridColumn:monthColumn(year+'-'+String(m).padStart(2,'0')+'-01')+' / span 3'}">{{ m }}月</span></div>
        <div class="stats-week-labels"><span v-for="name in weekdays" :key="name">{{ name }}</span></div>
        <div ref="grid" class="stats-heat-cells">
          <button v-for="c in cells" :key="c.date" :data-day="c.date" :class="[c.tone,{picked:selection===c.date}]"
            :style="{gridColumn:c.col,gridRow:c.row}" :disabled="c.date<effective.start||c.date>effective.end"
            :title="c.label" :aria-label="c.label" :aria-pressed="selection===c.date" :tabindex="tabDay===c.date?0:-1"
            @click="emit('select',c.date)" @keydown="move($event,c.date)"/>
        </div>
      </div></div>
      <FocusHeatLegend><button v-if="hasSelection" class="stats-text" @click="emit('detail',selection)">{{ dateLabel(selection) }} · 查看当天 <ArrowUpRight :size="13"/></button></FocusHeatLegend>
    </div></FoldTransition>
  </section>
</template>
