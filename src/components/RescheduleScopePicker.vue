<script setup lang="ts">
import {computed,useId} from 'vue';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {rescheduleCaptions} from '../taskReschedule';

const props=defineProps<{setId:string;joint:boolean;selected:string[];disabled:boolean}>();
const emit=defineEmits<{toggle:[];select:[ids:string[]]}>();
const {sets,goals}=useLearningWorkspace();
const current=computed(()=>sets.value.find(s=>s.id===props.setId));
const options=computed(()=>{
  const active=new Set(goals.value.filter(g=>g.participates).map(g=>g.id));
  return sets.value.filter(s=>s.id!==props.setId&&!s.archived&&active.has(s.official_goal_id||s.primary_goal_id||''));
});
const captions=computed(()=>rescheduleCaptions(sets.value)),optionsId=useId();
function select(id:string){
  emit('select',props.selected.includes(id)?props.selected.filter(x=>x!==id):[...props.selected,id]);
}
</script>
<template>
 <section class="reschedule-scope" aria-label="顺延范围">
  <div class="scope-heading"><h3>顺延范围</h3><small>{{ joint?(selected.length?selected.length+1+' 个学习集参与':'待选择'):'仅当前学习集' }}</small></div>
  <div class="scope-box" :class="{joint}">
   <button class="scope-switch" type="button" role="switch" :aria-checked="joint" aria-label="让其他学习集一起顺延" :aria-controls="joint?optionsId:undefined" :disabled="disabled" @click="emit('toggle')">
    <span><strong>让其他学习集一起顺延</strong><small>{{ joint?'勾选的学习集共用时段，日总量参考其中最高的当日学习时长':'仅计算「'+(current?.name||'当前学习集')+(captions.get(setId)?' · '+captions.get(setId):'')+'」的安排' }}</small></span>
    <span class="scope-track" aria-hidden="true"><i/></span>
   </button>
   <div v-if="joint" :id="optionsId" class="scope-options" aria-label="选择一起顺延的学习集">
    <label v-for="s in options" :key="s.id"><input type="checkbox" :value="s.id" :checked="selected.includes(s.id)" :disabled="disabled" @change="select(s.id)"><span><b>{{ s.name }}</b> <small>{{ captions.get(s.id) }}</small></span></label>
    <p v-if="!options.length">当前没有其他正在排期的正式计划。</p>
   </div>
  </div>
 </section>
</template>
