<script setup lang="ts">
import { ArrowRight, RefreshCw } from 'lucide-vue-next';
import { LoaderCircle, Info } from 'lucide-vue-next';
import { computed, defineAsyncComponent, watch } from 'vue';
import {accountUser} from './accountState';
import {useRoute} from 'vue-router';
const SettingsCenter=defineAsyncComponent(()=>import('./Workspace.vue'));
const route=useRoute();
const settingsOpen=computed(()=>route.name==='settings'||typeof route.query.settings==='string');
import AppShell from './layouts/AppShell.vue';
import AppDialogs from './components/AppDialogs.vue';
import TaskFocusDialog from './components/TaskFocusDialog.vue';
import ReminderCenter from './components/ReminderCenter.vue';
import ReminderToast from './components/ReminderToast.vue';
import { provideReminders } from './composables/useReminders';
import { provideTaskFocus } from './composables/useTaskFocus';
import { provideLearningWorkspace } from './composables/useLearningWorkspace';
import { provideConversations } from './composables/useConversations';
const workspace=provideLearningWorkspace();
const conversations=provideConversations(workspace);
watch(workspace.assistantRequest,async request=>{
  if(request&&workspace.setId.value===request.setId)await conversations.get(request.setId).openAdjustment(request.goalId,request.message);
});
const {loading,loadError,load,setId}=workspace;
const openingWorkspace=computed(()=>loading.value&&workspace.page.value!=='analytics');
const focus=provideTaskFocus(workspace);
const {open:reminderOpen}=provideReminders(focus);
const {open:focusOpen}=focus;
</script>
<template>
  <AppShell :settings-open="settingsOpen" :inert="(settingsOpen&&!loading&&!loadError)||focusOpen||reminderOpen">
    <div v-if="openingWorkspace" class="loading-screen"><LoaderCircle class="spin" :size="28"/><p>正在打开学习空间…</p></div>
    <div v-else-if="loadError" class="empty-state" role="alert"><Info :size="30"/><h1>暂时无法打开学习空间</h1><p>{{ loadError }}</p><div class="set-actions"><button data-action="load" v-action-pending="loading" class="button secondary action-control action-outline" @click="load"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新加载</button><RouterLink data-action="nav" class="button primary action-control action-link" to="/sets">返回我的学习集<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink></div></div>
    <RouterView v-slot="{Component}"><KeepAlive :max="8"><component :is="Component" v-if="!openingWorkspace&&!loadError" :key="setId||String($route.name||'global')"/></KeepAlive></RouterView>
  </AppShell>
  <SettingsCenter v-if="settingsOpen && !loading && !loadError" :key="accountUser?.id||'local'"/>
  <AppDialogs/>
  <TaskFocusDialog/>
  <ReminderCenter/>
  <ReminderToast v-if="!focusOpen"/>
</template>
