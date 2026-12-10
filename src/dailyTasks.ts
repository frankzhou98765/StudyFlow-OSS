import type {Task} from './types';
export function isDailyDate(value:unknown):value is string{
  return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number(value.slice(0,4))>0&&!Number.isNaN(Date.parse(value+'T12:00:00Z'))&&new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;
}
export interface DailyTask {completion_standard?:string;daily_task?:string;exam_subject?:string;estimate_known?:boolean;description_preview?:string;has_details?:boolean;learning_topic?:string;proposal_block?:boolean;subject?:string;rollover_conflict?:string;task_id:string;goal_id:string;set_id:string;goal_title:string;set_name:string;title:string;status:Task['status'];goal_revision:number;module_id:string|null;quantity_label:string|null;date:string|null;minutes:number;scheduled_dates:string[];slots:{start:string;end:string}[]}
export type OverdueTask=Pick<DailyTask,'goal_id'|'task_id'|'title'|'minutes'|'subject'|'estimate_known'>&{date:string};
export interface DailyPage {set_id:string;set_name:string;selected_date:string;today?:string;overdue?:OverdueTask[];overdue_total?:number;overdue_offset?:number;week_start:string;week_end:string;week:{total:number;completed:number};days:{date:string;total:number;completed:number}[];unscheduled_count:number;goals:{id:string;title:string;expected_completion_date?:string|null;revision:number;participates:boolean}[];items:DailyTask[];total:number;offset:number;limit:number;next_offset:number|null}

export function setDailyStatus(page:DailyPage,row:DailyTask,status:DailyTask['status']){
  const delta=Number(status==='done')-Number(row.status==='done');
  row.status=status;
  if(!delta)return;
  const scheduled=page.days.filter(day=>row.scheduled_dates.includes(day.date));
  if(scheduled.length)page.week.completed+=delta;
  for(const day of scheduled)day.completed+=delta;
}
