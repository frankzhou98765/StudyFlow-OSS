<script setup lang="ts">
import {computed,onUnmounted,ref,watch} from 'vue';
import {CalendarDays,ChevronLeft,ChevronRight,Clock3} from 'lucide-vue-next';
import {addDays,beijingNow,dateLabel,weekStart} from '../calendar';
import {isDailyDate} from '../dailyTasks';
import {planWeekStarts,planWeekSummary} from '../planWeek';
import {planScope,readPlan,readRevision,readTaskPage} from '../planCache';
import {useTaskActivity} from '../taskActivity';
import type {PlanOverview,TaskPage} from '../planQueries';
import type {State,Task,PlanAllocation} from '../types';

const props = defineProps<{ledger:State|PlanOverview;from?:string;to?:string}>();
const emit = defineEmits<{range:[from:string,to:string]}>();
const week = ref(''), snapshot = ref<State|null>(null), loading = ref(false), error = ref('');
const activity = useTaskActivity();
const today = computed(() => props.ledger.today || beijingNow().day);
const scope = computed(() => planScope(props.ledger.goal.study_set_id, props.ledger.goal.id));
const dates = computed(() => 'available_dates' in props.ledger
  ? props.ledger.available_dates : props.ledger.allocations?.map(item => item.date) || props.ledger.tasks.map(item => item.date || ''));
const weeks = computed(() => planWeekStarts(props.ledger.goal.start_date, props.ledger.goal.expected_completion_date || props.ledger.goal.end_date,
  [...dates.value,props.from || '',props.to || '']));
const weekIndex = computed(() => weeks.value.indexOf(week.value));
const end = computed(() => week.value ? addDays(week.value, 6) : '');
const rangeLabel = computed(() => {
  if (!week.value) return '';
  const first = week.value, last = end.value;
  return (first.slice(0,4) !== last.slice(0,4) ? first.slice(0,4)+'年' : '') + dateLabel(first) + ' — '
    + (first.slice(0,4) !== last.slice(0,4) ? last.slice(0,4)+'年' : '')
    + (first.slice(0,7) === last.slice(0,7) ? Number(last.slice(8))+'日' : dateLabel(last));
});
const summary = computed(() => snapshot.value && week.value ? planWeekSummary(snapshot.value, week.value) : null);
const visibleDays = computed(() => week.value ? Array.from({length:7}, (_, index) => ({
  date:addDays(week.value,index), weekday:['周一','周二','周三','周四','周五','周六','周日'][index],
  stats:summary.value?.days[index],
})) : []);
const allDates = computed(() => !props.from && !props.to);
const completeWeek = computed(() => props.from === week.value && props.to === end.value);
let generation = 0, alive = true, identity = '';

function clampWeek(date:string) {
  const candidate = weekStart(date), values = weeks.value;
  return candidate < values[0] ? values[0] : candidate > values[values.length-1] ? values[values.length-1] : candidate;
}
function selectWeek(value:string) {
  if (!weeks.value.includes(value)) return;
  week.value = value;
  emit('range', value, addDays(value,6));
}
function selectDate(date:string) {
  if (!isDailyDate(date)) return;
  week.value = clampWeek(date);
  emit('range',date,date);
}
async function readWeek(check=false) {
  const ticket = ++generation, s = scope.value, selectedWeek = week.value;
  snapshot.value = null;
  error.value = '';
  if (!selectedWeek) return;
  loading.value = true;
  try {
    if (check) await readRevision(s);
    if (!alive || ticket !== generation) return;
    const supplied = props.ledger;
    const current = supplied.revision >= s.known ? supplied : await readPlan(s,'overview');
    if (!alive || ticket !== generation) return;
    if ('tasks' in current) {snapshot.value = current; return;}
    const tasks:Task[] = [], allocations:PlanAllocation[] = [];
    let offset:number|null = 0;
    while (offset !== null) {
      const page:TaskPage = await readTaskPage(s,new URLSearchParams({
        start:selectedWeek,end:addDays(selectedWeek,6),limit:'200',offset:String(offset),
      }),current.revision);
      if (!alive || ticket !== generation) return;
      if (page.goal_revision !== current.revision || page.goal_revision < s.known) throw new Error('计划已更新，请刷新本周安排。');
      tasks.push(...page.items); allocations.push(...page.allocations);
      if (page.next_offset !== null && page.next_offset <= offset) throw new Error('周历读取未完成，请重试。');
      offset = page.next_offset;
    }
    snapshot.value = {...current,tasks:[...new Map(tasks.map(task => [task.id,task])).values()],
      allocations:[...new Map(allocations.map(item => [item.id,item])).values()],checkins:[]} as State;
  } catch (cause) {
    if (alive && ticket === generation) error.value = (cause as Error).message;
  } finally {
    if (alive && ticket === generation) loading.value = false;
  }
}
watch([() => props.ledger.goal.id,() => props.ledger.goal.study_set_id,() => props.from,() => props.to,weeks], () => {
  const key = JSON.stringify([props.ledger.goal.study_set_id,props.ledger.goal.id]);
  if (!weeks.value.length) {week.value = ''; return;}
  if (key !== identity) {
    identity = key; week.value = clampWeek(isDailyDate(props.from) ? props.from : today.value);
  } else if (isDailyDate(props.from)) week.value = clampWeek(props.from);
  else if (!weeks.value.includes(week.value)) week.value = clampWeek(today.value);
}, {immediate:true});
watch([() => props.ledger,week], () => {void readWeek();}, {immediate:true});
watch(activity, change => {
  if (change.setId !== props.ledger.goal.study_set_id || change.intent && !change.receipt) return;
  if (change.receipt && change.receipt.goalId !== props.ledger.goal.id) return;
  void readWeek(!change.receipt);
});
onUnmounted(() => {alive = false; ++generation;});
</script>

