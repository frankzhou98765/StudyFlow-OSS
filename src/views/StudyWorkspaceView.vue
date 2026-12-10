<script setup lang="ts">

import { ref, onActivated, onDeactivated, defineAsyncComponent } from 'vue';
const NotesView=defineAsyncComponent(()=>import('./NotesView.vue'));
const DailyTasksView=defineAsyncComponent(()=>import('./DailyTasksView.vue'));
const PagedStudyPlanView=defineAsyncComponent(()=>import('./PagedStudyPlanView.vue'));
const VersionHistory=defineAsyncComponent(()=>import('../components/VersionHistory.vue'));
import LegacyView from './LegacyView.vue';
import FocusStatistics from '../components/FocusStatistics.vue';
import TaskRescheduleHost from '../components/TaskRescheduleHost.vue';
import ChatView from './ChatView.vue';
import RequirementsView from './RequirementsView.vue';
import RouteDraftView from './RouteDraftView.vue';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import {accountUser} from '../accountState';
const {page,planOverview,setId,currentGoal,statisticsGoalId,loading}=useLearningWorkspace();
const instanceSetId=setId.value, active=ref(true);
onActivated(()=>{active.value=true;});
onDeactivated(()=>{active.value=false;});
</script>
<template>
  <NotesView v-if="page==='notes'&&active" :scope-set-id="instanceSetId"/>
  <DailyTasksView v-else-if="page==='daily'&&active&&setId===instanceSetId" :key="accountUser?.id" :scope-set-id="instanceSetId"/>
  <FocusStatistics v-else-if="page==='analytics'&&active&&setId===instanceSetId&&(statisticsGoalId||loading)" :key="statisticsGoalId" :set-id="instanceSetId" :goal-id="statisticsGoalId"/>
  <ChatView v-else-if="page==='chat'&&active" :scope-set-id="instanceSetId"/>
  <RequirementsView v-else-if="page==='requirements'&&active" :scope-set-id="instanceSetId"/>
  <RouteDraftView v-else-if="page==='route'&&active" :scope-set-id="instanceSetId"/>
  <VersionHistory v-else-if="page==='history'&&active&&currentGoal?.study_set_id===instanceSetId" :key="currentGoal.id"/>
  <TaskRescheduleHost v-else-if="page==='plan'&&active" :key="instanceSetId+'-'+currentGoal?.id" :set-id="instanceSetId" mode="course">
    <PagedStudyPlanView v-if="planOverview?.goal.study_set_id===instanceSetId"/>
    <LegacyView v-else :active="active" :scope-set-id="instanceSetId"/>
  </TaskRescheduleHost>
  <LegacyView v-else-if="!['onboarding','chat','requirements','route','notes','daily'].includes(page)" :active="active" :scope-set-id="instanceSetId"/>
</template>
