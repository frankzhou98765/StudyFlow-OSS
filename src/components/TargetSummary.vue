<script setup lang="ts">
import {computed} from 'vue';
import {daysBetween} from '../calendar';
import type {TargetFields} from '../requirementsApi';
const props=defineProps<{fields:TargetFields}>();
const types={general:'通用学习',job:'岗位求职',postgraduate:'目标院校考研'};
const duration=computed(()=>{
  const {available_from,period_end}=props.fields;
  if(!available_from||!period_end)return '待填写';
  const days=daysBetween(period_end,available_from)+1;
  if(!Number.isFinite(days)||days<1)return '请核对日期';
  return days%7===0?days/7+' 周':days+' 天';
});
const weekdays=computed(()=>props.fields.weekdays.map(day=>'周'+'一二三四五六日'[day-1]).join('、'));
</script>
<template>
  <aside class="panel target-summary" aria-label="目标摘要">
    <h2>目标摘要</h2>
    <dl class="plan-facts">
      <div><dt>类型</dt><dd>{{ types[fields.type] }}</dd></div>
      <div><dt>学习周期</dt><dd>{{ duration }}</dd></div>
      <div><dt>已有基础</dt><dd>{{ fields.baseline||'待填写' }}</dd></div>
      <div><dt>学习日</dt><dd>{{ weekdays||'待填写' }}</dd></div>
    </dl>
  </aside>
</template>
<style scoped>
.target-summary{padding:16px;min-width:0}
.target-summary h2{font-size:16px}
.target-summary dl{margin:7px 0 0}
.target-summary dl>div:last-child{border-bottom:0;padding-bottom:0}
</style>
