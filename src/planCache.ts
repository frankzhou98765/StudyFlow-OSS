import {watch,reactive,shallowReactive} from 'vue';
import {accountUser} from './accountState';
import {workspaceApi,requireOwner,WorkspaceApiError} from './workspaceApi';
import type {PlanOverview,TaskPage,TaskDetail} from './planQueries';
import type {State,Task,Checkin,PlanAllocation} from './types';
import type {Period,Range,Statistics} from './focusStatistics';
import {beijingNow} from './calendar';

export type PlanSnapshot=State|PlanOverview;
export type GoalRevision={goal_id:string;study_set_id:string;revision:number;archived:boolean;task_count:number;directory_revision:string};
export type PlanScope=ReturnType<typeof createScope>;
export function newStatisticsView(){
  return shallowReactive({
    data:undefined as Statistics|undefined, changes:0, readChanges:-1, checkedDay:'', checkedAt:0,
    period:'今日' as Period, anchor:'', selection:'', page:0, scroll:0,
    applied:{start:'',end:''} as Range, returnView:null as {period:Period;anchor:string}|null,
  });
}
function createScope(setId:string,goalId:string){
  return {owner:accountUser.value?.id||'',setId,goalId,known:0,taskVersions:new Map<string,number>(),accessEpoch:0,fullRequested:false,state:null as State|null,overview:null as PlanOverview|null,
    pages:new Map<string,TaskPage>(),reads:new Map<string,Promise<unknown>>(),week:0,scroll:0,filters:{} as Record<string,string>,statistics:newStatisticsView(),
    rowExpansion:reactive(new Map<string,boolean>()),panels:reactive({week:false,route:null as boolean|null}),taskDetails:reactive(new Map<string,TaskDetail>()),pageSizes:new Map<string,number>(),
    fullView:null as null|{mode:'courses'|'stages'|'dates';stage:string;module:string;status:string;query:string;today:boolean;expanded:string[];days:number;sections:number;dateFrom?:string;dateTo?:string}};
}
const scopes=new Map<string,PlanScope>();
watch(()=>accountUser.value?.id,()=>scopes.clear(),{flush:'sync'});
function scopeKey(setId:string,goalId:string){return JSON.stringify([accountUser.value?.id||'',setId,goalId]);}
export function knownRevision(setId:string,goalId:string){return scopes.get(scopeKey(setId,goalId))?.known??0;}
export function planScope(setId:string,goalId:string){
  const key=scopeKey(setId,goalId);
  let scope=scopes.get(key);
  if(!scope){scope=createScope(setId,goalId);scopes.set(key,scope);}
  return scope;
}
export function forgetPlan(s:PlanScope){
  Object.assign(s.statistics,newStatisticsView());
  s.panels.week=false;s.panels.route=null;
  s.accessEpoch++;s.taskDetails.clear();s.taskVersions.clear();s.known=0;s.fullRequested=false;s.reads.clear();s.state=null;s.overview=null;s.pages.clear();s.fullView=null;s.filters={};s.week=0;s.scroll=0;
}
export function forgetSetPlans(setId:string){
  for(const scope of scopes.values())if(scope.setId===setId)forgetPlan(scope);
}
function shared<T>(s:PlanScope,key:string,read:()=>Promise<T>):Promise<T>{
  const pending=s.reads.get(key);
  if(pending)return pending as Promise<T>;
  const epoch=s.accessEpoch;
  const operation=read().then(value=>{
    requireOwner(s.owner);
    if(epoch!==s.accessEpoch)throw new WorkspaceApiError('学习集访问状态已变化。',403);
    return value;
  }).finally(()=>{if(s.reads.get(key)===operation)s.reads.delete(key);});
  s.reads.set(key,operation);return operation;
}
export function readRevision(s:PlanScope){
  return shared(s,'revision',async()=>{
    const value=await workspaceApi<GoalRevision>(`/goals/${s.goalId}/revision?set_id=${encodeURIComponent(s.setId)}`);
    requireOwner(s.owner);
    if(value.goal_id!==s.goalId||value.study_set_id!==s.setId||value.archived)throw new WorkspaceApiError('这个目标不可在当前学习集中打开。',403);
    s.known=Math.max(s.known,value.revision);return value;
  });
}
export async function readFocusStatistics(s:PlanScope,force=false){
  const view=s.statistics, changes=view.changes, epoch=s.accessEpoch, day=beijingNow().day;
  if(!force&&view.data&&view.readChanges===changes&&view.checkedDay===day&&Date.now()-view.checkedAt<300_000)return;
  const result=await shared(s,'focus-statistics:'+day+':'+changes,()=>workspaceApi<Statistics>(`/goals/${s.goalId}/focus-statistics`));
  requireOwner(s.owner);
  if(epoch!==s.accessEpoch||changes!==view.changes||day!==beijingNow().day)return;
  if(!view.data){
    view.applied={start:result.today.slice(0,7)+'-01',end:result.today};
    view.anchor=view.selection=result.today;
  }else if(view.period!=='自定义'){
    if(view.anchor===view.data.today)view.anchor=result.today;
    if(view.selection===view.data.today)view.selection=result.today;
  }
  view.data=result;
  view.readChanges=changes;view.checkedDay=day;view.checkedAt=Date.now();
}
export function storeSnapshot<T extends PlanSnapshot>(s:PlanScope,value:T){
  requireOwner(s.owner);
  if(value.goal.study_set_id!==s.setId||value.goal.id!==s.goalId)throw new WorkspaceApiError('目标不属于当前学习集。',403);
  if(value.revision<s.known)return false;
  s.known=value.revision;
  if('tasks' in value)s.state=value;else s.overview=value;
  return true;
}
export function readPlan(s:PlanScope,kind:'state'):Promise<State>;
export function readPlan(s:PlanScope,kind:'overview'):Promise<PlanOverview>;
export function readPlan(s:PlanScope,kind:'state'|'overview'):Promise<PlanSnapshot>;
export async function readPlan(s:PlanScope,kind:'state'|'overview'):Promise<PlanSnapshot>{
  for(let attempt=0;attempt<3;attempt++){
    const cached=s[kind];if(cached&&cached.revision===s.known&&(kind==='state'||cached.today===beijingNow().day))return cached;
    const value=await shared(s,kind+':'+s.known,()=>workspaceApi<PlanSnapshot>(`/goals/${s.goalId}/${kind}?set_id=${encodeURIComponent(s.setId)}`));
    if(storeSnapshot(s,value))return value;
  }
  throw Error('计划仍在更新，请稍后重新读取。');
}
export async function readTaskPage(s:PlanScope,params:URLSearchParams,revision:number):Promise<TaskPage>{
  params.set('expected_revision',String(revision));params.set('set_id',s.setId);params.sort();
  const key=params.toString();
  if(revision<s.known)throw new WorkspaceApiError('任务版本已更新。',409);
  const cached=s.pages.get(key);if(cached)return cached;
  const page=await shared(s,'tasks:'+key,()=>workspaceApi<TaskPage>(`/goals/${s.goalId}/tasks?${key}`));
  requireOwner(s.owner);
  if(page.goal_id!==s.goalId||page.study_set_id!==s.setId)throw new WorkspaceApiError('任务列表不属于当前计划。',403);
  if(page.goal_revision!==revision||revision<s.known)throw new WorkspaceApiError('任务版本已更新。',409);
  s.known=revision;
  if(s.pages.size>=80)s.pages.delete(s.pages.keys().next().value!);
  s.pages.set(key,page);return page;
}
export async function readTaskDetail(s:PlanScope,id:string,revision=s.known):Promise<TaskDetail>{
 requireOwner(s.owner);
 const cached=s.taskDetails.get(id);if(cached&&cached.goal_revision>=Math.max(s.known,revision))return cached;
 const value=await shared(s,'task:'+id+':'+Math.max(s.known,revision),()=>workspaceApi<TaskDetail>(`/goals/${s.goalId}/tasks/${id}`));
 requireOwner(s.owner);
 if(value.task.id!==id||value.goal_revision<Math.max(s.known,revision))throw new WorkspaceApiError('任务版本已更新，请重新读取。',409);
 s.known=Math.max(s.known,value.goal_revision);s.taskDetails.set(id,value);return value;
}
// An item receipt confirms this task only. Other tasks, date ranges and checkin
// history keep their original snapshot revision until read from the ledger.
export function noteTask(s:PlanScope,revision:number,task?:Task,checkin?:Checkin,allocations?:PlanAllocation[]){
  s.known=Math.max(s.known,revision);
  if(checkin&&s.state&&s.state.revision<revision&&!s.state.checkins.some(c=>c.id===checkin.id)){
    s.state={...s.state,checkins:[...s.state.checkins,checkin]};
  }
  if(!task||(s.taskVersions.get(task.id)??-1)>=revision)return;
  s.taskVersions.set(task.id,revision);
  const detail=s.taskDetails.get(task.id);
  if(detail&&detail.goal_revision<=revision)s.taskDetails.set(task.id,{...detail,task,goal_revision:revision,last_checkin:checkin||detail.last_checkin,allocations:allocations||detail.allocations});
  const baseline=s.overview?.revision;
  let previous=s.state?.revision===baseline?s.state?.tasks.find(t=>t.id===task.id):undefined;
  if(!previous)for(const page of s.pages.values()){
    if(page.goal_revision===baseline)previous=page.items.find(t=>t.id===task.id);
    if(previous)break;
  }
  if(previous&&s.overview&&s.overview.revision<revision){
    const stats={...s.overview.stats};
    stats[previous.status]--;stats[task.status]++;
    stats.actual_minutes+=task.actual_minutes-previous.actual_minutes;
    s.overview={...s.overview,stats};
  }
  const patch=(items:Task[])=>items.map(t=>t.id===task.id?task:t);
  if(s.state&&s.state.revision<revision){
    s.state={...s.state,tasks:patch(s.state.tasks),allocations:allocations?[...(s.state.allocations||[]).filter(a=>a.task_id!==task.id),...allocations]:s.state.allocations};
  }
  for(const [key,page] of s.pages)if(page.goal_revision<=revision&&page.items.some(t=>t.id===task.id))s.pages.set(key,{...page,items:patch(page.items)});
}
