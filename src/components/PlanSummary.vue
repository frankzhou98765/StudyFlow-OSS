<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,useId} from 'vue';
import {CalendarDays,ChartNoAxesCombined,HelpCircle,History} from 'lucide-vue-next';
import {availabilityLabel} from '../availability';
import ReadingDrawer from './ReadingDrawer.vue';
import HelpNote from './HelpNote.vue';
import {currentPlanStage} from '../studyPlan';
import type {PlanOverview} from '../planQueries';
import type {State} from '../types';

const props=defineProps<{ledger:State|PlanOverview;versionPage?:boolean}>();
const helpId=useId()+'-plan-summary-help',helpButton=ref<HTMLButtonElement|null>(null),helpPanel=ref<HTMLElement|null>(null);
const helpPosition=ref({left:'12px',top:'12px'});
function placeHelp(){
  const panel=helpPanel.value,button=helpButton.value;if(!panel?.matches(':popover-open')||!button)return;
  const anchor=button.getBoundingClientRect(),box=panel.getBoundingClientRect();
  const top=anchor.bottom+box.height+8<=innerHeight-12?anchor.bottom+8:anchor.top-box.height-8;
  helpPosition.value={left:Math.max(12,Math.min(anchor.right-box.width,innerWidth-box.width-12))+'px',top:Math.max(12,Math.min(top,innerHeight-box.height-12))+'px'};
}
onMounted(()=>{window.addEventListener('resize',placeHelp);window.addEventListener('scroll',placeHelp,true);});
onUnmounted(()=>{window.removeEventListener('resize',placeHelp);window.removeEventListener('scroll',placeHelp,true);});
const stats=computed(()=>{
  const ledger=props.ledger;
  if('stats' in ledger)return ledger.stats;
  return {
    total:ledger.tasks.length,
    done:ledger.tasks.filter(task=>task.status==='done').length,
    minutes:ledger.tasks.reduce((sum,task)=>sum+task.minutes,0),
    unestimated:ledger.tasks.filter(task=>task.estimate_known===false).length,
  };
});
const percent=computed(()=>stats.value.total?Math.round(100*stats.value.done/stats.value.total):0);
const examSubjects=computed(()=>{
  const ledger=props.ledger;
  const modules=ledger.modules||[];
  if(!modules.some(m=>m.exam_subject))return [];
  const groups=new Map<string,{name:string;done:number;total:number;minutes:number}>();
  for(const module of modules){
    const parent=module.exam_subject;
    if(!parent)continue;
    const group=groups.get(parent)||{name:parent,done:0,total:0,minutes:0};
    if('module_stats' in ledger){
      const count=ledger.module_stats[module.id];
      if(count){group.done+=count.done;group.total+=count.total;group.minutes+=count.minutes;}
    }else for(const task of ledger.tasks){
      if(task.module_id===module.id){group.total++;group.done+=Number(task.status==='done');group.minutes+=task.minutes;}
    }
    groups.set(parent,group);
  }
  return [...groups.values()];
});
const currentStage=computed(()=>currentPlanStage(props.ledger)?.name);
const recentVersions=computed(()=>[...(props.ledger.versions||[])].reverse());
const activeVersion=computed(()=>recentVersions.value.find(v=>v.id===props.ledger.active_version_id)||recentVersions.value[0]);
const selectedVersion=ref('');
const viewingVersion=computed(()=>recentVersions.value.find(v=>v.id===selectedVersion.value)||activeVersion.value);
</script>

