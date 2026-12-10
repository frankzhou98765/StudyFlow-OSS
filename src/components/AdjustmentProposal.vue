<script setup lang="ts">
import { ArrowRight, ChevronDown, Layers3, RefreshCw, Trash2 } from 'lucide-vue-next';
import {CalendarDays, Info} from 'lucide-vue-next';
import {taskTitle} from '../taskSteps';
import { Check } from 'lucide-vue-next';
import {reducedMotion} from '../disclosureMotion';
import {defineAsyncComponent,nextTick,ref} from 'vue';
const FeedbackAdjustment=defineAsyncComponent(()=>import('./FeedbackAdjustment.vue'));
import type { ChatProposal } from '../composables/useConversations';
const opened=ref(false),preview=ref<HTMLElement|null>(null),confirm=ref<HTMLButtonElement|null>(null);
async function reveal(){
  const el=preview.value;
  const from=el?.getBoundingClientRect().height||0;
  opened.value=true;
  await nextTick();
  if(el&&!reducedMotion()&&el.animate){
    el.dataset.opening='';
    const motion=el.animate([{height:from+'px'},{height:el.getBoundingClientRect().height+'px'}],{duration:160,easing:'cubic-bezier(.2,0,.2,1)'});
    motion.onfinish=()=>{delete el.dataset.opening;};
  }
  (confirm.value&&!confirm.value.disabled?confirm.value:el)?.focus({preventScroll:true});
}
defineProps<{setId?:string;goalId?:string|null;draft:ChatProposal;busy:boolean;beforeBudget?:number;showSummary?:boolean}>();
defineEmits<{resolve:[id:string,apply:boolean];refresh:[];wholeShift:[];phaseShift:[]}>();
</script>
<template>
 <section class="conversation-proposal" :aria-label="'调整草案 '+draft.id" :data-proposal-id="draft.id">
  <span class="conversation-proposal-state">{{ {pending:'待确认',applied:setId?'已更新计划':'已应用',cancelled:'已放弃'}[draft.status]||draft.status }}</span>
  <h3>调整方案预览</h3><p v-if="showSummary||draft.kind==='feedback_adjustment'" class="proposal-summary">{{ draft.summary }}</p>
  <strong><template v-if="draft.status==='pending'&&beforeBudget!==undefined">{{ beforeBudget }} → {{ draft.daily_minutes }} 分钟</template><template v-else>每天 {{ draft.daily_minutes }} 分钟</template> · 期限 {{ draft.end_date }}</strong>
  <div ref="preview" class="proposal-preview" tabindex="-1" aria-label="计划调整明细">
  <FeedbackAdjustment v-if="draft.kind==='feedback_adjustment'" :draft="draft" :show-changes="opened"/>
  <button data-action="load" v-action-pending="busy" v-if="opened&&draft.date_policy==='overdue-independent-tasks-2'&&draft.status==='pending'&&!draft.stale" class="text-link action-control action-outline" :disabled="busy" @click="$emit('wholeShift')">预览整体改期</button>
  <button data-action="load" v-action-pending="busy" v-if="draft.phase_adjustment_available&&draft.status==='pending'&&!draft.stale" class="button secondary action-control action-outline" :disabled="busy" @click="$emit('phaseShift')">预览阶段顺延</button>
  <button data-action="load" v-action-pending="busy" v-if="draft.kind==='feedback_adjustment'&&draft.status==='pending'" class="text-link action-control action-outline" :disabled="busy" @click="$emit('refresh')"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>刷新调整状态</button>
  <details data-disclosure="section" v-fold v-else :open="!!setId&&opened"><summary><CalendarDays :size="16" aria-hidden="true" class="disclosure-icon"/>查看变更与每日安排</summary><div v-for="(change,j) in draft.changes" :key="j" class="proposal-change"><strong>{{ taskTitle(change.after) }}</strong><p>{{ change.before?change.before.date+' · '+change.before.minutes+' 分钟 → ':'新增 · ' }}{{ change.after.date }} · {{ change.after.minutes }} 分钟</p></div><p v-if="!draft.changes.length">任务内容保持原样，请核对日期安排与预算。</p><p v-for="day in draft.daily_totals||[]" :key="day.date">{{ day.date }}：{{ day.before }} → {{ day.after }} 分钟 ／ {{ day.capacity }} 分钟预算</p></details>
  <details data-disclosure="inline" v-if="draft.trace?.length"><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/>调整依据</summary><ol><li v-for="(item,i) in draft.trace" :key="i">{{ item }}</li></ol></details>
  </div>
  <div v-if="draft.status==='applied'&&setId&&goalId" class="proposal-actions">
    <RouterLink data-action="nav" class="button primary action-control action-link" :to="{path:'/sets/'+setId+'/plan',query:{goal:goalId}}">查看学习计划<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink>
    <RouterLink data-action="nav" class="button secondary action-control action-link" :to="{path:'/sets/'+setId+'/daily',query:{goal:goalId,date:draft.changes?.[0]?.after.date}}">查看每日任务<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink>
  </div>
  <div v-if="draft.status==='pending'" class="conversation-proposal-actions">
   <button data-action="reveal" v-if="setId&&!opened" class="button primary action-control action-outline" :disabled="busy" @click="reveal"><Layers3 class="action-symbol" :size="15" aria-hidden="true"/>查看计划<ChevronDown class="action-chevron" :size="14" aria-hidden="true"/></button>
   <button ref="confirm" data-action="save" v-action-pending="busy" v-else class="button primary action-control action-primary" :disabled="busy||draft.can_apply===false" @click="$emit('resolve',draft.id,true)"><Check :size="14"/>{{ setId?'确认更新计划':'确认应用调整' }}</button><button data-action="abandon" v-action-pending="busy" class="button secondary action-control action-caution" :disabled="busy" @click="$emit('resolve',draft.id,false)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>放弃这次调整</button></div>
 </section>
</template>
