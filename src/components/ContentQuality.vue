<script setup lang="ts">
import { Plus } from 'lucide-vue-next';
import {List, Info} from 'lucide-vue-next';
import {computed,ref,watch} from 'vue';
import {ClipboardCheck} from 'lucide-vue-next';
import type {ContentQualityReport} from '../planningTypes';
import SemanticAssessment from './SemanticAssessment.vue';
const props=defineProps<{report:ContentQualityReport;stale?:boolean}>();
const visible=ref(8);
watch(()=>props.report,()=>{visible.value=8;});
const pending=computed(()=>props.report.counts.error+props.report.counts.review);
</script>
<template>
 <section class="panel content-quality" aria-label="学习内容检查">
  <header><div><ClipboardCheck :size="19"/><h2>学习内容检查</h2></div><span class="quality-count">{{ pending?`${pending} 项待核对`:'已完成本地关联检查' }}</span></header>
  <p v-if="stale" class="quality-stale" role="status">检查基于已保存的草案。请先保存修改，再查看更新后的检查结果。</p>
  <p class="quality-boundary">仅检查已列要求、任务关联和资料标题的直接对应；内容语义完整性、资料年份与适用性尚未评估。</p>
  <dl><div><dt>大纲要求已关联任务</dt><dd>{{ report.stats.linked_requirements }} / {{ report.stats.requirements }}</dd></div><div><dt>资料条目直接对应</dt><dd>{{ report.stats.source_items?`${report.stats.matched_source_items} / ${report.stats.source_items}`:'暂无可逐项核对的清单' }}</dd></div><div><dt>要求具有原文引用</dt><dd>{{ report.stats.sourced_requirements }} / {{ report.stats.requirements }}</dd></div></dl>
  <details data-disclosure="inline" v-if="report.sources.length" class="quality-sources"><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>查看资料检查范围</summary><p v-for="source in report.sources" :key="source.id">{{ source.title }}：{{ source.items?`${source.matched} / ${source.items} 个标题或列表条目直接对应`:'未提取到明确标题或列表，内容覆盖待评估' }}</p></details>
  <p v-if="!report.issues.length" class="quality-empty">本地检查未发现上述问题。仍需核对目标覆盖和学习内容，当前结果不代表完整性已验证。</p>
  <ol v-else class="quality-issues"><li v-for="issue in report.issues.slice(0,visible)" :key="issue.id" :class="'quality-'+issue.level"><details data-disclosure="section" v-fold><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/><span class="quality-level">{{ issue.level==='error'?'关联问题':issue.level==='review'?'待核对':'依据说明' }}</span><strong>{{ issue.title }}</strong></summary><p>{{ issue.detail }}</p><p v-if="issue.location" class="quality-location">{{ issue.location }}</p><p v-if="issue.source_title" class="quality-location">{{ issue.source_title }}<template v-if="issue.source_line"> · 第 {{ issue.source_line }} 行</template></p><blockquote v-if="issue.quote">{{ issue.quote }}</blockquote><p class="quality-advice">{{ issue.suggestion }}</p></details></li></ol>
  <button data-action="more" v-if="report.issues.length>visible" class="button secondary action-control action-link" @click="visible+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看检查项（{{ Math.min(visible,report.issues.length) }} / {{ report.issues.length }}）</button><small v-else-if="report.issues.length>20" class="action-list-total" role="status">已显示全部 {{ report.issues.length }} 项</small>
  <p class="quality-footnote">检查结果只读，未自动补充、合并或删除任务。需要调整时，可在对话中说明待核对的问题。</p>
  <SemanticAssessment v-if="report.semantic_assessment" :assessment="report.semantic_assessment" :stale="stale"/>
 </section>
</template>
<style scoped>
.content-quality{min-width:0}.content-quality header,.content-quality header>div{display:flex;align-items:center;gap:10px}.content-quality header{justify-content:space-between;flex-wrap:wrap}.content-quality h2{font-size:18px;margin:0}.quality-count{font-size:12px;color:var(--muted,#777)}.quality-boundary,.quality-footnote,.quality-location{color:var(--muted,#777);font-size:13px;line-height:1.8}.content-quality dl{display:flex;flex-wrap:wrap;gap:18px 32px;margin:20px 0}.content-quality dt{font-size:12px;color:var(--muted,#777)}.content-quality dd{margin:4px 0 0;font-size:17px;font-weight:600}.quality-sources{font-size:13px;margin:14px 0}.quality-sources p{color:var(--muted,#777)}.quality-sources summary,.quality-issues summary{cursor:pointer}.quality-issues{list-style:none;padding:0;margin:16px 0;display:grid;gap:10px}.quality-issues li{border:1px solid var(--border,#E7E5DF);border-radius:14px;padding:13px 15px;min-width:0}.quality-issues summary{line-height:1.8;font-size:14px}.quality-level{display:inline-block;font-size:11px;border-radius:6px;padding:1px 7px;margin:0 8px 0 4px;background:var(--surface-muted);color:var(--muted,#777)}.quality-review .quality-level{background:var(--warning-soft);color:var(--warning)}.quality-error .quality-level{background:var(--danger-soft);color:var(--danger)}.quality-issues p,.quality-issues blockquote{font-size:13px;line-height:1.8;margin:10px 0 0;overflow-wrap:anywhere}.quality-issues blockquote{border-left:3px solid var(--border,#E7E5DF);padding-left:12px;color:var(--muted,#777)}.quality-advice{color:var(--muted,#777)}.quality-stale{border-left:3px solid var(--accent,#BCEAED);padding-left:12px;font-size:13px}.quality-footnote{margin-bottom:0}.quality-empty{font-size:13px;line-height:1.8}@media(max-width:600px){.content-quality dl{gap:16px}.content-quality dl>div{flex:1 1 140px}.quality-issues li{padding:12px}.content-quality h2{font-size:16px}}
</style>
