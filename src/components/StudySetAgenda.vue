<script setup lang="ts">
import { computed, ref } from 'vue';
import { CalendarClock, CalendarDays, ChevronDown, ChevronRight, RefreshCw } from 'lucide-vue-next';
import { dateLabel } from '../calendar';
import { taskDuration, type studySetWeek } from '../studySetSchedule';

const props = defineProps<{
  days: ReturnType<typeof studySetWeek>['days'];
  scaleMinutes: number;
  duplicateNames: Set<string>;
  labels: Map<string,string>;
  waiting: boolean;
  error: string;
}>();
defineEmits<{ retry: [] }>();
const expanded = ref(false);
const today = computed(() => props.days[0]);
const available = computed(() => !props.waiting && !props.error);
const weekdays = ['日','一','二','三','四','五','六'];
const weekday = (date: string) => weekdays[new Date(date + 'T12:00:00Z').getUTCDay()];
const todayEstimate = computed(() => today.value.unknown && !today.value.minutes ? '待估时' : '预计 ' + today.value.minutes + ' 分钟');
</script>

<template>
  <aside class="sets-rail" aria-label="跨学习集排期">
    <section class="sets-agenda" aria-label="今日待学" :class="{expanded}">
      <div class="sets-agenda-cap">
        <h2><CalendarClock :size="17"/>今日待学</h2>
        <div class="sets-duration" v-if="available">
          <template v-if="today.minutes || !today.unknown"><small>预计</small><strong>{{ today.minutes }}</strong><span>分钟</span></template>
          <span v-else>待估时</span>
        </div>
        <p v-if="available">{{ today.tasks.length }} 项任务 · 来自 {{ today.setCount }} 个学习集<span v-if="today.unknown"> · 含待估时任务</span></p>
        <time class="sets-date-leaf" :datetime="today.date"><small>{{ Number(today.date.slice(5,7)) }} 月</small><b>{{ today.date.slice(8) }}</b><span>星期{{ weekday(today.date) }}</span></time>
      </div>
      <button type="button" class="sets-mobile-agenda" aria-controls="sets-agenda-entries" :aria-expanded="expanded" @click="expanded=!expanded">
        <CalendarDays :size="17"/><strong>今日待学</strong><span>{{ error ? '读取失败' : waiting ? '读取中…' : today.tasks.length + ' 项 · ' + todayEstimate }}</span><ChevronDown :size="16"/>
      </button>
      <div id="sets-agenda-entries" class="sets-agenda-entries">
        <p v-if="error" class="sets-agenda-empty" role="alert">{{ error }} <button type="button" @click="$emit('retry')"><RefreshCw :size="14"/>重试</button></p>
        <p v-else-if="waiting" class="sets-agenda-empty">正在读取学习安排…</p>
        <p v-else-if="!today.tasks.length" class="sets-agenda-empty">今天没有待学任务</p>
        <RouterLink v-else v-for="task in today.tasks" :key="task.set.id + '/' + task.taskId" class="sets-agenda-entry"
          :to="{name:'study-daily',params:{setId:task.set.id},query:{date:task.date}}">
          <span class="sets-agenda-time">{{ task.time || '待定' }}</span>
          <span><strong :title="task.title">{{ task.title }}</strong><small>{{ task.set.name }}<template v-if="duplicateNames.has(task.set.name)"> · {{ labels.get(task.set.id) }}</template> · {{ taskDuration(task) }}</small></span>
          <ChevronRight :size="15" aria-hidden="true"/>
        </RouterLink>
      </div>
    </section>
    <section class="sets-week" aria-label="未来七天排期">
      <h2>未来 7 天排期</h2>
      <div class="sets-week-meta"><span>{{ dateLabel(today.date) }} – {{ dateLabel(days[6].date) }}</span><span :title="'纵轴刻度 0–'+scaleMinutes+' 分钟'">预计分钟</span></div>
      <p v-if="error" class="sets-agenda-empty"><button type="button" @click="$emit('retry')"><RefreshCw :size="14"/>重新读取排期</button></p>
      <p v-else-if="waiting" class="sets-agenda-empty">正在读取学习安排…</p>
      <div v-else class="sets-chart" role="list" aria-label="各日预计学习时长">
        <div v-for="(day,i) in days" :key="day.date" role="listitem" :class="{today:i===0}"
          :aria-label="dateLabel(day.date) + '，' + day.minutes + ' 分钟' + (day.unknown?'，含待估时任务':'')">
          <div class="sets-chart-track"><span>{{ !day.minutes && day.unknown ? '待估' : day.minutes }}</span><i :style="{height:day.minutes / scaleMinutes * 62 + 'px'}"/></div>
          <small>{{ i ? weekday(day.date) : '今天' }}</small>
        </div>
      </div>
      <p v-if="available && days.some(day => day.unknown)" class="sets-chart-note">时长合计仅计入已估时任务</p>
    </section>
  </aside>
</template>
