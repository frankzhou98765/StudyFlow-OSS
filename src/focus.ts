export const timerColors = {
  ice:['冰青','#c9eef1'], peach:['杏桃','#ffdfc2'], orchid:['丁香','#efdff6'],
  cream:['奶油','#fff8bf'], leaf:['嫩绿','#e1f3c7'], lilac:['雾紫','#f7effa'],
  wheat:['麦黄','#ffe797'], ivory:['米白','#f6f6ed'], charcoal:['炭黑','#262c29'],
} as const;
export type TimerColor=keyof typeof timerColors;
export interface TimerConfig { mode:'timer'|'pomodoro';color:TimerColor;focus_minutes:number;break_minutes:number }
export interface TimerPreference extends TimerConfig {preset_id:string|null}
export interface TimerPreset extends TimerConfig {id:string;name:string}
export interface TimerLibrary {configured:boolean;config:TimerPreference;presets:TimerPreset[]}
export const defaultTimer:TimerPreference={mode:'pomodoro',color:'lilac',focus_minutes:25,break_minutes:5,preset_id:'standard'};

export interface FocusSession {
  id:string; revision:number; goal_id:string; set_id:string; task_id:string|null; task_title:string; set_name:string;
  module_id?:string|null;module_name?:string;course_node_id?:string|null;chapter_name?:string|null;
  planned_seconds:number; break_seconds:number; phase:'focus'|'break';
  status:'running'|'paused'|'review'|'finished'|'closed'; elapsed_seconds:number;
  running_since:string|null; started_at:string; focus_seconds:number; outcome:'accepted'|'discarded'|null;
  reviewed_at:string|null; checkin_id:string|null;
  mode?:TimerConfig['mode'];color?:TimerColor;module_index?:number;segments?:{start:string;end:string}[];
}
export interface FocusReply { session:FocusSession|null; server_time:string }
export interface FocusSummary {
  total_seconds:number; total_rounds:number; server_time:string;
  days:{date:string;seconds:number;rounds:number}[];
  subjects?:{module_id:string|null;name:string;seconds:number;rounds:number;days:{date:string;seconds:number;rounds:number}[]}[];
  recent:{id:string;task_title:string;title?:string;description_preview?:string;learning_topic?:string;proposal_block?:boolean;focus_seconds:number;reviewed_at:string}[];
}
export interface FocusTarget { goal_id:string; set_id?:string;task_id?:string;module_id?:string;module_name?:string;module_index?:number;course_node_id?:string;title:string;set_name:string;context?:string }
export function focusElapsed(session:FocusSession, sinceSyncMs:number) {
  const limit=session.phase==='focus'?session.planned_seconds:session.break_seconds;
  return Math.min(limit,Math.max(0,session.elapsed_seconds+(session.status==='running'?Math.max(0,sinceSyncMs)/1000:0)));
}
export function focusClock(seconds:number) {
  const value=Math.max(0,Math.ceil(seconds));
  return `${String(Math.floor(value/60)).padStart(2,'0')}:${String(value%60).padStart(2,'0')}`;
}
export function focusDuration(seconds:number) {
  const value=Math.floor(seconds), minutes=Math.floor(value/60);
  return !minutes?value+' 秒':value%60?minutes+' 分 '+value%60+' 秒':minutes+' 分钟';
}

const beijingClock=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const beijingDate=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'});
export function focusIntervals(session:FocusSession) {
  const spans=(session.segments||[]).map(s=>({start:Date.parse(s.start),end:Date.parse(s.end)}));
  if(spans.some((s,i)=>!Number.isFinite(s.start)||!Number.isFinite(s.end)||s.end<s.start||(i>0&&s.start<spans[i-1].end)))return [];
  // The server floors the entire round once. JS timestamps have millisecond precision.
  const drift=spans.reduce((sum,s)=>sum+(s.end-s.start)/1000,0)-session.focus_seconds;
  const tolerance=spans.length/1000+1e-6;
  if(drift < -tolerance || drift >= 1+tolerance)return [];
  const crossDay=spans.length>0&&beijingDate.format(spans[0].start)!==beijingDate.format(spans[spans.length-1].end);
  return spans.filter(s=>s.end>s.start).map((s,i,all)=>{
    const start=beijingClock.format(s.start),end=beijingClock.format(s.end);
    const short=start.endsWith(':00')&&end.endsWith(':00')&&s.end-s.start>=60000;
    const stamp=(at:number,time:string)=>(crossDay?beijingDate.format(at)+' ':'')+(short?time.slice(0,5):time);
    return {date:beijingDate.format(s.start),label:stamp(s.start,start)+'–'+stamp(s.end,end),
      seconds:(s.end-s.start)/1000,pause:i?(s.start-all[i-1].end)/1000:0};
  });
}
