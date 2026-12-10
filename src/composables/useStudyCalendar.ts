import {taskTitle} from '../taskSteps';
import { computed, nextTick, onActivated, onDeactivated, onUnmounted, ref, watch } from 'vue';
import { workspaceApi, bootstrap, WorkspaceApiError, type Allocation, type CalendarData, type CalendarEvent, type CalendarVersions } from '../workspaceApi';
import { useLearningWorkspace } from './useLearningWorkspace';
import { addDays, beijingNow, calendarOwners, clockLabel, clockMinutes, daysBetween, monthCells, setTone, shiftMonth, weekStart, type CalendarEntry } from '../calendar';
import type { State } from '../types';
import { useRoute, useRouter } from 'vue-router';
import { userStorage } from '../userStorage';
import {knownRevision,planScope,storeSnapshot} from '../planCache';
import {accountUser} from '../accountState';
import {useTaskActivity,publishTaskActivity} from '../taskActivity';

type EventForm = Omit<CalendarEvent, 'set_id'>;
type MoveForm = { allocation: Allocation; date: string; start_time: string; end_time: string; time_origin:'explicit'|'estimated' };
type Dialog = { kind: 'detail'; entry: CalendarEntry } | { kind: 'move'; form: MoveForm } | { kind: 'event'; form: EventForm } | { kind: 'cancel'; event: CalendarEvent };
export function useStudyCalendar() {
  const taskActivity=useTaskActivity(),calendarSource=Symbol('calendar');
  const route=useRoute(), router=useRouter();
  const { sets, goals, ensureSets, refreshSets } = useLearningWorkspace();
  const today = ref(''), anchor = ref(''), miniMonth = ref(''), chosenSet = ref('');
  const includePaused = ref(false);
  const preference = ref<'day' | 'week' | 'month'>(innerWidth < 700 ? 'day' : 'week'), compact = ref(innerWidth < 700);
  try { const saved = localStorage.getItem('zhixu.calendar.view'); if (saved === 'day' || saved === 'week' || saved === 'month') preference.value = saved; } catch {}
  const mode = computed(() => preference.value);
  const miniDays = computed(() => miniMonth.value ? monthCells(miniMonth.value) : []);
  const days = computed(() => !anchor.value ? [] : mode.value === 'month' ? monthCells(anchor.value.slice(0, 7)) : mode.value === 'week' ? Array.from({ length: 7 }, (_, i) => addDays(weekStart(anchor.value), i)) : [anchor.value]);
  const range = computed(() => days.value.length ? { start: days.value[0], end: days.value.at(-1)! } : null);
  const calendar = ref<CalendarData | null>(null), futureEvents = ref<CalendarEvent[]>([]);
  const dailyBudget = ref(60), loading = ref(true), busy = ref(false), ready = ref(false), active = ref(false);
  const waiting = computed(() => loading.value && !calendar.value);
  const error = ref(''), futureError = ref(''), notice = ref(''), actionError = ref('');
  const scrollMinute = ref(420), now = ref(beijingNow());
  const dialog = ref<Dialog | null>(null);
  const detail = computed(() => dialog.value?.kind === 'detail' ? dialog.value.entry : null);
  const move = computed(() => dialog.value?.kind === 'move' ? dialog.value.form : null);
  const event = computed(() => dialog.value?.kind === 'event' ? dialog.value.form : null);
  const cancelTarget = computed(() => dialog.value?.kind === 'cancel' ? dialog.value.event : null);
  const availableSets = computed(() => sets.value.filter(item => !item.archived));
  const availableGoals = computed(() => {const official=new Set(availableSets.value.map(set=>set.official_goal_id===undefined?set.primary_goal_id:set.official_goal_id));return goals.value.filter(goal=>official.has(goal.id));});
  let epoch = 0, request = 0, upcomingRequest = 0, timer: ReturnType<typeof setInterval> | undefined;
  const owners=computed(()=>calendarOwners(sets.value,goals.value));
  const goalSet = (id: string | null) => owners.value.goalSets.get(id||'') || '';
  const entries = computed<CalendarEntry[]>(() => !calendar.value ? [] : [
    ...calendar.value.allocations.map(allocation => ({ key: 'task-' + allocation.id, title: taskTitle(allocation), date: allocation.date, start: allocation.start_time || null, end: allocation.end_time || null, minutes: allocation.minutes, subtitle: owners.value.setNames.get(goalSet(allocation.goal_id)) || allocation.goal_title, tone: setTone(goalSet(allocation.goal_id)), done: allocation.status === 'done', allocation })),
    ...calendar.value.events.map(item => ({ key: 'event-' + item.id, title: item.title, date: item.date, start: item.start_time, end: item.end_time, minutes: item.start_time && item.end_time ? clockMinutes(item.end_time) - clockMinutes(item.start_time) : item.minutes, subtitle: item.type === 'exam' ? '考试' : item.type === 'unavailable' ? '不可用时段' : '学习时段', tone: item.goal_id ? setTone(goalSet(item.goal_id)) : item.type === 'exam' ? 'calendar-tone-exam' : 'calendar-tone-neutral', done: false, event: item })),
  ]);
  const countdowns = computed(() => [
    ...futureEvents.value.filter(item => item.type === 'exam' && (!chosenSet.value || (item.set_id || goalSet(item.goal_id)) === chosenSet.value)).map(item => ({ key: 'exam-' + item.id, label: '考试 · ' + item.title, date: item.date, days: daysBetween(item.date, today.value), type: 'exam', event: item })),
    ...availableGoals.value.flatMap(goal => {
      const date=goal.expected_completion_date||goal.end_date;
      if(!date||date<today.value||chosenSet.value&&goal.study_set_id!==chosenSet.value)return [];
      return [{key:'goal-'+goal.id,label:(goal.expected_completion_date?'预计完成 · ':'目标 · ')+goal.title,date,days:daysBetween(date,today.value),type:'goal',event:undefined}];
    }),
  ].sort((a, b) => a.date.localeCompare(b.date)));

  const rangeKey = computed(() => JSON.stringify([accountUser.value?.id, range.value?.start, range.value?.end, chosenSet.value, includePaused.value]));
  let displayedRange = '', dirty = false, upcomingDay = '', upcomingRevision: number | undefined;
  let rangeRead: Promise<void> | undefined, futureRead: Promise<void> | undefined, checking: Promise<void> | undefined;
  function invalidateRange() {
    ++request; rangeRead = undefined; dirty = true;
  }
  function invalidateUpcoming() {
    ++upcomingRequest; futureRead = undefined; upcomingRevision = undefined;
  }
  function discardData() {
    ++epoch; invalidateRange(); invalidateUpcoming(); checking = undefined;
    calendar.value = null; futureEvents.value = []; dialog.value = null;
    ready.value = false; loading.value = false; futureError.value = ''; notice.value = '';
  }
  function readError(reason: unknown) {
    if (reason instanceof WorkspaceApiError && [401,403].includes(reason.status)) discardData();
    error.value = (reason as Error).message;
  }
  function loadCalendar() {
    if (!ready.value || !active.value || !range.value) return;
    const key = rangeKey.value, window = range.value, set = chosenSet.value;
    if (displayedRange === key && rangeRead) return rangeRead;
    if (displayedRange !== key) calendar.value = null;
    displayedRange = key; loading.value = true; error.value = '';
    const current = ++request;
    const relevant = () => current === request && active.value && key === rangeKey.value;
    const path = `/calendar?start=${window.start}&end=${window.end}&include_paused=${includePaused.value}${set?'&set_id='+encodeURIComponent(set):''}`;
    const stale = (result:CalendarData) => result.allocations.some(a=>a.revision<knownRevision(goalSet(a.goal_id),a.goal_id));
    const read = async () => {
      let result = await workspaceApi<CalendarData>(path);
      if (!relevant()) return;
      if (stale(result)) { result = await workspaceApi<CalendarData>(path); if (!relevant()) return; }
      if (stale(result)) throw Error('日历版本已变化，请重新核对。');
      calendar.value = result; dailyBudget.value = result.daily_budget; dirty = false;
    };
    rangeRead = read().catch(e => { if (relevant()) { dirty = true; readError(e); } }).finally(() => {
      if (current === request) { rangeRead = undefined; loading.value = false; }
    });
    return rangeRead;
  }
  function loadUpcoming() {
    const day = today.value;
    if (futureRead && day === upcomingDay) return futureRead;
    const current = ++upcomingRequest;
    upcomingDay = day; upcomingRevision = undefined; futureError.value = '';
    futureRead = workspaceApi<CalendarData>(`/calendar?start=${day}&end=${addDays(day, 365)}&events_only=true`).then(result => {
      if (current === upcomingRequest && active.value) { futureEvents.value = result.events; upcomingRevision = result.revision; }
    }).catch(e => {
      if (current !== upcomingRequest || !active.value) return;
      if (e instanceof WorkspaceApiError && [401,403].includes(e.status)) readError(e);
      else futureError.value = '考试信息暂未更新，可刷新日历重试。';
    }).finally(() => { if (current === upcomingRequest) futureRead = undefined; });
    return futureRead;
  }
  async function initialize() {
    const current = ++epoch; active.value = true; ready.value = false; loading.value = true; error.value = '';
    try {
      const boot = await bootstrap(false); await ensureSets();
      if (current !== epoch || !active.value) return;
      if (linkedSetMissing()) {
        await refreshSets();
        if (current !== epoch || !active.value) return;
      }
      try { includePaused.value = userStorage.getItem('zhixu.calendar.include-paused') === 'true'; } catch {}
      today.value = boot.today; dailyBudget.value = boot.daily_budget;
      if (!anchor.value) { anchor.value = boot.today; miniMonth.value = boot.today.slice(0, 7); }
      if (chosenSet.value && !availableSets.value.some(set => set.id === chosenSet.value)) chosenSet.value = '';
      if (!readLink()) return;
      await nextTick();
      if (current !== epoch || !active.value) return;
      ready.value = true;
      await Promise.all([loadCalendar(), loadUpcoming()]);
    } catch (e) { if (current === epoch && active.value) { readError(e); loading.value = false; } }
  }
  async function refresh() {
    if (!ready.value) { await initialize(); return; }
    const current = epoch;
    try {
      await ensureSets();
      if (current === epoch && active.value) await Promise.all([loadCalendar(), loadUpcoming()]);
    } catch (e) { if (current === epoch && active.value) readError(e); }
  }
  function changeView(value: 'day' | 'week' | 'month') { preference.value = value; try { localStorage.setItem('zhixu.calendar.view', value); } catch {} }
  function linkedSetMissing() {
    const set = route.query.set;
    return typeof set === 'string' && !!set && !availableSets.value.some(item => item.id === set);
  }
  function readLink() {
    if (linkedSetMissing()) {
      const checkDirectory = ready.value;
      discardData();
      if (checkDirectory) void initialize();
      else error.value = '链接中的学习集不存在或已归档，请从学习集中重新打开日历。';
      return false;
    }
    const day=typeof route.query.date==='string'?route.query.date:'';
    if(day&&day!==anchor.value&&/^\d{4}-\d{2}-\d{2}$/.test(day)&&Number.isFinite(Date.parse(day+'T12:00:00Z'))&&new Date(day+'T12:00:00Z').toISOString().slice(0,10)===day)chooseDay(day);
    const view=route.query.view;if(view==='day'||view==='week'||view==='month')changeView(view);
    if(typeof route.query.set==='string'){
      chosenSet.value=route.query.set;
    }
    return true;
  }
  function chooseDay(day: string, drill = false) { anchor.value = day; miniMonth.value = day.slice(0, 7); scrollMinute.value = 420; if (drill) changeView('day'); }
  function changePeriod(amount: number) { chooseDay(mode.value === 'month' ? shiftMonth(anchor.value, amount) : addDays(anchor.value, amount * (mode.value === 'week' ? 7 : 1))); }
  function changeMiniMonth(amount: number) {
    miniMonth.value = shiftMonth(miniMonth.value + '-01', amount).slice(0, 7);
    if (mode.value === 'month') chooseDay(miniMonth.value + '-01');
  }
  function close() { if (!busy.value) { dialog.value = null; actionError.value = ''; } }
  function showDetail(entry: CalendarEntry) { actionError.value = ''; dialog.value = { kind: 'detail', entry }; }
  function editAllocation(allocation: Allocation, date = allocation.date, hour?: number | null) {
    if (allocation.status === 'done') return;
    let start = allocation.start_time || '', end = allocation.end_time || '';
    if (hour === null) { start = ''; end = ''; }
    else if (hour !== undefined) { start = clockLabel(hour * 60); const duration=allocation.reserved_minutes || allocation.minutes; end = duration && hour * 60 + duration <= 1439 ? clockLabel(hour * 60 + duration) : ''; }
    actionError.value = ''; dialog.value = { kind: 'move', form: { allocation, date, start_time: start, end_time: end, time_origin:'explicit' } };
  }
  function newEvent() {
    actionError.value = '';
    dialog.value = { kind: 'event', form: { id: '', title: '', type: 'exam', date: anchor.value || today.value, goal_id: chosenSet.value ? availableGoals.value.find(goal => goal.study_set_id === chosenSet.value)?.id || null : null, start_time: null, end_time: null, minutes: 0, review_deadline: null } };
  }
  function editEvent(item: CalendarEvent) { actionError.value = ''; dialog.value = { kind: 'event', form: { id: item.id, title: item.title, type: item.type, date: item.date, goal_id: item.goal_id, start_time: item.start_time, end_time: item.end_time, minutes: item.minutes, review_deadline: item.review_deadline } }; }
  function confirmCancel(item: CalendarEvent) { actionError.value = ''; dialog.value = { kind: 'cancel', event: item }; }
  async function mutate(action: () => Promise<void>) {
    if (busy.value || !calendar.value) return;
    busy.value = true; actionError.value = ''; notice.value = '';
    try { await action(); }
    catch (e) { if (active.value) actionError.value = (e as Error).message; }
    finally { busy.value = false; }
  }
  async function saveMove() {
    const form = move.value; if (!form) return;
    await mutate(async () => {
      const result = await workspaceApi<State>('/allocations/' + form.allocation.id, 'PATCH', { goal_id: form.allocation.goal_id, expected_revision: form.allocation.revision, date: form.date, start_time: form.start_time || null, end_time: form.end_time || null, time_origin:form.time_origin });
      invalidateRange();
      storeSnapshot(planScope(result.goal.study_set_id,result.goal.id),result);
      const tid=form.allocation.task_id;
      publishTaskActivity(result.goal.study_set_id,calendarSource,{goalId:result.goal.id,revision:result.revision,task:result.tasks.find(t=>t.id===tid),allocations:result.allocations?.filter(a=>a.task_id===tid)});
      if (!active.value) return;
      dialog.value = null; chooseDay(form.date); if (form.start_time) scrollMinute.value = Math.max(0, clockMinutes(form.start_time) - 60);
      await refresh(); notice.value = '安排已更新，学习计划同步显示。'+(result.schedule_warnings||[]).map(w=>w.message).join(' ');
    });
  }
  async function scheduleOne(a:Allocation) {
    await mutate(async()=>{
      await workspaceApi('/goals/'+a.goal_id+'/allocations/'+a.id+'/schedule','POST',{expected_revision:a.revision});
      invalidateRange();
      publishTaskActivity(goalSet(a.goal_id),calendarSource);
      if(active.value){dialog.value=null;await refresh();notice.value='任务时刻已更新。';}
    });
  }
  async function saveEvent() {
    const form = event.value; if (!form) return;
    await mutate(async () => {
      if (!form.title.trim()) throw new Error('请填写事件名称。');
      const { id, ...fields } = form;
      await workspaceApi('/calendar/events' + (id ? '/' + id : ''), id ? 'PATCH' : 'POST', { ...fields, title: form.title.trim(), start_time: form.start_time || null, end_time: form.end_time || null, review_deadline: form.review_deadline || null, expected_revision: calendar.value!.revision });
      invalidateRange(); invalidateUpcoming();
      if (!active.value) return;
      dialog.value = null; chooseDay(form.date); if (form.start_time) scrollMinute.value = Math.max(0, clockMinutes(form.start_time) - 60);
      await Promise.all([loadCalendar(),loadUpcoming()]); notice.value = '日历事件已保存。';
    });
  }
  async function cancelEvent() {
    const item = cancelTarget.value; if (!item) return;
    await mutate(async () => {
      await workspaceApi('/calendar/events/' + item.id + '/cancel', 'POST', { expected_revision: calendar.value!.revision });
      invalidateRange(); invalidateUpcoming();
      if (!active.value) return;
      dialog.value = null; await Promise.all([loadCalendar(),loadUpcoming()]); notice.value = '已取消这条事件，学习计划与打卡记录保留。';
    });
  }
  function drag(e: DragEvent, allocation: Allocation) { if (allocation.status === 'done') { e.preventDefault(); return; } if (e.dataTransfer) { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', allocation.id); } }
  function drop(e: DragEvent, day: string, hour?: number | null) {
    if (busy.value || day < today.value) return;
    const allocation = calendar.value?.allocations.find(item => item.id === e.dataTransfer?.getData('text/plain'));
    if (allocation) editAllocation(allocation, day, hour);
  }
  function reconcile() {
    const before = calendar.value, current = request, key = rangeKey.value;
    if (!active.value || !ready.value || !before || displayedRange !== key) return;
    if (checking) return checking;
    const relevant = () => active.value && current === request && key === rangeKey.value;
    const check = async () => {
      const query = chosenSet.value ? '?set_id=' + encodeURIComponent(chosenSet.value) : '';
      const stamp = await workspaceApi<CalendarVersions & {today:string}>('/calendar/revision' + query);
      if (!relevant()) return;
      const directoryChanged = stamp.directory_revision !== before.directory_revision;
      if (directoryChanged) {
        await refreshSets();
        if (!relevant()) return;
        if (chosenSet.value && !availableSets.value.some(set => set.id === chosenSet.value)) chosenSet.value = '';
      }
      const newDay = today.value !== stamp.today;
      today.value = stamp.today;
      error.value = '';
      await Promise.all([
        (dirty || newDay || directoryChanged || stamp.revision !== before.revision || stamp.plan_revision !== before.plan_revision) && loadCalendar(),
        (newDay || upcomingDay !== stamp.today || upcomingRevision !== stamp.revision || futureError.value) && loadUpcoming(),
      ]);
    };
    const pending = check().catch(e => { if (relevant()) readError(e); })
      .finally(() => { if (checking === pending) checking = undefined; });
    checking = pending;
    return pending;
  }
  function resize() { compact.value = innerWidth < 700; }
  function syncQuery() {
    if(!active.value || !ready.value || route.path!=='/calendar')return;
    const query={...route.query,date:anchor.value,view:preference.value,set:chosenSet.value||undefined};
    if(route.query.date!==query.date || route.query.view!==query.view || (route.query.set||undefined)!==query.set)void router.replace({query});
  }
  watch([anchor,preference,chosenSet],syncQuery);
  watch(includePaused, value => { try { userStorage.setItem('zhixu.calendar.include-paused', String(value)); } catch {} });
  watch(taskActivity, change => {
    if (change.source === calendarSource || (change.intent && !change.receipt) || (chosenSet.value && change.setId && chosenSet.value !== change.setId)) return;
    invalidateRange();
    if (active.value && ready.value) void loadCalendar();
  });
  watch(rangeKey, () => { if (ready.value) void loadCalendar(); });
  watch([()=>route.query.date,()=>route.query.view,()=>route.query.set],()=>{
    if(!active.value || route.path !== '/calendar') return;
    if(ready.value) readLink();
    else if(!loading.value) void initialize();
  });
  watch(() => accountUser.value?.id, () => {
    discardData(); chosenSet.value = ''; anchor.value = ''; miniMonth.value = ''; today.value = '';
    if (active.value && route.path === '/calendar') void initialize();
  }, {flush:'sync'});
  onActivated(() => {
    active.value = true; now.value = beijingNow();
    timer = setInterval(() => {
      const priorDay = now.value.day;
      now.value = beijingNow();
      if (priorDay !== now.value.day) void reconcile();
    }, 60000);
    if (!ready.value || !calendar.value) { void initialize(); return; }
    if (!readLink()) return;
    syncQuery();
    if (displayedRange === rangeKey.value) void reconcile();
    else void loadCalendar();
  });
  onDeactivated(() => {
    active.value = false; ++epoch; ++request; ++upcomingRequest;
    dirty ||= !!rangeRead;
    rangeRead = futureRead = checking = undefined;
    loading.value = false; dialog.value = null; clearInterval(timer);
  });
  window.addEventListener('resize', resize);window.addEventListener('focus',reconcile);window.addEventListener('online',reconcile);
  onUnmounted(() => { clearInterval(timer); window.removeEventListener('resize', resize);window.removeEventListener('focus',reconcile);window.removeEventListener('online',reconcile); });
  return { sets, goals, availableSets, availableGoals, today, anchor, miniMonth, miniDays, chosenSet, includePaused, compact, preference, mode, days, range, rangeKey, calendar, entries, countdowns, dailyBudget, loading, waiting, ready, busy, error, futureError, actionError, notice, dialog, detail, move, event, cancelTarget, scrollMinute, now, goalSet, changeView, chooseDay, changePeriod, changeMiniMonth, initialize, refresh, close, showDetail, editAllocation, scheduleOne, newEvent, editEvent, confirmCancel, saveMove, saveEvent, cancelEvent, drag, drop };
}
