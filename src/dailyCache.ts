import {reactive,watch} from 'vue';
import {accountUser} from './accountState';
import {beijingNow} from './calendar';
import {setDailyStatus,type DailyPage} from './dailyTasks';
import type {Task} from './types';

type DailyView = {
  day:string; unscheduled:boolean; includePaused:boolean; offset:number; overdueOffset:number;
  backlogOpen:boolean; scroll:number; position:number;
};
type Entry = {page:DailyPage; includePaused:boolean};
type DailySession = {view:DailyView|null; pages:Map<string,Entry>; unverified:Set<string>; epoch:number; today:string};
const sessions=new Map<string,DailySession>();

export function dailySession(setId:string) {
  let session=sessions.get(setId);
  const today=beijingNow().day;
  if(!session){
    session={view:null,pages:new Map(),unverified:reactive(new Set<string>()),epoch:0,today};
    sessions.set(setId,session);
  }else if(session.today!==today){
    session.pages.clear();
    session.today=today;
  }
  return session;
}
export function forgetDailySet(setId:string) {
  const session=sessions.get(setId);
  if(session){session.epoch++;session.pages.clear();session.unverified.clear();session.view=null;}
}
watch(()=>accountUser.value?.id,()=>{
  for(const id of sessions.keys())forgetDailySet(id);
  sessions.clear();
},{flush:'sync'});

export function rememberDailyPage(session:DailySession,path:string,includePaused:boolean,page:DailyPage) {
  const revisions=new Map(page.goals.map(goal=>[goal.id,goal.revision]));
  for(const [key,entry] of session.pages){
    const sameFilter=entry.includePaused===includePaused;
    if((sameFilter&&entry.page.goals.length!==revisions.size)||entry.page.goals.some(goal=>
      (sameFilter||revisions.has(goal.id))&&revisions.get(goal.id)!==goal.revision))session.pages.delete(key);
  }
  // Keep confirmed responses separate from the optimistic checkbox state on screen.
  session.pages.delete(path);
  session.pages.set(path,{includePaused,page:structuredClone(page)});
  for(const row of page.items)session.unverified.delete(row.goal_id+'/'+row.task_id);
  if(session.pages.size>24)session.pages.delete(session.pages.keys().next().value!);
}

export function cachedDailyPage(session:DailySession,path:string,week:string,includePaused:boolean,overdueOffset:number) {
  const page=session.pages.get(path)?.page;
  const entries=[...session.pages.values()].reverse().filter(entry=>entry.includePaused===includePaused);
  const summary=entries.find(entry=>entry.page.week_start===week)?.page;
  const context=entries.find(entry=>(entry.page.overdue_offset??0)===overdueOffset)?.page;
  // Clone together so a shared response also shares its live progress counters.
  return structuredClone({page:page??null,summary:summary??null,context:context??null});
}

export function invalidateDailyPages(setId?:string) {
  for(const [id,session] of sessions)if(!setId||setId===id){session.epoch++;session.pages.clear();}
}

export function noteDailyCompletion(setId:string,goalId:string,task:Task,revision:number) {
  const session=sessions.get(setId);
  if(!session)return;
  session.unverified.delete(goalId+'/'+task.id);
  const pages=[...session.pages.values()].map(entry=>entry.page);
  const previous=pages.flatMap(page=>page.items).find(row=>
    row.goal_id===goalId&&row.task_id===task.id&&row.goal_revision===revision-1);
  // Other days in the same week also count this task, including split-day tasks.
  const baseline=previous&&{...previous};
  for(const [path,{page}] of session.pages){
    const goal=page.goals.find(item=>item.id===goalId);
    if(!goal||goal.revision>=revision)continue;
    if(!baseline||goal.revision!==revision-1){
      session.pages.delete(path);
      continue;
    }
    const row=page.items.find(item=>item.goal_id===goalId&&item.task_id===task.id);
    setDailyStatus(page,row??{...baseline},task.status);
    if(task.status==='done'&&page.overdue?.some(item=>item.goal_id===goalId&&item.task_id===task.id)){
      page.overdue=page.overdue.filter(item=>item.goal_id!==goalId||item.task_id!==task.id);
      page.overdue_total=Math.max(0,(page.overdue_total??1)-1);
    }
    goal.revision=revision;
    for(const item of page.items)if(item.goal_id===goalId)item.goal_revision=revision;
  }
}
