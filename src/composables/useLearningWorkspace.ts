import {selectionForSend} from '../personalModels';
import {userStorage} from '../userStorage';

import { computed, inject, onMounted, onUnmounted, provide, ref, watch, type InjectionKey } from 'vue';
import {resumeSurfaceOpen,surfaceOpener} from '../actionControls';
import { useRoute, useRouter } from 'vue-router';
import {accountUser} from '../accountState';
import {planScope,knownRevision,readPlan,readRevision,storeSnapshot,noteTask,forgetPlan,forgetSetPlans,type PlanSnapshot} from '../planCache';
import { bootstrap, workspaceApi, WorkspaceApiError } from '../workspaceApi';
import { api } from '../api';
import type { State, Task } from '../types';
import type {PlanOverview,TaskDetail,CheckinReceipt} from '../planQueries';
import {publishTaskActivity,useTaskActivity} from '../taskActivity';
import {isDailyDate} from '../dailyTasks';
import {dailySession,forgetDailySet} from '../dailyCache';
import {beijingNow} from '../calendar';

import type { StudySet, GoalItem } from '../workspaceApi';

export function createLearningWorkspace() {
const taskActivity=useTaskActivity();
const state = ref<State | null>(null);
const planOverview=ref<PlanOverview|null>(null);
const currentPlan=computed(()=>state.value||planOverview.value),currentGoal=computed(()=>currentPlan.value?.goal);
const runtimeMode=ref<'demo'|'llm'>('demo');
const route = useRoute(), router = useRouter();
const sets = ref<StudySet[]>([]), goals = ref<GoalItem[]>([]);
const setId = computed(() => typeof route.params.setId === 'string' ? route.params.setId : '');
const lastSetId=ref('');
try{lastSetId.value=userStorage.getItem('zhixu.set.active')||'';}catch{}
const activeSet = computed(() => sets.value.find(s => s.id === (setId.value || lastSetId.value || state.value?.goal.study_set_id)) || null);
const inWorkspace = computed(() => !!setId.value && !!activeSet.value && !activeSet.value.archived);
const page = computed({
  get: () => route.name === 'study-plan' ? (({create:'onboarding',history:'history',overview:'dashboard'} as Record<string,string>)[String(route.query.tool)] || 'plan') : String(route.meta.page || 'home'),
  set: (value: string) => { void navigate(value); },
});
const statisticsTarget=ref<{setId:string;requested:string;goalId:string}|null>(null);
const statisticsGoalId=computed(()=>{
  const target=statisticsTarget.value;
  return target&&page.value==='analytics'&&target.setId===setId.value&&target.requested===(route.query.goal||'')&&!activeSet.value?.archived?target.goalId:'';
});
const statisticsProgressError=ref('');
const workspacePage = computed(() => ['sets','onboarding','calendar','settings','admin'].includes(page.value));
let scopeGeneration = 0,checkinRead=0;
let statsEpoch=0,readStatsEpoch=0;
let directoryReady=false,directoryStamp='',directoryEpoch=0;
let directoryRead:Promise<void>|undefined;
function ensureSets(attempt=0){
  if(directoryReady)return Promise.resolve();
  if(directoryRead)return directoryRead;
  const epoch=directoryEpoch,stats=statsEpoch;
  const read=async()=>{
    let setStamp='',goalStamp='';
    const [items,records]=await Promise.all([
      workspaceApi<StudySet[]>('/study-sets','GET',undefined,undefined,h=>setStamp=h.get('X-Directory-Revision')||''),
      workspaceApi<GoalItem[]>('/goals','GET',undefined,undefined,h=>goalStamp=h.get('X-Directory-Revision')||''),
    ]);
    if(epoch!==directoryEpoch)return ensureSets();
    const oldGoal=setStamp&&records.some(g=>g.revision<knownRevision(g.study_set_id,g.id));
    const totals=new Map<string,{tasks:number;done:number}>();
    for(const g of records){
      const value=totals.get(g.study_set_id)||{tasks:0,done:0};
      value.tasks+=g.task_count;value.done+=g.done;totals.set(g.study_set_id,value);
    }
    const splitSnapshot=setStamp&&items.some(s=>s.task_count!==(totals.get(s.id)?.tasks||0)||s.completed_count!==(totals.get(s.id)?.done||0));
    if(setStamp!==goalStamp||stats!==statsEpoch||oldGoal||splitSnapshot){
      if(attempt>=2)throw new Error('目录仍在变化，请稍后重新读取。');
      directoryRead=undefined;return ensureSets(attempt+1);
    }
    sets.value=items;goals.value=records;directoryReady=true;directoryStamp=setStamp;readStatsEpoch=stats;
  };
  const pending:Promise<void>=read().finally(()=>{if(directoryRead===pending)directoryRead=undefined;});
  directoryRead=pending;return pending;
}
function ensureSummaries(){return directoryReady&&readStatsEpoch!==statsEpoch?refreshSets():ensureSets();}
function refreshSets(){
  directoryEpoch++;directoryReady=false;directoryRead=undefined;return ensureSets();
}
function forgetStudySet(sid:string){
  forgetSetPlans(sid);
  forgetDailySet(sid);
  if(statisticsTarget.value?.setId===sid)statisticsTarget.value=null;
  sets.value=sets.value.filter(s=>s.id!==sid);
  goals.value=goals.value.filter(g=>g.study_set_id!==sid);
  if(lastSetId.value===sid){
    lastSetId.value='';
    try{userStorage.removeItem('zhixu.set.active');}catch{}
  }
}
async function navigate(value: string) {
  if(value==='onboarding')value='chat';
  if(value==='assistant'){await askAssistant();return;}
  const globals: Record<string,string> = {home:'/',sets:'/sets',calendar:'/calendar',settings:'/settings'};
  if (globals[value]) { await router.push(globals[value]); return; }
  const sid = setId.value || activeSet.value?.id;
  if (!sid) { await router.push('/sets'); return; }
  const tool = ({onboarding:'create',history:'history',dashboard:'overview'} as Record<string,string>)[value];
  await router.push({path:`/sets/${encodeURIComponent(sid)}/${value === 'daily' ? 'daily' : value === 'analytics' ? 'stats' : value === 'notes' ? 'notes' : value === 'chat' ? 'chat' : 'plan'}`,query:{...(tool?{tool}:{}),...(route.query.goal?{goal:route.query.goal}:{})}});
}
async function switchSet(id: string) {
  if(page.value==='daily'){
    await router.push({path:`/sets/${encodeURIComponent(id)}/daily`,query:{date:isDailyDate(route.query.date)?route.query.date:beijingNow().day}});
  }else await router.push(`/sets/${encodeURIComponent(id)}/plan`);
}
let lastVisited='';
async function synchronizeRoute(background=false){
  const generation=++scopeGeneration,sid=setId.value,view=page.value;
  const requested=typeof route.query.goal==='string'?route.query.goal:'';
  ++checkinRead;
  loadError.value='';
  statisticsProgressError.value='';
  const current=()=>generation===scopeGeneration&&setId.value===sid;
  if(!sid){state.value=null;planOverview.value=null;loading.value=false;lastVisited='';return;}
  const group=()=>sets.value.find(s=>s.id===sid);
  const pick=()=>{
    const set=group();
    return set?.official_goal_id===undefined?set?.primary_goal_id||undefined:set.official_goal_id||undefined;
  };
  let gid=pick();
  const summaryPage=view==='chat'||view==='daily'||view==='analytics'||view==='history';
  const overviewOnly=()=>summaryPage||view==='plan'&&(goals.value.find(g=>g.id===gid)?.task_count||0)>500;
  function showCached(){
    const scope=gid&&planScope(sid,gid);
    const cached=scope&&(overviewOnly()&&!(scope.fullRequested&&view==='plan')?scope.overview||scope.state:scope.state||view==='plan'&&scope.overview);
    if(cached){show(cached);loading.value=false;return true;}
    return false;
  }
  if(group()?.archived||requested&&requested!==gid||!showCached()){
    state.value=null;planOverview.value=null;
    const warmDaily=view==='daily'&&inWorkspace.value&&!requested&&dailySession(sid).pages.size>0;
    loading.value=!warmDaily;
  }
  if(!background){modal.value=null;versionDiff.value=null;}
  try{
    if(group()?.archived)throw new WorkspaceApiError('这个学习集已归档。',403);
    let primaryCount:number|undefined;
    if(view==='plan'&&!directoryReady){
      const info=await workspaceApi<{study_set_id:string;official_goal_id?:string|null;primary_goal_id:string|null;primary_task_count:number;primary_revision:number;archived:boolean}>(`/study-sets/${sid}/revision`);
      if(!current())return;
      if(info.study_set_id!==sid||info.archived)throw new WorkspaceApiError('这个学习集不存在或已归档。',403);
      gid=(info.official_goal_id===undefined?info.primary_goal_id:info.official_goal_id)||undefined;primaryCount=info.primary_task_count;
      if(gid){const scope=planScope(sid,gid);scope.known=Math.max(scope.known,info.primary_revision);if(!requested||requested===gid)showCached();}
    }else if(!directoryReady||!group()){
      await ensureSets();
      if(!current())return;
      if(!group()||group()!.archived)throw new WorkspaceApiError('这个学习集不存在或已归档。',403);
      gid=pick();if(!requested||requested===gid)showCached();
    }
    if(requested&&requested!==gid){
      const query=new URLSearchParams({goal_id:requested});
      if(typeof route.query.task==='string')query.set('task_id',route.query.task);
      const target=await workspaceApi<{study_set_id:string;goal_id:string;task_id:string|null}>(`/study-sets/${sid}/plan-link?${query}`);
      if(!current())return;
      if(target.study_set_id!==sid||!target.goal_id)throw new WorkspaceApiError('链接中的任务不属于当前学习集。',403);
      if(target.goal_id!==requested){
        await router.replace({path:route.path,query:{...route.query,goal:target.goal_id,...(target.task_id?{task:target.task_id}:{})},hash:route.hash});return;
      }
      gid=target.goal_id;
    }
    lastSetId.value=sid;
    try{userStorage.setItem('zhixu.set.active',sid);}catch{}
    if(view==='analytics')statisticsTarget.value=gid?{setId:sid,requested,goalId:gid}:null;
    if(gid){
      const scope=planScope(sid,gid);
      const summary=goals.value.find(g=>g.id===gid&&g.study_set_id===sid);
      const cached=!!(scope.state||scope.overview);
      let count=primaryCount??summary?.task_count??0;
      if(scope.accessEpoch>0||primaryCount===undefined&&(cached||!summary)){
        const revision=await readRevision(scope);
        if(!current())return;
        count=revision.task_count;
        if(directoryReady&&directoryStamp&&directoryStamp!==revision.directory_revision){
          await refreshSets();if(!current())return;
          if(!requested&&pick()!==gid){await synchronizeRoute();return;}
        }
      }
      const compact=summaryPage||view==='plan'&&count>500&&!scope.fullRequested;
      const snapshot=readPlan(scope,compact?'overview':'state');
      // Start with the selected goal, but keep navigation available if its
      // ledger is slow. The two account lists are shared with bootstrap.
      if(!directoryReady)void ensureSets().catch(()=>{});
      const value=await snapshot;
      if(!current())return;
      if(scope.known>value.revision){await synchronizeRoute(true);return;}
      show(value);
    }else if(primaryCount===undefined&&directoryReady){
      // An empty learning set can acquire its first goal in another tab.
      const latest=await workspaceApi<{primary_goal_id:string|null;directory_revision:string;archived:boolean}>(`/study-sets/${sid}/revision`);
      if(!current())return;
      if(latest.archived)throw new WorkspaceApiError('这个学习集已归档。',403);
      if(directoryStamp&&directoryStamp!==latest.directory_revision){await refreshSets();if(current())await synchronizeRoute();return;}
    }
    if(lastVisited!==sid){lastVisited=sid;void workspaceApi<Pick<StudySet,'id'|'last_visited_at'>>(`/study-sets/${sid}/visit?compact=true`,'POST',{}).then(item=>{
      sets.value=sets.value.map(s=>s.id===item.id?{...s,last_visited_at:item.last_visited_at}:s);
    }).catch(()=>{if(current())notify('学习集已打开，但最近访问时间暂未保存。');});}
  }catch(e){
    if(current()){
      if(e instanceof WorkspaceApiError&&[401,403,404].includes(e.status)){
        statisticsTarget.value=null;
        forgetDailySet(sid);
        if(gid)forgetPlan(planScope(sid,gid));state.value=null;planOverview.value=null;directoryEpoch++;directoryRead=undefined;directoryReady=false;
      }
      if(statisticsGoalId.value)statisticsProgressError.value=(e as Error).message;
      else if(!currentPlan.value)loadError.value=(e as Error).message;
      else notify('暂时无法核对最新计划。'+(e as Error).message);
    }
  }finally{if(current())loading.value=false;}
}
const loading = ref(true), busy = ref(false), loadError = ref(''), toast = ref('');
const modal = ref<'goal' | 'checkin' | 'edit' | 'about' | null>(null);
const activeTask = ref<Task | null>(null);
const selectedDate = ref('');
const calendarMonth = ref('');
const filter = ref('all');
const assistantRequest=ref<{id:string;setId:string;goalId:string;message:string}|null>(null);
const pendingHandoff=ref<{setId:string;text:string}|null>(null);
const versionDiff=ref<{version:{number:number;daily_minutes:number;end_date:string;allocations?:unknown[]};previous:{daily_minutes:number;end_date:string}|null;changes:{before:Task|null;after:Task|null}[];allocation_changes:{before:{date:string;minutes:number}|null;after:{date:string;minutes:number}|null}[]}|null>(null);
async function showVersion(id:string){await run(async()=>{const gid=state.value!.goal.id;const value=await workspaceApi<typeof versionDiff.value>(`/goals/${gid}/versions/${id}`);if(state.value?.goal.id===gid)versionDiff.value=value;});}
const goalForm = ref({title: '28 天掌握 Python 基础', subject: 'Python 入门', level: '零基础', start_date: '', days: 28, daily_minutes: 60});
const checkinForm = ref({status: 'done' as Task['status'], actual_minutes: 30, note: ''});
const editForm = ref({title: '', description: '', completion_standard: undefined as string|undefined, date: '', minutes: 30});
let toastTimer: ReturnType<typeof setTimeout>;

const phases = computed(() => currentPlan.value?.stages?.map(s=>s.name) || ['启程 · 基础语法', '探索 · 数据结构', '进阶 · 函数与模块', '实践 · 综合项目']);
const currentTitle = computed(() => (({admin:'管理后台',home:'主页',dashboard:'学习概览',daily:'每日任务',plan:'学习计划',chat:'AI 对话',requirements:'目标要求',route:'学习路线',analytics:'学习统计',history:'版本记录',sets:'我的学习集',calendar:'日历',onboarding:'建立学习计划',settings:'设置',notes:'学习笔记'} as Record<string,string>)[page.value] || '页面不存在'));
const done = computed(() => planOverview.value?.stats.done ?? state.value?.tasks.filter(t => t.status === 'done').length ?? 0);
const total = computed(() => planOverview.value?.stats.total ?? state.value?.tasks.length ?? 0);
const percent = computed(() => Math.round(done.value / (total.value || 1) * 100));
const actualMinutes = computed(() => state.value?.tasks.reduce((sum, t) => sum + t.actual_minutes, 0) || 0);
const displayedTasks = computed(() => state.value?.planning_version===2 ? (state.value.allocations||[]).map(a=>({...state.value!.tasks.find(t=>t.id===a.task_id)!,date:a.date,minutes:a.minutes})) : state.value?.tasks||[]);
const todayTasks = computed(() => displayedTasks.value.filter(t => t.date === selectedDate.value));
const todayDone = computed(() => todayTasks.value.filter(t => t.status === 'done').length);
const overdue = computed(() => state.value?.tasks.filter(t => t.date && t.date < state.value!.today && t.status !== 'done').length || 0);
const remainingDays = computed(() => state.value ? Math.max(0, dayDifference(state.value.goal.expected_completion_date||state.value.goal.end_date, state.value.today) + 1) : 0);
const currentDay = computed(() => currentPlan.value ? Math.max(1, dayDifference(currentPlan.value.today, currentPlan.value.goal.start_date) + 1) : 1);
const planDays = computed(() => currentPlan.value ? dayDifference(currentPlan.value.goal.expected_completion_date||currentPlan.value.goal.end_date, currentPlan.value.goal.start_date) + 1 : 28);
const currentPhase = computed(() => Math.min(phases.value.length, planOverview.value?.today_task_phase || todayTasks.value[0]?.phase || Math.ceil(currentDay.value / Math.max(planDays.value, 1) * phases.value.length)));
const streak = computed(() => {
  if (!state.value) return 0;
  const days = new Set(state.value.checkins.filter(c => c.status === 'done').map(c => c.date));
  let day = days.has(state.value.today) ? state.value.today : addDays(state.value.today, -1), count = 0;
  while (days.has(day)) { count++; day = addDays(day, -1); }
  return count;
});
const groupedTasks = computed(() => {
  const groups: Record<string, Task[]> = {};
  for (const task of displayedTasks.value) {
    if (filter.value !== 'all' && (filter.value === 'done' ? task.status !== 'done' : task.status === 'done')) continue;
    (groups[task.date||''] ||= []).push(task);
  }
  return Object.entries(groups).sort(([a], [b]) => a.localeCompare(b));
});
const calendarCells = computed(() => {
  if (!calendarMonth.value) return [];
  const [year, month] = calendarMonth.value.split('-').map(Number);
  const first = new Date(year, month - 1, 1);
  const offset = (first.getDay() + 6) % 7;
  const days = new Date(year, month, 0).getDate();
  return Array.from({length: Math.ceil((offset + days) / 7) * 7}, (_, i) => {
    const d = i - offset + 1;
    if (d < 1 || d > days) return null;
    const key = `${year}-${String(month).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    const tasks = displayedTasks.value.filter(t => t.date === key);
    return {day: d, key, hasTasks: tasks.length > 0, done: tasks.length > 0 && tasks.every(t => t.status === 'done')};
  });
});
const weekBars = computed(() => Array.from({length: 7}, (_, i) => {
  const day = addDays(state.value?.today || '2026-01-01', i - 6);
  const mins = state.value?.tasks.filter(t => t.date === day).reduce((n, t) => n + t.actual_minutes, 0) || 0;
  return {day, mins, label: dateObject(day).toLocaleDateString('zh-CN', {weekday: 'narrow'})};
}));
const maxBar = computed(() => Math.max(60, ...weekBars.value.map(b => b.mins)));
const recentNotes = computed(() => state.value?.checkins.filter(c => c.note).slice(-5).reverse() || []);

function dateObject(s: string) { return new Date(`${s}T12:00:00`); }
function addDays(s: string, days: number) { const d = dateObject(s); d.setDate(d.getDate() + days); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; }
function dayDifference(a: string, b: string) { return Math.round((dateObject(a).getTime() - dateObject(b).getTime()) / 86400000); }
function displayDate(s: string | null, full = false) { if(!s)return '待安排';return dateObject(s).toLocaleDateString('zh-CN', {month: 'long', day: 'numeric', ...(full ? {weekday: 'long' as const} : {})}); }
function notify(text: string) { toast.value = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.value = '', 5000); }
async function run(action: () => Promise<void>) { if (busy.value) return; busy.value = true; try { await action(); } catch (e) { notify((e as Error).message); } finally { busy.value = false; } }
async function load(){
  loadError.value='';
  try{
    const boot=bootstrap(false).then(result=>{
      runtimeMode.value=result.mode;goalForm.value.start_date=result.today;
      if(!selectedDate.value){selectedDate.value=result.today;calendarMonth.value=result.today.slice(0,7);}
      if(!lastSetId.value)lastSetId.value=result.active_goal?.study_set_id||'';
    });
    const navigation=synchronizeRoute();
    const directory=setId.value&&(page.value==='plan'||route.query.goal)?navigation.then(()=>ensureSets()):ensureSets();
    await Promise.all([boot,navigation,directory]);
  }catch(e){if(!currentPlan.value)loadError.value=(e as Error).message;}
  finally{if(!setId.value)loading.value=false;}
}
function openGoal() { goalForm.value.start_date = state.value?.today||goalForm.value.start_date; modal.value = 'goal'; }
function show(value:PlanSnapshot){
  if('tasks' in value){state.value=value;planOverview.value=null;}
  else{planOverview.value=value;state.value=null;}
  selectedDate.value=value.today;calendarMonth.value=value.today.slice(0,7);
}
function adopt(value:PlanSnapshot){
  const scope=planScope(value.goal.study_set_id,value.goal.id);
  if(!storeSnapshot(scope,value))return;
  if(setId.value===scope.setId&&(!currentGoal.value||currentGoal.value.id===scope.goalId)&&(!route.query.goal||route.query.goal===scope.goalId)){
    show(value);
  }
}
function receiveState(value:State){adopt(value);}
function receiveOverview(value:PlanOverview){adopt(value);}
function receiveCheckinReceipt(value:CheckinReceipt,generation=scopeGeneration){
  const scope=planScope(value.goal.study_set_id,value.goal.id);
  noteTask(scope,value.revision,value.updated_task,value.last_checkin);
  storeSnapshot(scope,value);
  const here=generation===scopeGeneration&&currentGoal.value?.id===scope.goalId&&setId.value===scope.setId;
  if(here){if(state.value&&scope.state)show(scope.state);else if(scope.overview)show(scope.overview);}
  return here;
}
async function loadCompleteState(mode:'courses'|'stages'|'dates'='courses'){
 const goal=currentGoal.value,path=route.path;if(!goal)return;
 await run(async()=>{const scope=planScope(goal.study_set_id,goal.id),value=await readPlan(scope,'state');if(path!==route.path||page.value!=='plan'||currentGoal.value?.id!==goal.id)return;
 scope.fullRequested=true;
 if(scope.fullView)scope.fullView.mode=mode;
 try{userStorage.setItem('zhixu.plan.view.'+goal.id,mode);}catch{}receiveState(value);});
}
async function createGoal() {
  await run(async () => {
    const f = goalForm.value;
    const selection=runtimeMode.value==='llm'?{model_selection:await selectionForSend()}:{};
    state.value = await api<State>('/goals', 'POST', {...selection,title: f.title, subject: f.subject, level: f.level, start_date: f.start_date, end_date: addDays(f.start_date, f.days - 1), daily_minutes: f.daily_minutes});
    modal.value = null; await refreshSets(); await router.push(`/sets/${state.value!.goal.study_set_id}/plan`); selectedDate.value = f.start_date; notify('新的学习计划已准备好，开始第一步吧。');
  });
}
let dialogRevision=0;
async function openCheckin(t: Task) {
 const opener=surfaceOpener();
 const goal=currentGoal.value,snapshot=currentPlan.value,read=++checkinRead;
 if(!goal||!snapshot)return;
 const scope=planScope(goal.study_set_id,goal.id);
 let previous=state.value?.checkins.slice().reverse().find(c=>c.task_id===t.id);
 dialogRevision=snapshot.revision;
 if(planOverview.value||scope.known>snapshot.revision){
   try{
     const detail=await workspaceApi<TaskDetail>(`/goals/${goal.id}/tasks/${t.id}`);
     if(read!==checkinRead||currentGoal.value?.id!==goal.id)return;
     if(detail.goal_revision<scope.known)throw Error('学习进度已变化，请重新打开打卡。');
     dialogRevision=detail.goal_revision;t=detail.task;previous=detail.last_checkin||undefined;
   }catch(e){if(read===checkinRead)notify((e as Error).message);return;}
 }
 resumeSurfaceOpen(opener);
 activeTask.value = t; checkinForm.value = {status: t.status === 'pending' ? 'done' : t.status, actual_minutes: previous ? t.actual_minutes : t.minutes, note: ''}; modal.value = 'checkin';
}
async function saveCheckin() {
  await run(async () => {
    const current=currentPlan.value!,gid=current.goal.id,generation=scopeGeneration;
    const result=await workspaceApi<CheckinReceipt>(`/goals/${gid}/checkins?compact=true`,'POST',{...checkinForm.value,task_id:activeTask.value!.id,expected_revision:dialogRevision});
    if(receiveCheckinReceipt(result,generation))modal.value=null;
    publishTaskActivity(result.goal.study_set_id,undefined,{goalId:gid,revision:result.revision,task:result.updated_task,checkin:result.last_checkin});
    notify('学习记录已保存，每一步都算数。');
  });
}
function openEdit(t: Task,revision=currentPlan.value!.revision) { dialogRevision=revision;activeTask.value = t; editForm.value = {title: t.title, description: t.description, completion_standard:t.completion_standard, date: t.date||'', minutes: t.minutes}; modal.value = 'edit'; }
async function saveEdit() {
  await run(async () => {
    const current=currentPlan.value!, gid=current.goal.id,compact=!!planOverview.value&&current.planning_version===2;
    const result=current.planning_version===2
      ? await workspaceApi<State|PlanOverview>(`/goals/${gid}/tasks/${activeTask.value!.id}`+(compact?'?compact=true':''),'PATCH',{title:editForm.value.title,description:editForm.value.description,completion_standard:editForm.value.completion_standard,expected_revision:dialogRevision})
      : await api<State>(`/tasks/${activeTask.value!.id}?goal_id=${encodeURIComponent(gid)}`, 'PATCH', editForm.value);
    adopt(result);if(currentGoal.value?.id===gid)modal.value=null;
    publishTaskActivity(result.goal.study_set_id,undefined,{goalId:gid,revision:result.revision});
    notify('任务已更新，并保留计划版本。');
  });
}
async function askAssistant(message = '') {
  const target=currentGoal.value;
  if(!target||target.study_set_id!==setId.value){notify('请先打开要调整的学习目标。');return;}
  const sid=target.study_set_id,gid=target.id;
  if(route.name!=='study-plan'||page.value!=='plan')await router.push({path:'/sets/'+sid+'/plan',query:route.query.goal?{goal:route.query.goal}:{}});
  if(!currentGoal.value&&setId.value===sid)await synchronizeRoute();
  if(setId.value===sid&&currentGoal.value?.id===gid)assistantRequest.value={id:crypto.randomUUID(),setId:sid,goalId:gid,message};
}
function changeMonth(delta: number) { const [y, m] = calendarMonth.value.split('-').map(Number); const d = new Date(y, m - 1 + delta, 1); calendarMonth.value = `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`; }
async function resetDemo() { await run(async () => { state.value = await api<State>('/demo', 'POST'); selectedDate.value = state.value.today; calendarMonth.value = state.value.today.slice(0,7); modal.value = null; await refreshSets(); await router.push(`/sets/${state.value!.goal.study_set_id}/plan`); notify('已载入全新的 Python 示例，原目标仍保留在本地数据库。'); }); }
function handleEscape(e: KeyboardEvent) { if (e.key === 'Escape' && !busy.value) modal.value = null; }
watch([setId,()=>route.query.goal,page],()=>{void synchronizeRoute();});
let active=true;
function reconcile(){
  if(active&&setId.value&&['plan','analytics','dashboard','history'].includes(page.value))void synchronizeRoute(true);
}
watch(taskActivity,change=>{
  if(change.intent&&!change.receipt)return;
  statsEpoch++;
  if(change.receipt?.scheduleChanged)void refreshSets().catch(e=>notify((e as Error).message));
  if(change.setId&&change.setId!==setId.value)return;
  if(change.receipt&&currentGoal.value?.id===change.receipt.goalId){
    const scope=planScope(setId.value,change.receipt.goalId),cached=state.value?scope.state:scope.overview;
    if(cached)show(cached);
    // The confirmed task and checkin can be shown immediately. Keep the
    // ledger's revision unchanged; activation or focus still verifies it.
    if(state.value&&change.receipt.checkin&&scope.known===change.receipt.revision&&scope.state?.revision===change.receipt.revision-1)return;
  }
  reconcile();
});
watch(()=>accountUser.value?.id,()=>{++scopeGeneration;++directoryEpoch;directoryRead=undefined;directoryReady=false;sets.value=[];goals.value=[];state.value=null;planOverview.value=null;statisticsTarget.value=null;},{flush:'sync'});
watch([()=>route.query.adjust,loading],async([action,waiting])=>{
  if(action!=='1'||waiting||loadError.value||route.name!=='study-plan')return;
  const path=route.path,target=state.value?.goal,query={...route.query};delete query.adjust;
  await router.replace({query});
  if(route.path===path&&target&&state.value?.goal.id===target.id)void askAssistant();
},{flush:'post'});
onMounted(() => { load(); window.addEventListener('keydown', handleEscape);window.addEventListener('focus',reconcile);window.addEventListener('online',reconcile); });
onUnmounted(() => { active=false;++scopeGeneration;clearTimeout(toastTimer); window.removeEventListener('keydown', handleEscape);window.removeEventListener('focus',reconcile);window.removeEventListener('online',reconcile); });

return {statisticsGoalId,statisticsProgressError,assistantRequest,pendingHandoff,state,planOverview,currentPlan,currentGoal,receiveOverview,receiveCheckinReceipt,loadCompleteState,runtimeMode,page,workspacePage,loading,busy,loadError,toast,notify,modal,activeTask,selectedDate,calendarMonth,filter,versionDiff,showVersion,goalForm,checkinForm,editForm,phases,currentTitle,done,total,percent,actualMinutes,displayedTasks,todayTasks,todayDone,overdue,remainingDays,currentDay,planDays,currentPhase,streak,groupedTasks,calendarCells,weekBars,maxBar,recentNotes,displayDate,load,openGoal,receiveState,createGoal,openCheckin,saveCheckin,openEdit,saveEdit,askAssistant,changeMonth,resetDemo,sets,goals,setId,activeSet,inWorkspace,navigate,switchSet,refreshSets,ensureSets,ensureSummaries,forgetStudySet,reconcile};
}
const contextKey: InjectionKey<ReturnType<typeof createLearningWorkspace>> = Symbol('learning-workspace');
export function provideLearningWorkspace() { const value=createLearningWorkspace(); provide(contextKey,value); return value; }
export function useLearningWorkspace() { const value=inject(contextKey); if(!value)throw new Error('Learning workspace provider missing'); return value; }
