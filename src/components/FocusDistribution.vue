<script setup lang="ts">
import { computed } from 'vue';
import { duration, subjectTone, type Subject } from '../focusStatistics';
const props=defineProps<{subjects:Subject[];amounts:Record<string,number>;seconds:number;title:string;ring?:boolean}>();
const rows=computed(()=>{
  let offset=0;
  return props.subjects.map((s,i)=>({...s,tone:subjectTone(i),seconds:props.amounts[s.id]||0})).sort((a,b)=>b.seconds-a.seconds).map(s=>{
    const share=props.seconds?s.seconds/props.seconds*100:0;
    const row={...s,share,offset};offset+=share;return row;
  });
});
</script>
<template>
  <section class="stats-card stats-distribution" :aria-label="title">
    <h2>{{ title }}</h2>
    <div v-if="ring" class="stats-ring">
      <svg viewBox="0 0 42 42" aria-hidden="true"><circle class="stats-ring-track" cx="21" cy="21" r="16" fill="none" stroke-width="5"/>
        <circle v-for="s in rows.filter(s=>s.seconds>0)" :key="s.id" :class="s.tone" cx="21" cy="21" r="16" fill="none" stroke-width="5" pathLength="100" :stroke-dasharray="s.share+' '+(100-s.share)" :stroke-dashoffset="-s.offset" transform="rotate(-90 21 21)"/>
      </svg><div><strong>{{ seconds>=3600?Number((seconds/3600).toFixed(1)):Math.floor(seconds/60) }}</strong><small>{{ seconds>=3600?'小时':'分钟' }}</small></div>
    </div>
    <ul><li v-for="s in rows" :key="s.id" :class="s.tone">
      <div><span><i class="stats-dot"/>{{ s.name }}</span><span>{{ duration(s.seconds) }}</span><small>{{ Number(s.share.toFixed(1)) }}%</small></div>
      <div v-if="!ring" class="stats-share"><i :style="{width:s.share+'%'}"/></div>
    </li></ul>
    <footer v-if="!ring"><span>合计</span><strong>{{ duration(seconds) }}</strong></footer>
  </section>
</template>
