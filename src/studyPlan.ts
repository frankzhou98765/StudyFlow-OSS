import type { PlanAllocation, PlanStage, State, Task } from './types';
import type {PlanSnapshot} from './planCache';
import {proposalOffset} from './learningProposal';

export function currentPlanStage(ledger:PlanSnapshot) {
  const {learning_proposal:proposal, today, stages} = ledger;
  if (proposal && !proposal.undated_route) {
    const day = proposalOffset(proposal.goal.start_date, today);
    const active = proposal.stages.find((stage,index) => {
      const scheduled=stages?.[index];
      if(scheduled?.scheduled_start_date&&scheduled.scheduled_end_date)
        return scheduled.scheduled_start_date<=today&&today<=scheduled.scheduled_end_date;
      return stage.start_day <= day && day <= stage.end_day;
    });
    if (active) return active;
  }
  let nextStage:PlanStage|undefined;
  if ('stats' in ledger) {
    nextStage = stages?.find(stage => {
      const count = ledger.stage_stats[stage.id];
      return count && count.done < count.total;
    });
  } else {
    const task = ledger.tasks.find(t => t.status !== 'done' && t.date && t.date >= today)
      || ledger.tasks.find(t => t.status !== 'done');
    if (task) nextStage = stages?.find(s => s.id === task.phase_id) || stages?.[task.phase - 1];
  }
  return proposal?.stages.find(stage => stage.name === nextStage?.name) || nextStage;
}

export interface PlanRow {key:string;task:Task;date:string;minutes:number;slots:{start:string;end:string}[];allocationCount:number}
export interface PlanSection {key:string;stage:PlanStage|null;name:string;tasks:Task[];done:number;minutes:number}
export interface TaskSchedule {dates:string[];allocations:PlanAllocation[]}
export const unclassifiedKey='unclassified';

/** A read model only: stage IDs are authoritative, old ordinal phases are a fallback. */
export function buildStudyPlan(state:State) {
  const sections:PlanSection[]=(state.stages||[]).map(s=>({key:'stage:'+s.id,stage:s,name:s.name,tasks:[],done:0,minutes:0}));
  const unclassified:PlanSection={key:unclassifiedKey,stage:null,name:'未分类任务',tasks:[],done:0,minutes:0};
  for(const task of state.tasks){
    const matches=task.phase_id?sections.filter(s=>s.stage!.id===task.phase_id):[];
    const section=task.phase_id?(matches.length===1?matches[0]:unclassified):
      Number.isInteger(task.phase)&&task.phase>=1&&task.phase<=sections.length?sections[task.phase-1]:unclassified;
    section.tasks.push(task);section.done+=Number(task.status==='done');section.minutes+=task.minutes;
  }
  if(unclassified.tasks.length)sections.push(unclassified);
  const schedules=new Map<string,TaskSchedule>(state.tasks.map(t=>[t.id,{dates:[],allocations:[]}]));
  const rows=new Map<string,PlanRow>();
  function append(task:Task,date:string,minutes:number,allocation?:PlanAllocation){
    const key=task.id+':'+date;
    let row=rows.get(key);
    if(!row){row={key,task,date,minutes:0,slots:[],allocationCount:0};rows.set(key,row);}
    row.minutes+=minutes;
    if(allocation){row.allocationCount++;if(allocation.start_time&&allocation.end_time)row.slots.push({start:allocation.start_time,end:allocation.end_time});}
    const schedule=schedules.get(task.id)!;
    if(date&&!schedule.dates.includes(date))schedule.dates.push(date);
    if(allocation)schedule.allocations.push(allocation);
  }
  if(state.planning_version===2){
    const tasks=new Map(state.tasks.map(t=>[t.id,t]));
    for(const allocation of state.allocations||[]){const task=tasks.get(allocation.task_id);if(task)append(task,allocation.date,allocation.minutes,allocation);}
    for(const task of state.tasks)if(!schedules.get(task.id)!.allocations.length)append(task,'',0);
  }else for(const task of state.tasks)append(task,task.date||'',task.minutes);
  for(const schedule of schedules.values())schedule.dates.sort();
  const days=new Map<string,PlanRow[]>();
  for(const row of rows.values()){row.slots.sort((a,b)=>a.start.localeCompare(b.start));const day=days.get(row.date)||[];day.push(row);days.set(row.date,day);}
  const taskSections=new Map(sections.flatMap(s=>s.tasks.map(t=>[t.id,s.key] as const)));
  const done=state.tasks.filter(t=>t.status==='done').length;
  const modules=(state.modules||[]).map(module=>{
    const tasks=state.tasks.filter(t=>t.module_id===module.id),done=tasks.filter(t=>t.status==='done').length;
    return {module,tasks,done,total:tasks.length,percent:tasks.length?Math.round(done/tasks.length*100):0,minutes:tasks.reduce((n,t)=>n+t.minutes,0),actualMinutes:tasks.reduce((n,t)=>n+t.actual_minutes,0)};
  });
  return {sections,schedules,taskSections,modules,days:[...days.entries()].sort(([a],[b])=>(a||'9999').localeCompare(b||'9999')),
    total:state.tasks.length,done,percent:state.tasks.length?Math.round(done/state.tasks.length*100):0,
    plannedMinutes:state.tasks.reduce((n,t)=>n+t.minutes,0),unclassifiedCount:unclassified.tasks.length};
}
export function tasksByFirstDate(tasks:Task[],firstDate:(task:Task)=>string){
  const groups=new Map<string,Task[]>();
  for(const task of tasks){const date=firstDate(task),group=groups.get(date)||[];group.push(task);groups.set(date,group);}
  return [...groups.entries()].sort(([a],[b])=>(a||'9999').localeCompare(b||'9999'));
}
export function matchesPlanStatus(task:Task,filter:string){return filter==='all'||(filter==='done'?task.status==='done':task.status!=='done');}
