<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {ChevronRight} from 'lucide-vue-next';
import {rescheduleCaptions,type ReschedulePreview} from '../taskReschedule';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
const props=defineProps<{preview:ReschedulePreview}>();
const {sets}=useLearningWorkspace();
const captions=computed(()=>rescheduleCaptions(sets.value));
const open=ref<string[]>([]);
const groups=computed(()=>props.preview.sets||[]);
watch(()=>groups.value.map(g=>g.set_id).join(','),()=>{open.value=[];});
function toggle(id:string){open.value=open.value.includes(id)?open.value.filter(s=>s!==id):[...open.value,id];}
function date(day:string){return (day.slice(0,4)===props.preview.today?.slice(0,4)?day.slice(5):day).replaceAll('-','/');}
</script>
<template>
 <section v-if="groups.length" class="reschedule-sets" aria-label="按学习集核对日期变化">
  <div class="scope-heading"><h3>日期变化</h3><small>共 {{ groups.reduce((sum,g)=>sum+g.task_count,0) }} 项改期</small></div>
  <div v-for="(g,index) in groups" :key="g.set_id" class="scope-result" :data-set-id="g.set_id">
   <button type="button" :aria-expanded="open.includes(g.set_id)" @click="toggle(g.set_id)">
    <span><strong>{{ g.name }}</strong><small>{{ captions.get(g.set_id)?captions.get(g.set_id)+' · ':'' }}{{ g.task_count?g.task_count+' 项改期':'原排期' }}</small></span>
    <span class="scope-finish"><small>预计完成</small><span v-if="g.before!==g.after">{{ date(g.before) }} → </span><b>{{ date(g.after) }}</b></span><ChevronRight :size="14"/>
   </button>
   <template v-if="open.includes(g.set_id)">
    <div v-for="(c,i) in index?g.changes:preview.changes.filter(c=>c.changed!==false)" :key="i" class="scope-change">
     <span>{{ c.title }}<small v-if="c.from_slots?.some(s=>s.start_time)">原 {{ c.from_slots.map(s=>date(s.date)+(s.start_time?' '+s.start_time+'–'+s.end_time:'')).join('、') }}</small><small v-else>原 {{ c.from_dates.map(date).join('、') }}</small></span>
     <span>{{ date(c.to_date) }}<small>{{ c.start_time?c.start_time+'–'+c.end_time+' · ':'' }}{{ c.minutes }} 分钟</small></span>
    </div>
    <p v-if="!g.task_count">这个学习集沿用原排期。</p>
   </template>
  </div>
 </section>
</template>
