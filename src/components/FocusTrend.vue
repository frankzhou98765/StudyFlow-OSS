<script setup lang="ts">
import { computed } from 'vue';
import { duration } from '../focusStatistics';
const props=defineProps<{title:string;values:{label:string;seconds:number|null}[];monthly?:boolean;note?:string}>();
const max=computed(()=>{
  const unit=props.monthly?3600:60;
  return Math.max(1,Math.ceil(Math.max(...props.values.map(v=>v.seconds||0))/unit))*unit;
});
const points=computed(()=>props.values.map((v,i)=>({...v,x:4+i*92/Math.max(1,props.values.length-1),y:90-(v.seconds||0)/max.value*78})));
const valid=computed(()=>points.value.filter(p=>p.seconds!==null));
const line=computed(()=>valid.value.map(p=>p.x+','+p.y).join(' '));
</script>
<template>
  <section class="stats-card stats-trend" :aria-label="title">
    <header class="stats-card-head"><h2>{{ title }}</h2><small class="stats-push">{{ note||(monthly?'小时':'分钟') }}</small></header>
    <div class="stats-chart-area"><div class="stats-y-axis"><span>{{ Math.ceil(max/(monthly?3600:60)) }}</span><span>0</span></div>
      <div class="stats-chart-body"><svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" :aria-label="title">
        <desc>{{ values.map(v=>v.label+' '+(v.seconds===null?'未计入':duration(v.seconds))).join('，') }}</desc>
        <path v-for="y in [12,51,90]" :key="y" :d="'M 0 '+y+' H 100'" class="stats-chart-grid"/>
        <polygon v-if="valid.length" :points="valid[0].x+',90 '+line+' '+valid[valid.length-1].x+',90'" class="stats-chart-fill"/>
        <polyline :points="line" class="stats-chart-line"/>
      </svg>
      <span v-for="p in valid" :key="p.label" class="stats-chart-point" :style="{left:p.x+'%',top:p.y+'%'}" :title="p.label+' · '+duration(p.seconds!)"><small v-if="monthly">{{ Number((p.seconds!/3600).toFixed(1)) }}</small></span>
      </div>
    </div>
    <div class="stats-x-axis"><template v-for="(v,i) in values" :key="v.label"><span v-if="monthly||i===0||i%7===0||i===values.length-1">{{ v.label }}</span></template></div>
  </section>
</template>
