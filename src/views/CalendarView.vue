<script setup lang="ts">
import ActionSurface from '../components/ActionSurface.vue';
import { Check, Trash2 } from 'lucide-vue-next';
import NumberStepper from '../components/NumberStepper.vue';
import FoldTransition from '../components/FoldTransition.vue';
import {List} from 'lucide-vue-next';
import {taskTitle} from '../taskSteps';
import TaskContent from '../components/TaskContent.vue';
import { computed, nextTick, onActivated, onDeactivated, ref, watch } from 'vue';
import { onBeforeRouteLeave } from 'vue-router';
import { ArrowUpRight, BookOpen, CalendarDays, ChevronLeft, ChevronRight, Clock3, GraduationCap, LoaderCircle, Plus, RefreshCw, SlidersHorizontal, X } from 'lucide-vue-next';
import { Timer, Bell, Download } from 'lucide-vue-next';
import CalendarExportDialog from '../components/CalendarExportDialog.vue';
import CalendarSetFilter from '../components/CalendarSetFilter.vue';
import CalendarTimeDialog from '../components/CalendarTimeDialog.vue';
import { useReminders } from '../composables/useReminders';
import { useTaskFocus } from '../composables/useTaskFocus';
const focus=useTaskFocus();
import CalendarEntryCard from '../components/CalendarEntryCard.vue';
import { useStudyCalendar } from '../composables/useStudyCalendar';
import { useFocusTrap } from '../composables/useFocusTrap';
import { dateLabel, clockMinutes, timedLayout, calendarDayIndex, hourHeight, twoLineHeight, type CalendarEntry } from '../calendar';
const c = useStudyCalendar();
const reminders=useReminders(),exportOpen=ref(false),timeOpen=ref(false);
onDeactivated(()=>{exportOpen.value=false;timeOpen.value=false;});
const { sets, goals, availableSets, availableGoals, today, anchor, miniMonth, miniDays, chosenSet, includePaused, compact, mode, days, range, calendar, entries, countdowns, dailyBudget, loading, waiting, ready, busy, error, futureError, actionError, notice, dialog, detail, move, event, cancelTarget, scrollMinute, now } = c;
const showFilters = ref(false), timeline = ref<HTMLElement | null>(null), modal = ref<HTMLElement | null>(null);
const untimedExpanded = ref(false);
const activeEntries=computed(()=>entries.value.filter(e=>e.allocation?.participates!==false));
const pausedEntries=computed(()=>includePaused.value?entries.value.filter(e=>e.allocation?.participates===false):[]);
const untimedTasks=computed(()=>activeEntries.value.filter(e=>e.allocation&&!e.start));
const untimedTaskCount=computed(()=>new Set(untimedTasks.value.map(e=>e.allocation!.task_id)).size);
const untimedSummary=computed(()=>{
  const groups=new Map<string,{name:string;tone:string;tasks:Set<string>}>();
  let minutes=0,estimated=0,unknown=false;
  for(const entry of untimedTasks.value){
    const item=entry.allocation!,name=item.subject||entry.subtitle,key=JSON.stringify([c.goalSet(item.goal_id),name]);
    const group=groups.get(key)||{name,tone:entry.tone,tasks:new Set<string>()};
    group.tasks.add(item.task_id);groups.set(key,group);
    if(item.estimate_known===false)unknown=true;
    else{minutes+=entry.minutes;estimated++;}
  }
  const duration=estimated?minutes+' 分钟'+(unknown?'（另含待估时）':''):'待估时';
  return {groups:[...groups].map(([key,g])=>({key,name:g.name,tone:g.tone,count:g.tasks.size})),duration};
});
const allDay=computed(()=>activeEntries.value.filter(e=>e.event&&!e.start));
const dailyTimed=computed(()=>activeEntries.value.filter(e=>e.start).sort((a,b)=>a.start!.localeCompare(b.start!)));
const underway=computed(()=>anchor.value===today.value?dailyTimed.value.filter(e=>clockMinutes(e.start!)<=now.value.minutes&&clockMinutes(e.end!)>now.value.minutes):[]);
const nextEntry=computed(()=>anchor.value<today.value?null:dailyTimed.value.find(e=>anchor.value>today.value||clockMinutes(e.start!)>now.value.minutes));
const timeDay=ref('');
function openTimes(day=''){timeDay.value=day;timeOpen.value=true;}
watch([mode,anchor,chosenSet],()=>{untimedExpanded.value=false;});
const dialogOpen = computed(() => !!dialog.value);
useFocusTrap(dialogOpen, modal, c.close);
const periodLabel = computed(() => {
  if (!anchor.value) return '正在读取日期…';
  if (mode.value === 'month') return anchor.value.slice(0, 4) + ' 年 ' + Number(anchor.value.slice(5, 7)) + ' 月';
  if (mode.value === 'day') return anchor.value.slice(0, 4) + '年' + dateLabel(anchor.value, true);
  const first = days.value[0], last = days.value.at(-1)!;
  return first.slice(0, 4) + '年' + dateLabel(first) + ' — ' + (last.slice(0, 4) !== first.slice(0, 4) ? last.slice(0, 4) + '年' : '') + dateLabel(last);
});
const monthLabel = computed(() => !miniMonth.value ? '' : miniMonth.value.slice(0, 4) + ' 年 ' + Number(miniMonth.value.slice(5)) + ' 月');
const dialogTitle = computed(() => detail.value ? '安排详情' : move.value ? '确认移动安排' : event.value ? event.value.id?'编辑日历事件':'添加考试或事件' : '确认取消事件');
const eventSet=computed({
 get:()=>event.value?.goal_id?c.goalSet(event.value.goal_id):'',
 set:(sid:string)=>{if(event.value)event.value.goal_id=availableGoals.value.find(g=>g.study_set_id===sid)?.id||null;},
});
const hours = Array.from({ length: 24 }, (_, i) => i);
const indexedDays=computed(()=>calendarDayIndex(activeEntries.value));
function forDay(day: string) { return indexedDays.value.get(day)?.entries||[]; }
function unscheduled(day: string) { return (indexedDays.value.get(day)?.unscheduled||[]).filter(e=>e.allocation); }
function timed(day: string) { return indexedDays.value.get(day)?.timed||[]; }
function entryStyle(item: ReturnType<typeof timedLayout>[number]) { return { top: item.top + 'px', height: item.height + 'px', left: `calc(${item.lane / item.lanes * 100}% + 3px)`, width: `calc(${100 / item.lanes}% - 6px)` }; }
function planLink(entry: CalendarEntry) {
  const allocation = entry.allocation!;
  return { path: '/sets/' + encodeURIComponent(c.goalSet(allocation.goal_id)) + '/plan', query: { goal: allocation.goal_id, task: allocation.task_id, date: allocation.date } };
}
function startFocus(){const item=detail.value?.allocation;if(!item)return;const value={goal_id:item.goal_id,task_id:item.task_id,title:taskTitle(item),context:[item.subject,item.date,item.start_time&&item.end_time?item.start_time+'–'+item.end_time:null].filter(Boolean).join(' · '),set_name:detail.value!.subtitle};c.close();focus.requestStart(value);}
function setReminder(){
  const entry=detail.value;if(!entry)return;
  const a=entry.allocation,e=entry.event,gid=a?.goal_id||e?.goal_id||null,sid=c.goalSet(gid);
  c.close();reminders.show({kind:a?'allocation':'event',source_id:a?.id||e!.id,goal_id:gid,task_id:a?.task_id||null,set_id:sid||null,set_name:sets.value.find(s=>s.id===sid)?.name||'个人安排',title:entry.title,date:entry.date,start_time:entry.start,end_time:entry.end,event_type:e?.type});
}
function eventArchived() { return !!detail.value?.event?.goal_id && !!sets.value.find(set => set.id === c.goalSet(detail.value!.event!.goal_id))?.archived; }
let savedScroll: {key:string; top:number} | undefined;
onBeforeRouteLeave(() => {
  savedScroll = timeline.value && calendar.value ? { key:c.rangeKey.value, top:timeline.value.scrollTop } : undefined;
});
onActivated(async () => {
  const position = savedScroll;
  savedScroll = undefined;
  await nextTick();
  if (position?.key === c.rangeKey.value && timeline.value) timeline.value.scrollTop = position.top;
});
watch([waiting, mode, scrollMinute, () => range.value?.start], async () => {
  await nextTick();
  if (waiting.value || !timeline.value) return;
  const first = scrollMinute.value===420 ? (mode.value==='day' ? underway.value[0]||nextEntry.value||dailyTimed.value[0] : dailyTimed.value[0])?.start : null;
  timeline.value.scrollTop = (first ? Math.max(0,clockMinutes(first)-40) : scrollMinute.value) / 60 * hourHeight;
}, { flush: 'post' });
watch(() => dialog.value?.kind, async kind => { if (kind) { await nextTick(); modal.value?.querySelector<HTMLElement>('form input, button')?.focus(); } }, { flush: 'post' });
const calendarRaw=ref(false);
watch(detail,()=>calendarRaw.value=false);
</script>

