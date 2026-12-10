<script setup lang="ts">
import { computed } from 'vue';
import { calendarWeeks, cellTone, dayHint, daySeconds, duration, subjectTone, weekdays, type Range, type Statistics } from '../focusStatistics';
const props=defineProps<{month:string;data:Statistics;chosen:Range;selection:string;compact?:boolean}>();
defineEmits<{select:[date:string]}>();
const cells=computed(()=>calendarWeeks(props.month).map(date=>{
  const tone=cellTone(date,props.chosen,props.data),day=props.data.days[date],valid=tone.startsWith('level-');
  return {date,inside:date.startsWith(props.month),tone,valid,seconds:valid?daySeconds(day):0,subjects:valid?day?.subjects:{},hint:dayHint(date,tone,day)};
}));
const seconds=computed(()=>cells.value.reduce((sum,c)=>sum+(c.inside?c.seconds:0),0));
const scope=computed(()=>{
  const inside=cells.value.filter(c=>c.inside),valid=inside.filter(c=>c.valid);
  if(!valid.length)return '无计入日期';
  return valid.length===inside.length?'全月':Number(valid[0].date.slice(8))+' 日至 '+Number(valid[valid.length-1].date.slice(8))+' 日';
});
</script>
<template>
  <div :class="['stats-month',{'stats-month-small':compact}]">
    <template v-if="compact"><header><strong>{{ Number(month.slice(5)) }} 月</strong><small>{{ duration(seconds) }}</small></header><small class="stats-month-scope">{{ scope }}</small></template>
    <div class="stats-month-grid">
      <span v-for="w in weekdays" :key="w" class="stats-weekday">{{ compact?w.slice(1):w }}</span>
      <template v-for="c in cells" :key="c.date">
        <button v-if="c.inside" :data-day="c.date" :class="[c.tone,{picked:selection===c.date}]" :disabled="!c.valid" :aria-pressed="selection===c.date" :aria-label="c.hint" :title="c.hint" @click="$emit('select',c.date)">
          <span>{{ Number(c.date.slice(8)) }}</span><small v-if="!compact&&c.valid">{{ duration(c.seconds) }}</small>
          <span v-if="!compact&&c.seconds" class="stats-month-bar"><template v-for="(s,i) in data.subjects" :key="s.id"><i v-if="c.subjects?.[s.id]" :class="subjectTone(i)" :style="{flexGrow:c.subjects[s.id]}"/></template></span>
        </button>
        <span v-else aria-hidden="true"/>
      </template>
    </div>
  </div>
</template>
