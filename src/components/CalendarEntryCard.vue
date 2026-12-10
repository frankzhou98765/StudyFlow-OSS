<script setup lang="ts">
import type { CalendarEntry } from '../calendar';
import type { Allocation } from '../workspaceApi';
const props = defineProps<{ entry: CalendarEntry; compact?: boolean; queueRow?: boolean; short?: boolean }>();
const emit = defineEmits<{ select: [entry: CalendarEntry]; drag: [event: DragEvent, allocation: Allocation] }>();
function start(event: DragEvent) { if (props.entry.allocation) emit('drag', event, props.entry.allocation); else event.preventDefault(); }
</script>
<template>
  <button data-action="open" class="action-embedded" type="button" :class="['calendar-entry', entry.tone, { 'entry-done': entry.done, 'entry-compact': compact, 'entry-short': short }]" :data-entry-key="entry.key" :aria-label="(entry.allocation ? '查看任务安排：' : '查看日历事件：') + entry.title" :aria-description="short ? entry.start + '–' + entry.end + (entry.done ? ' · 已完成' : '') + (entry.allocation?.forecast ? ' · 预排' : '') : undefined" :title="entry.title + ' · ' + entry.date + ' · ' + (entry.start ? entry.start + '–' + entry.end : entry.allocation ? '待安排时刻' : '全天 / 无固定时段')" :draggable="!!entry.allocation && !entry.done" @dragstart="start" @click.stop="emit('select', entry)">
    <span v-if="queueRow" class="queue-subject" :title="entry.allocation?.subject||entry.subtitle"><span class="queue-subject-name">{{ entry.allocation?.subject||entry.subtitle }}</span></span><strong>{{ entry.title }}</strong>
    <span v-if="queueRow" class="calendar-entry-meta">{{ entry.allocation?.estimate_known===false?'待估时':entry.minutes+' 分钟' }}{{ entry.done?' · 已完成':'' }}{{ entry.allocation?.forecast?' · 预排':'' }}</span>
    <span v-else-if="short" class="calendar-entry-meta">{{ entry.start }}–{{ entry.end }}</span>
    <span v-else class="calendar-entry-meta">{{ entry.start ? entry.start + '–' + entry.end : entry.allocation ? (entry.allocation.manual_time?'只保留日期':entry.allocation.time_pending_reason || (entry.allocation.estimate_known===false?'待估时':entry.minutes + ' 分钟 · 待安排时刻')) : entry.subtitle }}{{ entry.done ? ' · 已完成' : '' }}{{ entry.allocation?.forecast?' · 预排':'' }}{{ entry.allocation?.participates===false?' · 暂停排期':'' }}</span>
  </button>
</template>
