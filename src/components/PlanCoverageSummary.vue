<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {planScope,readPlan} from '../planCache';
import type {PlanCoverage} from '../types';
const props=defineProps<{coverage?:PlanCoverage|null;goal:{id:string;study_set_id:string};revision:number}>();
const projection=ref<PlanCoverage|null>(),coverage=computed(()=>props.coverage===undefined?projection.value:props.coverage);
watch([()=>props.goal.id,()=>props.goal.study_set_id,()=>props.coverage,()=>props.revision],async(_next,_old,onCleanup)=>{
 let active=true;onCleanup(()=>{active=false;});projection.value=undefined;
 if(props.coverage!==undefined)return;
 try{
  const value=await readPlan(planScope(props.goal.study_set_id,props.goal.id),'overview');
  if(active&&value.goal.id===props.goal.id&&value.revision>=props.revision)projection.value=value.plan_coverage;
 }catch{ /* A plan from an older server still has its original route and tasks. */ }
},{immediate:true});
const missing=computed(()=>coverage.value?.months.filter(m=>m.missing_days)||[]);
const unknown=computed(()=>coverage.value?.months.some(m=>m.unknown_days));
</script>

<template>
  <section v-if="coverage" class="panel coverage-summary" aria-label="计划周期与每日安排">
    <h3>计划周期与每日安排</h3>
    <p>目标日期 <strong>{{ coverage.end }}</strong> · 计划开始于 {{ coverage.start }}</p>
    <p v-if="coverage.last_scheduled">每日任务已排到 <strong>{{ coverage.last_scheduled }}</strong>，首个安排在 {{ coverage.first_scheduled }}。</p>
    <p v-else>尚未保存每日任务。</p>
    <p v-if="missing.length">{{ missing[0].first_missing }} 至 {{ missing.at(-1)!.last_missing }} 之间有 {{ missing.reduce((sum,m)=>sum+m.missing_days,0) }} 个学习日待补齐。</p>
    <p v-if="unknown">部分日期的可学习星期尚未确定。</p>
    <details><summary>按月查看安排</summary>
      <ul><li v-for="month in coverage.months" :key="month.month">
        <strong>{{ month.month }}</strong><span>已排 {{ month.scheduled_days }} 天</span>
        <span v-if="month.missing_days">待补 {{ month.missing_days }} 天</span>
        <span v-if="month.unknown_days">可用日期待定</span>
        <span v-if="!month.scheduled_days&&!month.missing_days&&!month.unknown_days">无待补学习日</span>
      </li></ul>
    </details>
  </section>
</template>

<style scoped>
.coverage-summary{margin:16px 0;padding:20px}.coverage-summary h3{margin:0 0 10px}
.coverage-summary p{margin:5px 0}.coverage-summary summary{margin-top:12px;cursor:pointer}
.coverage-summary ul{padding:0;list-style:none}.coverage-summary li{display:flex;flex-wrap:wrap;gap:12px;padding:6px 0}
</style>
