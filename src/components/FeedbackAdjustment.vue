<script setup lang="ts">
import { Plus } from 'lucide-vue-next';
import {MessageSquare, Info, ChartColumn} from 'lucide-vue-next';
import ReadingDrawer from './ReadingDrawer.vue';
import {ref} from 'vue';
import type {ChatProposal} from '../composables/useConversations';
import SqliteExampleCard from './SqliteExampleCard.vue';
defineProps<{draft:ChatProposal;showChanges?:boolean}>();
const visible=ref(8),visibleChanges=ref(6),visibleDays=ref(8);
function dates(rows:{date:string;minutes:number}[]){return rows.length?`${rows[0].date} — ${rows[rows.length-1].date} · ${rows.length} 天 · ${rows.reduce((n,d)=>n+d.minutes,0)} 分钟`:'暂无日期';}
</script>
<template>
 <div class="feedback-adjustment" aria-label="学习反馈与调整依据">
  <span class="feedback-origin">{{ draft.restoration?'历史版本恢复':draft.origin==='simulation'?'模拟模型建议':draft.origin==='model'?'模型反馈调整':'本地进度重排' }}</span>
  <p v-if="draft.restoration" class="feedback-note">来源 V{{ draft.restoration.number }}。恢复未完成任务的内容和每日投入，依据当前进度重新排期；当前日期窗口与固定安排保留。保留 {{ draft.restoration.retained_task_ids.length }} 项后来新增任务，保护 {{ draft.restoration.protected_completed_ids.length }} 项已完成记录。</p>
  <ul v-if="draft.restoration?.unavailable_tasks.length"><li v-for="task in draft.restoration.unavailable_tasks" :key="task.id">{{ task.title }}：{{ task.reason }}</li></ul>
  <p v-if="draft.origin==='simulation'" class="feedback-note">人工构造的模拟建议，用于验证调整流程，内容质量尚未经过真实模型验收。</p>
  <p v-if="draft.blocking_reason" class="feedback-warning" role="status">{{ draft.blocking_reason }}。请基于最新情况重新预览，当前不能应用。</p>
  <section v-if="draft.conflict_details" aria-label="时间冲突明细"><p>{{ draft.conflict_details.date }} 合计 {{ draft.conflict_details.required }} 分钟，可用 {{ draft.conflict_details.available }} 分钟。</p><ul><li v-for="(item,i) in draft.conflict_details.contributors" :key="i">{{ item.title }}：{{ item.minutes }} 分钟</li></ul><p class="feedback-note">请先核对是否同时执行这些计划，可在计划中调整参与排期或时间。当前没有替你暂停任何计划。</p></section>
  <template v-if="draft.learning_basis">
   <p class="feedback-note">以下为准备这份草案时的学习记录；后续反馈单独保留，不回写历史预览。</p>
   <dl class="feedback-metrics"><div><dt>已完成 / 部分完成</dt><dd>{{ draft.learning_basis.progress.completed_tasks }} / {{ draft.learning_basis.progress.partial_tasks }} 项</dd></div><div><dt>任务累计用时</dt><dd>{{ draft.learning_basis.progress.actual_minutes }} 分钟</dd></div><div><dt>已确认专注</dt><dd>{{ draft.learning_basis.progress.focus_rounds }} 轮 · {{ Math.round(draft.learning_basis.progress.focus_seconds/60*10)/10 }} 分钟</dd></div></dl>
   <p class="feedback-note">反馈共 {{ draft.learning_basis.progress.feedback_count }} 条。累计打卡用时不重复相加，专注用时单列；已用时间不自动换算成完成比例。已完成任务和固定时段保留。</p>
   <details data-disclosure="inline"><summary><MessageSquare :size="16" aria-hidden="true" class="disclosure-icon"/>查看学习反馈依据</summary><blockquote v-for="item in draft.learning_basis.evidence" :key="item.id"><strong>{{ item.title }}</strong><p>{{ item.detail||'未填写文字反馈' }}</p><p v-if="item.difficulty">记录难度 {{ item.difficulty }} / 5 · 当时累计 {{ item.actual_minutes }} 分钟</p></blockquote></details>
   <details data-disclosure="inline" v-if="draft.learning_basis.changes.length"><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/>查看局部修改理由</summary><article v-for="item in draft.learning_basis.changes.slice(0,visibleChanges)" :key="item.task_id"><strong>{{ item.title }}</strong><p>{{ item.reason }}</p><blockquote v-for="evidence in item.evidence" :key="evidence.id"><strong>{{ evidence.title }}</strong><p>{{ evidence.detail||'未填写文字反馈' }}</p></blockquote></article><button data-action="more" v-if="draft.learning_basis.changes.length>visibleChanges" class="text-link action-control action-link" @click="visibleChanges+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看修改理由</button><small v-else-if="draft.learning_basis.changes.length>20" class="action-list-total" role="status">已显示全部 {{ draft.learning_basis.changes.length }} 项</small></details>
  </template>
  <p v-if="draft.before" class="feedback-note">安排期限：{{ draft.before.end_date }} → {{ draft.end_date }}。学习时间与日期变化也需一并核对。</p>
  <template v-for="change in draft.changes" :key="change.after.id"><section v-if="change.after.exercise_example" aria-label="本次任务的练习输入与查询"><h4>{{ change.after.date }} · {{ change.after.title }}</h4><SqliteExampleCard :value="change.after.exercise_example"/></section></template>
  <section v-if="draft.phase_impact" aria-label="阶段日期与期限影响">
   <h4>阶段日期与期限影响</h4>
   <p>未完成安排顺延 {{ draft.phase_impact.shift_days }} 天，{{ draft.phase_impact.shifted_tasks }} 项任务的开始日期变化。目标期限：{{ draft.phase_impact.deadline_before }} → {{ draft.phase_impact.deadline_after }}。</p>
   <p v-if="draft.phase_impact.fixed_deadline">固定日期：{{ draft.phase_impact.fixed_deadline }}</p>
   <article v-for="phase in draft.phase_impact.phases" :key="phase.id"><strong>{{ phase.name }}</strong><p>{{ phase.before.start_date }} — {{ phase.before.end_date }} → {{ phase.after.start_date }} — {{ phase.after.end_date }}</p><p>可用 {{ phase.available_days_before }} → {{ phase.available_days_after }} 天<span v-if="phase.deadline_limited">，受目标期限约束</span></p></article>
   <p class="feedback-warning">{{ draft.phase_impact.warning }}</p>
   <details data-disclosure="inline" v-fold><summary><ChartColumn :size="16" aria-hidden="true" class="disclosure-icon"/>查看每日投入变化（{{ draft.phase_impact.daily_totals.length }} 天）</summary><p v-for="day in draft.phase_impact.daily_totals.slice(0,visibleDays)" :key="day.date">{{ day.date }}：{{ day.before }} → {{ day.after }} 分钟</p><button data-action="more" v-if="draft.phase_impact.daily_totals.length>visibleDays" class="text-link action-control action-link" @click="visibleDays+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看每日投入</button><small v-else-if="draft.phase_impact.daily_totals.length>20" class="action-list-total" role="status">已显示全部 {{ draft.phase_impact.daily_totals.length }} 项</small></details>
  </section>
  <ReadingDrawer title="内容变化" :preview="showChanges">
    <template #trigger>查看内容变化（{{ draft.task_differences?.length||0 }} 项）</template>
    <article v-for="change in draft.task_differences?.slice(0,visibleChanges)" :key="change.id"><strong>{{ change.added?'新增活动 · ':'' }}{{ change.title }}</strong>
      <p v-for="field in change.fields" :key="field.label" class="reading-change-field"><b>{{ field.label }}：</b><span>{{ field.before??'未设置' }}</span> → <span>{{ field.after??'未设置' }}</span></p>
    </article>
    <button data-action="more" v-if="(draft.task_differences?.length||0)>visibleChanges" class="text-link action-control action-link" @click="visibleChanges+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看内容变化</button><small v-else-if="(draft.task_differences?.length||0)>20" class="action-list-total" role="status">已显示全部 {{ (draft.task_differences?.length||0) }} 项</small>
  </ReadingDrawer>
  <ReadingDrawer v-if="draft.date_changes?.length" title="日期影响" :preview="showChanges">
    <template #trigger>查看日期影响（{{ draft.date_changes.length }} 项任务）</template>
    <article v-for="entry in draft.date_changes.slice(0,visible)" :key="entry.task_id"><strong>{{ entry.title }}</strong>
      <div class="reading-date-pair"><p><b>原来</b>{{ dates(entry.before) }}</p><p><b>修改后</b>{{ dates(entry.after) }}</p></div>
    </article>
    <button data-action="more" v-if="draft.date_changes.length>visible" class="text-link action-control action-link" @click="visible+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看日期影响</button><small v-else-if="draft.date_changes.length>20" class="action-list-total" role="status">已显示全部 {{ draft.date_changes.length }} 项</small>
  </ReadingDrawer>
  <p v-if="draft.workload" class="feedback-note">未完成任务预计后续投入 {{ draft.workload.workload.remaining_minutes }} 分钟；建议容量缺口 {{ draft.workload.workload.shortage_minutes }} 分钟。{{ draft.workload.workload.over_budget_days||0 }} 天超出每日建议。日期可排下不代表估时或学习效果已验证。</p>
 </div>
</template>
<style scoped>
.feedback-adjustment{font-size:13px;line-height:1.8;min-width:0;overflow-wrap:anywhere}.feedback-origin{display:inline-block;background:var(--accent-soft);color:var(--accent-ink);padding:2px 8px;border-radius:6px;font-size:11px;margin:12px 0 0}.feedback-note{color:var(--muted);font-size:12px}.feedback-warning{border-left:3px solid var(--warning);padding-left:12px;color:var(--warning)}.feedback-metrics{display:flex;flex-wrap:wrap;gap:12px 24px;margin:16px 0}.feedback-metrics dt{font-size:11px;color:var(--muted)}.feedback-metrics dd{margin:4px 0;font-weight:600}.feedback-adjustment details{margin:16px 0}.feedback-adjustment summary{cursor:pointer}.feedback-adjustment blockquote{margin:12px 0;border-left:3px solid var(--border);padding-left:12px}.feedback-adjustment article{border:1px solid var(--border);padding:12px;border-radius:12px;margin:12px 0}.feedback-adjustment p{margin:7px 0}
</style>
