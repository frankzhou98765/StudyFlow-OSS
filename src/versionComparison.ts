import {daysBetween} from './calendar';
import type {Version} from './types';

export interface VersionSlot {
  date:string; start_time:string|null; end_time:string|null; minutes:number|null; locked:boolean;
}
export interface ScheduleSide {date:string|null; minutes:number|null; slots:VersionSlot[]}
export interface DiffText {text:string; changed:boolean}
export interface VersionField {label:string; group:'content'|'schedule'; before:DiffText[]; after:DiffText[]}
export interface TaskChange {
  id:string; title:string; subject:string; module:string; kind:'added'|'removed'|'changed';
  schedule:boolean; estimate:boolean; before:ScheduleSide|null; after:ScheduleSide|null;
  fields:VersionField[]; shared:{label:string;text:string}[];
}
export interface VersionComparison {version:Version; previous:Version|null; rows:TaskChange[]; slot_changes:number}

export const writtenDate = (day?:string|null) => day ? day.replaceAll('-', '.') : '日期待定';
export const effort = (minutes:number|null) => minutes == null ? '待估时' : minutes+' 分钟';
export function dateDelta(before?:string|null, after?:string|null) {
  return before && after ? daysBetween(after,before) : null;
}
export function dateChange(before?:string|null, after?:string|null) {
  const delta = dateDelta(before,after);
  if (delta === null) return after ? '已排期' : '日期待定';
  return delta > 0 ? '推迟 '+delta+' 天' : delta < 0 ? '提前 '+Math.abs(delta)+' 天' : '同日';
}
export function changeLabel(row:TaskChange) {
  if (row.kind === 'added') return '新增任务';
  if (row.kind === 'removed') return '移除任务';
  const labels=[];
  if (row.fields.some(f=>f.group==='content')) labels.push('内容修改');
  if (row.estimate) labels.push('用时调整');
  if (row.schedule) labels.push(row.fields.some(f=>f.group==='schedule')?'日期限制调整':row.before?.date === row.after?.date ? '时段调整' : '改期');
  return labels.join(' · ');
}
export function impact(rows:TaskChange[]) {
  const scheduleOnly = rows.length > 0 && rows.every(r=>r.kind==='changed' && r.schedule && !r.estimate && !r.fields.some(f=>f.group==='content'));
  const deltas=rows.map(r=>dateDelta(r.before?.date,r.after?.date));
  const postponed=scheduleOnly && deltas.every(d=>d!==null && d>0);
  const advanced=scheduleOnly && deltas.every(d=>d!==null && d<0);
  if (scheduleOnly) {
    const prefix=postponed?'全部向后排，':advanced?'全部提前，':'';
    const allMoved=deltas.every(d=>d!==null && d!==0);
    return {scheduleOnly:true,postponed,advanced,label:allMoved?'项任务改期':'项任务调整日程',text:prefix+'学习内容和预计用时相同'};
  }
  const counts = [
    ['新增', rows.filter(r=>r.kind==='added').length], ['移除',rows.filter(r=>r.kind==='removed').length],
    ['内容修改',rows.filter(r=>r.kind==='changed' && r.fields.some(f=>f.group==='content')).length], ['用时调整',rows.filter(r=>r.estimate).length],
    ['日程调整',rows.filter(r=>r.schedule).length],
  ] as const;
  return {scheduleOnly:false,postponed:false,advanced:false,label:'项任务有变化',
    text:counts.filter(([,n])=>n).map(([label,n])=>label+' '+n+' 项').join(' · ')};
}
export function rowValue(row:TaskChange,side:'before'|'after',scheduleOnly:boolean) {
  const value=row[side];
  if (!value) return side==='before'?'尚无此任务':'已移除';
  if (scheduleOnly && row.before?.date!==row.after?.date) return writtenDate(value.date);
  if (row.estimate) return effort(value.minutes);
  if (row.kind==='changed' && row.fields.length) return row.fields[0][side].map(t=>t.text).join('') || '未填写';
  if (row.schedule && row.before && row.after && row.before.date===row.after.date) {
    const old=row.before.slots, now=row.after.slots;
    if (old.length!==now.length) return value.slots.length+' 段日程';
    const index=old.findIndex((a,i)=>{const b=now[i];return a.date!==b.date||a.start_time!==b.start_time||
      a.end_time!==b.end_time||a.minutes!==b.minutes||a.locked!==b.locked;});
    if (index>=0) {
      const a=old[index], b=now[index], slot=value.slots[index];
      if (a.date!==b.date) return writtenDate(slot.date);
      if (a.start_time!==b.start_time||a.end_time!==b.end_time) return slot.start_time&&slot.end_time?slot.start_time+' – '+slot.end_time:'未指定时刻';
      if (a.minutes!==b.minutes) return effort(slot.minutes);
      return slot.locked?'时段已固定':'时段可调整';
    }
  }
  return writtenDate(value.date);
}
export function dateTicks(from:string,to:string) {
  const span=daysBetween(to,from);
  if (!Number.isFinite(span) || Math.abs(span)<2) return [];
  const ticks:{at:number;text:string}[]=[];
  const first=new Date((from<to?from:to)+'T12:00:00Z'), last=new Date((from<to?to:from)+'T12:00:00Z');
  const months=(last.getUTCFullYear()-first.getUTCFullYear())*12+last.getUTCMonth()-first.getUTCMonth();
  if (months<2) return ticks;
  const step=Math.max(1,Math.ceil(months/8));
  const date=new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,1,12));
  while (date<last) {
    const at=100*daysBetween(date.toISOString().slice(0,10),from)/span;
    if (at>4 && at<96) ticks.push({at,text:months>16?date.getUTCFullYear()+'.'+(date.getUTCMonth()+1):(date.getUTCMonth()+1)+'月'});
    date.setUTCMonth(date.getUTCMonth()+step);
  }
  return ticks;
}
