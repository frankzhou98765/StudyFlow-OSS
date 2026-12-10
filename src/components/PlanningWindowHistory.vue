<script setup lang="ts">
import type {PlanningRange} from '../learningProposal';
defineProps<{windows?:(PlanningRange&{proposal_id:string;saved_at:string})[]}>();
</script>
<template><details v-if="windows?.length" class="panel planning-window-history" aria-label="已保存安排范围"><summary>已保存安排范围</summary><p v-for="range in windows" :key="range.proposal_id">{{ range.start_date }} 至 {{ range.end_date }} · {{ range.days }} 天 · 已保存；远期为预排，原有学习记录保留。</p></details></template>
<style scoped>.planning-window-history{padding:16px;margin:16px 0;font-size:13px}.planning-window-history summary{cursor:pointer}.planning-window-history p{overflow-wrap:anywhere;color:var(--muted)}</style>
