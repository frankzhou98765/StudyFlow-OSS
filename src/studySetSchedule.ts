import { addDays } from './calendar';
import type { Allocation, GoalItem, StudySet } from './workspaceApi';

export interface ScheduledStudyTask {
  set: StudySet;
  taskId: string;
  title: string;
  date: string;
  time: string | null;
  order: number;
  minutes: number;
  estimated: boolean;
}

export function studySetWeek(today: string, sets: StudySet[], plans: Map<string, GoalItem>, allocations: Allocation[]) {
  const owners = new Map<string, StudySet>();
  for (const set of sets) {
    const plan = plans.get(set.id);
    if (!set.archived && plan) owners.set(plan.id, set);
  }
  const dates = Array.from({ length: 7 }, (_, offset) => addDays(today, offset));
  const byDate = new Map(dates.map(date => [date, { tasks: new Map<string, ScheduledStudyTask>(), scaleMinutes: 0 }]));
  for (const slot of allocations) {
    const set = owners.get(slot.goal_id), day = byDate.get(slot.date);
    if (!set || !day || slot.status === 'done') continue;
    // Use the same axis before and after a pause. Bars only include participating plans.
    if (slot.estimate_known !== false) day.scaleMinutes += slot.minutes;
    if (plans.get(set.id)?.participates === false) continue;
    const tasks = day.tasks;
    const key = slot.goal_id + '/' + slot.task_id;
    let task = tasks.get(key);
    if (!task) {
      task = { set, taskId: slot.task_id, title: slot.title, date: slot.date, time: null, order: slot.order, minutes: 0, estimated: true };
      tasks.set(key, task);
    }
    if (slot.start_time && (!task.time || slot.start_time < task.time)) task.time = slot.start_time;
    task.order = Math.min(task.order, slot.order);
    if (slot.estimate_known === false) task.estimated = false;
    else task.minutes += slot.minutes;
  }
  const next = new Map<string, ScheduledStudyTask>();
  const days = dates.map(date => {
    const tasks = Array.from(byDate.get(date)!.tasks.values()).sort((a, b) =>
      (a.time || '24:00').localeCompare(b.time || '24:00') || a.order - b.order || a.taskId.localeCompare(b.taskId));
    for (const task of tasks) if (!next.has(task.set.id)) next.set(task.set.id, task);
    return {
      date, tasks, minutes: tasks.reduce((sum, task) => sum + task.minutes, 0),
      unknown: tasks.filter(task => !task.estimated).length, setCount: new Set(tasks.map(task => task.set.id)).size,
    };
  });
  const peak = Math.max(1, ...Array.from(byDate.values(), day => day.scaleMinutes));
  return { next, days, scaleMinutes: Math.ceil(peak / 30) * 30 };
}

export function studySetLabels(sets: StudySet[]) {
  const details = new Map<string, string>(), seen = new Set<string>(), duplicates = new Set<string>();
  for (const set of sets) {
    const detail = [set.subject, set.primary_goal_title, set.description].find(text => text?.trim() && text.trim() !== set.name.trim())?.trim()
      || '创建于 ' + set.created_at.slice(0, 10);
    details.set(set.id, detail);
    const key = JSON.stringify([set.archived, set.name, detail]);
    if (seen.has(key)) duplicates.add(key);
    seen.add(key);
  }
  for (const set of sets) {
    const detail = details.get(set.id)!;
    if (duplicates.has(JSON.stringify([set.archived, set.name, detail]))) details.set(set.id, detail + ' · ' + set.id.slice(-6));
  }
  return details;
}

export function taskDuration(task: ScheduledStudyTask) {
  return task.estimated ? task.minutes + ' 分钟' : '待估时';
}
