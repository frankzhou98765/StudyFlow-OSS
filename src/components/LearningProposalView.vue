<script setup lang="ts">
import {BookOpen, Info, List} from 'lucide-vue-next';
import {availabilityLabel} from '../availability';
import {computed,ref,watch} from 'vue';
import TaskPreviewRow from './TaskPreviewRow.vue';
import {subjectLabel} from '../taskSteps';
import SourceComparison from './SourceComparison.vue';
import SqliteExampleCard from './SqliteExampleCard.vue';
import {proposalDate,proposalDays,type LearningProposal,type LearningRoute} from '../learningProposal';
const props=defineProps<{data:LearningProposal;routeOnly?:false;planPage?:false}|{data:LearningRoute;routeOnly:true;planPage?:boolean}>();
const page=ref(0),pageSize=28;
const studyOrder=computed(()=>{
 const order=new Map<number,number>();
 if(!props.routeOnly&&props.data.granularity==='day'&&props.data.estimated_end){
  const scheduled=props.data.recurring.length?proposalDays(props.data):props.data.days;
  for(const day of [...scheduled].sort((a,b)=>a.day-b.day)){
   if(day.blocks.length)order.set(day.day,order.size+1);
  }
 }
 return order;
});
function dayLabel(day:number){
 const date=proposalDate(props.data.window_start,day),order=studyOrder.value.get(day);
 return order?`第 ${order} 个学习日 · ${date}`:date;
}
const pages=computed(()=>Math.max(1,Math.ceil(props.data.window_days/pageSize)));
watch(()=>[props.data.window_start,props.data.window_days],()=>page.value=0);
const days=computed(()=>props.routeOnly?[]:proposalDays(props.data as LearningProposal,page.value*pageSize,(page.value+1)*pageSize));
const compact=computed(()=>days.value.some(day=>day.blocks.some(b=>b.completion_standard)));
const courseGroups=computed(()=>{
 const groups=new Map<string,string[]>();
 for(const m of props.data.modules){
   if(!m.exam_subject)continue;
   const courses=groups.get(m.exam_subject)||[];
   courses.push(m.name);groups.set(m.exam_subject,courses);
 }
 return groups;
});
const examples=computed(()=>days.value.flatMap(day=>day.blocks.filter(block=>block.exercise_example).map(block=>({day:day.day,block}))));
</script>
<template>
 <section class="learning-proposal" :class="{'route-only':routeOnly,'plan-route-body':planPage}" aria-label="学习方案">
  <slot v-if="planPage"/>
  <header v-if="!routeOnly"><span>{{ data.detail==='full'?'完整方案':'学习方案' }}</span><h3>{{ data.goal.title }}</h3><p>{{ data.goal.outcome }}</p><p v-if="!data.undated_route&&!data.granularity">{{ data.goal.start_date }} — {{ data.goal.end_date }} · {{ availabilityLabel(data.goal) }}</p></header>
  <p v-if="!routeOnly">{{ data.explanation }}</p>
  <dl v-if="courseGroups.size" class="daily-card-lines" aria-label="考试科目与学习科目"><template v-for="[name,courses] in courseGroups" :key="name"><dt>{{ name }}</dt><dd>{{ courses.join('、') }}</dd></template></dl>
  <p v-if="!planPage && data.estimated_end && !data.undated_route">预计结束日期 {{ data.goal.end_date }}（估算）</p>
  <details data-disclosure="inline" v-if="data.source_context?.sources.length" class="proposal-source-basis"><summary><BookOpen :size="16" aria-hidden="true" class="disclosure-icon"/>资料依据与适用范围</summary><SourceComparison :sources="data.source_context.sources"/><p>{{ data.source_context.notice }}</p><article v-for="source in data.source_context.sources" :key="source.source_id"><strong>{{ source.title }}</strong><p>{{ source.message }}</p><small v-if="source.quote_matched">引用片段已匹配原文；适用性仍按上述说明判断。</small></article></details>
  <details data-disclosure="inline" v-if="!planPage" :open="!routeOnly"><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/>方案依据与假设</summary><div class="proposal-conditions"><div v-if="data.known.length"><h4>已知条件</h4><ul><li v-for="s in data.known" :key="s">{{ s }}</li></ul></div><div v-if="data.assumptions.length"><h4>待确认与规划假设</h4><ul><li v-for="s in data.assumptions" :key="s">{{ s }}</li></ul></div></div></details>
  <section v-if="routeOnly && !planPage" role="region" aria-label="全周期路线表">
   <header class="saved-route-heading"><h4>完整阶段路线</h4><span>{{ data.stages.length }} 个阶段</span></header>
   <ol class="saved-route-stages">
    <li v-for="(stage,i) in data.stages" :key="i">
     <span class="saved-route-index">{{ i+1 }}</span>
     <div><strong>{{ stage.name }}</strong><p>{{ stage.focus }}</p></div>
     <small v-if="!data.undated_route">{{ proposalDate(data.goal.start_date,stage.start_day) }} — {{ proposalDate(data.goal.start_date,stage.end_day) }}</small>
    </li>
   </ol>
  </section>
  <template v-else-if="!routeOnly">
  <h4>全周期阶段路线</h4>
  <div class="proposal-table-scroll" role="region" aria-label="全周期路线表" tabindex="0"><table class="proposal-route-table"><thead><tr><th>阶段</th><th v-if="!data.undated_route">时间范围</th><th>重点与里程碑</th></tr></thead><tbody><tr v-for="s in data.stages" :key="s.name"><th scope="row">{{ s.name }}</th><td v-if="!data.undated_route" class="proposal-route-date">{{ proposalDate(data.goal.start_date,s.start_day) }} — {{ proposalDate(data.goal.start_date,s.end_day) }}</td><td class="proposal-route-focus">{{ s.focus }}</td></tr></tbody></table></div></template>
  <template v-if="data.granularity==='week'"><h4>每周学习主题</h4><ol><li v-for="w in data.week_themes" :key="w.start">{{ w.theme }}</li></ol></template>
  <h4 v-if="!data.granularity">时间分配与学习方法</h4>
  <details data-disclosure="inline" v-fold v-if="data.paths?.length" class="proposal-stage-paths"><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>查看阶段内的学习顺序</summary><article v-for="path in data.paths" :key="path.stage+'-'+path.module"><strong>{{ data.stages[path.stage]?.name }} · {{ data.modules[path.module]?.name }}</strong><p>{{ path.topics.join(' → ') }}</p></article></details>
  <ul v-if="!data.granularity" class="proposal-modules"><li v-for="m in data.modules" :key="m.name"><strong>{{ m.name }} · 每周建议 {{ m.weekly_minutes }} 分钟</strong><p>{{ m.method }}</p></li></ul>
  <template v-if="!routeOnly&&(!data.granularity||data.granularity==='day')">
   <h4>近期每日安排 · {{ data.window_start }} 起 {{ data.window_days }} 天</h4>
   <nav v-if="pages>1" class="proposal-pagination" aria-label="每日安排分页"><button type="button" class="button secondary" :disabled="page===0" @click="page--">上一段日期</button><span>第 {{ page*pageSize+1 }}–{{ Math.min((page+1)*pageSize,data.window_days) }} 天，共 {{ data.window_days }} 天</span><button type="button" class="button secondary" :disabled="page+1===pages" @click="page++">下一段日期</button></nav><div v-if="!compact" class="proposal-table-scroll" role="region" aria-label="日期与学习模块任务表" tabindex="0"><table class="proposal-daily-table"><thead><tr><th>日期</th><th v-for="m in data.modules" :key="m.name">{{ m.name }}</th><th>复盘与休息</th><th>合计</th></tr></thead><tbody><tr v-for="day in days" :key="day.day"><th scope="row">{{ dayLabel(day.day) }}</th><td v-for="(m,index) in data.modules" :key="m.name"><template v-for="(b,k) in day.blocks.filter(b=>b.module===index)" :key="b.plan_item_id||k"><TaskPreviewRow :task="{title:b.topic,description:b.content,completion_standard:b.completion_standard,steps:b.steps,learning_topic:b.topic,proposal_block:true}"/><small v-if="b.repeat_reason">重复目的：{{ b.repeat_reason }}</small><small v-if="b.estimate_known!==false&&b.minutes>0">{{ b.minutes }} 分钟</small></template><span v-if="!day.blocks.some(b=>b.module===index)">—</span></td><td><span v-if="day.kind==='rest'">休息</span><div v-for="(b,k) in day.blocks.filter(b=>b.module===null)" :key="b.plan_item_id||k"><TaskPreviewRow :task="{title:b.topic,description:b.content,completion_standard:b.completion_standard,steps:b.steps,learning_topic:b.topic,proposal_block:true}"/><small v-if="b.repeat_reason"> · 重复目的：{{ b.repeat_reason }}</small></div><small>{{ day.note }}</small></td><td>{{ day.kind==='preserved'?'保持原时长':day.blocks.reduce((n,b)=>n+b.minutes,0)+' 分钟' }}</td></tr></tbody></table></div>
   <div class="proposal-mobile-days" :class="{'compact-card-days':compact}"><article v-for="day in days" :key="day.day"><h5>{{ dayLabel(day.day) }} · {{ day.kind==='preserved'?'原安排保留':day.kind==='rest'?'休息':day.blocks.reduce((n,b)=>n+b.minutes,0)+' 分钟' }}</h5><div v-for="(b,k) in day.blocks" :key="b.plan_item_id||k"><strong v-if="!b.completion_standard">{{ b.module===null?'综合复盘':data.modules[b.module].name }}<template v-if="b.estimate_known!==false&&b.minutes>0"> · {{ b.minutes }} 分钟</template></strong><TaskPreviewRow :task="{title:b.topic,description:b.content,completion_standard:b.completion_standard,minutes:b.minutes,steps:b.steps,learning_topic:b.topic,proposal_block:true}" :context="b.completion_standard?subjectLabel(b.exam_subject||(b.module===null?undefined:data.modules[b.module].exam_subject),b.subject||(b.module===null?undefined:data.modules[b.module].name)):undefined"/><small v-if="b.repeat_reason">重复目的：{{ b.repeat_reason }}</small></div><p v-if="day.note">{{ day.note }}</p></article></div>
  </template>
  <template v-if="!planPage"><h4>每周复盘与调整</h4><p>{{ data.review_rule }}</p></template>
  <section v-for="item in examples" :key="item.block.plan_item_id||item.day+'|'+item.block.content" aria-label="任务附带的练习输入与查询"><h4>{{ proposalDate(data.window_start,item.day) }} · {{ item.block.module===null?'综合复盘':data.modules[item.block.module].name }}</h4><SqliteExampleCard v-if="item.block.exercise_example" :value="item.block.exercise_example"/></section>
  <p v-if="!planPage" class="proposal-footnote">本次全部具体日期任务确认后进入日历，长范围按段查看。未安排日期的阶段仍是路线；远期具体任务为预排，可根据反馈调整。任务完成率不代表整个目标完成，专注用时不等于掌握程度。</p>
 </section>
