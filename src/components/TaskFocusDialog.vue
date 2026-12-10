<script setup lang="ts">
import ActionSurface from './ActionSurface.vue';
import { computed, nextTick, onUnmounted, ref, watch } from 'vue';
import { ArrowUpRight, ChartNoAxesCombined, Check, ChevronRight, Coffee, Layers2, LibraryBig, Minus, Pause, Play, Plus, Settings, Square, X } from 'lucide-vue-next';
import { useTaskFocus } from '../composables/useTaskFocus';
import { useFocusTrap } from '../composables/useFocusTrap';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { focusClock, focusDuration, timerColors, type TimerConfig, type TimerPreset, type FocusTarget } from '../focus';
import { subjectTone } from '../focusStatistics';
import FocusTaskPicker from './FocusTaskPicker.vue';
import TimerConfigFields from './TimerConfigFields.vue';
import TimerRecordReview from './TimerRecordReview.vue';
const f=useTaskFocus();
const {open,target,session,choosing,preparing,busy,error,syncError,info,settings,status,countdown,label,elapsed,displayTitle,displayContext}=f;
const prefs=f.preferences;
const {presets,pending,ready,error:prefError}=prefs;
const {activeSet,currentGoal,goals,sets}=useLearningWorkspace();
const page=ref<'home'|'settings'|'library'|'create'>('home'),discarding=ref(false);
const creating=ref(false),name=ref(''),draft=ref<TimerConfig>({...settings.value});
const modal=ref<HTMLElement|null>(null),heading=ref<HTMLElement|null>(null);
const popupPosition=ref<{left:string;top:string}|undefined>();
let anchor:HTMLElement|null=null,observer:ResizeObserver|undefined;
function placePopup(){
  if(!open.value||!anchor?.isConnected||innerWidth<768||!modal.value){popupPosition.value=undefined;return;}
  const trigger=anchor.getBoundingClientRect(),box=modal.value.getBoundingClientRect();
  let left=trigger.right+12;
  if(left+box.width>innerWidth-12)left=trigger.left-box.width-12;
  const top=trigger.top<innerHeight/2?trigger.bottom+8:trigger.bottom-box.height;
  popupPosition.value={left:Math.max(12,Math.min(left,innerWidth-box.width-12))+'px',top:Math.max(12,Math.min(top,innerHeight-box.height-12))+'px'};
}
watch(open,async value=>{
  anchor=value?(document.activeElement as HTMLElement|null)?.closest<HTMLElement>('.focus-widget button,.focus-trigger')||null:null;
  if(!value){popupPosition.value=undefined;page.value='home';discarding.value=false;choosing.value=false;}
  await nextTick();placePopup();
},{flush:'sync'});
watch([open,f.settingsRequested],([visible,requested])=>{if(visible&&requested&&!session.value)page.value='settings';});
watch(modal,value=>{observer?.disconnect();if(value){observer=new ResizeObserver(placePopup);observer.observe(value);}});
window.addEventListener('resize',placePopup);window.addEventListener('scroll',placePopup,true);
onUnmounted(()=>{observer?.disconnect();window.removeEventListener('resize',placePopup);window.removeEventListener('scroll',placePopup,true);});
function close(){if(!busy.value&&!creating.value)open.value=false;}
useFocusTrap(open,modal,close);
const view=computed(()=>{
  if(discarding.value)return 'discard';
  if(session.value&&!target.value&&(!choosing.value||status.value!=='finished')){
    if(status.value==='review')return 'review';
    if(status.value==='finished')return 'saved';
    return 'running';
  }
  return choosing.value?'picker':page.value;
});
const title=computed(()=>({settings:'设置',create:'新建计时器',library:'计时器库',picker:'学习归属',review:'确认本轮记录',discard:'放弃本轮记录？',home:'学习计时器',saved:'学习计时器',running:'学习计时器'})[view.value]);
watch(view,async()=>{if(open.value){await nextTick();if(modal.value)modal.value.scrollTop=0;heading.value?.focus({preventScroll:true});}});
function back(){
  if(view.value==='picker')choosing.value=false;
  else page.value=view.value==='create'?'library':'home';
}
const isRest=computed(()=>session.value?.phase==='break');
const total=computed(()=>session.value?(isRest.value?session.value.break_seconds:session.value.planned_seconds):0);
const roundView=computed(()=>['running','review','saved','discard'].includes(view.value));
const scope=computed(()=>roundView.value?session.value:target.value);
const scopeSet=computed(()=>scope.value?.set_name||activeSet.value?.name||'选择学习集');
const statsLink=computed(()=>{
  const sid=scope.value?.set_id||activeSet.value?.id||sets.value.find(s=>!s.archived)?.id;
  const gid=scope.value?.goal_id||(currentGoal.value?.study_set_id===sid?currentGoal.value?.id:null)||sets.value.find(s=>s.id===sid)?.primary_goal_id||goals.value.find(g=>g.study_set_id===sid)?.id;
  return sid?{path:'/sets/'+sid+'/stats',query:gid?{goal:gid}:{}}:{path:'/sets'};
});
const color=computed(()=>view.value==='create'?draft.value.color:roundView.value?session.value?.color||'lilac':settings.value.color);
const sage=computed(()=>['review','saved','discard'].includes(view.value));
function custom(config:TimerConfig){
  const current=settings.value;
  if(config.mode!==current.mode||config.color!==current.color||config.focus_minutes!==current.focus_minutes||config.break_minutes!==current.break_minutes)
    return prefs.update({...config,preset_id:null});
}
async function usePreset(p:TimerPreset){
  const {mode,color,focus_minutes,break_minutes,id}=p;
  if(await prefs.update({mode,color,focus_minutes,break_minutes,preset_id:id}))page.value='home';
}
function newPreset(){
  const {mode,color,focus_minutes,break_minutes}=settings.value;
  draft.value={mode,color,focus_minutes,break_minutes};name.value='';page.value='create';
}
async function create(){
  if(creating.value||!name.value.trim())return;
  creating.value=true;
  try{if(await prefs.create({...draft.value,name:name.value.trim()}))page.value='library';}finally{creating.value=false;}
}
function selected(value:FocusTarget){target.value=value;choosing.value=false;info.value='';}
</script>
<template>
  <Teleport to="body"><ActionSurface><div v-if="open" :class="['modal-backdrop','focus-backdrop',{'focus-anchored':!!popupPosition}]" @click.self="close">
    <section ref="modal" class="modal timer-panel" :class="{'timer-charcoal':!sage&&color==='charcoal','timer-sage':sage}" :style="{...popupPosition,'--timer-paper':sage?'#eff5eb':timerColors[color][1]}" role="dialog" aria-modal="true" aria-labelledby="timer-title">
      <header class="timer-header"><h2 id="timer-title" ref="heading" tabindex="-1">{{ title }}</h2><div>
        <template v-if="['settings','library','create','picker'].includes(view)"><button class="timer-icon" :aria-label="view==='create'?'返回计时器库':'返回计时器'" :disabled="creating" @click="back"><X :size="18"/></button></template>
        <template v-else><button class="timer-icon bare" aria-label="收起计时器" :disabled="busy" @click="close"><Minus :size="19"/></button>
          <button v-if="view==='home'" class="timer-icon" aria-label="设置" :disabled="!ready" @click="page='settings'"><Settings :size="18"/></button></template>
      </div></header>
      <p v-if="error||syncError" class="workspace-error" role="alert">{{ error||syncError }} <button v-if="syncError" @click="f.sync">同步计时</button></p>
      <p v-if="prefError&&!roundView" class="workspace-error" role="alert">{{ prefError }} <button @click="prefs.load">重新读取配置</button></p>
      <p v-if="info" class="timer-note" role="status">{{ info }}</p>
      <template v-if="view==='home'">
        <div class="timer-dial"><div class="timer-clock" :class="{'timer-clock-long':settings.focus_minutes>=100}" aria-label="设定专注时长">{{ focusClock(settings.focus_minutes*60) }}</div>
          <div class="timer-caption">{{ settings.mode==='timer'?'计时器':'番茄钟' }}<template v-if="settings.mode==='pomodoro'"><i/>休息 {{ settings.break_minutes }} 分钟</template></div></div>
        <div class="timer-quick" role="group" aria-label="快捷专注时长"><button v-for="m in [10,25,50]" :key="m" :disabled="!ready" :aria-pressed="settings.focus_minutes===m" @click="custom({...settings,focus_minutes:m})">{{ m }} 分钟</button></div>
      </template>
      <template v-if="view==='running'&&session">
        <div class="timer-running-dial"><span class="focus-state" :class="{'is-paused':status==='paused'}"><Pause v-if="status==='paused'" :size="14"/><Coffee v-else-if="isRest" :size="15"/><i v-else/>{{ label }}</span>
          <div class="timer-clock" :class="{'timer-clock-long':countdown.length>5}" role="timer" aria-label="剩余时间">{{ countdown }}</div></div>
        <div class="timer-progress" :class="{'is-paused':status==='paused'}"><i :style="{width:Math.min(100,elapsed/total*100)+'%'}"/></div>
        <div class="timer-progress-caption"><span>{{ isRest?'已休息':'已专注' }} {{ focusDuration(elapsed) }}</span><span>{{ isRest?'共':'目标' }} {{ total/60 }} 分钟</span></div>
      </template>
      <template v-if="view==='home'||view==='running'&&!isRest">
        <component :is="view==='home'?'button':'div'" class="timer-scope" :aria-label="view==='home'?'学习归属':undefined" :disabled="view==='home'&&preparing||undefined" @click="view==='home'&&(choosing=true)">
          <Layers2 :size="16"/><span>{{ scopeSet }}</span><span>/</span><b :class="subjectTone(scope?.module_index||0)"><i class="timer-dot"/>{{ scope?.module_name||(preparing?'读取中…':'选择科目') }}</b><ChevronRight v-if="view==='home'" :size="15"/></component>
        <div v-if="scope?.task_id" class="timer-task"><strong class="focus-task-title">{{ displayTitle }}</strong><small v-if="displayContext">{{ displayContext }}</small>
          <RouterLink v-if="view==='running'&&session" :to="{path:'/sets/'+session.set_id+'/plan',query:{goal:session.goal_id,task:session.task_id}}" @click="close">打开对应任务 <ArrowUpRight :size="12"/></RouterLink></div>
      </template>
      <button v-if="view==='home'" class="timer-primary timer-start" :disabled="(!target?.module_id&&!target?.task_id)||busy||preparing||!ready||pending||!!prefError" @click="f.start"><Play :size="18"/>{{ busy?'正在开始…':'开始计时' }}</button>
      <div v-else-if="view==='running'" class="timer-actions"><button class="timer-primary" :disabled="busy" @click="f.action(status==='paused'?'resume':'pause')"><Play v-if="status==='paused'" :size="16"/><Pause v-else :size="16"/>{{ (status==='paused'?'继续':'暂停')+(isRest?'休息':'计时') }}</button>
        <button class="timer-soft" :disabled="busy" @click="f.action('finish')"><Square :size="15"/>{{ isRest?'结束休息':'结束并确认' }}</button></div>
      <template v-else-if="view==='settings'"><div class="timer-form"><TimerConfigFields :config="settings" @change="custom"/></div><button class="timer-new" @click="newPreset"><Plus :size="18"/>新建计时器<ChevronRight :size="15"/></button></template>
      <template v-else-if="view==='library'"><div class="timer-presets"><div v-for="p in presets" :key="p.id" class="timer-preset" :class="{selected:p.id===settings.preset_id}">
        <span :style="{background:timerColors[p.color][1],color:p.color==='charcoal'?'white':'#20372b'}">{{ focusClock(p.focus_minutes*60) }}</span><div><strong>{{ p.name }}</strong><small>{{ p.mode==='timer'?'计时器 · 单次倒计时':'番茄钟 · 休息 '+p.break_minutes+' 分钟' }}</small></div>
        <b v-if="p.id===settings.preset_id"><Check :size="14"/>已选用</b><button v-else :disabled="pending" @click="usePreset(p)">选用</button></div></div><button class="timer-soft timer-bottom" @click="newPreset"><Plus :size="17"/>新建计时器</button></template>
      <form v-else-if="view==='create'" class="timer-create" @submit.prevent="create"><div class="timer-form"><label>名称<input v-model="name" aria-label="计时器名称" maxlength="80" required></label><TimerConfigFields :config="draft" @change="draft=$event"/></div>
        <button class="timer-primary timer-bottom" :disabled="creating||!name.trim()"><Check :size="18"/>存入计时器库</button></form>
      <FocusTaskPicker v-else-if="view==='picker'" :initial="target" @select="selected" @navigate="close"/>
      <TimerRecordReview v-else-if="view==='review'" @discard="discarding=true"/>
      <template v-else-if="view==='discard'"><p class="timer-note">放弃后，本轮不会计入专注统计。</p><div class="timer-actions timer-bottom"><button class="timer-soft" :disabled="busy" @click="discarding=false">返回确认</button><button class="timer-primary" :disabled="busy" @click="f.action('discard')">确认放弃</button></div></template>
      <template v-else-if="view==='saved'&&session"><div class="timer-saved"><span><Check :size="28"/></span><h3>{{ isRest?'休息结束':'本轮专注已保存' }}</h3>
        <p v-if="!isRest" :class="subjectTone(session.module_index||0)"><i class="timer-dot"/>{{ session.module_name||'未归属' }} · {{ focusDuration(session.focus_seconds) }} · {{ session.focus_seconds>0?1:0 }} 轮</p></div>
        <button v-if="!isRest" class="timer-primary" :disabled="busy" @click="f.action('break')"><Coffee :size="17"/>开始 {{ session.break_seconds/60 }} 分钟休息</button><button class="timer-link" :disabled="busy" @click="f.action('dismiss')">完成本轮</button></template>
      <footer v-if="['home','running','saved'].includes(view)" class="timer-footer"><RouterLink :to="statsLink" @click="close"><ChartNoAxesCombined :size="16"/>查看学习统计</RouterLink>
        <template v-if="view==='home'"><i/><button :disabled="!ready" @click="page='library'"><LibraryBig :size="16"/>计时器库</button></template></footer>
    </section></div></ActionSurface></Teleport>
</template>
<style src="../styles/timer-panel.css"></style>
