import type {State,Task,PlanAllocation,Checkin} from './types';
import type {LearningRoute} from './learningProposal';
export interface TaskCounts {unestimated?:number;total:number;done:number;partial:number;pending:number;minutes:number;actual_minutes:number}
export interface PlanOverview extends Pick<State,'active_version_id'|'plan_coverage'|'learning_calendar'|'planning_windows'|'goal'|'revision'|'today'|'mode'|'planning_version'|'stages'|'modules'|'proposal_origin'|'outline_ref'|'versions'> {
 today_task_phase?:number|null;
 learning_proposal?:LearningRoute;
 stats:TaskCounts;module_stats:Record<string,TaskCounts>;stage_stats:Record<string,Pick<TaskCounts,'total'|'done'|'minutes'>>;available_dates:string[];has_course_catalog:boolean;last_studied_at:string|null;
 course_nodes:{id:string;parent_id?:string|null;kind:string;name:string;module_id?:string;order?:number}[];
}
export interface TaskPage {goal_id:string;study_set_id:string;items:Task[];allocations:PlanAllocation[];total:number;offset:number;limit:number;next_offset:number|null;goal_revision:number}
export interface TaskDetail {checkins?:Checkin[];task:Task;allocations:PlanAllocation[];goal_revision:number;last_checkin:Checkin|null}
export interface CheckinReceipt extends PlanOverview {updated_task?:Task;last_checkin:Checkin}

export function tasksByScheduledDate(tasks:Task[],allocations:PlanAllocation[]):Map<string,Task[]>{
 const datesByTask=new Map<string,Set<string>>();
 for(const allocation of allocations){
  if(!datesByTask.has(allocation.task_id))datesByTask.set(allocation.task_id,new Set());
  datesByTask.get(allocation.task_id)!.add(allocation.date);
 }
 const result=new Map<string,Task[]>();
 for(const task of tasks){
  for(const day of datesByTask.get(task.id)||[]){
   if(!result.has(day))result.set(day,[]);
   result.get(day)!.push(task);
  }
 }
 return result;
}
