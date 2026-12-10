<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {ArrowUp,ChevronDown,Search} from 'lucide-vue-next';
import {writtenDate} from '../versionComparison';
import {effortLabel,slotLabel,type SavedSchedule} from '../versionSchedule';
const props=defineProps<{schedule:SavedSchedule;number:number}>();
const filter=ref('全部'),query=ref(''),limit=ref(5);
const tabs=computed(()=>[['全部',props.schedule.rows.length],['逾期',props.schedule.overdue],['已完成',props.schedule.done]] as const);
const filtered=computed(()=>props.schedule.rows.filter(t=>(filter.value==='全部'||(filter.value==='逾期'?t.overdue:t.status==='done'))
  &&(t.title+' '+t.subject).toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())));
watch([filter,query],()=>{limit.value=5;});
</script>
<template>
  <section class="panel vh-tasks" aria-label="已恢复的学习日程">
    <header class="vh-task-head"><div><h2>V{{ number }} 的学习日程</h2><p>按 V{{ number }} 保存的开始日期排序</p></div>
      <label class="vh-search"><Search :size="15"/><input v-model="query" type="search" placeholder="搜索任务" aria-label="搜索原定任务"></label></header>
    <nav class="vh-tabs" aria-label="按任务状态筛选"><button v-for="[name,count] in tabs" :key="name" :aria-pressed="filter===name" @click="filter=name">{{ name }} <small>{{ count }}</small></button></nav>
    <div class="vh-saved-grid vh-table-head" aria-hidden="true"><span>学习任务</span><span>原定开始日 <ArrowUp :size="12"/></span><span>原定时段</span><span>预计用时</span><span>状态</span></div>
    <div v-for="r in filtered.slice(0,limit)" :key="r.id" class="vh-saved-grid vh-saved-row">
      <span class="vh-task-name"><strong>{{ r.title }}</strong><small>{{ r.subject }}</small></span>
      <time>{{ r.date?writtenDate(r.date):'待安排' }}</time>
      <div class="vh-slots"><span v-if="!r.slots.length">{{ r.date?'只定日期':'待安排' }}</span>
        <span v-for="(s,i) in r.slots" :key="i"><small v-if="r.slots.length>1">{{ s.date.slice(5) }} </small>{{ slotLabel(s) }}</span></div>
      <span>{{ effortLabel(r.minutes) }}</span><span class="vh-status" :class="{late:r.overdue}">{{ r.status==='done'?'已完成':r.overdue?'逾期':r.status==='partial'?'已部分完成':'待完成' }}</span>
    </div>
    <p v-if="!filtered.length" class="vh-empty">没有符合条件的任务</p>
    <footer v-else class="vh-task-foot"><small>已显示 {{ Math.min(limit,filtered.length) }} / {{ filtered.length }} 项</small>
      <button v-if="limit<filtered.length" class="text-link" @click="limit+=20">查看更多任务 <ChevronDown :size="14"/></button></footer>
  </section>
</template>
