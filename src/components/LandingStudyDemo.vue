<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { BookOpen } from 'lucide-vue-next';
import type { LandingExample } from '../landingExamples';
import LandingRouteMap from './LandingRouteMap.vue';

const props = defineProps<{ example: LandingExample }>();
const card = ref<HTMLElement | null>(null);
const chapters = ['学习目标', '阶段路线', '今日任务'];
const cuts = [0, 5000, 11000, 18000] as const;
const duration = cuts[3];
const time = ref(0), playing = ref(false), poster = ref(true);
const manualChapter = ref<number | null>(null), week = ref(false);
const checked = ref<number[]>([]), announcement = ref('');
const scene = computed(() => poster.value ? 2 : time.value < cuts[1] ? 0 : time.value < cuts[2] ? 1 : 2);
const action = computed(() => playing.value ? '暂停' : time.value >= duration ? '重播' : time.value > 0 ? '继续' : '播放');
const heroLabel = computed(() => action.value === '播放' ? '看 18 秒演示' : action.value + '演示');
const showFacts = computed(() => time.value >= 1400 || manualChapter.value === 0);
const budgetStart = computed(() => props.example.goal.lastIndexOf('，') + 1);
const trace = computed(() => {
  if (scene.value === 2 || (scene.value === 1 && manualChapter.value === 1)) return 1;
  if (scene.value === 0) return 0;
  const progress = Math.min(1, (time.value-cuts[1])/2550);
  return matchMedia('(prefers-reduced-motion: reduce)').matches && progress > 0 ? 1 : progress;
});
let frame = 0, startedAt = 0, demonstrateCheck = true;

function pause() {
  playing.value = false;
  cancelAnimationFrame(frame);
}
function reset() {
  pause();
  time.value = 0;
  poster.value = true;
  manualChapter.value = null;
  checked.value = [];
  demonstrateCheck = true;
  week.value = false;
  announcement.value = '';
}
function tick(now: number) {
  if (!playing.value) return;
  time.value = Math.min(duration, now - startedAt);
  if (time.value >= 15000 && demonstrateCheck) {
    checked.value = [0];
    demonstrateCheck = false;
  }
  if (time.value >= duration) {
    pause();
    announcement.value = '演示结束，可以重播或切换章节。';
  } else {
    frame = requestAnimationFrame(tick);
  }
}
function toggle() {
  if (playing.value) { pause(); return; }
  if (poster.value || time.value >= duration) reset();
  poster.value = false;
  playing.value = true;
  startedAt = performance.now() - time.value;
  frame = requestAnimationFrame(tick);
}
function reveal(focus = false) {
  const el = card.value;
  if (!el) return;
  const rect = el.getBoundingClientRect();
  if (rect.top < 0 || rect.bottom > innerHeight) el.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  if (focus) el.focus({ preventScroll: true });
}
function playFromHero() {
  toggle();
  if (playing.value) reveal();
}
function selectChapter(i: number) {
  pause();
  poster.value = false;
  time.value = cuts[i]!;
  manualChapter.value = i;
  week.value = false;
  if (i === 2) { checked.value = []; demonstrateCheck = true; }
  announcement.value = '已切换至' + chapters[i];
}
function chapterKey(event: KeyboardEvent, i: number) {
  let next: number;
  switch (event.key) {
    case 'ArrowRight': next = (i+1) % chapters.length; break;
    case 'ArrowLeft': next = (i+chapters.length-1) % chapters.length; break;
    case 'Home': next = 0; break;
    case 'End': next = chapters.length-1; break;
    default: return;
  }
  event.preventDefault();
  selectChapter(next);
  card.value?.querySelectorAll<HTMLButtonElement>('[data-chapter]')[next]?.focus();
}
function fraction(i: number) {
  return poster.value ? 0 : Math.max(0, Math.min(1, (time.value-cuts[i]!) / (cuts[i+1]!-cuts[i]!)));
}
function changeRoute(viewWeek: boolean) {
  pause();
  manualChapter.value = 1;
  week.value = viewWeek;
}
function toggleTask(i: number) {
  pause();
  demonstrateCheck = false;
  checked.value = checked.value.includes(i) ? checked.value.filter(n => n !== i) : [...checked.value, i];
  announcement.value = '已完成 ' + checked.value.length + ' 项示例任务。';
}
function onVisibility() { if (document.hidden) pause(); }
onMounted(() => document.addEventListener('visibilitychange', onVisibility));
onUnmounted(() => { pause(); document.removeEventListener('visibilitychange', onVisibility); });
defineExpose({ heroLabel, playFromHero, reset, pause, reveal });
</script>

