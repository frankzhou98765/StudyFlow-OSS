<script setup lang="ts">
import { Plus } from 'lucide-vue-next';
import {Info, FileText} from 'lucide-vue-next';
import {computed,ref,watch} from 'vue';
import type {SemanticAssessment,SemanticFinding} from '../planningTypes';
const props=defineProps<{assessment:SemanticAssessment;stale?:boolean}>();
const visible=ref(6);
watch(()=>props.assessment,()=>{visible.value=6;});
const findings=computed(()=>{const r=props.assessment.result;return r?[...r.coverage.map(f=>({...f,category:'目标与内容'})),...r.duplicates.map(f=>({...f,category:'内容重叠建议'})),...r.materials.map(f=>({...f,category:'材料适用性'}))]:[];});
function label(f:SemanticFinding){return ({covered:'可承接',partial:'部分承接',missing:'建议补充',uncertain:'尚待确认',applicable:'适用建议',year_mismatch:'年份待核对',scope_mismatch:'范围待核对',conflict:'材料冲突'} as Record<string,string>)[f.status||f.kind||'']||'重复候选';}
</script>
<template>
 <section class="semantic-assessment" aria-label="语义评估与证据">
  <header><h3>语义评估与证据</h3><span v-if="assessment.origin==='simulation'" class="simulation-badge">模拟数据</span></header>
  <p v-if="assessment.status==='not_run'" class="assessment-note">尚未进行语义评估。当前仅有本地关联检查，未调用真实模型。</p>
  <p v-else-if="assessment.status==='stale'" class="assessment-notice" role="status">目标、资料或大纲已变化，旧模拟评估已失效。请基于新快照重新评估。</p>
  <p v-else-if="assessment.status==='invalid'" class="assessment-notice" role="status">已保存的模拟评估未通过证据校验，暂不展示结论，请重新核对。</p>
  <template v-else-if="assessment.result">
   <p class="assessment-notice">以下为人工构造的模拟模型回复，证据定位已校验；结论正确性、来源权威性和完整覆盖尚未验证。</p>
   <p v-if="stale" class="assessment-notice" role="status">存在未保存的修改，以下模拟评估仅对应原来保存的草案。</p>
   <p>{{ assessment.result.conclusion }}</p>
   <p class="assessment-note">已回应 {{ assessment.result.coverage.length }} / {{ assessment.result.counts.items }} 个当前检查项；{{ assessment.result.counts.unassessed }} 项未评估。{{ assessment.result.complete?'本批检查项已回应，仍不代表全部目标知识已覆盖。':'本批评估尚未完成，不视为完整结论。' }}</p>
   <p class="assessment-note">本地文字未匹配和模拟语义建议分别保留，可查看对应任务与原文后再决定是否修改。</p>
   <ol class="semantic-findings"><li v-for="(finding,i) in findings.slice(0,visible)" :key="i"><details data-disclosure="section" v-fold><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/><span>{{ label(finding) }}</span><strong>{{ finding.title||finding.category }}</strong></summary><p>{{ finding.explanation }}</p><p v-if="finding.related.length" class="assessment-note">对应内容：{{ finding.related.join('、') }}</p><p v-if="finding.comparison_field" class="assessment-note">比较依据：{{ finding.comparison_field==='exam_year'?'参加考试的年份':'入学年份' }}</p><details data-disclosure="inline" class="semantic-evidence"><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>查看原文证据（{{ finding.evidence.length }}）</summary><div v-for="(e,j) in finding.evidence" :key="j"><small>{{ e.label }} · 第 {{ e.line }} 行</small><blockquote>{{ e.quote }}</blockquote></div></details></details></li></ol>
   <button data-action="more" v-if="findings.length>visible" class="button secondary action-control action-link" @click="visible+=20"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看模拟结论（{{ Math.min(visible,findings.length) }} / {{ findings.length }}）</button><small v-else-if="findings.length>20" class="action-list-total" role="status">已显示全部 {{ findings.length }} 项</small>
   <ul v-if="assessment.result.limitations.length" class="assessment-note"><li v-for="(text,i) in assessment.result.limitations" :key="i">{{ text }}</li></ul>
  </template>
 </section>
</template>
<style scoped>
.semantic-assessment{border-top:1px solid var(--border);margin-top:22px;padding-top:20px;font-size:13px;line-height:1.8;overflow-wrap:anywhere}.semantic-assessment header{display:flex;align-items:center;flex-wrap:wrap;gap:10px}.semantic-assessment h3{font-size:16px;margin:0}.simulation-badge{background:var(--accent-soft);color:var(--accent-ink);border-radius:6px;padding:1px 8px;font-size:12px}.assessment-note{color:var(--muted)}.assessment-notice{border-left:3px solid var(--accent-mint);padding-left:12px;color:var(--text-secondary)}.semantic-findings{list-style:none;display:grid;gap:10px;padding:0;margin:16px 0}.semantic-findings>li{border:1px solid var(--border);border-radius:12px;padding:12px 14px;min-width:0}.semantic-findings summary{cursor:pointer}.semantic-findings summary>span{font-size:11px;background:var(--surface-muted);color:var(--muted);padding:2px 6px;border-radius:5px;margin-right:8px}.semantic-findings p{margin:10px 0}.semantic-evidence{margin-top:12px}.semantic-evidence>div{margin-top:12px}.semantic-evidence small{color:var(--muted)}.semantic-evidence blockquote{border-left:3px solid var(--border);margin:6px 0 14px;padding-left:12px;white-space:pre-wrap}.semantic-evidence summary{color:var(--accent-ink)}
</style>
