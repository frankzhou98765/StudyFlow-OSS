<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {ArrowRight,ArrowUp,ChevronDown,ChevronRight,Search} from 'lucide-vue-next';
import VersionTaskDetail from './VersionTaskDetail.vue';
import {changeLabel,dateChange,dateDelta,rowValue,type TaskChange,type VersionComparison,type impact} from '../versionComparison';
const props=defineProps<{comparison:VersionComparison;summary:ReturnType<typeof impact>;latest:boolean;restoring?:boolean;setId:string}>();
const subject=ref(''),query=ref(''),limit=ref(5),selected=ref<TaskChange|null>(null);
const subjects=computed(()=>{
  const counts=new Map<string,number>();
  for(const r of props.comparison.rows)counts.set(r.subject,(counts.get(r.subject)||0)+1);
  return [...counts].sort((a,b)=>b[1]-a[1]);
});
const filtered=computed(()=>{
  const term=query.value.trim().toLocaleLowerCase();
  return props.comparison.rows.filter(r=>{
    if(subject.value&&r.subject!==subject.value)return false;
    if(!term)return true;
    const oldTitle=r.fields.find(f=>f.label==='任务名称')?.before.map(p=>p.text).join('')||'';
    return [r.title,oldTitle,r.subject,r.module].some(v=>v.toLocaleLowerCase().includes(term));
  });
});
watch([query,subject],()=>{limit.value=5;});
function difference(row:TaskChange){
  if(!props.summary.scheduleOnly)return changeLabel(row);
  const delta=dateDelta(row.before?.date,row.after?.date);
  if(delta!=null&&(props.summary.postponed||props.summary.advanced))return (props.restoring?(delta<0?'提前 ':'推迟 '):'')+Math.abs(delta)+' 天';
  return delta===0?changeLabel(row):dateChange(row.before?.date,row.after?.date);
}
const title=computed(()=>props.summary.scheduleOnly?(props.restoring?'任务日期对照':'任务改期明细'):'任务变更明细');
const dateColumns=computed(()=>props.summary.scheduleOnly&&props.comparison.rows.every(r=>r.before?.date!==r.after?.date));
</script>
<template>
  <section v-if="comparison.previous" class="panel vh-tasks" :aria-label="title">
    <header class="vh-task-head"><div><h2>{{ title }}</h2>
      <p v-if="comparison.slot_changes">{{ comparison.slot_changes }} 段日程变动已按任务合并</p></div>
      <label v-if="comparison.rows.length" class="vh-search"><Search :size="15"/><input v-model="query" type="search" placeholder="搜索任务" aria-label="搜索任务"></label></header>
    <template v-if="comparison.rows.length">
      <nav class="vh-tabs" aria-label="按科目筛选">
        <button :aria-pressed="subject===''" @click="subject=''">全部 <small>{{ comparison.rows.length }}</small></button>
        <button v-for="[name,count] in subjects" :key="name" :aria-pressed="subject===name" @click="subject=name">{{ name }} <small>{{ count }}</small></button>
      </nav>
      <div class="vh-table-head vh-grid" aria-hidden="true"><span>学习任务</span>
        <span><b>V{{ comparison.previous.number }}</b>{{ restoring?(dateColumns?'当前开始日':'当前安排'):(dateColumns?'原开始日':'调整前') }}</span><i/>
        <span><b>V{{ comparison.version.number }}</b>{{ restoring?(dateColumns?'原定开始日':'原定安排'):(dateColumns?'新开始日':'调整后') }}<ArrowUp v-if="dateColumns" :size="11"/></span>
        <span>{{ restoring&&dateColumns?'日期变化':summary.postponed?'推迟天数':summary.advanced?'提前天数':'变化' }}</span><i/></div>
      <button v-for="r in filtered.slice(0,limit)" :key="r.id" class="vh-task vh-grid" :aria-label="r.title+'，查看任务明细'" aria-haspopup="dialog" @click="selected=r">
        <span class="vh-task-name"><strong>{{ r.title }}</strong><small>{{ r.subject }}<template v-if="r.module&&r.module!==r.subject"> · {{ r.module }}</template></small></span>
        <span class="vh-old-value" :title="rowValue(r,'before',summary.scheduleOnly)">{{ rowValue(r,'before',summary.scheduleOnly) }}</span>
        <ArrowRight class="vh-row-arrow" :size="14"/>
        <span class="vh-new-value" :title="rowValue(r,'after',summary.scheduleOnly)">{{ rowValue(r,'after',summary.scheduleOnly) }}</span>
        <span class="vh-change-label">{{ difference(r) }}</span><ChevronRight class="vh-row-more" :size="14"/>
      </button>
      <div v-if="!filtered.length" class="vh-empty"><p>没有找到匹配的任务</p><button class="text-link" @click="subject='';query=''">清除筛选</button></div>
      <footer v-else class="vh-task-foot"><small>已显示 {{ Math.min(limit,filtered.length) }} / {{ filtered.length }} 项</small>
        <button v-if="limit<filtered.length" data-action="more" class="text-link" @click="limit+=20">查看更多任务 <ChevronDown :size="14"/></button></footer>
    </template>
    <p v-else class="vh-empty">这两版的任务内容、预计用时和日程相同。</p>
    <VersionTaskDetail v-if="selected" :row="selected" :previous="comparison.previous.number" :version="comparison.version.number" :latest="latest" :set-id="setId" @close="selected=null"/>
  </section>
</template>
