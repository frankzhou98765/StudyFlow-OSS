export interface RhythmTask {
  estimate_known?:boolean;description_preview?:string;learning_topic?:string;proposal_block?:boolean;
  task_id:string;goal_id:string;set_id:string;title:string;set_name:string;status:'pending'|'partial'|'done';
  date:string;minutes:number;slots:{start:string;end:string}[];goal_revision?:number;
}
export interface RhythmMilestone {id:string;type:'exam'|'goal';title:string;date:string;days:number;goal_id:string|null;set_id:string|null;set_name:string}
export interface LearningRhythm {
  today:string;timezone:string;set_id:string|null;scheduled_goal_count:number;
  tasks:{total:number;completed:number;planned_minutes:number;items:RhythmTask[];has_more:boolean;groups?:{set_id:string;set_name:string;total:number;completed:number;items:RhythmTask[];has_more:boolean}[]};
  focus:{today_seconds:number;today_rounds:number;week_seconds:number;week_rounds:number;active_days:number;days:{date:string;seconds:number;rounds:number}[]};
  milestones:RhythmMilestone[];server_time:string;
}
export function rhythmMinutes(seconds:number) {return seconds>0&&seconds<60?'不足 1 分钟':`${Math.floor(seconds/60)} 分钟`;}
export function calendarRhythmLink(day:string,setId?:string|null) {return {path:'/calendar',query:{date:day,view:'day',set:setId||''}};}
