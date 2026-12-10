<script setup lang="ts">
import {SlidersHorizontal, FileText, History} from 'lucide-vue-next';
import {computed,ref,watch} from 'vue';
import {ChevronRight,Pencil} from 'lucide-vue-next';
import {changeKey,weekDayName,type ProposalChange,type TaskEdits} from '../learningProposal';
import {taskTitle,subjectLabel} from '../taskSteps';
import TaskPreviewRow from './TaskPreviewRow.vue';
import SqliteExampleCard from './SqliteExampleCard.vue';
const props=defineProps<{days:Map<string,ProposalChange[]>;selected:string;item:string;editing:boolean;edits:TaskEdits;legacy:boolean;busy:boolean}>();
const emit=defineEmits<{choose:[row:ProposalChange];edit:[row:ProposalChange,patch:TaskEdits[string]]}>();
const body=ref<HTMLElement|null>(null);
watch(()=>props.selected,date=>{
 if(!props.editing)body.value?.querySelector<HTMLElement>(`[data-agenda-group="${date}"]`)?.scrollIntoView({block:'nearest'});
},{flush:'post'});
const entries=computed(()=>Array.from(props.days.values()).flat());
const active=computed(()=>{const rows=props.days.get(props.selected);return rows?.find(row=>changeKey(row)===props.item)||rows?.[0];});
const presentation=(row:ProposalChange)=>({...row.after,minutes:row.after.estimate_known===false?0:row.after.minutes,learning_topic:row.after.learning_topic||row.after.title,proposal_block:true});
const subject=(row:ProposalChange)=>subjectLabel(row.after.exam_subject,row.after.subject);
const time=(row:ProposalChange)=>row.after.estimate_known===false||!row.after.minutes?'待估时':row.after.minutes+' 分钟';
</script>
<template>
 <section ref="body" class="confirm-tasks week-agenda-body" aria-label="本次待保存任务" :class="{'week-agenda-edit':editing}">
  <template v-if="editing">
   <aside class="agenda-index"><h3>本周任务 <small>{{entries.length}} 项</small></h3>
    <button v-for="row in entries" :key="changeKey(row)" :disabled="busy" :aria-pressed="row===active" @click="emit('choose',row)">
     <time :datetime="row.after.date">{{row.after.date.slice(5).replace('-','.')}}</time><span>{{taskTitle(presentation(row))}}</span><Pencil v-if="row===active" :size="14"/><ChevronRight v-else :size="14"/>
    </button>
   </aside>
   <article v-if="active" :key="changeKey(active)" class="confirm-task agenda-form"><header><h3>{{taskTitle(presentation(active))}}</h3><small>{{active.after.date}} · {{weekDayName(active.after.date)}} · {{time(active)}}</small></header>
    <label>当日任务<textarea :aria-label="active.after.date+' 的'+(active.after.subject||'学习')+'任务'" :disabled="busy" required :value="edits[changeKey(active)]?.content??active.after.description" @input="emit('edit',active,{content:($event.target as HTMLTextAreaElement).value})"/></label>
    <label v-if="active.after.completion_standard">完成标准<textarea required :disabled="busy" :value="edits[changeKey(active)]?.completion_standard??active.after.completion_standard" @input="emit('edit',active,{completion_standard:($event.target as HTMLTextAreaElement).value})"/></label>
    <details data-disclosure="inline" v-if="legacy" class="task-fields"><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>任务设置</summary>
     <label>关联主题<input maxlength="120" :disabled="busy" :value="edits[changeKey(active)]?.topic??active.after.learning_topic" @input="emit('edit',active,{topic:($event.target as HTMLInputElement).value})"></label>
     <label v-if="active.after.estimate_known!==false">建议分钟<input type="number" min="1" max="1440" :disabled="busy" :value="edits[changeKey(active)]?.minutes??active.after.minutes" @input="emit('edit',active,{minutes:($event.target as HTMLInputElement).valueAsNumber})"></label>
    </details>
    <SqliteExampleCard v-if="active.after.exercise_example" :value="active.after.exercise_example"/>
   </article>
   <p v-else class="agenda-empty">当天没有待编辑任务，可选择其他日期。</p>
  </template>
  <template v-else>
   <div class="agenda-column-head" aria-hidden="true"><span>日期</span><span>学习任务</span><span>完成标准</span><span>预计用时</span><span>操作</span></div>
   <section v-for="[date,rows] in days" :key="date" :aria-label="date" :data-agenda-group="date">
    <article v-for="row in rows" :key="changeKey(row)" class="confirm-task week-agenda-row" :class="{'agenda-current':selected===date,'agenda-standard':!!row.after.completion_standard}">
     <time :datetime="date" class="agenda-stamp"><b>{{date.slice(5).replace('-','.')}}</b><small>{{weekDayName(date)}}</small></time>
     <TaskPreviewRow :task="presentation(row)" :context="subject(row)" open/>
     <span v-if="!row.after.completion_standard||!row.after.minutes||row.after.estimate_known===false" class="agenda-time">{{time(row)}}</span>
     <button class="agenda-edit-button" :aria-label="'编辑：'+taskTitle(presentation(row))" :disabled="busy" @click="emit('choose',row)"><Pencil :size="14"/>编辑</button>
     <details data-disclosure="inline" v-fold v-if="row.after.exercise_example" class="agenda-extra"><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>练习示例</summary><SqliteExampleCard :value="row.after.exercise_example"/></details>
     <details data-disclosure="inline" v-if="row.before" class="agenda-extra"><summary><History :size="16" aria-hidden="true" class="disclosure-icon"/>已修改 · 原安排</summary><TaskPreviewRow :task="row.before" open/><small v-if="row.before.minutes>0">原预计 {{row.before.minutes}} 分钟</small>
      <small v-for="a in row.allocations" :key="a.id">{{a.date}} {{a.start_time?a.start_time+'–'+a.end_time:'（只保留日期）'}}</small>
     </details>
    </article>
   </section>
  </template>
 </section>
</template>
