<script setup lang="ts">
import {ref} from 'vue';
import {Download,Ellipsis,SlidersHorizontal} from 'lucide-vue-next';
import {availabilityLabel} from '../availability';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {workspaceApi} from '../workspaceApi';
import type {State} from '../types';
import type {PlanOverview} from '../planQueries';

const props=defineProps<{ledger:State|PlanOverview}>();
const workspace=useLearningWorkspace(),exporting=ref(false);
async function exportPlan(){
  if(exporting.value)return;
  const ledger=props.ledger;
  exporting.value=true;
  try{
    const state='tasks' in ledger?ledger:await workspaceApi<State>(`/goals/${ledger.goal.id}/state?set_id=${ledger.goal.study_set_id}`);
    if(state.goal.id!==props.ledger.goal.id)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(state,null,2)],{type:'application/json'}));
    const link=document.createElement('a');link.href=url;link.download='learning-plan.json';link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(error){workspace.notify((error as Error).message);}
  finally{exporting.value=false;}
}
</script>
<template>
  <header class="compact-plan-heading">
    <div>
      <h1>{{ ledger.goal.title }}</h1>
      <p>{{ ledger.learning_proposal?.undated_route ? '日期待定' : ledger.goal.start_date+' — '+(ledger.goal.expected_completion_date||ledger.goal.end_date) }} · {{ availabilityLabel(ledger.goal) }}</p>
    </div>
    <div class="heading-actions">
      <button class="button secondary" :disabled="exporting" @click="exportPlan"><Download :size="15"/>导出计划</button>
      <button class="button secondary" @click="workspace.askAssistant()"><SlidersHorizontal :size="15"/>调整计划</button>
      <details class="plan-header-menu" @keydown.esc="($event.currentTarget as HTMLDetailsElement).open=false">
        <summary class="button secondary" aria-label="更多计划操作"><Ellipsis :size="16"/></summary>
        <div class="panel" @click="($event.currentTarget as HTMLElement).closest('details')!.open=false">
          <button @click="workspace.openGoal()">快捷表单</button>
          <button @click="workspace.navigate('chat')">新建计划</button>
        </div>
      </details>
    </div>
  </header>
</template>
