export interface ReminderSource {kind:'allocation'|'event';source_id:string;goal_id:string|null;task_id:string|null;set_id:string|null;set_name:string;title:string;date:string;start_time:string|null;end_time:string|null;event_type?:string}
export interface ReminderFields {kind:'allocation'|'event'|'weekly';source_id:string|null;goal_id:string|null;set_id:string|null;title:string;weekdays:number[];at_time:string;advance_minutes:number;enabled:boolean}
export interface ReminderRule extends ReminderFields {id:string;revision:number;available:boolean;next_at:string|null;cancelled:boolean;updated_at:string}
export interface ReminderPreferences {enabled:boolean;sound:boolean;revision:number}
export interface ReminderList {rules:ReminderRule[];settings:ReminderPreferences;server_time:string}
export interface ReminderDelivery {id:string;revision:number;reminder_id:string;title:string;set_name:string;kind:ReminderFields['kind'];source_id:string|null;task_id:string|null;goal_id:string|null;set_id:string|null;date:string;start_at:string;due_at:string;expires_at:string;owner:string;lease_until:string;status:string}
export interface ReminderReply {delivery:ReminderDelivery|null;settings:ReminderPreferences;server_time:string}
export function reminderLink(item:ReminderDelivery) {
  return item.task_id&&item.goal_id&&item.set_id
    ? {path:'/sets/'+encodeURIComponent(item.set_id)+'/plan',query:{goal:item.goal_id,task:item.task_id,date:item.date}}
    : {path:'/calendar',query:{date:item.date,view:'day',set:item.set_id||''}};
}
export function reminderDate(value:string) {return new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(value));}