</template>
<style>
.learning-proposal.route-only{padding:16px;border-radius:12px}
.saved-route-heading{display:flex;align-items:center;justify-content:space-between;gap:10px}
.learning-proposal .saved-route-heading h4{margin:0}
.saved-route-stages{list-style:none;margin:6px 0 0;padding:0}
.saved-route-stages li{display:grid;grid-template-columns:22px minmax(0,1fr) auto;align-items:start;gap:8px;border-bottom:1px solid var(--border);padding:10px 0}
.saved-route-stages li:last-child{border-bottom:0}
.saved-route-stages li p{margin:1px 0!important;font-size:12px;color:var(--muted)}
.saved-route-heading span,.saved-route-stages li small{font-size:11px;color:var(--muted)}
.saved-route-index{border-radius:50%;width:22px;height:22px;display:grid;place-items:center;background:var(--success-soft);color:var(--success);font-size:12px}
@media(max-width:560px){.saved-route-stages li{grid-template-columns:22px minmax(0,1fr)}.saved-route-stages li small{grid-column:2}}
.proposal-pagination{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin:12px 0;font-size:12px}.learning-proposal{border:1px solid var(--border);background:var(--card,var(--surface));border-radius:20px;padding:24px;min-width:0;line-height:1.7}.learning-proposal h3{font-size:22px;margin:4px 0 12px}.learning-proposal h4{font-size:16px;margin:24px 0 10px}.learning-proposal p{white-space:normal!important;margin:6px 0!important}.learning-proposal header>span,.proposal-footnote,.learning-proposal small{color:var(--muted)}.proposal-conditions{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:20px}.proposal-conditions ul,.proposal-modules{padding-left:20px}.proposal-modules{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 28px}.proposal-table-scroll{overflow:auto;max-width:100%;border:1px solid var(--border);border-radius:12px}.learning-proposal table{border-collapse:collapse;width:100%;font-size:14px}.learning-proposal td,.learning-proposal th{padding:12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--border)}.learning-proposal th{font-weight:600}.proposal-daily-table td{min-width:150px}.proposal-daily-table th:first-child{min-width:110px}.proposal-mobile-days{display:none}.proposal-mobile-days.compact-card-days{display:block}.proposal-footnote{font-size:13px;border-top:1px solid var(--border);padding-top:14px}.conversation-compact .learning-proposal{padding:14px}.conversation-compact .proposal-daily-table{display:none}.conversation-compact .proposal-mobile-days{display:block}.proposal-mobile-days article{padding:12px 0;border-bottom:1px solid var(--border)}.proposal-mobile-days h5{font-size:15px;margin:4px 0 12px}.proposal-mobile-days article>div{margin:12px 0}
@media(max-width:650px){.learning-proposal{padding:16px}.proposal-daily-table{display:none}.proposal-mobile-days{display:block}.proposal-conditions{grid-template-columns:1fr;gap:0}}

.conversation-compact .proposal-route-table,.conversation-compact .proposal-route-table tbody,.conversation-compact .proposal-route-table tr,.conversation-compact .proposal-route-table th,.conversation-compact .proposal-route-table td{display:block;width:auto}.conversation-compact .proposal-route-table thead{display:none}.conversation-compact .proposal-route-table tr{padding:12px}.conversation-compact .proposal-route-table th,.conversation-compact .proposal-route-table td{padding:4px 0;border:0}.conversation-compact .proposal-route-table tr+tr{border-top:1px solid var(--border)}.proposal-route-date{font-size:13px;color:var(--muted)}
@media(max-width:650px){.proposal-route-table,.proposal-route-table tbody,.proposal-route-table tr,.proposal-route-table th,.proposal-route-table td{display:block;width:auto}.proposal-route-table thead{display:none}.proposal-route-table tr{padding:12px}.proposal-route-table th,.proposal-route-table td{padding:4px 0;border:0}.proposal-route-table tr+tr{border-top:1px solid var(--border)}.proposal-route-focus{font-size:14px}}
</style>
