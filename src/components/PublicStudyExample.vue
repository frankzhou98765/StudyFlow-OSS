<script setup lang="ts">
import {CalendarDays,Clock3} from 'lucide-vue-next';
defineProps<{heading?:boolean}>();
const steps=[
  {text:'运行第一个 hello.py',minutes:60},
  {text:'练习 print 输出与报错',minutes:120},
  {text:'独立重写并记录易错点',minutes:60},
];
</script>
<template>
  <section class="public-study-example" aria-label="学习计划示例">
    <h2 v-if="heading">从一份计划，到今天这一步。</h2>
    <div class="panel">
      <header><span><CalendarDays :size="15"/>学习日 · 第一天</span><span>学习计划示例</span></header>
      <div class="public-example-body">
        <h3>环境搭建与第一个脚本</h3>
        <ol><li v-for="(step,index) in steps" :key="step.text"><span class="plan-step-number">{{ index+1 }}</span><span>{{ step.text }} <small><Clock3 :size="12"/>{{ step.minutes }} 分钟</small></span></li></ol>
      </div>
    </div>
  </section>
</template>
<style scoped>
.public-study-example {min-width:0}
.public-study-example h2 {font-size:26px;margin:0 0 14px}
.public-study-example .panel {overflow:hidden}
.public-study-example header,.public-study-example header span {display:flex;align-items:center;gap:6px}
.public-study-example header {justify-content:space-between;flex-wrap:wrap;background:var(--success-soft);color:var(--success);padding:8px 14px;font-size:12px}
.public-example-body {padding:12px 14px}
.public-example-body h3 {font-size:17px;margin-bottom:8px}
.public-example-body ol {list-style:none;margin:0;padding:0}
.public-example-body li {display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid var(--border);font-size:13px}
.public-example-body .plan-step-number {display:grid;place-items:center;flex:0 0 20px;width:20px;height:20px;border-radius:50%;background:var(--success-soft);color:var(--success);font-size:11px}
.public-example-body small {display:inline-flex;align-items:center;gap:4px;margin-left:4px;white-space:nowrap;color:var(--muted);font-size:11px}
</style>
