import {clockMinutes} from './calendar';

export type Window = {weekday: number; start: string; end: string};
export type TimeRow = {days: number[]; start: string; end: string};
export type Preferences = {windows: Window[]; max_block_minutes: number; break_minutes: number; auto_schedule?: boolean; unknown_minutes?: number | null};
export type PreferenceRecord = {preferences: Preferences; revision: number; suggested_windows?: Window[]};
export type TimeDraft = {rows: TimeRow[]; block: number | ''; gap: number | ''; reserve: number | ''; automatic: boolean};
type Slot = {id: string; start_time: string; end_time: string; minutes: number; reserved_minutes?: number};
type Change = {goal_id: string; task_id: string; title: string; date: string; after: Slot[]};
export type PendingTask = {goal_id: string; task_id: string; allocation_id: string; title: string; date: string; reason: string; reason_code?: string; missing_minutes?: number};
type Retained = {id: string; date: string; title: string; start_time: string; end_time: string; kind:'fixed'|'scheduled'};
export type TimePreview = {content_hash: string; calendar_revision: number; preference_revision: number; can_apply: boolean; changes: Change[]; retained: Retained[]; unplaced: PendingTask[]; skipped: PendingTask[]};
export const weekdays = ['周一','周二','周三','周四','周五','周六','周日'];
export const presets = [
  {name:'工作日晚间', days:[1,2,3,4,5], start:'19:00', end:'21:00'},
  {name:'周末上午', days:[6,7], start:'09:00', end:'11:00'},
  {name:'每天午间', days:[1,2,3,4,5,6,7], start:'12:30', end:'13:00'},
];
export function blankRow(): TimeRow {return {days:[],start:'',end:''};}
export function toDraft(p: Preferences): TimeDraft {
  const groups = new Map<string,TimeRow>();
  for (const w of p.windows) {
    const key=w.start+'-'+w.end;
    const row=groups.get(key) ?? {days:[],start:w.start,end:w.end};
    row.days.push(w.weekday); groups.set(key,row);
  }
  for (const row of groups.values()) row.days.sort((a,b)=>a-b);
  return {rows:[...groups.values()],block:p.max_block_minutes,gap:p.break_minutes,reserve:p.unknown_minutes??'',automatic:!!p.auto_schedule};
}
export function toPreferences(d: TimeDraft): Preferences {
  return {windows:d.rows.flatMap(r=>r.days.map(weekday=>({weekday,start:r.start,end:r.end}))),max_block_minutes:Number(d.block),
    break_minutes:Number(d.gap), unknown_minutes:d.reserve===''?null:d.reserve, auto_schedule:d.automatic};
}
export function dayLabel(days: number[]) {
  if(days.length===7)return '每天';
  if(days.length>2 && days.at(-1)!-days[0]+1===days.length)return weekdays[days[0]-1]+'至'+weekdays[days.at(-1)!-1];
  return days.map(d=>weekdays[d-1]).join('、') || '请选择星期';
}
export function durationLabel(n: number) {
  if(n<60)return n+' 分钟';
  return Math.floor(n/60)+' 小时'+(n%60?' '+(n%60)+' 分钟':'');
}
export function draftError(d: TimeDraft) {
  const spans:TimeRow[][]=weekdays.map(()=>[]);
  for(const [i,row] of d.rows.entries()){
    const prefix=d.rows.length>1?'第 '+(i+1)+' 个时段':'';
    if(!row.days.length)return prefix+'请选择至少一个星期。';
    if(![row.start,row.end].every(t=>/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t)))return prefix+'请填写有效的开始和结束时间。';
    if(row.end<=row.start)return prefix+'结束时间须晚于开始时间，跨夜请分两天填写。';
    for(const day of row.days){
      if(!Number.isInteger(day)||day<1||day>7)return '请选择有效的星期。';
      if(spans[day-1].some(s=>row.start<s.end&&s.start<row.end))return weekdays[day-1]+'的两个时段重叠，请调整时间。';
      spans[day-1].push(row);
    }
  }
  if(d.rows.reduce((n,r)=>n+r.days.length,0)>70)return '每周最多可设置 70 个时段。';
  if(d.automatic&&!d.rows.length)return '开启自动安排前，请先添加一个空闲时段。';
  if(typeof d.block!=='number'||!Number.isInteger(d.block)||d.block<5||d.block>1440)return '单段学习时长须在 5 至 1440 分钟之间。';
  if(typeof d.gap!=='number'||!Number.isInteger(d.gap)||d.gap<0||d.gap>180)return '休息时长须在 0 至 180 分钟之间。';
  if(d.reserve!==''&&(!Number.isInteger(d.reserve)||d.reserve<1||d.reserve>1440))return '预留时长须在 1 至 1440 分钟之间。';
  return '';
}
export function changedCount(changes: Change[]) {return new Set(changes.map(c=>c.goal_id+'/'+c.task_id)).size;}
type TimelineEntry = {id:string; title:string; start_time:string; end_time:string; kind:'new'|'fixed'|'scheduled'; reserved?:boolean};
type TimelineDay = {date:string; entries:TimelineEntry[]; tasks:Set<string>; minutes:number};
export function previewDays(p: TimePreview) {
  const groups=new Map<string,TimelineDay>();
  function day(date:string){
    const group:TimelineDay=groups.get(date)??{date,entries:[],tasks:new Set<string>(),minutes:0};
    groups.set(date,group);return group;
  }
  for(const r of p.retained)day(r.date).entries.push(r);
  for(const c of p.changes){
    const section=day(c.date);
    section.tasks.add(c.goal_id+'/'+c.task_id);
    for(const s of c.after){
      section.minutes+=clockMinutes(s.end_time)-clockMinutes(s.start_time);
      section.entries.push({...s,id:c.goal_id+'/'+s.id,title:c.title,kind:'new',reserved:!!s.reserved_minutes});
    }
  }
  for(const g of groups.values())g.entries.sort((a,b)=>a.start_time.localeCompare(b.start_time)||a.end_time.localeCompare(b.end_time));
  return [...groups.values()].sort((a,b)=>a.date.localeCompare(b.date));
}
