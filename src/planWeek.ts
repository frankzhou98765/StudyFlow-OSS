import {addDays, daysBetween, weekStart} from './calendar';
import {isDailyDate} from './dailyTasks';
import {buildStudyPlan} from './studyPlan';
import type {State} from './types';

export function planWeekStarts(start:string, end:string, dates:readonly string[] = []) {
  const valid = [start, end, ...dates].filter(isDailyDate).sort();
  if (!valid.length) return [];
  const first = weekStart(valid[0]), last = weekStart(valid[valid.length - 1]);
  return Array.from({length:Math.floor(daysBetween(last, first) / 7) + 1}, (_, i) => addDays(first, i * 7));
}

export function planWeekSummary(state:State, start:string) {
  const schedule = buildStudyPlan(state), rows = new Map(schedule.days);
  const unique = new Map<string, State['tasks'][number]>();
  const days = Array.from({length:7}, (_, index) => {
    const date = addDays(start, index), entries = rows.get(date) || [];
    for (const entry of entries) unique.set(entry.task.id, entry.task);
    return {
      date,
      total:entries.length,
      done:entries.filter(entry => entry.task.status === 'done').length,
      minutes:entries.some(entry => entry.task.estimate_known === false) ? null : entries.reduce((sum, entry) => sum + entry.minutes, 0),
    };
  });
  return {
    days,
    total:unique.size,
    done:[...unique.values()].filter(task => task.status === 'done').length,
    minutes:days.some(day => day.minutes === null) ? null : days.reduce((sum, day) => sum + (day.minutes || 0), 0),
  };
}

export function inPlanDateRange(date:string, from:string, to:string) {
  return (!from && !to) || !!date && (!from || date >= from) && (!to || date <= to);
}
