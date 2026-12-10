import { addDays, daysBetween, shiftMonth, weekStart } from './calendar';

export type Period = '今日'|'本周'|'月'|'年度'|'自定义';
export interface Range { start:string; end:string }
export interface Subject { id:string; name:string }
export interface Span { subject:string; start:number; end:number }
export interface FocusDay { subjects:Record<string,number>; rounds:number; longest:number; spans:Span[] }
export interface Statistics { today:string; start_date:string; subjects:Subject[]; days:Record<string,FocusDay> }
export const weekdays = ['周一','周二','周三','周四','周五','周六','周日'];
export const bands = ['0','1–59','60–119','120–179','≥180'];
export function weekday(day:string) { return weekdays[daysBetween(day,weekStart(day))]; }

export function periodRange(period:Period, anchor:string, custom:Range):Range {
  if (period === '自定义') return custom;
  if (period === '本周') {
    const start = weekStart(anchor);
    return {start,end:addDays(start,6)};
  }
  if (period === '月') {
    const start = anchor.slice(0,7)+'-01';
    return {start,end:addDays(shiftMonth(start,1),-1)};
  }
  if (period === '年度') return {start:anchor.slice(0,4)+'-01-01',end:anchor.slice(0,4)+'-12-31'};
  return {start:anchor,end:anchor};
}
export function customView({start,end}:Range) {
  const within = (months:number) => {
    const anniversary = shiftMonth(start,months);
    return end < anniversary || (end === anniversary && anniversary.slice(8) < start.slice(8));
  };
  return within(1) ? 'timeline' : within(12) ? 'months' : 'years';
}
export function intersection(a:Range,b:Range):Range {
  return {start:a.start>b.start?a.start:b.start,end:a.end<b.end?a.end:b.end};
}
export function dayCount(range:Range) { return Math.max(0,daysBetween(range.end,range.start)+1); }
export function dates(start:string,count:number) { return Array.from({length:count},(_,i)=>addDays(start,i)); }
export function daySeconds(day?:FocusDay) { return Object.values(day?.subjects||{}).reduce((sum,n)=>sum+n,0); }
export function totals(days:Statistics['days'],range:Range) {
  const subjects:Record<string,number> = {};
  let seconds=0,rounds=0,longest=0,activeDays=0;
  for (const [date,day] of Object.entries(days)) {
    if (date<range.start || date>range.end) continue;
    const amount=daySeconds(day);
    seconds+=amount;
    if (amount>0) activeDays++;
    rounds+=day.rounds;
    longest=Math.max(longest,day.longest);
    for (const [id,n] of Object.entries(day.subjects)) subjects[id]=(subjects[id]||0)+n;
  }
  const count=dayCount(range);
  return {seconds,rounds,longest,activeDays,subjects,average:count?seconds/count:0};
}
export function duration(seconds:number) {
  if (seconds>0 && seconds<60) return Math.max(1,Math.round(seconds))+' 秒';
  const minutes=Math.floor(seconds/60),hours=Math.floor(minutes/60);
  return hours ? hours+' 小时'+(minutes%60?' '+minutes%60+' 分':'') : minutes+' 分钟';
}
export function cellTone(date:string,chosen:Range,data:Statistics) {
  if (date>data.today) return 'future';
  if (date<chosen.start || date>chosen.end) return 'outside';
  if (date<data.start_date) return 'before';
  const s=daySeconds(data.days[date]);
  return 'level-'+(s>=10800?4:s>=7200?3:s>=3600?2:s>0?1:0);
}
export function dayHint(date:string,tone:string,day?:FocusDay) {
  const states:Record<string,string>={outside:'区间外',before:'起始日前',future:'未到日期'};
  return date+' · '+(states[tone]||duration(daySeconds(day)));
}
export function calendarWeeks(month:string) {
  const first=month+'-01',last=addDays(shiftMonth(first,1),-1),start=weekStart(first);
  return dates(start, Math.ceil((daysBetween(last,start)+1)/7)*7);
}
export function subjectTone(index:number) {
  return 'calendar-tone-'+(['0','2','exam','1','3'][index%5]||'neutral');
}
export function clockTime(seconds:number,withSeconds=false) {
  const minute=Math.floor(seconds/60);
  const time=String(Math.floor(minute/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
  return withSeconds?time+':'+String(Math.floor(seconds%60)).padStart(2,'0'):time;
}
export function clockWindow(spans:Span[],full=false) {
  if (full) return {first:0,last:24};
  if (!spans.length) return {first:8,last:17};
  let first=24,last=0;
  for (const s of spans) {
    first=Math.min(first,Math.floor(s.start/3600));
    last=Math.max(last,Math.ceil(s.end/3600));
  }
  return {first,last};
}

export interface TimeLabel {
  spans:Span[]; start:number; end:number; seconds:number; position:number; row:number
}

// Only captions share space. Each recorded interval keeps its original geometry.
export function timeLabels(spans:Span[],clock:{first:number;last:number},pixels:number,horizontal:boolean) {
  const width=horizontal?108:36, rows:TimeLabel[][]=horizontal?[[],[]]:[[]];
  const labels:TimeLabel[]=[];
  for(const span of spans) {
    const fraction=((span.start+span.end)/7200-clock.first)/(clock.last-clock.first);
    const inset=Math.min(width/2,pixels/2);
    const at=Math.max(inset,Math.min(pixels-inset,fraction*pixels));
    const row=rows.findIndex(lane=>!lane.length || at-lane[lane.length-1].position>=width);
    if(row<0) {
      const previous=labels[labels.length-1];
      previous.spans.push(span);
      previous.start=Math.min(previous.start,span.start);
      previous.end=Math.max(previous.end,span.end);
      previous.seconds+=span.end-span.start;
    } else {
      const label={spans:[span],start:span.start,end:span.end,seconds:span.end-span.start,position:at,row};
      rows[row].push(label);
      labels.push(label);
    }
  }
  return labels;
}
