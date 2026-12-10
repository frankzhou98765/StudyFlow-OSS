<script setup lang="ts">
import {Check, Layers3} from 'lucide-vue-next';
import { Flag, ListTree, CalendarDays } from 'lucide-vue-next';
import type { PlanningScope, ScopePreview, TargetContext } from '../planningTypes';
defineProps<{target:TargetContext;scope?:PlanningScope|null;preview?:ScopePreview|null;startDate:string;endDate:string;minutes:number;scheduled?:boolean}>();
function duration(value:number|null){return value===null?'投入待估计':`${value.toLocaleString('zh-CN')} 分钟${value>=60?'（'+Number((value/60).toFixed(1))+' 小时）':''}`;}
</script>
<template>
 <section class="planning-overview panel" aria-label="长期路线与本期范围">
  <header class="planning-overview-header"><span class="planning-scope-icon"><ListTree :size="20"/></span><div><h2>学习目标与安排</h2><p>先看目标与范围，再展开课程和每天的安排。</p></div></header>
  <div class="planning-levels">
   <article><span class="planning-level-label"><Flag :size="14"/>长期目标</span><h3>{{ target.subject||'学习方向待明确' }}</h3><p>{{ target.outcome||'最终成果待明确' }}</p><small v-if="target.exam_year">{{ target.exam_year }} 年参加考试<span v-if="target.enrollment_year"> · {{ target.enrollment_year }} 年入学</span></small><small v-if="target.fixed_deadline">固定节点：{{ target.fixed_deadline }}</small><small v-else-if="target.exam_year">具体考试日期尚未核定，不猜测考试日。</small></article>
   <article><span class="planning-level-label"><ListTree :size="14"/>本期范围</span><h3>{{ scope?.period_focus||'本期重点尚待细化' }}</h3><p>{{ startDate }} — {{ endDate }}</p><details data-disclosure="inline" class="planning-acceptance"><summary><Check :size="16" aria-hidden="true" class="disclosure-icon"/>查看完成标准</summary><p>{{ scope?.period_acceptance||'旧大纲未单独记录范围，不能据此认定长期目标已覆盖。' }}</p></details></article>
   <article><span class="planning-level-label"><CalendarDays :size="14"/>任务总投入</span><h3>{{ duration(minutes) }}</h3><p>{{ scope?.full_plan?(scheduled?'完整目录任务已进入计划':'目录任务待确认排期'):(scheduled?'仅本期任务已进入计划':'仅这些本期任务会进入排期') }}</p><small>{{ scope?.full_plan?'整个日期范围已分段生成任务；远期安排可随学习反馈调整。':'后续路线尚未安排到日历。任务完成率只统计本期任务。' }}</small></article>
  </div>
  <template v-if="preview">
   <dl class="planning-capacity" aria-label="本期工作量与容量"><div><dt>本期窗口</dt><dd>{{ preview.period.window_days }} 天</dd></div><div><dt>预计任务投入</dt><dd>{{ preview.period.total_minutes }} 分钟</dd></div><div><dt>参考可用时间</dt><dd>{{ preview.period.available_minutes }} 分钟</dd></div><div><dt>{{ preview.already_scheduled?'已安排任务日期':'当前任务预计覆盖' }}</dt><dd>{{ preview.period.scheduled_days }} 天</dd></div></dl>
   <p class="planning-capacity-note">每日参考 {{ preview.period.daily_budget }} 分钟 · 缓冲 {{ preview.period.buffer_percent }}%。共享时间偏好仅供参考；实际安排考虑学习日与日历占用，预览不会写入日历。</p>
   <p v-if="scope" class="planning-capacity-note">长期路线{{ preview.route_estimate.complete?'预计总投入':'已估计部分的投入' }}：{{ duration(preview.route_estimate.known_minutes) }}<template v-if="!preview.route_estimate.complete">，另有 {{ preview.route_estimate.unestimated_milestones }} 个里程碑投入待估计，不能按零分钟处理</template>。这些不是已经排期或完成的工作。</p>
   <p v-if="preview.period.shortage_minutes" class="planning-shortage" role="alert">超出建议时间 {{ preview.period.shortage_minutes }} 分钟。{{ preview.period.requires_overload?`可以保留全部任务，按单日最高约 ${preview.period.peak_daily_minutes} 分钟确认安排；也可先调整。`:'预计投入仅供参考，不影响保存或自行确认完成；固定日期另行核对。' }}</p>
   <ul class="planning-scope-notes"><li v-for="text in preview.warnings" :key="text">{{ text }}</li></ul>
   <div v-if="preview.coverage.length" class="planning-coverage"><span v-for="row in preview.coverage" :key="row.name">{{ row.name }} · {{ row.in_period?'本期任务已提及':row.in_route?'路线已提及，本期待细化':'路线待补充' }}</span><small>按已记录科目与文字匹配提示，不代表考纲完整性已核验。</small></div>
  </template>
  <details data-disclosure="section" v-fold v-if="scope" class="planning-route-details"><summary><Layers3 :size="16" aria-hidden="true" class="disclosure-icon"/>查看路线概览与后续工作 <span>{{ scope.milestones.length }} 个里程碑 · 规划建议，尚未联网核验</span></summary>
   <ol class="planning-milestones"><li v-for="(item,index) in scope.milestones" :key="item.id"><span class="planning-milestone-number">{{ String(index+1).padStart(2,'0') }}</span><div><div class="planning-milestone-title"><h3>{{ item.name }}</h3><span :class="{'milestone-current':item.current_stage_ids.length}">{{ item.current_stage_ids.length?(scope.full_plan?'已生成任务，尚不代表完成':'本期涉及，尚不代表完成'):'后续细化，尚未排期' }}</span></div><small v-if="item.start_date">{{ item.start_date }} — {{ item.end_date }}</small><p>{{ item.outcome }}</p><p class="planning-topics">{{ item.topics.join(' · ') }}</p><small>路线投入估计：{{ duration(item.estimated_minutes) }}</small></div></li></ol>
   <p class="planning-capacity-note">路线投入是待核对的估计，不等于已安排的任务量；投入待估计的里程碑不会按零分钟计为已覆盖。</p>
   <h3 class="planning-remaining-heading">本期之后，仍需继续</h3><ul class="planning-scope-notes"><li v-for="text in scope.remaining_work" :key="text">{{ text }}</li></ul>
  </details>
  <p v-if="scheduled" class="planning-capacity-note">这里保留建计划时确认的路线快照；后续调整、打卡与新增任务以当前任务列表为准，不会自动把路线标为完成。</p>
 </section>
</template>
