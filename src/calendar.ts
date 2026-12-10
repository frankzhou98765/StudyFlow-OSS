import type { Allocation, CalendarEvent, StudySet, GoalItem } from './workspaceApi';

export function calendarOwners(sets:ReadonlyArray<Pick<StudySet,'id'|'name'>>,goals:ReadonlyArray<Pick<GoalItem,'id'|'study_set_id'>>) {
  return {setNames:new Map(sets.map(set=>[set.id,set.name])),goalSets:new Map(goals.map(goal=>[goal.id,goal.study_set_id]))};
}

// Calendar dates are civil dates in Beijing, independent of the browser time zone.
export function addDays(day: string, amount: number) {
  const value = new Date(day + 'T12:00:00Z');
  value.setUTCDate(value.getUTCDate() + amount); return value.toISOString().slice(0, 10);
}
export function weekStart(day: string) {
  return addDays(day, -((new Date(day + 'T12:00:00Z').getUTCDay() + 6) % 7));
}
export function monthCells(month: string) {
  const start = weekStart(month + '-01');
  return Array.from({ length: 42 }, (_, index) => addDays(start, index));
}
export function shiftMonth(day: string, amount: number) {
  const value = new Date(day.slice(0, 7) + '-01T12:00:00Z'); value.setUTCMonth(value.getUTCMonth() + amount);
  const last = new Date(Date.UTC(value.getUTCFullYear(), value.getUTCMonth() + 1, 0)).getUTCDate();
  return value.toISOString().slice(0, 7) + '-' + String(Math.min(last, Number(day.slice(8)))).padStart(2, '0');
}
export function daysBetween(end: string, start: string) { return Math.round((Date.parse(end + 'T12:00:00Z') - Date.parse(start + 'T12:00:00Z')) / 86400000); }
export function dateLabel(day: string, weekday = false) {
  return new Date(day + 'T12:00:00Z').toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric', ...(weekday ? { weekday: 'long' as const } : {}) });
}
export function clockMinutes(clock: string) { const [hours, minutes] = clock.split(':').map(Number); return hours * 60 + minutes; }
export function clockLabel(minutes: number) { return String(Math.floor(minutes / 60)).padStart(2, '0') + ':' + String(minutes % 60).padStart(2, '0'); }
export function beijingNow(value = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(value);
  const get = (key: string) => parts.find(part => part.type === key)!.value;
  return { day: get('year') + '-' + get('month') + '-' + get('day'), minutes: Number(get('hour')) * 60 + Number(get('minute')) };
}
export interface CalendarEntry {
  key: string; title: string; date: string; start: string | null; end: string | null;
  minutes: number; subtitle: string; tone: string; done: boolean;
  allocation?: Allocation; event?: CalendarEvent;
}
export function calendarDayIndex(entries:CalendarEntry[]) {
  const grouped=new Map<string,{entries:CalendarEntry[];unscheduled:CalendarEntry[];timed:ReturnType<typeof timedLayout>}>();
  for(const entry of entries){const day=entry.date;let group=grouped.get(day);if(!group){group={entries:[],unscheduled:[],timed:[]};grouped.set(day,group);}group.entries.push(entry);if(!entry.start)group.unscheduled.push(entry);}
  for(const group of grouped.values())group.timed=timedLayout(group.entries);
  return grouped;
}
export function setTone(id: string) {
  let hash = 0; for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) | 0;
  return 'calendar-tone-' + Math.abs(hash % 4);
}
export const hourHeight = 56;
const minEntryHeight = 22;
export const twoLineHeight = 44;
export function timedLayout(entries: CalendarEntry[]) {
  const sorted = entries.filter(entry => entry.start && entry.end).map(entry => {
    const start = clockMinutes(entry.start!), end = clockMinutes(entry.end!);
    return { entry, start, end, top: start * hourHeight / 60, height: Math.max(minEntryHeight, (end-start) * hourHeight / 60), lane: 0, lanes: 1 };
  }).sort((a, b) => a.start - b.start || a.end - b.end);
  let group: typeof sorted = [], groupEnd = -1, ends: number[] = [];
  const finish = () => { for (const item of group) item.lanes = ends.length; group = []; ends = []; };
  for (const item of sorted) {
    if (group.length && item.top >= groupEnd) finish();
    const bottom = Math.max(item.end * hourHeight / 60, item.top + minEntryHeight);
    if (!group.length) groupEnd = bottom;
    let lane = ends.findIndex(end => end <= item.top);
    if (lane < 0) lane = ends.length;
    item.lane = lane; ends[lane] = bottom; groupEnd = Math.max(groupEnd, bottom); group.push(item);
  }
  finish(); return sorted;
}
