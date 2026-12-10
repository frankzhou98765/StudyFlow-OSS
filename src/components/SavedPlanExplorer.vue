<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,useId,watch} from 'vue';
import {ArrowRight,CalendarDays,CalendarRange,Route,X} from 'lucide-vue-next';
import {beijingNow} from '../calendar';
import {showSurface,dismissSurface} from '../disclosureMotion';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {useTaskFocus} from '../composables/useTaskFocus';
import {proposalDate,type LearningProposal} from '../learningProposal';
import LearningWeekCalendar from './LearningWeekCalendar.vue';
import '../styles/plan-explorer.css';

type Tab='route'|'week';
const props=defineProps<{data:LearningProposal;setId:string;goalId:string|null;initialTab:Tab;hasWeek:boolean}>();
const emit=defineEmits<{close:[]}>();
const dialog=ref<HTMLDialogElement|null>(null),detail=ref<HTMLElement|null>(null),id=useId();
const workspace=useLearningWorkspace(),focus=useTaskFocus();
const suspended=computed(()=>!!workspace.modal.value||focus.open.value);
const tab=ref<Tab>(props.hasWeek?props.initialTab:'route');
const today=beijingNow().day;
const dated=computed(()=>!props.data.undated_route);
const phases=computed(()=>props.data.stages.map(stage=>{
 const parts=stage.name.match(/^(.+?)[：:]\s*(.+)$/u);
 return {...stage,label:parts?.[1]||stage.name,title:parts?.[2]||stage.name,
  start:proposalDate(props.data.goal.start_date,stage.start_day),end:proposalDate(props.data.goal.start_date,stage.end_day)};
}));
const current=computed(()=>dated.value?phases.value.findIndex(p=>p.start<=today&&today<=p.end):-1);
const selected=ref(Math.max(0,current.value));
const phase=computed(()=>phases.value[selected.value]);
const subjects=computed(()=>(phase.value?.modules||[]).map(i=>props.data.modules[i]?.name).filter(Boolean));
const paths=computed(()=>props.data.paths?.filter(p=>p.stage===selected.value&&p.topics.length)||[]);
const focusLines=computed(()=> (phase.value?.focus||'').split(/[；;\n]+/u).map(text=>text.trim()).filter(Boolean).map(text=>{
 const names=subjects.value.filter(name=>text.includes(name));
 return {text,label:names.length===1?names[0]:''};
}));
const themes=computed(()=>props.data.granularity==='week'?props.data.week_themes?.filter(w=>!phase.value||w.start>=phase.value.start&&w.start<=phase.value.end):[]);
const weekDate=ref(today<props.data.goal.start_date?props.data.goal.start_date:today>props.data.goal.end_date?props.data.goal.end_date:today);
const dotted=(date:string)=>date.replaceAll('-','.');
function syncDialog(){
 if(suspended.value)dialog.value?.close();
 else if(dialog.value&&!dialog.value.open)showSurface(dialog.value,false);
}
function closeExplorer(){dismissSurface(dialog.value,()=>emit('close'),false);}
onMounted(syncDialog);
watch(suspended,syncDialog,{flush:'post'});
onBeforeUnmount(()=>dialog.value?.close());
watch(selected,()=>{if(detail.value)detail.value.scrollTop=0;},{flush:'post'});
function setTab(value:Tab,moveFocus=false){
 tab.value=value;
 if(moveFocus)void nextTick(()=>document.getElementById(id+'-'+value)?.focus({preventScroll:true}));
}
function navigateTabs(event:KeyboardEvent){
 if(!props.hasWeek||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
 event.preventDefault();
 setTab(event.key==='Home'?'route':event.key==='End'?'week':tab.value==='route'?'week':'route',true);
}
function firstWeek(){
 if(phase.value)weekDate.value=phase.value.start;
 setTab('week',true);
}
function dismissBackdrop(event:MouseEvent){
 if(event.target!==dialog.value||!dialog.value)return;
 const r=dialog.value.getBoundingClientRect();
 if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeExplorer();
}
</script>
<template>
 <Teleport to="body"><dialog ref="dialog" class="plan-explorer" :aria-labelledby="id+'-title'" @cancel.prevent="closeExplorer" @click="dismissBackdrop">
  <header class="explorer-header"><span class="explorer-emblem"><Route :size="23" aria-hidden="true"/></span>
   <div><h2 :id="id+'-title'">{{hasWeek?'路线与周任务':'完整路线'}}</h2><p :title="data.goal.title">{{data.goal.title}}</p></div>
   <button type="button" class="explorer-close" aria-label="关闭" autofocus @click="closeExplorer"><X :size="18"/></button>
  </header>
  <div class="explorer-nav"><div role="tablist" aria-label="学习计划视图" @keydown="navigateTabs">
   <button :id="id+'-route'" role="tab" :aria-selected="tab==='route'" :tabindex="tab==='route'?0:-1" :aria-controls="id+'-body'" @click="setTab('route')"><Route :size="16"/>阶段路线</button>
   <button v-if="hasWeek" :id="id+'-week'" role="tab" :aria-selected="tab==='week'" :tabindex="tab==='week'?0:-1" :aria-controls="id+'-body'" @click="setTab('week')"><CalendarDays :size="16"/>每周任务</button>
  </div><small v-if="dated">{{dotted(data.goal.start_date)}} — {{dotted(data.goal.end_date)}}</small></div>
  <section :id="id+'-body'" role="tabpanel" :aria-labelledby="id+'-'+tab" class="explorer-panel" tabindex="0">
   <div v-if="tab==='route'&&phase" class="explorer-route">
    <nav class="explorer-phases" aria-label="阶段目录"><h3>阶段目录 <span>{{phases.length}}</span></h3>
     <button v-for="(p,i) in phases" :key="i" :aria-pressed="selected===i" @click="selected=i"><span class="phase-number">{{i+1}}</span><span><b>{{p.label}}</b><small v-if="dated">{{dotted(p.start.slice(5))}} – {{dotted(p.end.slice(5))}}</small></span></button>
    </nav>
    <label class="explorer-phase-select">阶段目录<select v-model.number="selected"><option v-for="(p,i) in phases" :key="i" :value="i">第 {{i+1}} 阶段 · {{p.label}}</option></select></label>
    <article ref="detail" class="explorer-phase-detail">
     <p class="explorer-phase-index">第 {{selected+1}} 阶段 <span v-if="current===selected">● 当前阶段</span></p>
     <h3>{{phase.title}}</h3><p v-if="dated" class="explorer-dates"><CalendarRange :size="15"/>{{dotted(phase.start)}} — {{dotted(phase.end)}}</p>
     <h4 v-if="focusLines.length">阶段重点</h4>
     <div v-for="(line,i) in focusLines" :key="i" class="explorer-focus-line"><b v-if="line.label&&focusLines.length>1">{{line.label}}</b><span>{{line.text}}</span></div>
     <dl v-if="paths.length" class="explorer-topics"><template v-for="path in paths" :key="path.module"><dt>{{data.modules[path.module]?.name}}</dt><dd>{{path.topics.join(' → ')}}</dd></template></dl>
     <p v-else-if="subjects.length&&!focusLines.some(l=>l.label)" class="explorer-subjects">{{subjects.join(' · ')}}</p>
     <ul v-if="themes?.length"><li v-for="w in themes" :key="w.start">{{w.start}} · {{w.theme}}</li></ul>
     <button v-if="hasWeek&&dated" type="button" class="explorer-jump" @click="firstWeek">查看阶段首周<ArrowRight :size="15"/></button>
    </article>
   </div>
   <p v-else-if="tab==='route'" class="explorer-note">{{data.explanation||data.goal.outcome||'暂无阶段路线'}}</p>
   <LearningWeekCalendar v-else :data="data" :set-id="setId" :goal-id="goalId" :agenda="!!goalId" :explorer="!!goalId" :initial-date="weekDate" @summary="weekDate=$event.date"/>
  </section>
 </dialog></Teleport>
</template>
