<script setup lang="ts">
import {computed} from 'vue';
import {ChevronDown,ChevronLeft,ChevronRight,Clock3,Coffee} from 'lucide-vue-next';
import {proposalDate,proposalOffset,weekDayName,type AgendaDay} from '../learningProposal';
const props=defineProps<{start:string;week:number;weeks:number[];days:AgendaDay[];selected:string;today:string;todayInRange:boolean;busy?:boolean;editing?:boolean;compact?:boolean;total:number;complete?:number}>();
const emit=defineEmits<{pick:[week:number,date:string]}>();
const index=computed(()=>props.weeks.indexOf(props.week));
const todayWeek=computed(()=>Math.floor(proposalOffset(props.start,props.today)/7)+1);
const activeDays=computed(()=>props.days.filter(d=>!d.outside));
const range=computed(()=>{
 const dates=activeDays.value.length?activeDays.value:props.days;
 const first=dates[0]?.date,last=dates.at(-1)?.date;
 if(!first||!last)return '';
 const month=(s:string)=>Number(s.slice(5,7))+' 月 ',day=(s:string)=>Number(s.slice(8))+' 日';
 return month(first)+day(first)+' — '+(first.slice(0,7)===last.slice(0,7)?'':month(last))+day(last);
});
const minutes=computed(()=>activeDays.value.some(d=>d.count&&d.minutes==null)?null:activeDays.value.reduce((sum,d)=>sum+(d.minutes||0),0));
const rest=computed(()=>activeDays.value.filter(d=>d.empty==='休息').length);
function move(week:number){if(week)emit('pick',week,proposalDate(props.start,(week-1)*7));}
</script>
<template>
 <section class="week-agenda-nav" aria-label="整周安排">
  <div class="week-agenda-toolbar"><div class="week-agenda-range"><h3>{{range}}</h3>
   <label v-if="weeks.length>1" class="week-agenda-picker"><select aria-label="选择学习周次" :value="week" :disabled="busy" @change="move(Number(($event.target as HTMLSelectElement).value))"><option v-for="n in weeks" :key="n" :value="n">第 {{n}} 周</option></select><ChevronDown :size="14"/></label><span v-else class="week-single">第 {{week}} 周</span></div>
   <nav aria-label="切换学习周"><button aria-label="上一周" title="上一周" :disabled="busy||index<=0" @click="move(weeks[index-1])"><ChevronLeft :size="14"/><template v-if="!compact">上一周</template></button><button v-if="!compact||todayInRange&&selected!==today" :disabled="busy||!todayInRange||!weeks.includes(todayWeek)" @click="emit('pick',todayWeek,today)">今天</button><button aria-label="下一周" title="下一周" :disabled="busy||index+1>=weeks.length" @click="move(weeks[index+1])"><template v-if="!compact">下一周</template><ChevronRight :size="14"/></button></nav>
  </div>
  <div class="week-agenda-days" aria-label="本周日期"><button v-for="day in days" :key="day.date" :data-agenda-date="day.date" :disabled="busy||day.outside" :aria-pressed="selected===day.date" :aria-label="day.date+' '+weekDayName(day.date)+' '+(day.count?day.count+' 项任务':day.empty||'暂无任务')" :class="{rest:!day.count}" @click="emit('pick',week,day.date)">
   <template v-if="compact"><small>{{weekDayName(day.date)}}</small><b>{{Number(day.date.slice(8))}}</b><small>{{day.count?day.count+' 项':day.empty}}</small></template>
   <template v-else><span class="agenda-today" v-if="day.date===today">今天</span><span class="agenda-day-number">{{Number(day.date.slice(8))}} <small>{{weekDayName(day.date)}}</small></span>
   <span class="agenda-day-note"><template v-if="day.count"><i/><span>{{day.done!=null?day.done+'/':''}}{{day.count}} 项<span class="agenda-day-time"> · {{day.minutes==null?'待估时':day.minutes+' 分钟'}}</span></span></template><template v-else><Coffee v-if="day.empty==='休息'" :size="13"/>{{day.empty||'暂无任务'}}</template></span>
   </template></button></div>
 </section>
 <div v-if="!editing&&!compact" class="week-agenda-summary"><h3>本周任务 <small>{{total}} 项</small></h3><div><span><Clock3 :size="15"/>{{minutes==null?'含待估时任务':'预计 '+(minutes>=60&&minutes%60===0?minutes/60+' 小时':minutes+' 分钟')}}</span>
  <span v-if="complete!=null" class="agenda-completed"><progress :value="complete" :max="total||1"/>已完成 {{complete}} / {{total}} 项</span><span v-else-if="rest"><Coffee :size="15"/>{{rest}} 天休息</span></div></div>
</template>
