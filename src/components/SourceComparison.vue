<script setup lang="ts">
import { ExternalLink } from 'lucide-vue-next';
import type {LearningProposal} from '../learningProposal';
defineProps<{sources:NonNullable<LearningProposal['source_context']>['sources']}>();
const labels={reference:'学习参考',unknown:'待核对',conflict:'存在冲突',scoped:'声明范围匹配'};
</script>
<template><div class="source-comparison" role="region" aria-label="资料版本对照" tabindex="0"><table><thead><tr><th>资料</th><th>参加考试年</th><th>招生年</th><th>课程年</th><th>教材版次</th><th>依据状态</th></tr></thead><tbody><tr v-for="source in sources" :key="source.source_id"><th><a data-action="external" class="action-control action-link" v-if="/^https?:\/\//.test(source.url)" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}<ExternalLink class="action-symbol" :size="13" aria-hidden="true"/></a><span v-else>{{ source.title }}</span></th><td>{{ source.scope?.exam_year||source.scope?.year||'待核对' }}</td><td>{{ source.scope?.admission_year||'待核对' }}</td><td>{{ source.scope?.course_year||'待核对' }}</td><td>{{ source.scope?.textbook_edition||'待核对' }}</td><td>{{ labels[source.status] }}<small>{{ source.quote_matched?'引用片段已匹配':'尚未匹配引用片段' }}</small><small v-if="source.scope?.valid_until">声明有效期至 {{ source.scope.valid_until }}</small></td></tr></tbody></table></div></template>
<style scoped>.source-comparison{overflow:auto;max-width:100%;margin:12px 0}.source-comparison table{min-width:600px}.source-comparison small{display:block;line-height:1.6}.source-comparison a{color:var(--accent,#4161eb)}</style>
