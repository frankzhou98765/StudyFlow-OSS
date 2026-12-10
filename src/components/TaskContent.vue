<script setup lang="ts">
import {computed} from 'vue';
import {Clock3,FileText} from 'lucide-vue-next';
import ReadingDrawer from './ReadingDrawer.vue';
import {taskPresentation,type TaskText} from '../taskSteps';
const props=defineProps<{task:TaskText}>();
const raw=defineModel<boolean>('raw',{default:false});
const p=computed(()=>taskPresentation(props.task));
</script>
<template>
 <div class="task-content">
  <dl v-if="task.completion_standard" class="daily-card-lines"><dt>当日任务</dt><dd>{{ task.daily_task||task.description }}</dd><dt>完成标准</dt><dd>{{ task.completion_standard }}</dd></dl>
  <ol v-else-if="p.steps" class="plan-step-list"><li v-for="(step,index) in p.steps" :key="index" class="plan-step"><span class="plan-step-number" aria-hidden="true">{{ index+1 }}</span><div class="plan-step-body"><span class="plan-step-text">{{ step.content }}</span><span v-if="step.minutes!==undefined" class="plan-step-time"><Clock3 :size="14" :stroke-width="1.5"/><span>{{ step.minutes }} 分钟</span></span></div></li></ol>
  <pre v-else class="plan-task-original" data-original-task>{{ p.original }}</pre>
  <ReadingDrawer v-if="p.steps&&!task.completion_standard" v-model:open="raw" title="任务原文" :icon="FileText" class="task-original-entry">
    <template #trigger>查看原文</template>
    <template #default="{close}"><pre class="plan-task-original" data-original-task>{{ p.original }}</pre><button type="button" class="text-link" @click="close">返回步骤</button></template>
  </ReadingDrawer>
 </div>
</template>
<style>
.daily-card-lines{display:grid;grid-template-columns:max-content minmax(0,1fr);align-items:baseline;gap:8px 15px;margin:0 0 12px}.daily-card-lines dt{color:var(--text-secondary);font-size:13px}.daily-card-lines dd{margin:0;font-size:15px;line-height:1.65;overflow-wrap:anywhere;white-space:pre-wrap}.card-time{display:inline-flex;align-items:center;gap:4px;margin-left:8px;color:var(--text-secondary);font-size:12px;white-space:nowrap}.card-time svg{flex:none}
.task-expand{display:inline-flex;align-items:center;gap:4px;min-height:32px;font-size:12px;font-weight:400;color:var(--success);vertical-align:middle;padding:4px 2px;white-space:nowrap}.task-content{min-width:0}.plan-step-list{list-style:none;margin:0;padding:0;display:grid;gap:6px}.plan-step{display:flex;align-items:flex-start;gap:9px;min-width:0}.plan-step-number{display:grid;place-items:center;width:20px;height:20px;flex:none;border-radius:50%;background:var(--success-soft);color:var(--success);font-size:12px;font-weight:500;margin-top:2px}.plan-step-body{min-width:0;font-size:14px;line-height:1.7;font-weight:400;overflow-wrap:anywhere}.plan-step-text{white-space:pre-wrap}.plan-step-time{display:inline-flex;align-items:center;gap:4px;white-space:nowrap;font-size:12px;font-weight:400;color:var(--text-secondary);margin-left:.55em;vertical-align:baseline}.plan-step-time svg{flex:none;align-self:center}.plan-task-original{font:400 14px/1.7 var(--font-mono,monospace);white-space:pre-wrap;overflow-wrap:anywhere;margin:0}.task-original-toggle{font-size:12px;color:var(--success);padding:5px 0;min-height:30px;margin-top:3px}
</style>
