<script setup lang="ts">
import {computed, nextTick, ref, watch} from 'vue';
import {ArrowRight, Check, ChevronDown, Clock3, Moon, Plus, SlidersHorizontal, Sun, Sunrise, Trash2} from 'lucide-vue-next';
import NumberStepper from './NumberStepper.vue';
import {blankRow, dayLabel, durationLabel, presets, weekdays, type TimeDraft, type TimeRow} from '../calendarTime';
import {clockLabel, clockMinutes} from '../calendar';

const draft=defineModel<TimeDraft>({required:true});
defineProps<{error:string; firstUse:boolean; suggested:boolean}>();
const active=ref(0), advanced=ref(false), reserveInput=ref<HTMLInputElement|null>(null);
const row=computed(()=>draft.value.rows[active.value]);
const icons=[Moon,Sunrise,Sun];
watch(()=>draft.value,()=>{active.value=0;});
function matches(r:TimeRow|undefined,p:TimeRow) {return !!r&&r.start===p.start&&r.end===p.end&&r.days.join()===p.days.join();}
function usePreset(p:TimeRow){draft.value.rows[active.value]={start:p.start,end:p.end,days:[...p.days]};}
function add(){
  const p=presets.find(p=>!draft.value.rows.some(r=>matches(r,p)));
  draft.value.rows.push(p?{start:p.start,end:p.end,days:[...p.days]}:blankRow());
  active.value=draft.value.rows.length-1;
}
function remove(){draft.value.rows.splice(active.value,1);active.value=Math.max(0,Math.min(active.value,draft.value.rows.length-1));}
function toggleDay(day:number){row.value.days=row.value.days.includes(day)?row.value.days.filter(n=>n!==day):[...row.value.days,day].sort((a,b)=>a-b);}
async function focusReserve(){advanced.value=true;await nextTick();reserveInput.value?.focus();reserveInput.value?.scrollIntoView({block:'nearest'});}
defineExpose({focusReserve});
const chart=computed(()=>{
  const days=weekdays.map((_,i)=>draft.value.rows.filter(r=>r.days.includes(i+1)&&r.start&&r.end>r.start)
    .map(r=>({start:clockMinutes(r.start),end:clockMinutes(r.end)})));
  const intervals=days.flat();
  const total=intervals.reduce((n,r)=>n+r.end-r.start,0), count=days.filter(d=>d.length).length;
  const left=intervals.length?Math.max(0,Math.floor((Math.min(...intervals.map(r=>r.start))-30)/120)*120):480;
  const right=intervals.length?Math.min(1440,Math.ceil((Math.max(...intervals.map(r=>r.end))+30)/120)*120):1320;
  const [value,...unit]=durationLabel(total).split(' ');
  return {days,total,count,left,right,value,unit:unit.join(' ')};
});
</script>
<template>
  <div class="ct-week">
    <div class="ct-week-grid">
      <section class="ct-editor" aria-label="编辑每周空闲时间">
        <h3>常用时段</h3>
        <p v-if="suggested" class="ct-note">已从聊天中填入你提到的空闲时段，请核对后保存。</p>
        <p v-else-if="firstUse" class="ct-note">先点一个常用时段，再按自己的作息微调。</p>
        <div class="ct-presets">
          <button v-for="(p,i) in presets" :key="p.name" type="button" :aria-pressed="matches(row,p)" @click="usePreset(p)">
            <component :is="icons[i]" :size="17"/><strong>{{p.name}}</strong><small>{{p.start}}–{{p.end}}</small>
          </button>
        </div>
        <template v-for="(other,i) in draft.rows" :key="i">
          <button v-if="i!==active" type="button" class="ct-other" @click="active=i">
            <Clock3 :size="15"/>{{dayLabel(other.days)}}　{{other.start}}–{{other.end}}<span>编辑</span>
          </button>
        </template>
        <template v-if="row">
          <div class="ct-repeat-heading"><h3>重复日期</h3><button type="button" class="ct-remove" @click="remove"><Trash2 :size="14"/>移除此时段</button></div>
          <div class="ct-days" role="group" aria-label="重复日期">
            <button v-for="(w,i) in weekdays" :key="w" type="button" :aria-label="w" :aria-pressed="row.days.includes(i+1)" @click="toggleDay(i+1)">
              <Check v-if="row.days.includes(i+1)" :size="12"/>{{w}}
            </button>
          </div>
          <div class="ct-clocks">
            <label>开始时间<input v-model="row.start" data-action="time" type="time" step="60" required></label>
            <ArrowRight :size="17" aria-hidden="true"/>
            <label>结束时间<input v-model="row.end" data-action="time" type="time" step="60" required></label>
          </div>
        </template>
        <p v-if="error && (draft.rows.length>1 || row?.start || row?.end || row?.days.length || advanced)" class="ct-error" role="alert">{{error}}</p>
        <button type="button" class="ct-link ct-add" @click="add"><Plus :size="15"/>添加另一个时段</button>
      </section>
      <aside class="ct-week-card" aria-label="每周可用时间">
        <h4>每周可用</h4>
        <div class="ct-capacity" aria-live="polite">
          <b>{{error?'—':chart.value}}</b><span v-if="!error">{{chart.unit}}</span><small>{{error?'待完善':'覆盖 '+chart.count+' 天'}}</small>
        </div>
        <div class="ct-week-axis" aria-hidden="true"><span></span><div><span>{{clockLabel(chart.left)}}</span><span>{{clockLabel((chart.left+chart.right)/2)}}</span><span>{{clockLabel(chart.right)}}</span></div></div>
        <div v-for="(intervals,i) in chart.days" :key="i" class="ct-week-line" :aria-label="weekdays[i]+' '+(intervals.map(r=>clockLabel(r.start)+'–'+clockLabel(r.end)).join('、')||'未设置')">
          <span>{{weekdays[i]}}</span><div><i v-for="(r,j) in intervals" :key="j" :style="{left:(r.start-chart.left)/(chart.right-chart.left)*100+'%',width:(r.end-r.start)/(chart.right-chart.left)*100+'%'}"/></div>
        </div>
        <p class="ct-legend"><i/>可用时段</p>
      </aside>
    </div>
    <section class="ct-options">
      <button type="button" :aria-expanded="advanced" aria-controls="clock-settings" @click="advanced=!advanced"><SlidersHorizontal :size="17"/><strong>排程设置</strong><span>自动安排{{draft.automatic?'已开启':'已关闭'}} · 休息 {{draft.gap}} 分钟</span><ChevronDown :size="16"/></button>
      <div v-if="advanced" id="clock-settings">
        <div class="ct-numbers">
          <label>单段最长（分钟）<NumberStepper><input v-model.number="draft.block" data-action="number" type="number" min="5" max="1440" required></NumberStepper></label>
          <label>段间休息（分钟）<NumberStepper><input v-model.number="draft.gap" data-action="number" type="number" min="0" max="180" required></NumberStepper></label>
          <label>未估时任务预留（分钟）<NumberStepper><input ref="reserveInput" v-model.number="draft.reserve" data-action="number" type="number" min="1" max="1440" placeholder="可选"></NumberStepper></label>
        </div>
        <label class="ct-auto"><input v-model="draft.automatic" data-action="check" type="checkbox"><span><strong>自动安排学习时间</strong><small>开启并保存后，系统会为今天起已有和新保存的待排任务安排时间。预留时长仅用于日历。</small></span></label>
      </div>
    </section>
  </div>
</template>
