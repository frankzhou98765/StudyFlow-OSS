<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, toRefs, watch } from 'vue';
import { ArrowUpRight, CalendarDays, Check, ChevronLeft, ChevronRight, Pencil } from 'lucide-vue-next';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { useTaskFocus } from '../composables/useTaskFocus';
import { workspaceApi, WorkspaceApiError } from '../workspaceApi';
import { newStatisticsView, planScope, readFocusStatistics } from '../planCache';
import { addDays, dateLabel, daysBetween, shiftMonth } from '../calendar';
import { isDailyDate } from '../dailyTasks';
import { calendarWeeks, customView, dates, dayCount, daySeconds, duration, intersection, periodRange, subjectTone, totals, weekday, weekdays, type Period, type Range } from '../focusStatistics';
import FocusDistribution from './FocusDistribution.vue';
import FocusHeatLegend from './FocusHeatLegend.vue';
import FocusMonthCalendar from './FocusMonthCalendar.vue';
import FocusTimeline from './FocusTimeline.vue';
import FocusTrend from './FocusTrend.vue';
import FocusYearHeatmap from './FocusYearHeatmap.vue';

const props=defineProps<{setId:string;goalId:string}>();
const {activeSet,currentGoal,goals,done,total,percent,phases,currentPhase,statisticsProgressError,reconcile}=useLearningWorkspace();
const {statisticsChanged,chooseTask}=useTaskFocus();
const scope=props.goalId?planScope(props.setId,props.goalId):null;
const saved=scope?.statistics??newStatisticsView();
const {data,period,anchor,selection,page,applied,returnView}=toRefs(saved);
const hasProgress=computed(()=>!!props.goalId&&currentGoal.value?.id===props.goalId&&currentGoal.value.study_set_id===props.setId);
const title=computed(()=>hasProgress.value?currentGoal.value?.title:goals.value.find(g=>g.id===props.goalId&&g.study_set_id===props.setId)?.title);
const periods:Period[]=['今日','本周','月','年度','自定义'];
const error=ref(''), saving=ref(false);
const draft=ref<Range>({...applied.value});
const pickerMonth=ref(applied.value.end.slice(0,7)),picking=ref<'start'|'end'>('start');
const editing=ref(false),startDraft=ref(''),saveError=ref(''),rangeError=ref('');
let generation=0,timer:ReturnType<typeof setTimeout>;
let main:HTMLElement|null=null,restored=false;
async function load(force=false) {
  if(!scope)return;
  const current=++generation;
  error.value='';
  try {
    await readFocusStatistics(scope,force);
    if(current!==generation||!data.value)return;
    if(!draft.value.start){draft.value={...applied.value};pickerMonth.value=applied.value.end.slice(0,7);}
    if(!editing.value)startDraft.value=data.value.start_date;
  } catch(e) {
    if(current!==generation)return;
    if(e instanceof WorkspaceApiError&&[401,403,404].includes(e.status))Object.assign(saved,newStatisticsView());
    error.value=(e as Error).message;
  }
}
function midnight(){
  const day=86400000;
  timer=setTimeout(()=>{void load(true);reconcile();midnight();},day-(Date.now()+8*3600000)%day+1000);
}
function resume(){if(!document.hidden)void load();}
function remember(){if(main&&restored)saved.scroll=main.scrollTop;}
function restore(){if(main&&data.value&&!restored){main.scrollTop=saved.scroll;restored=true;}}
watch(()=>saved.changes,()=>{void load();});
watch(()=>!!data.value,restore,{flush:'post'});
onMounted(()=>{
  if(!scope)return;
  main=document.getElementById('workspace-content');restore();main?.addEventListener('scroll',remember,{passive:true});
  document.addEventListener('visibilitychange',resume);window.addEventListener('online',resume);
  void load();midnight();
});
onUnmounted(()=>{
  ++generation;clearTimeout(timer);main?.removeEventListener('scroll',remember);
  document.removeEventListener('visibilitychange',resume);window.removeEventListener('online',resume);
});
async function saveStart(){
  if(saving.value||!data.value||!scope)return;
  if(!isDailyDate(startDraft.value)){saveError.value='请选择有效的统计起始日。';return;}
  saving.value=true;saveError.value='';
  try{
    const result=await workspaceApi<{start_date:string}>('/goals/'+props.goalId+'/focus-statistics','PATCH',{start_date:startDraft.value});
    editing.value=false;statisticsChanged(scope.setId,scope.goalId,result.start_date);
  }catch(e){saveError.value=(e as Error).message;}finally{saving.value=false;}
}
function setPeriod(value:Period){
  if(period.value===value)return;
  period.value=value;returnView.value=null;anchor.value=data.value?.today||'';
  if(value!=='自定义')selection.value=anchor.value;
}
function applyRange(){
  const {start,end}=draft.value;
  if(!isDailyDate(start)||!isDailyDate(end)||start>end){rangeError.value='请选择完整日期，结束日期应在开始日期当天或之后。';return;}
  rangeError.value='';applied.value={start,end};page.value=0;
  pickerMonth.value=end.slice(0,7);
  selection.value=end>data.value!.today?data.value!.today:end;
}
function pickDate(date:string){
  if(picking.value==='start'||date<draft.value.start){
    draft.value.start=date;
    if(date>draft.value.end)draft.value.end=date;
    picking.value='end';
  }else{draft.value.end=date;picking.value='start';}
}
function viewDay(date:string){
  returnView.value={period:period.value,anchor:anchor.value};
  anchor.value=selection.value=date;period.value='今日';
}
function back(){
  if(!returnView.value)return;
  period.value=returnView.value.period;anchor.value=returnView.value.anchor;returnView.value=null;
}
function step(amount:number){
  anchor.value=period.value==='年度'?shiftMonth(anchor.value,amount*12):period.value==='月'?shiftMonth(anchor.value,amount):addDays(anchor.value,amount*(period.value==='本周'?7:1));
  if(anchor.value>data.value!.today)anchor.value=data.value!.today;
  selection.value=anchor.value;
}
const chosen=computed(()=>periodRange(period.value,anchor.value,applied.value));
const available=computed(()=>({start:data.value!.start_date,end:data.value!.today}));
const effective=computed(()=>intersection(chosen.value,available.value));
const sum=computed(()=>totals(data.value!.days,effective.value));
const lifetime=computed(()=>totals(data.value!.days,available.value));
const prefix=computed(()=>({今日:anchor.value===data.value!.today?'今日':'当日',本周:'本周',月:'本月',年度:'年度',自定义:'区间'})[period.value]);
const metrics=computed(()=>{
  const s=sum.value;
  return [[prefix.value+'专注',duration(s.seconds)],['专注轮次',s.rounds+' 轮'],...(period.value==='今日'?
    [['专注科目',Object.values(s.subjects).filter(n=>n>0).length+' 门'],['最长一轮',duration(s.longest)]]:
    [['日均专注',duration(Math.round(s.average/60)*60)],['专注天数',s.activeDays+' 天']])];
});
const view=computed(()=>data.value&&period.value==='自定义'?customView(chosen.value):'');
const timeline=computed(()=>['今日','本周'].includes(period.value)||view.value==='timeline');
const years=computed(()=>{
  const first=Number(chosen.value.start.slice(0,4)),last=Number(chosen.value.end.slice(0,4));
  return Array.from({length:last-first+1},(_,i)=>last-i);
});
const monthCount=computed(()=>{
  const {start,end}=chosen.value;
  return (Number(end.slice(0,4))-Number(start.slice(0,4)))*12+Number(end.slice(5,7))-Number(start.slice(5,7))+1;
});
const pages=computed(()=>view.value==='months'?Math.ceil(monthCount.value/4):Math.ceil(dayCount(chosen.value)/7));
const visibleDates=computed(()=>{
  const start=addDays(chosen.value.start,view.value==='timeline'?page.value*7:0);
  return dates(start,Math.min(7,daysBetween(chosen.value.end,start)+1));
});
const visibleMonths=computed(()=>view.value==='months'?Array.from({length:Math.min(4,monthCount.value-page.value*4)},(_,i)=>shiftMonth(chosen.value.start.slice(0,7)+'-01',page.value*4+i).slice(0,7)):[]);
watch(visibleMonths,months=>{
  if(view.value!=='months'||!months.length)return;
  const visible=intersection(effective.value,{start:months[0]+'-01',end:addDays(shiftMonth(months[months.length-1]+'-01',1),-1)});
  if(selection.value<visible.start||selection.value>visible.end)selection.value=visible.start<=visible.end?visible.end:'';
});
const selectedDay=computed(()=>selection.value>=effective.value.start&&selection.value<=effective.value.end?selection.value:'');
const monthSeconds=computed(()=>{
  const result:Record<string,number>={};
  for(const [date,day] of Object.entries(data.value!.days)){
    if(date<effective.value.start||date>effective.value.end)continue;
    const key=date.slice(0,7);result[key]=(result[key]||0)+daySeconds(day);
  }
  return result;
});
function monthAmount(year:number,month:number) {
  const key=year+'-'+String(month).padStart(2,'0');
  if(effective.value.start>effective.value.end||key<effective.value.start.slice(0,7)||key>effective.value.end.slice(0,7))return null;
  return monthSeconds.value[key]||0;
}
const hours=(s:number)=>Number((s/3600).toFixed(1));
const comparison=computed(()=>years.value.map(year=>{
  const months=Array.from({length:12},(_,i)=>monthAmount(year,i+1));
  return {year,months,total:hours(months.reduce<number>((sum,n)=>sum+(n||0),0))};
}));
const trend=computed(()=>period.value==='年度'?Array.from({length:12},(_,i)=>({label:(i+1)+'月',seconds:monthAmount(years.value[0],i+1)})):
  dates(chosen.value.start,dayCount(chosen.value)).map(d=>({label:Number(d.slice(8))+'日',seconds:d>=effective.value.start&&d<=effective.value.end?daySeconds(data.value!.days[d]):null})));