<template>
  <aside class="plan-summary-rail panel" aria-label="计划概览">
    <header class="plan-summary-heading">
      <h2>已生成任务进度</h2>
      <button ref="helpButton" type="button" class="plan-summary-help" :popovertarget="helpId" aria-label="进度统计说明" title="进度统计说明"><HelpCircle :size="16" aria-hidden="true"/></button>
    </header>
    <div :id="helpId" ref="helpPanel" popover="auto" class="plan-summary-help-panel" role="note" aria-label="进度统计说明" :style="helpPosition" @toggle="placeHelp">
      <h3>进度怎么计算？</h3>
      <p>这里统计整个计划中已生成的任务，完成率为已完成数除以总数。</p>
      <p>跨天任务只计一次：同一任务分到多天学习，仍算 1 项。</p>
    </div>
    <div class="plan-completion">
      <strong>{{ percent }}<small>%</small></strong>
      <span>已完成 {{ stats.done }} / {{ stats.total }} 项</span>
    </div>
    <div class="plan-progress-track" role="progressbar" aria-label="任务完成率" :aria-valuenow="percent">
      <span :style="{width:percent+'%'}"/>
    </div>
    <dl class="plan-summary-figures">
      <div :class="{'plan-variable-availability':ledger.goal.weekday_minutes}">
        <dt>{{ ledger.goal.weekday_minutes ? '可用时间参考' : '每日可用' }}<HelpNote v-if="ledger.goal.weekday_minutes" label="可用时间参考说明"><p>这里显示你按星期设置的学习时间。当天能安排的时长取决于对应星期的设置。</p></HelpNote></dt>
        <dd v-if="ledger.goal.weekday_minutes" class="plan-figure-detail">{{ availabilityLabel(ledger.goal) }}</dd>
        <dd v-else>{{ ledger.goal.daily_minutes }}<small> 分钟</small></dd>
      </div>
      <div><dt>已安排投入</dt><dd v-if="stats.unestimated" class="plan-figure-detail">含未估时任务</dd><dd v-else>{{ stats.minutes.toLocaleString('zh-CN') }}<small> 分钟</small></dd></div>
    </dl>
    <dl class="plan-facts plan-summary-facts">
      <div><dt>{{ ledger.goal.expected_completion_date?'预计完成':'目标日期' }}</dt><dd>{{ ledger.goal.expected_completion_date || ledger.goal.end_date || '待定' }}</dd></div>
      <div class="plan-current-stage"><dt>当前阶段</dt><dd>{{ currentStage || (stats.total && stats.done===stats.total ? '已完成' : '待安排') }}</dd></div>
    </dl>
    <dl v-if="examSubjects.length" class="plan-facts" aria-label="考试科目进度">
      <div v-for="s in examSubjects" :key="s.name"><dt>{{ s.name }}</dt><dd>{{ s.done }} / {{ s.total }} 项 · {{ s.minutes }} 分钟</dd></div>
    </dl>
    <nav class="plan-summary-links" aria-label="计划快捷入口">
      <RouterLink aria-label="查看学习日历" title="学习日历" :to="{path:'/calendar',query:{set:ledger.goal.study_set_id,date:ledger.today,view:'day'}}"><CalendarDays :size="14" aria-hidden="true"/><span>日历</span></RouterLink>
      <RouterLink aria-label="查看学习统计" title="学习统计" :to="{name:'study-stats',params:{setId:ledger.goal.study_set_id},query:{goal:ledger.goal.id}}"><ChartNoAxesCombined :size="14" aria-hidden="true"/><span>统计</span></RouterLink>
      <ReadingDrawer v-if="!versionPage" :key="ledger.goal.id" title="计划版本记录" label="查看计划版本" :icon="History">
        <template #trigger>版本</template>
        <template #default="{close}">
          <div class="version-drawer-list"><button v-for="version in recentVersions" :key="version.id" type="button" :aria-pressed="viewingVersion?.id===version.id" @click="selectedVersion=version.id"><strong>V{{ version.number }}{{ version.id===activeVersion?.id?' · 当前使用':'' }}</strong><span>{{ version.reason }}</span></button></div>
          <p v-if="viewingVersion">每天 {{ viewingVersion.daily_minutes }} 分钟 · 期限 {{ viewingVersion.end_date }}</p><p v-else>暂无版本记录。</p>
          <RouterLink class="button secondary" :to="{name:'study-plan',params:{setId:ledger.goal.study_set_id},query:{goal:ledger.goal.id,tool:'history'}}" @click="close">进入完整版本管理</RouterLink>
        </template>
      </ReadingDrawer>
    </nav>
  </aside>
</template>
