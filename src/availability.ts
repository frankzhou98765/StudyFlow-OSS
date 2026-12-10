export interface Availability {daily_minutes:number;weekdays?:number[];weekday_minutes?:Record<string,number>|null;weekday_minutes_from?:string|null;summary?:{available_weekdays?:number[]};availability_history?:{start:string;minutes:number|null;weekday_minutes?:Record<string,number>|null;weekdays:number[]}[]}
export function availabilityLabel(goal:Availability){
 const pattern=goal.weekday_minutes;
 if(!pattern)return `每日可用 ${goal.daily_minutes} 分钟`;
 const days=[...new Set([...(goal.weekdays||goal.summary?.available_weekdays||[]),...Object.keys(pattern).map(Number)])].sort((a,b)=>a-b);
 return days.map(day=>`周${'一二三四五六日'[day-1]}${pattern[String(day)]===0?'休息':pattern[String(day)]===undefined?'时长未确定':pattern[String(day)]+'分钟'}`).join('；')+(goal.weekday_minutes_from?`（${goal.weekday_minutes_from}起）`:'');
}
export function availabilityAt(goal:Availability,day:string):number|null{
 const periods=(goal.availability_history||[]).filter(row=>row.start<=day).sort((a,b)=>a.start.localeCompare(b.start));
 const period=periods.at(-1),weekday=String(new Date(day+'T12:00:00Z').getUTCDay()||7);
 const days=period?.weekdays??goal.weekdays??goal.summary?.available_weekdays;
 if(days&&!days.includes(Number(weekday)))return 0;
 if(goal.availability_history?.length&&!period)return null;
 const pattern=period?period.weekday_minutes:goal.weekday_minutes;
 return pattern?pattern[weekday]??null:period?period.minutes:goal.daily_minutes;
}
