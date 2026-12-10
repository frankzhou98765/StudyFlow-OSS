<script setup lang="ts">
import {taskTitle} from '../taskSteps';
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { Check } from 'lucide-vue-next';
import { subjectTone } from '../focusStatistics';
import { workspaceApi, type StudySet, type GoalItem } from '../workspaceApi';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import type { State } from '../types';
import type {Task} from '../types';
import type { FocusTarget } from '../focus';
const props=defineProps<{initial:FocusTarget|null}>();
const emit=defineEmits<{select:[value:FocusTarget];navigate:[]}>();
const workspace=useLearningWorkspace();
const sets=ref<StudySet[]>([]),goals=ref<GoalItem[]>([]),states=ref<State[]>([]);
const setId=ref(''),subjectKey=ref(''),taskId=ref(''),loading=ref(true),error=ref('');
const availableGoals=computed(()=>goals.value.filter(goal=>goal.study_set_id===setId.value));
const subjects=computed(()=>{
  const items=states.value.flatMap(state=>(state.modules?.length?state.modules:[{id:'goal:'+state.goal.id,name:state.goal.subject||state.goal.title}])
    .map((module,index)=>({key:JSON.stringify([state.goal.id,module.id]),module,index,state})));
  return items.map(item=>({...item,label:items.some(other=>other.key!==item.key&&other.module.name===item.module.name)?`${item.module.name}（${item.state.goal.title}）`:item.module.name}));
});
const selected=computed(()=>subjects.value.find(item=>item.key===subjectKey.value));
const availableTasks=computed(()=>selected.value?.state.tasks.filter(t=>t.status!=='done'&&(t.module_id===selected.value!.module.id||!selected.value!.state.modules?.length))
  .sort((a,b)=>(a.date||'9999').localeCompare(b.date||'9999'))||[]);
let generation=0;
async function loadTasks(){
  const current=++generation,sid=setId.value,owners=[...availableGoals.value];
  states.value=[];subjectKey.value='';taskId.value='';error.value='';
  if(!owners.length){loading.value=false;return;}
  loading.value=true;
  try{
    const result=await Promise.all(owners.map(goal=>workspaceApi<State>(`/goals/${goal.id}/state`)));
    if(current!==generation||setId.value!==sid)return;
    if(result.some((state,index)=>state.goal.id!==owners[index].id||state.goal.study_set_id!==sid))throw new Error('任务所属学习集已变化，请重新选择。');
    states.value=result;
    const initial=props.initial?.set_id===sid?props.initial:null;
    const preferred=subjects.value.find(s=>s.state.goal.id===initial?.goal_id&&s.module.id===initial?.module_id);
    if(preferred){subjectKey.value=preferred.key;taskId.value=availableTasks.value.find(t=>t.id===initial?.task_id)?.id||'';}
  }catch(e){if(current===generation)error.value=(e as Error).message;}
  finally{if(current===generation)loading.value=false;}
}
function chooseSet(){
  void loadTasks();
}
function taskContext(task:Task){return [task.subject||selected.value?.module.name,task.date,...(selected.value?.state.allocations||[]).filter(a=>a.task_id===task.id&&a.start_time&&a.end_time).map(a=>a.start_time+'–'+a.end_time)].filter(Boolean).join(' · ');}
function chooseTask(){
  const subject=selected.value,task=availableTasks.value.find(task=>task.id===taskId.value),group=sets.value.find(set=>set.id===setId.value);
  if(group&&subject&&(!taskId.value||task))emit('select',{goal_id:subject.state.goal.id,set_id:setId.value,task_id:task?.id,module_id:subject.module.id,module_name:subject.module.name,module_index:subject.index,course_node_id:task?.course_node_id||undefined,title:task?taskTitle(task):subject.module.name,context:task?taskContext(task):undefined,set_name:group.name});
}
async function load(){
  const current=++generation;loading.value=true;error.value='';states.value=[];subjectKey.value='';taskId.value='';
  try{
    const [groups,records]=await Promise.all([workspaceApi<StudySet[]>('/study-sets?sort=recent&archived=false'),workspaceApi<GoalItem[]>('/goals')]);
    if(current!==generation)return;
    sets.value=groups.filter(group=>!group.archived);goals.value=records;
    setId.value=sets.value.find(group=>group.id===(props.initial?.set_id||workspace.activeSet.value?.id))?.id||sets.value[0]?.id||'';
    chooseSet();
  }catch(e){if(current===generation){error.value=(e as Error).message;loading.value=false;}}
}
onMounted(load);onUnmounted(()=>{++generation;});
</script>
<template>
  <div class="focus-task-picker">
    <p v-if="error" class="workspace-error" role="alert">{{ error }} <button type="button" class="text-link" @click="load">重新加载任务</button></p>
    <template v-if="sets.length">
      <label>学习集<select v-model="setId" @change="chooseSet"><option v-for="set in sets" :key="set.id" :value="set.id">{{ set.name }}</option></select></label>
      <fieldset v-if="availableGoals.length"><legend>学习科目</legend><div class="timer-subjects">
        <button v-for="subject in subjects" :key="subject.key" type="button" :class="subjectTone(subject.index)" :aria-pressed="subjectKey===subject.key" @click="subjectKey=subject.key;taskId=''"><i class="timer-dot"/>{{ subject.label }}<Check v-if="subjectKey===subject.key" :size="15"/></button>
      </div></fieldset>
      <label v-if="availableGoals.length">关联任务（可选）<select v-model="taskId" :disabled="loading||!selected||!availableTasks.length"><option value="">{{ loading?'正在读取任务…':'仅按科目计时' }}</option><option v-for="task in availableTasks" :key="task.id" :value="task.id">{{ taskTitle(task) }} · {{ taskContext(task) }}</option></select></label>
      <p v-if="!loading&&!error&&!availableGoals.length" class="focus-hint">这个学习集还没有计划。<RouterLink :to="`/sets/${setId}/plan?tool=create`" @click="emit('navigate')">先建立学习计划 ↗</RouterLink></p>
    </template>
    <p v-else-if="loading" class="focus-hint">正在读取学习集…</p>
    <p v-else-if="!error" class="focus-hint">先创建一个学习集，再从任务开始专注。<RouterLink to="/sets?create=1" @click="emit('navigate')">创建学习集 ↗</RouterLink></p>
  </div>
  <button class="timer-primary timer-bottom" type="button" :disabled="loading||!!error||!selected" @click="chooseTask"><Check :size="18"/>确认选择</button>
</template>