<template>
  <article id="demo" ref="card" class="lp-demo" role="region" aria-label="分步学习计划演示" tabindex="-1">
    <header class="lp-cover">
      <div class="lp-cover-info">
        <div class="lp-cover-caption"><BookOpen aria-hidden="true"/>学习计划示例</div>
        <h2>{{ example.title }}</h2>
        <p><span>{{ example.basis }}</span><span class="lp-dot-sep">·</span><span>{{ example.duration }}</span><span class="lp-dot-sep">·</span><span>每天 <b>{{ example.minutes }}</b> 分钟</span></p>
      </div>
      <LandingRouteMap :labels="example.mapLabels" :progress="trace" :poster="poster"/>
    </header>
    <div class="lp-body-paper">
      <section v-if="scene === 0" class="lp-scene lp-scene-goal lp-is-entering" aria-labelledby="lp-goal-title">
        <div class="lp-scene-head"><h3 id="lp-goal-title">说出你的目标</h3><span class="lp-scene-meta">学习者输入</span></div>
        <blockquote>{{ example.goal.slice(0,budgetStart) }}<span :class="{'lp-highlight': showFacts}">{{ example.goal.slice(budgetStart) }}</span></blockquote>
        <div class="lp-goal-facts" :style="{visibility: showFacts ? 'visible' : 'hidden'}">
          <div><small>学习基础</small><strong>{{ example.basis }}</strong></div><div><small>计划跨度</small><strong>{{ example.duration }}</strong></div><div><small>每日投入</small><strong>{{ example.minutes }} 分钟</strong></div>
        </div>
      </section>
      <section v-else-if="scene === 1" class="lp-scene lp-scene-route lp-is-entering" aria-labelledby="lp-route-title">
        <div class="lp-scene-head"><h3 id="lp-route-title">{{ week ? '本周安排' : '阶段路线' }}</h3>
          <div class="lp-switch" role="group" aria-label="路线视图"><button :aria-pressed="!week" @click="changeRoute(false)">阶段</button><button :aria-pressed="week" @click="changeRoute(true)">本周</button></div>
        </div>
        <ol v-if="week" class="lp-week"><li v-for="(day,i) in example.week" :key="day"><small>周{{ '一二三四五'[i] }}</small><b>{{ day }}</b><span>{{ example.minutes }} 分钟</span></li></ol>
        <ol v-else class="lp-stages"><li v-for="(stage,i) in example.stages" :key="stage.weeks" :style="{visibility: manualChapter===1 || time>=cuts[1]+i*650 ? 'visible' : 'hidden'}"><i class="lp-route-node"/><span class="lp-range">{{ stage.weeks }}</span><span>{{ stage.title }}</span></li></ol>
      </section>
      <section v-else class="lp-scene lp-scene-today" :class="{'lp-is-entering': !poster}" aria-labelledby="lp-today-title">
        <div class="lp-scene-head"><div class="lp-scene-title-group"><h3 id="lp-today-title">今日任务</h3><span class="lp-day-tag">第 1 天</span></div>
          <span class="lp-scene-meta">{{ checked.length ? checked.length + ' / ' + example.tasks.length + ' 已完成 · ' : '试勾一项 · 共 ' }}{{ example.minutes }} 分钟</span>
        </div>
        <div class="lp-tasks"><label v-for="(task,i) in example.tasks" :key="task.title" class="lp-task">
          <input type="checkbox" :checked="checked.includes(i)" @change="toggleTask(i)">
          <span class="lp-task-title">{{ task.title }}</span><span class="lp-task-min"><b>{{ task.minutes }}</b> 分钟</span>
        </label></div>
      </section>
    </div>
    <footer class="lp-player" aria-label="演示播放控件">
      <button class="lp-transport" :aria-label="action+'演示'" :title="action+'演示'" @click="toggle">{{ action }}</button>
      <div class="lp-chapters" role="group" aria-label="选择演示章节">
        <button v-for="(name,i) in chapters" :key="name" :data-chapter="i" :aria-pressed="!poster && scene===i" @click="selectChapter(i)" @keydown="chapterKey($event,i)">
          <span class="lp-rail"><i :style="{'--fraction': fraction(i)}"/></span><span>{{ name }}</span>
        </button>
      </div>
      <span class="lp-timer"><b>0:{{ String(Math.floor(time/1000)).padStart(2,'0') }}</b><span> / </span>0:18</span>
    </footer>
    <div class="sr-only" role="status">{{ announcement }}</div>
  </article>
</template>