<template>
  <section v-if="week" class="plan-date-navigator" aria-label="学习计划周历" :aria-busy="loading">
    <div class="plan-week-toolbar">
      <div class="plan-week-title"><h2>{{ rangeLabel }}</h2>
        <select aria-label="选择学习计划周次" :value="week" @change="selectWeek(($event.target as HTMLSelectElement).value)">
          <option v-for="(start,index) in weeks" :key="start" :value="start">第 {{ index+1 }} 周 · {{ dateLabel(start) }}</option>
        </select>
      </div>
      <div class="plan-week-controls" role="group" aria-label="切换计划周">
        <button :disabled="weekIndex<=0" aria-label="上一周计划" @click="selectWeek(weeks[weekIndex-1])"><ChevronLeft :size="15"/>上一周</button>
        <button @click="selectDate(today)">今天</button>
        <button :disabled="weekIndex>=weeks.length-1" aria-label="下一周计划" @click="selectWeek(weeks[weekIndex+1])">下一周<ChevronRight :size="15"/></button>
      </div>
    </div>
    <nav class="plan-week-days" aria-label="学习计划日期">
      <button v-for="item in visibleDays" :key="item.date"
        :aria-label="item.date+'的学习计划'" :aria-pressed="from===item.date && to===item.date"
        :class="{'is-today':item.date===today,'is-empty':item.stats?.total===0}"
        @click="selectDate(item.date)">
        <span v-if="item.date===today" class="plan-day-today">今天</span>
        <span class="plan-day-number">{{ Number(item.date.slice(8)) }}<small>{{ item.weekday }}</small></span>
        <span class="plan-day-meta" v-if="item.stats">
          <template v-if="item.stats.total"><i aria-hidden="true"/>{{ item.stats.total }} 项<span class="plan-day-minutes"> · {{ item.stats.minutes===null?'含待估时':item.stats.minutes+' 分钟' }}</span></template>
          <template v-else>暂无任务</template>
        </span>
        <span v-else class="plan-day-meta">{{ loading?'读取中':'未读取' }}</span>
      </button>
    </nav>
    <div class="plan-week-caption">
      <div class="plan-date-scope" role="group" aria-label="学习任务日期范围">
        <button :aria-pressed="allDates" @click="emit('range','','')">全部日期</button>
        <button :aria-pressed="completeWeek" @click="emit('range',week,end)">本周任务</button>
        <span v-if="!allDates&&!completeWeek"><CalendarDays :size="13"/>{{ from===to?dateLabel(from!):'自定义日期范围' }}</span>
      </div>
      <span v-if="summary" class="plan-week-count"><Clock3 :size="14"/>本周 {{ summary.total }} 项 · 已完成 {{ summary.done }} 项<span> · {{ summary.minutes===null?'含待估时任务':'预计 '+summary.minutes+' 分钟' }}</span></span>
      <span v-else-if="loading" role="status">正在读取本周安排…</span>
    </div>
    <p v-if="error" class="workspace-error" role="alert">{{ error }} <button class="text-link" @click="readWeek(true)">刷新周历</button></p>
  </section>
</template>