const dateText=(day:string)=>day.replaceAll('-','.');
const rangeText=(r:Range)=>dateText(r.start)+' — '+dateText(r.end);
</script>
<template>
  <section class="study-statistics" aria-label="专注回顾">
    <header class="stats-heading">
      <div><h1>学习统计</h1><p v-if="activeSet?.id===setId">{{ activeSet.name }} <template v-if="title"><span aria-hidden="true">|</span> {{ title }}</template></p></div>
      <div v-if="data" class="stats-cutoff">
        <div><span>统计起始日</span>
          <template v-if="editing"><input v-model="startDraft" type="date" aria-label="统计起始日" :disabled="saving" @keydown.enter="saveStart" @keydown.esc="editing=false"><button class="button primary" :disabled="saving" @click="saveStart"><Check :size="14"/> 保存</button></template>
          <button v-else class="stats-start-button" aria-label="修改统计起始日" @click="startDraft=data.start_date;saveError='';editing=true"><CalendarDays :size="15"/>{{ data.start_date }} <Pencil :size="12"/> 修改</button>
        </div>
        <small v-if="saveError" role="alert">{{ saveError }}</small><small v-else>{{ editing?'应用于当前学习目标的所有统计周期':'起始日至今累计 '+duration(lifetime.seconds)+' · '+lifetime.rounds+' 轮' }}</small>
      </div>
    </header>
    <p v-if="error" role="alert" class="workspace-error">{{ error }} <button class="stats-text" @click="load(true)">重试</button></p>
      <div class="stats-toolbar"><nav aria-label="统计周期"><button v-for="p in periods" :key="p" :disabled="!scope" :aria-pressed="period===p" @click="setPeriod(p)">{{ p }}</button></nav>
        <div v-if="data" class="stats-date-nav">
          <button v-if="returnView" class="stats-text" @click="back">返回{{ returnView.period==='自定义'?'区间':returnView.period }}</button>
          <small v-if="period==='自定义'"><CalendarDays :size="14"/> 已应用区间</small><button v-else class="stats-arrow" aria-label="上一周期" @click="step(-1)"><ChevronLeft :size="16"/></button>
          <strong>{{ period==='今日'?dateText(anchor)+' '+weekday(anchor):period==='年度'?anchor.slice(0,4)+' 年':rangeText(chosen) }}</strong>
          <button v-if="period!=='自定义'" class="stats-arrow" aria-label="下一周期" :disabled="chosen.end>=data.today" @click="step(1)"><ChevronRight :size="16"/></button>
        </div>
      </div>
    <div v-if="!data&&!error" class="stats-card stats-placeholder" role="status" aria-live="polite">正在读取专注记录…</div>
    <template v-if="data">
      <dl class="stats-card stats-kpis"><div v-for="[label,value] in metrics" :key="label"><dt>{{ label }}</dt><dd><template v-for="(part,i) in value.split(' ')" :key="i"><b v-if="i%2===0">{{ part }}</b><span v-else>{{ ' '+part+' ' }}</span></template></dd></div></dl>
      <div :class="['stats-layout',{'stats-annual':period==='年度'}]">
        <div class="stats-main">
          <FocusTimeline v-if="timeline" :key="period" :data="data" :effective="effective" :dates="visibleDates" :by-subject="period==='今日'" :title="(period==='本周'?'一周':prefix)+'专注时间轴'" @detail="viewDay">
            <template v-if="view==='timeline'" #tools><div class="stats-pager"><button class="stats-arrow" aria-label="上一页日期" :disabled="!page" @click="page--"><ChevronLeft :size="14"/></button><small>{{ visibleDates[0].slice(5) }} — {{ visibleDates.at(-1)?.slice(5) }}</small><button class="stats-arrow" aria-label="下一页日期" :disabled="page+1>=pages" @click="page++"><ChevronRight :size="14"/></button></div></template>
            <template #caption>{{ view==='timeline'?'当前显示第 '+(page*7+1)+'–'+(page*7+visibleDates.length)+' 天，共 '+dayCount(chosen)+' 天':period==='今日'?dateLabel(anchor,true):'北京时间' }}</template>
          </FocusTimeline>
          <section v-if="period==='月'||view==='months'" class="stats-card stats-calendar">
            <header class="stats-card-head"><h2>{{ period==='月'?'月度':'区间' }}专注日历</h2>
              <div v-if="view==='months'" class="stats-pager"><button class="stats-arrow" aria-label="上一页月份" :disabled="!page" @click="page--"><ChevronLeft :size="14"/></button><small>{{ visibleMonths[0] }} — {{ visibleMonths.at(-1) }}</small><button class="stats-arrow" aria-label="下一页月份" :disabled="page+1>=pages" @click="page++"><ChevronRight :size="14"/></button></div><small v-else class="stats-push">北京时间</small>
            </header>
            <div :class="{'stats-months':view==='months'}"><FocusMonthCalendar v-for="month in (period==='月'?[anchor.slice(0,7)]:visibleMonths)" :key="month" :compact="view==='months'" :month="month" :data="data" :chosen="chosen" :selection="selectedDay" @select="selection=$event"/></div>
            <FocusHeatLegend v-if="view==='months'"/><div v-else class="stats-legend"><span v-for="(s,i) in data.subjects" :key="s.id" :class="subjectTone(i)"><i class="stats-dot"/>{{ s.name }}</span><small class="stats-push">色条表示当天各科占比</small></div>
            <FocusTimeline v-if="selectedDay" :data="data" :dates="[selectedDay]" :effective="effective" by-subject horizontal :title="dateLabel(selectedDay)+' · 科目时间轴'"><template #tools><small class="stats-push">合计 {{ duration(daySeconds(data.days[selectedDay])) }}</small></template></FocusTimeline>
          </section>
          <template v-if="period==='年度'||view==='years'">
            <FocusYearHeatmap v-for="(year,i) in years" :key="period+year" :year="year" :multi="view==='years'" :initial-open="i<2" :chosen="chosen" :data="data" :selection="selection" @select="selection=$event" @detail="viewDay"/>
            <section v-if="view==='years'" class="stats-card stats-comparison" aria-label="每月专注时长对照表">
              <header class="stats-card-head"><h2>每月专注时长</h2><small class="stats-push">单位为小时</small></header><div><table><thead><tr><th>年份</th><th v-for="m in 12" :key="m">{{ m }}月</th><th>区间合计</th></tr></thead><tbody><tr v-for="row in comparison" :key="row.year"><th>{{ row.year }}</th><td v-for="(value,i) in row.months" :key="i">{{ value===null?'—':hours(value) }}</td><td><strong>{{ row.total }}</strong></td></tr></tbody></table></div>
            </section>
          </template>
        </div>
        <aside class="stats-side">
          <form v-if="period==='自定义'" class="stats-card stats-range" :class="{'stats-short-range':view==='timeline'}" @submit.prevent="applyRange">
            <h2>选择查看区间</h2><label>开始日期<input v-model="draft.start" type="date" required @focus="picking='start'" @change="isDailyDate(draft.start)&&(pickerMonth=draft.start.slice(0,7))"></label><label>结束日期<input v-model="draft.end" type="date" required @focus="picking='end'" @change="isDailyDate(draft.end)&&(pickerMonth=draft.end.slice(0,7))"></label>
            <div v-if="view==='timeline'" class="stats-range-mini"><header><button type="button" class="stats-text" aria-label="区间日历上个月" @click="pickerMonth=shiftMonth(pickerMonth+'-01',-1).slice(0,7)"><ChevronLeft :size="14"/></button><strong>{{ pickerMonth.slice(0,4) }} 年 {{ Number(pickerMonth.slice(5)) }} 月</strong><button type="button" class="stats-text" aria-label="区间日历下个月" @click="pickerMonth=shiftMonth(pickerMonth+'-01',1).slice(0,7)"><ChevronRight :size="14"/></button></header>
              <div><span v-for="w in weekdays" :key="w">{{ w.slice(1) }}</span><template v-for="d in calendarWeeks(pickerMonth)" :key="d"><button v-if="d.startsWith(pickerMonth)" type="button" :aria-label="'选择'+(picking==='start'?'开始':'结束')+'日期 '+d" :class="{'in-range':d>=draft.start&&d<=draft.end,endpoint:d===draft.start||d===draft.end}" @click="pickDate(d)">{{ Number(d.slice(8)) }}</button><span v-else/></template></div>
            </div>
            <p v-if="rangeError" role="alert">{{ rangeError }}</p>
            <footer><div>所选 {{ dayCount(chosen) }} 天<small>计入统计 {{ dayCount(effective) }} 天</small></div><button class="button primary" type="submit">应用区间</button></footer>
          </form>
          <FocusTrend v-if="period==='年度'" :values="trend" title="每月专注时长" monthly :note="anchor.slice(0,4)===data.today.slice(0,4)?Number(data.today.slice(5,7))+' 月统计至 '+Number(data.today.slice(8))+' 日':'单位为小时'"/>
          <FocusDistribution :subjects="data.subjects" :amounts="sum.subjects" :seconds="sum.seconds" :title="prefix+'科目分布'" :ring="period!=='自定义'&&period!=='年度'"/>
          <FocusTrend v-if="period==='月'" :values="trend" title="每日专注时长"/>
          <section v-if="period==='今日'||period==='本周'" class="stats-card stats-progress">
            <h2>计划进度</h2>
            <template v-if="hasProgress"><small>累计完成任务</small><div><strong>{{ done }} / {{ total }}</strong> 项 <b>{{ percent }}%</b></div><div class="stats-share"><i :style="{width:percent+'%'}"/></div>
              <p>当前阶段 <strong>{{ phases[currentPhase-1]||'待安排' }}</strong></p></template>
            <p v-if="statisticsProgressError" role="alert">{{ statisticsProgressError }} <button class="stats-text" @click="reconcile">重试</button></p>
            <p v-else-if="!hasProgress" role="status">正在读取计划进度…</p>
            <div class="stats-progress-links"><RouterLink class="stats-text" :to="{name:'study-plan',params:{setId},query:{goal:goalId}}">查看学习计划 <ArrowUpRight :size="14"/></RouterLink><button class="stats-text" @click="chooseTask">按科目开始专注</button></div>
          </section>
        </aside>
      </div>
    </template>
  </section>
</template>
<style src="../styles/focus-statistics.css"></style>
