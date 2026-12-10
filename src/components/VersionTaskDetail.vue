<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue';
import {ArrowLeft,BookOpen,CalendarDays,CalendarRange,MoveRight,X} from 'lucide-vue-next';
import {dismissSurface,showSurface} from '../disclosureMotion';
import {dateChange,dateDelta,effort,writtenDate,type ScheduleSide,type TaskChange,type VersionSlot} from '../versionComparison';

const props=defineProps<{row:TaskChange;previous:number;version:number;latest:boolean;setId:string}>();
const emit=defineEmits<{close:[]}>();
const dialog=ref<HTMLDialogElement|null>(null);
let opener:HTMLElement|null=null;
onMounted(()=>{
  opener=document.activeElement instanceof HTMLElement?document.activeElement:null;
  if(dialog.value) showSurface(dialog.value,false);
});
onBeforeUnmount(()=>{
  dialog.value?.close();
  if(opener?.isConnected) opener.focus({preventScroll:true});
});
function close(){dismissSurface(dialog.value,()=>emit('close'),false);}
function outside(event:MouseEvent){
  if(event.target!==dialog.value||!dialog.value)return;
  const r=dialog.value.getBoundingClientRect();
  if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)close();
}
function schedule(side:ScheduleSide|null){
  if(!side)return {slots:[],days:0,total:0};
  const slots:VersionSlot[]=side.slots.length?side.slots:side.date?
    [{date:side.date,start_time:null,end_time:null,minutes:side.minutes,locked:false}]:[];
  return {slots,days:new Set(slots.map(s=>s.date)).size,total:slots.reduce((n,s)=>n+(s.minutes??0),0)};
}
const sides=computed(()=>[
  {name:'原安排',number:props.previous,side:props.row.before,...schedule(props.row.before)},
  {name:props.latest?'当前安排':'所选版安排',number:props.version,side:props.row.after,...schedule(props.row.after)},
]);
const dayShift=computed(()=>dateDelta(props.row.before?.date,props.row.after?.date));
const description=computed(()=>{
  const [a,b]=sides.value, row=props.row;
  if(row.kind==='added')return '这项任务从 V'+props.version+' 加入学习计划。';
  if(row.kind==='removed')return '从 V'+props.version+' 起，计划中移除了这项任务。';
  if(row.estimate){
    const old=a.side!.minutes, now=b.side!.minutes;
    const difference=old!=null&&now!=null?'，'+(now>old?'增加 ':'减少 ')+Math.abs(now-old)+' 分钟':'';
    return '预计用时从 '+effort(old)+' 调整为 '+effort(now)+difference+'。';
  }
  if(row.schedule&&a.slots.length===1&&b.days>1&&a.total===b.total&&a.total===a.side?.minutes)
    return '原定一次学完的 '+a.total+' 分钟，现在分到 '+b.days+' 天学习。';
  if(row.fields.length)return '本次修改了'+row.fields.map(f=>f.label).join('、')+'。';
  if(dayShift.value)return '开始日从 '+writtenDate(row.before?.date)+' 调整到 '+writtenDate(row.after?.date)+'。';
  return '对照两个版本的日期、时刻和每段用时。';
});
function weekday(day:string){return '周'+'日一二三四五六'[new Date(day+'T12:00:00Z').getUTCDay()];}
</script>
<template>
  <dialog ref="dialog" class="vh-dialog" aria-labelledby="version-task-title" @cancel.prevent="close" @click="outside">
    <header class="vh-doc-head"><span><CalendarRange :size="16"/>{{ row.schedule?'任务改期明细':'任务变更明细' }}　/　{{ row.subject }}</span>
      <button class="icon-button" aria-label="关闭任务明细" autofocus @click="close"><X :size="17"/></button></header>
    <div class="vh-sheet">
      <div class="vh-sheet-intro"><div><h2 id="version-task-title">{{ row.title }}</h2><p>{{ description }}</p></div>
        <span class="vh-delay" v-if="dayShift"><MoveRight :size="14"/>开始日{{ dateChange(row.before?.date,row.after?.date) }}</span></div>
      <section v-if="row.fields.length" class="vh-fields" aria-label="有变化的字段">
        <div v-for="f in row.fields" :key="f.label"><h3>{{ f.label }}</h3><div class="vh-field-pair">
          <div v-for="side in (['before','after'] as const)" :key="side"><small>V{{ side==='before'?previous:version }}</small>
            <p v-if="f[side].length"><template v-for="(part,i) in f[side]" :key="i"><mark v-if="part.changed">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></p>
            <p v-else>{{ row[side]?'未填写':'无此任务' }}</p>
          </div></div></div>
      </section>
      <div v-if="row.schedule||row.kind!=='changed'||row.estimate" class="vh-schedules">
        <section v-for="(s,index) in sides" :key="s.number" class="vh-schedule" :class="{after:index===1}">
          <header><h3><b class="vh-ver">V{{ s.number }}</b>{{ s.name }}</h3>
            <small v-if="s.slots.length">{{ s.days }} 天 · {{ s.slots.length }} 段</small></header>
          <template v-if="s.side">
            <div v-if="s.total>0&&s.slots.length<=18" class="vh-duration-bar" aria-label="各学习时段的分钟数">
              <span v-for="(slot,i) in s.slots" :key="i" :style="{flexGrow:slot.minutes||0}" :title="effort(slot.minutes)">
                <template v-if="slot.minutes!=null && slot.minutes/s.total>=0.13">{{ slot.minutes }} 分钟</template></span>
            </div>
            <ul v-if="s.slots.length"><li v-for="(slot,i) in s.slots" :key="i">
              <div><strong>{{ writtenDate(slot.date) }}</strong> <small>{{ weekday(slot.date) }}</small>
                <p>{{ slot.start_time&&slot.end_time?slot.start_time+' – '+slot.end_time:'未指定时刻' }}<template v-if="slot.locked"> · 已固定</template></p></div>
              <span>{{ effort(slot.minutes) }}</span>
            </li></ul>
            <p v-else class="vh-slot-empty">日期待定 · 预计用时{{ effort(s.side.minutes) }}</p>
          </template><p v-else class="vh-slot-empty">{{ index===0?'此版尚无这项任务':'此版已移除这项任务' }}</p>
        </section>
      </div>
      <details v-if="row.shared.length" v-fold data-disclosure="section" class="vh-shared">
        <summary><BookOpen :size="16"/>{{ row.fields.length?'两版相同的内容':'学习内容与完成标准' }}<small>两版相同</small></summary>
        <dl><template v-for="f in row.shared" :key="f.label"><dt>{{ f.label }}</dt><dd>{{ f.text }}</dd></template></dl>
      </details>
    </div>
    <footer><button class="button secondary" @click="close"><ArrowLeft :size="15"/>返回改期列表</button>
      <RouterLink v-if="latest&&row.after?.date" class="button primary" :to="{path:'/calendar',query:{set:setId,date:row.after.date,view:'day'}}"><CalendarDays :size="15"/>查看 V{{ version }} 学习日历</RouterLink></footer>
  </dialog>
</template>
