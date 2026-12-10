import type {InjectionKey} from 'vue';
import type {StudySet} from './workspaceApi';

export function rescheduleCaptions(sets:StudySet[]){
  const labels=sets.map(s=>{
    const text=[s.primary_goal_title,s.description,s.subject].find(v=>v&&v!==s.name)||'';
    return {s,text,key:JSON.stringify([s.name,text])};
  });
  const counts=new Map<string,number>();
  for(const {key} of labels)counts.set(key,(counts.get(key)||0)+1);
  return new Map(labels.map(({s,key,text})=>[s.id,counts.get(key)===1?text:
    [text,s.created_at.slice(0,16).replace('T',' '),'编号 '+s.id.slice(-4)].filter(Boolean).join(' · ')]));
}

export interface RescheduleTarget {
  goalId:string; taskId:string; title:string; today:string; date?:string|null; subject?:string|null; minutes?:number;
}
export const courseReschedule:InjectionKey<(target:RescheduleTarget)=>void> = Symbol('course-reschedule');
export function parseStudyMinutes(value:string):number|null {
  const text=value.trim(),minutes=Number(text);
  return /^\d+$/.test(text)&&minutes>=1&&minutes<=1440?minutes:null;
}
export function studyDuration(minutes:number):string {
  const hours=Math.floor(minutes/60),rest=minutes%60;
  return [hours?hours+' 小时':'',rest||!hours?rest+' 分钟':''].filter(Boolean).join(' ');
}
export interface ReschedulePreview {
  today?:string;
  can_apply:boolean; preview_hash:string|null; reason:string; scope_count:number; selected_count:number;
  needed_minutes:number; available_minutes:number|null;
  scheduled_count?:number; shifted_count?:number;
  subjects?:{key:string;name:string;scheduled:number;shifted:number;pending:number;action:'calendar'|'selection'|'duration'|null;reason:string;before:string|null;after:string|null}[];
  unscheduled?:{task_id:string;subject_key?:string;title:string;minutes:number|null;reason:string}[];
  overload_dates?:string[]; completion?:{before:string;after:string;delta_days:number}|null;
  availability_note?:string;
  recovery?:{until:string;caught_up_on:string|null;remaining_minutes:number;extra_days:number;rest_days:number;added_minutes:number;unselected_overdue_count:number}|null;
  week?:{date:string;before:number;after:number;budget:number|null;rest:boolean;added_minutes:number;tasks:{task_id:string;title:string;minutes:number|null;start_time:string|null;end_time:string|null;kind:'catchup'|'shift'|'original'}[]}[];
  boundary:{label:string;date:string;time:string|null;fixed?:boolean};
  changes:{task_id:string;title:string;changed?:boolean;subject_key?:string;kind?:'catchup'|'shift';from_dates:string[];from_slots?:{date:string;start_time:string|null;end_time:string|null}[];to_date:string;minutes:number;start_time:string|null;end_time:string|null}[];
  loads:{date:string;before:number;after:number;budget:number|null}[];
  scope_error?:string;
  sets?:{set_id:string;goal_id:string;name:string;plan_title:string;before:string;after:string;task_count:number;changes:ReschedulePreview['changes']}[];
}