<template>
  <div class="calendar-view">
    <div class="calendar-page" :inert="dialogOpen||exportOpen||timeOpen">
      <header class="calendar-page-heading"><h1>学习日历</h1></header>

      <CalendarTimeDialog v-if="timeOpen&&range" :set-id="chosenSet" :start="timeDay||range.start" :end="timeDay||range.end" :single-day="!!timeDay" :today="today" @close="timeOpen=false" @saved="c.refresh"/>
      <div class="calendar-toolbar">
        <div class="calendar-reminder-tools">
        <button data-action="open" class="calendar-utility action-control action-outline" @click="reminders.show()"><Bell :size="14"/>学习提醒</button>
        <button data-action="open" class="calendar-utility action-control action-outline" :disabled="!ready" @click="exportOpen=true"><Download :size="14"/>导出日历</button>
        <button data-action="open" class="calendar-utility action-control action-outline" :disabled="!ready" @click="openTimes()"><Clock3 :size="14"/>安排学习时间</button>
        <small>网页内提醒 · 关闭后可使用系统日历</small>
        </div>
        <div class="calendar-tools"><div class="calendar-view-options" role="group" aria-label="日历视图"><button data-action="tab" class="action-control action-pill" :disabled="!ready" :aria-pressed="mode === 'day'" @click="c.changeView('day')">日</button><button data-action="tab" class="action-control action-pill" :disabled="!ready" :aria-pressed="mode === 'week'" @click="c.changeView('week')">周</button><button data-action="tab" class="action-control action-pill" :disabled="!ready" :aria-pressed="mode === 'month'" @click="c.changeView('month')">月</button></div><button data-action="open" class="button primary calendar-add action-control action-primary" :disabled="busy || !calendar" @click="c.newEvent"><Plus :size="17"/><span>添加考试或事件</span></button><button data-action="load" v-action-pending="busy || loading" class="icon-button calendar-refresh action-control action-icon" aria-label="刷新日历" :disabled="loading || busy" @click="c.refresh"><RefreshCw :size="17"/></button></div>
      </div>
      <p v-if="notice" class="calendar-notice" role="status">{{ notice }}</p>
      <div v-if="error" class="calendar-read-error" role="alert"><span>{{ error }}</span><button data-action="load" v-action-pending="busy || loading" class="action-control action-outline" @click="c.refresh"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新加载日历</button></div>
      <button v-if="compact" class="calendar-filter-toggle" :aria-expanded="showFilters" aria-controls="calendar-rail-content" @click="showFilters = !showFilters"><SlidersHorizontal :size="15"/>日期与学习集筛选<span>{{ chosenSet ? '已筛选' : '全部学习集' }}</span></button>
      <div class="calendar-workspace">
        <FoldTransition :disabled="!compact"><aside v-show="!compact || showFilters" id="calendar-rail-content" class="calendar-rail" aria-label="日历日期与筛选">
          <section class="calendar-mini" aria-label="小月历">
            <div class="calendar-mini-heading"><h2>{{ monthLabel }}</h2><div><button data-action="page" class="icon-button action-control action-icon" aria-label="小月历上个月" :disabled="!ready" @click="c.changeMiniMonth(-1)"><ChevronLeft :size="15"/></button><button data-action="page" class="icon-button action-control action-icon" aria-label="小月历下个月" :disabled="!ready" @click="c.changeMiniMonth(1)"><ChevronRight :size="15"/></button></div></div>
            <div class="calendar-mini-week" aria-hidden="true"><span v-for="day in ['一','二','三','四','五','六','日']" :key="day">{{ day }}</span></div>
            <div class="calendar-mini-grid"><button data-action="day" class="action-embedded" v-for="day in miniDays" :key="day" :class="{ 'mini-outside': !day.startsWith(miniMonth), 'mini-today': day === today, 'mini-selected': day === anchor, 'mini-in-week': mode === 'week' && days.includes(day) }" :aria-label="'选择日期：' + day" :aria-pressed="day === anchor" @click="c.chooseDay(day)">{{ Number(day.slice(8)) }}</button></div>
          </section>
          <CalendarSetFilter v-model="chosenSet" v-model:paused="includePaused" :sets="availableSets" :budget="dailyBudget"/>
          <details data-disclosure="section" v-fold.goals class="calendar-countdowns" open>
            <summary class="calendar-rail-heading"><CalendarDays :size="17" aria-hidden="true"/><h2>目标与考试</h2><ChevronRight :size="14" class="calendar-disclosure"/></summary>
            <div class="calendar-goal-content">
              <p v-if="futureError" class="calendar-rail-empty">{{ futureError }}</p>
              <button v-for="item in countdowns" :key="item.key" class="calendar-countdown" @click="c.chooseDay(item.date)">
                <span><strong :title="item.label">{{ item.label }}</strong><small>{{ item.date }}{{ item.type === 'exam' ? ' · 已确认日期' : ' · 目标期限' }}</small></span>
                <span class="calendar-countdown-days"><b>{{ item.days === 0 ? '今' : item.days }}</b><small>{{ item.days === 0 ? '天' : '天后' }}</small></span>
              </button>
              <div class="calendar-rail-empty"><p v-if="!countdowns.length&&!futureError">还没有即将到来的目标或考试。</p><button data-action="open" class="action-control action-primary" :disabled="!calendar || busy" @click="c.newEvent">添加考试日期 <Plus :size="13"/></button></div>
            </div>
          </details>
        </aside></FoldTransition>
        <section class="calendar-board" aria-label="学习时间表" :class="{'calendar-board-week':mode==='week'}" :aria-busy="loading">
          <header class="calendar-board-heading">
            <strong>{{ periodLabel }}</strong>
            <div class="calendar-period">
              <button data-action="page" class="button secondary calendar-today action-control action-outline" :disabled="!ready" @click="c.chooseDay(today)">今天</button>
              <button data-action="page" class="icon-button action-control action-icon" :aria-label="mode==='month'?'上一月':mode==='week'?'上一周':'上一天'" :disabled="!ready" @click="c.changePeriod(-1)"><ChevronLeft :size="17"/></button>
              <button data-action="page" class="icon-button action-control action-icon" :aria-label="mode==='month'?'下一月':mode==='week'?'下一周':'下一天'" :disabled="!ready" @click="c.changePeriod(1)"><ChevronRight :size="17"/></button>
            </div>
          </header>
          <div v-if="waiting" class="calendar-board-status" role="status"><LoaderCircle class="spin" :size="23"/><p>正在读取日历安排…</p></div>
          <div v-else-if="error && !calendar" class="calendar-board-status"><CalendarDays :size="30"/><p>暂时无法显示这个时段的安排，请重新加载。</p></div>
          <template v-else-if="mode === 'month'">
            <div class="calendar-month-week" aria-hidden="true"><span v-for="day in ['周一','周二','周三','周四','周五','周六','周日']" :key="day">{{ day }}</span></div>
            <div class="calendar-month-grid"><div v-for="day in days" :key="day" class="calendar-month-cell" :class="{ 'month-outside': !day.startsWith(anchor.slice(0, 7)), 'month-today': day === today }" @dragover.prevent @drop.prevent="c.drop($event, day)"><button data-action="day" :aria-current="day===today ? 'date' : undefined" class="calendar-month-date action-embedded" :aria-label="'查看当天：' + day" @click="c.chooseDay(day, true)">{{ Number(day.slice(8)) }}</button><CalendarEntryCard v-for="entry in forDay(day).slice(0, 3)" :key="entry.key" :entry="entry" compact @select="c.showDetail" @drag="c.drag"/><button data-action="day" v-if="forDay(day).length > 3" class="calendar-month-more action-embedded" @click="c.chooseDay(day, true)">还有 {{ forDay(day).length - 3 }} 项</button></div></div>
          </template>
          <template v-else>
            <div class="calendar-day-head" :style="{ '--calendar-days': days.length }"><span class="calendar-head-zone">北京<br>时间</span><button data-action="tab" class="action-embedded" v-for="(day, i) in days" :key="day" :class="{ 'head-today': day === today, 'head-selected': day === anchor }" :aria-label="'查看当天：' + day" @click="c.chooseDay(day, true)"><small>{{ mode === 'day' ? dateLabel(day, true) : ['周一','周二','周三','周四','周五','周六','周日'][i] }}</small><strong>{{ Number(day.slice(8)) }}</strong></button></div>
            <section v-if="allDay.length" class="calendar-all-day" aria-label="全天事件"><h3>全天事件</h3><CalendarEntryCard v-for="entry in allDay" :key="entry.key" :entry="entry" @select="c.showDetail"/></section>
            <div v-if="untimedTaskCount" class="calendar-date-task-tools calendar-queue-bar">
              <button type="button" class="calendar-queue-toggle" :aria-label="'待安排时间（'+untimedTaskCount+'）'" :aria-expanded="untimedExpanded" aria-controls="calendar-date-tasks" @click="untimedExpanded=!untimedExpanded"><Clock3 :size="15"/><strong>待安排时间</strong><span>{{ untimedTaskCount }} 项 · {{ untimedSummary.duration }}</span><ChevronRight :size="14" class="queue-chevron"/></button>
              <div class="calendar-queue-subjects"><span v-for="group in untimedSummary.groups" :key="group.key" :class="['queue-subject',group.tone]" :title="group.name+' · '+group.count+' 项'"><span class="queue-subject-name">{{ group.name }}</span><span class="queue-subject-count">{{ group.count }}</span></span></div>
              <button data-action="open" v-if="anchor>=today" type="button" class="calendar-queue-schedule action-control action-outline" @click="openTimes(anchor)">安排时间</button>
            </div>
            <FoldTransition><div v-if="untimedExpanded" id="calendar-date-tasks" class="calendar-unscheduled calendar-unscheduled-expanded" :class="{'calendar-queue-day':mode==='day'}" :style="{ '--calendar-days': days.length }"><span>日期安排</span><div v-for="day in days" :key="day" :data-unscheduled-day="day" @dragover.prevent @drop.prevent="c.drop($event, day, null)"><CalendarEntryCard v-for="entry in unscheduled(day)" :key="entry.key" :entry="entry" :queue-row="mode==='day'" @select="c.showDetail" @drag="c.drag"/><span v-if="!unscheduled(day).length" class="calendar-nothing">—</span></div></div></FoldTransition>
            <div ref="timeline" class="calendar-time-scroll" tabindex="0" aria-label="按小时查看学习安排">
              <div class="calendar-time-grid" :style="{ '--calendar-days': days.length }"><div class="calendar-hour-axis"><span v-for="hour in hours" :key="hour" :style="{ top: hour * hourHeight + 'px' }">{{ String(hour).padStart(2, '0') }}:00</span></div><div v-for="day in days" :key="day" class="calendar-time-column" :class="{ 'time-today': day === today }" :data-timeline-day="day"><div v-for="hour in hours" :key="hour" class="calendar-hour-slot" :data-hour="hour" @dragover.prevent @drop.prevent="c.drop($event, day, hour)"/><CalendarEntryCard v-for="item in timed(day)" :key="item.entry.key" :entry="item.entry" :short="item.height < twoLineHeight" :style="entryStyle(item)" @select="c.showDetail" @drag="c.drag"/><div v-if="day === now.day" class="calendar-now-line" :style="{ top: now.minutes / 60 * hourHeight + 'px' }" :aria-label="'当前北京时间 ' + String(Math.floor(now.minutes / 60)).padStart(2, '0') + ':' + String(now.minutes % 60).padStart(2, '0')"/></div></div>
              <div v-if="!entries.length" class="calendar-empty-schedule"><CalendarDays :size="31"/><h2>给下一次学习，安排一个时间。</h2><p>添加考试或学习时段，也可以从学习计划中安排任务。</p><button data-action="open" class="button primary action-control action-primary" :disabled="busy || !calendar" @click="c.newEvent"><Plus :size="15"/>添加考试</button></div>
            </div>
          </template>
          <footer class="calendar-board-footer"><Clock3 :size="12"/>北京时间 · UTC+8</footer>
          <details data-disclosure="section" v-fold v-if="!waiting && pausedEntries.length" class="calendar-paused"><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>暂停排期（{{ new Set(pausedEntries.map(e=>e.allocation!.task_id)).size }}）</summary><CalendarEntryCard v-for="entry in pausedEntries" :key="entry.key" :entry="entry" @select="c.showDetail"/></details>
        </section>
      </div>
    </div>
    <CalendarExportDialog v-if="exportOpen" :set-id="chosenSet" :today="today" :set-name="sets.find(s=>s.id===chosenSet)?.name||''" @close="exportOpen=false"/>
    <Teleport to="body"><ActionSurface><div v-if="dialogOpen" :key="dialog?.kind" class="modal-backdrop" @click.self="c.close"><section ref="modal" class="modal calendar-dialog" role="dialog" aria-modal="true" :aria-label="dialogTitle"><button data-action="close" class="modal-close icon-button action-control action-icon" aria-label="关闭对话框" :disabled="busy" @click="c.close"><X :size="19"/></button>
      <div v-if="detail" class="calendar-detail-reminder"><button data-action="open" v-if="(detail.allocation&&!detail.done&&detail.start)||(detail.event&&(detail.event.type==='exam'||detail.event.type==='study_block'&&detail.start)&&!eventArchived())" class="button secondary action-control action-outline" @click="setReminder"><Bell :size="14"/>设置学习提醒</button><p v-else-if="detail.allocation&&!detail.start&&!detail.done" class="reminder-hint">先通过「移动安排」填写起止时间，就可以为任务设置提醒。</p></div>
      <template v-if="detail"><span :class="['calendar-detail-symbol', detail.tone]"><BookOpen v-if="detail.allocation" :size="24"/><GraduationCap v-else-if="detail.event?.type === 'exam'" :size="25"/><CalendarDays v-else :size="24"/></span><p class="calendar-detail-kind">{{ detail.allocation ? (detail.done ? '已完成 · 只读安排' : '学习任务') : detail.subtitle }}{{ eventArchived() ? ' · 关联学习集已归档' : '' }}</p><h2>{{ detail.title }}</h2><p class="calendar-detail-date">{{ dateLabel(detail.date, true) }} · {{ detail.start ? detail.start + '–' + detail.end : detail.allocation ? '时刻待安排' : '全天 / 无固定时段' }}</p><p v-if="detail.allocation" class="calendar-detail-copy">{{ detail.allocation.goal_title }}<template v-if="detail.allocation.subject"> · {{ detail.allocation.subject }}</template><br>{{ detail.allocation.estimate_known===false?'待估时':detail.minutes+' 分钟' }} · {{ detail.allocation.status === 'partial' ? '部分完成' : detail.done ? '已完成' : '待学习' }}</p><TaskContent v-if="detail.allocation?.description || detail.allocation?.acceptance || detail.allocation?.step" :task="{...detail.allocation,description:detail.allocation.description||detail.allocation.acceptance||detail.allocation.step}" :raw="calendarRaw" @update:raw="calendarRaw=$event"/><p v-if="detail.allocation?.time_pending_reason" class="calendar-form-hint">{{ detail.allocation.time_pending_reason }}</p><p v-if="detail && actionError" role="alert">{{ actionError }}</p><p v-if="detail.event?.review_deadline" class="calendar-detail-copy">复习截止日：{{ detail.event.review_deadline }}</p><div class="calendar-dialog-actions"><template v-if="detail.allocation"><button data-action="open" v-if="!detail.done" class="button primary action-control action-outline" @click="startFocus"><Timer :size="15"/>开始专注</button><button data-action="open" class="button primary action-control action-outline" :disabled="detail.done || busy" @click="c.editAllocation(detail.allocation)">移动安排</button><button data-action="load" v-action-pending="busy" v-if="!detail.start&&!detail.done&&detail.date>=today&&detail.allocation.participates!==false" class="button secondary action-control action-outline" @click="c.scheduleOne(detail.allocation)"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新自动安排</button><RouterLink data-action="nav" v-if="c.goalSet(detail.allocation.goal_id)" class="button secondary action-control action-link" :to="planLink(detail)" @click="c.close">打开学习任务 <ArrowUpRight :size="14"/></RouterLink></template><template v-else-if="detail.event"><button data-action="open" class="button primary action-control action-outline" @click="c.editEvent(detail.event)">编辑事件</button><button data-action="confirm" class="button secondary action-control action-caution" @click="c.confirmCancel(detail.event)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>取消事件</button></template></div></template>
      <form v-else-if="move" @submit.prevent="c.saveMove"><h2>确认移动安排</h2><p class="modal-description">{{ move.allocation.title }} · {{ move.allocation.estimate_known===false ? '待估时' + (move.allocation.reserved_minutes ? '，日历预留 '+move.allocation.reserved_minutes+' 分钟' : '') : move.allocation.minutes+' 分钟' }}。预计投入只作参考；保存前检查可学习日期和已固定时段。</p><label>新的日期<input data-action="date" v-model="move.date" type="date" :min="today" required></label><div class="form-row"><label>开始时间（可选）<input data-action="time" v-model="move.start_time" type="time" @input="move.time_origin='explicit'"></label><label>结束时间（可选）<input data-action="time" v-model="move.end_time" type="time" @input="move.time_origin='explicit'"></label></div><button data-action="clear" type="button" class="text-link action-control action-outline" @click="move.start_time='';move.end_time=''"><X class="action-symbol" :size="15" aria-hidden="true"/>只保留日期</button><p class="calendar-form-hint">确认后保留所选日期和钟点。清空起止时间可只保留日期。</p><p v-if="actionError" class="workspace-error" role="alert">{{ actionError }}</p><button data-action="save" v-action-pending="busy" class="button primary full action-control action-primary" :disabled="busy"><Check class="action-symbol" :size="15" aria-hidden="true"/>{{ busy ? '正在保存…' : '确认移动' }}</button></form>
      <form v-else-if="event" @submit.prevent="c.saveEvent"><h2>{{ event.id?'编辑日历事件':'添加考试或事件' }}</h2>
        <label>类型<select data-action="pick" v-select-menu v-model="event.type"><option value="exam">考试</option><option value="study_block">学习时段</option><option value="unavailable">不可用</option></select></label><label>名称<input v-model="event.title" required maxlength="100" placeholder="例如：考研英语阶段测验"></label><label>日期<input data-action="date" v-model="event.date" type="date" :min="event.id ? undefined : today" required></label><div class="form-row"><label>开始时间<input data-action="time" v-model="event.start_time" type="time"></label><label>结束时间<input data-action="time" v-model="event.end_time" type="time"></label></div><label>关联学习集<select data-action="pick" v-select-menu v-model="eventSet"><option value="">不关联学习集</option><option v-for="s in availableSets.filter(s=>availableGoals.some(g=>g.study_set_id===s.id))" :key="s.id" :value="s.id">{{ s.name }}</option></select></label>
        <details data-disclosure="inline" v-fold class="dialog-options"><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>复习截止日与全天安排</summary><label>未指定时段时占用分钟<NumberStepper><input data-action="number" v-model.number="event.minutes" type="number" min="0" max="1440"></NumberStepper></label><label v-if="event.type === 'exam'">复习截止日（可选）<input data-action="date" v-model="event.review_deadline" type="date" :max="event.date"></label><p class="calendar-form-hint">没有具体时刻时显示在全天区域；全天不可用将阻止当天排期。</p></details>
        <p v-if="actionError" class="workspace-error" role="alert">{{ actionError }}</p>
        <footer class="dialog-actions"><button type="button" class="button secondary" :disabled="busy" @click="c.close">取消</button><button class="button primary" :disabled="busy">{{ busy ? '正在保存…' : '保存日历事件' }}</button></footer>
      </form>
      <template v-else-if="cancelTarget"><h2>取消这条日历事件？</h2><p class="modal-description">{{ cancelTarget.title }} · {{ cancelTarget.date }}</p><p class="calendar-detail-copy">取消后不再占用日历时间，学习计划与打卡记录保留。</p><p v-if="actionError" class="workspace-error" role="alert">{{ actionError }}</p><div class="calendar-dialog-actions"><button data-action="dismiss" class="button secondary action-control action-link" :disabled="busy" @click="c.close"><X class="action-symbol" :size="15" aria-hidden="true"/>保留事件</button><button data-action="danger" v-action-pending="busy" class="button primary action-control action-danger" :disabled="busy" @click="c.cancelEvent"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>{{ busy ? '正在处理…' : '确认取消事件' }}</button></div></template>
    </section></div></ActionSurface></Teleport>
  </div>
</template>
