<script setup lang="ts">
import { ArrowRight, CalendarDays } from 'lucide-vue-next';
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Menu, PanelRightOpen, ChevronRight, LibraryBig, Timer } from 'lucide-vue-next';
import { useTaskFocus } from '../composables/useTaskFocus';
import AppSidebar from '../components/AppSidebar.vue';
import PanelResizer from '../components/PanelResizer.vue';
import FocusWidget from '../components/FocusWidget.vue';
import AssistantPanel from '../components/AssistantPanel.vue';
import { useShellUi } from '../composables/useShellUi';
import { useFocusTrap } from '../composables/useFocusTrap';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import {accountUser,registrationOpen} from '../accountState';
import { guestLoginPath, guestRegisterPath } from '../publicEntry';
const {activeSet,inWorkspace,currentTitle,page,setId,assistantRequest}=useLearningWorkspace();
const assistantAvailable=computed(()=>inWorkspace.value&&!['chat','requirements','route'].includes(page.value));
const {isMobile,assistantOverlay,collapsed,assistantOpen,mobileNav,toggleNav,toggleAssistant,openAssistant,closeAssistant,overlayAssistant,leftWidth,rightWidth,leftMax,rightMax,leftExpand,panelStyle,resizeLeft,resizeRight,saveWidths,resizing,transitioning,dragging,cancelResize,docked}=useShellUi(assistantAvailable);
const route=useRoute(),router=useRouter();
const props=defineProps<{settingsOpen:boolean}>();
let settingsOrigin:string|undefined, reopenDrawer=false, focusAvatarOnOpen=false;
async function enterSettings(section:string){
  settingsOrigin=route.path;reopenDrawer=mobileNav.value;mobileNav.value=false;
  await router.push({path:route.path,query:{...route.query,settings:section},hash:route.hash,state:{settingsOverlay:true}});
}
watch(()=>props.settingsOpen,async open=>{
  if(open||!settingsOrigin)return;
  const restored=route.path===settingsOrigin;settingsOrigin=undefined;
  if(!restored)return;
  if(isMobile.value&&reopenDrawer){focusAvatarOnOpen=true;mobileNav.value=true;return;}
  await nextTick();sidebar.value?.querySelector<HTMLButtonElement>('.user-toggle')?.focus({preventScroll:true});
});
const focus=useTaskFocus();
const {session:focusSession,status:focusStatus,countdown:focusCountdown,label:focusLabel}=focus;
const sidebar=ref<HTMLElement|null>(null),assistant=ref<HTMLElement|null>(null),assistantToggle=ref<HTMLButtonElement|null>(null);
const showAssistant=computed(()=>assistantAvailable.value&&assistantOpen.value);
const assistantMounted=ref(showAssistant.value);
watch(showAssistant,value=>{
  if(value)assistantMounted.value=true;
  else if(assistant.value?.contains(document.activeElement)||document.activeElement?.getAttribute('aria-controls')==='study-assistant')assistantToggle.value?.focus({preventScroll:true});
});
watch(setId,()=>{assistantMounted.value=showAssistant.value;});
const assistantDialog=computed(()=>assistantOverlay.value&&showAssistant.value);
const blocked=computed(()=>mobileNav.value||assistantDialog.value);
useFocusTrap(mobileNav,sidebar,()=>{
  const picker=sidebar.value?.querySelector<HTMLElement>('[popover]:popover-open');
  if(picker){picker.hidePopover();sidebar.value?.querySelector<HTMLButtonElement>(`[aria-controls="${picker.id}"]`)?.focus();}
  else mobileNav.value=false;
},()=>{
  if(!focusAvatarOnOpen)return null;
  focusAvatarOnOpen=false;return sidebar.value?.querySelector<HTMLButtonElement>('.user-toggle')||null;
});
useFocusTrap(assistantDialog,assistant,closeAssistant);
watch(()=>route.path,()=>{mobileNav.value=false;overlayAssistant.value=false;});
watch(assistantRequest,request=>{if(request?.setId===setId.value)openAssistant();},{flush:'post'});
</script>
<template>
  <div :class="['v2-shell',{'left-collapsed':collapsed,'right-open':showAssistant&&!assistantOverlay,'chat-workspace':page==='chat','panels-resizing':resizing,'panels-transitioning':transitioning}]" :style="panelStyle">
    <a data-action="jump" href="#workspace-content" class="skip-link action-embedded">跳到主要内容</a>
    <div v-if="blocked" class="drawer-backdrop" @click="mobileNav=false;overlayAssistant=false"/>
    <aside id="app-sidebar" ref="sidebar" :class="['v2-sidebar',{'mobile-open':mobileNav}]" :role="isMobile&&mobileNav?'dialog':undefined" :aria-modal="isMobile&&mobileNav?true:undefined" aria-label="学习导航" :inert="(isMobile&&!mobileNav)||assistantDialog"><AppSidebar :collapsed="collapsed" :mobile="isMobile" @toggle="toggleNav" @navigated="mobileNav=false" @settings="enterSettings"/></aside>
    <div class="v2-center" :inert="blocked">
      <header class="v2-topbar">
        <div class="v2-breadcrumb"><button v-if="isMobile" class="icon-button" aria-label="打开导航" aria-controls="app-sidebar" :aria-expanded="mobileNav" @click="toggleNav"><Menu :size="20"/></button><LibraryBig v-else :size="16"/><RouterLink data-action="nav" class="action-control action-link" v-if="inWorkspace" to="/sets">我的学习集<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink><ChevronRight v-if="inWorkspace" :size="13"/><span v-if="inWorkspace" class="breadcrumb-set" :title="activeSet?.name">{{ activeSet?.name }}</span><ChevronRight v-if="inWorkspace" :size="13"/><strong><span v-if="page==='chat'" id="chat-topic-slot"/><span v-if="page==='notes'" id="note-breadcrumb-slot"/><span>{{ currentTitle }}</span></strong></div>
        <div class="v2-topbar-actions">
          <RouterLink v-if="page==='sets'" to="/calendar" class="sets-calendar-link" aria-label="打开学习日历"><CalendarDays :size="16"/>学习日历</RouterLink>
          <button v-if="focusSession" :class="['focus-trigger',{'needs-review':focusStatus==='review'}]" aria-label="打开任务番茄钟" @click="focus.show"><Timer :size="15"/><span>{{ focusStatus==='review'?'待确认':focusStatus==='finished'?'本轮结束':focusCountdown }}</span><small>{{ focusLabel }}</small></button>
          <div v-if="page==='chat'" id="chat-toolbar-slot"/>
          <button v-if="inWorkspace&&!['chat','requirements','route'].includes(page)" ref="assistantToggle" class="button secondary assistant-toggle" aria-controls="study-assistant" :aria-expanded="showAssistant" :aria-label="showAssistant?'收起 AI 助手':'展开 AI 助手'" @click="toggleAssistant"><PanelRightOpen :size="16"/><span>AI 助手</span></button>
        </div>
      </header>
      <div v-if="accountUser?.kind==='guest'" class="guest-banner" role="status"><span>游客体验 · AI 演示 · 24小时未使用后清理</span><div class="guest-banner-actions"><RouterLink data-action="nav" :to="guestLoginPath(route.fullPath)" class="guest-login-link action-control action-link">登录已有账号<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink><RouterLink data-action="nav" class="action-control action-link" v-if="registrationOpen" :to="guestRegisterPath(route.fullPath)">注册并保留学习记录<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink></div></div>
      <main id="workspace-content" class="v2-content" tabindex="-1"><slot/></main>
    </div>
    <div v-if="docked" :class="['assistant-dock',{'assistant-dock-closed':!showAssistant}]">
      <aside v-if="assistantMounted" id="study-assistant" ref="assistant" class="v2-assistant assistant-surface" role="complementary" aria-label="知序 AI 助手" :aria-hidden="!showAssistant" :inert="!showAssistant"><AssistantPanel :key="setId" @close="closeAssistant" @action="overlayAssistant=false"/></aside>
    </div>
    <aside v-else-if="showAssistant" id="study-assistant" ref="assistant" class="v2-assistant assistant-drawer" role="dialog" aria-modal="true" aria-label="知序 AI 助手"><AssistantPanel :key="setId" @close="closeAssistant" @action="overlayAssistant=false"/></aside>
    <PanelResizer v-if="!isMobile" side="left" :style="{left:(leftWidth-4)+'px'}" :value="leftWidth" :min="68" :max="leftMax" :expanded-min="leftExpand" :expanded-floor="196" controls="app-sidebar" label="左侧栏宽度" @resize="resizeLeft" @commit="saveWidths" @cancel="cancelResize" @dragging="dragging"/>
    <PanelResizer v-if="docked&&showAssistant" side="right" :style="{right:(rightWidth-4)+'px'}" :value="rightWidth" :min="0" :max="rightMax" :expanded-min="280" :expanded-floor="280" controls="study-assistant" label="AI 助手宽度" @resize="resizeRight" @commit="saveWidths" @cancel="cancelResize" @dragging="dragging"/>
    <FocusWidget v-if="isMobile&&!blocked" variant="mobile"/>
  </div>
</template>
<style scoped>.guest-banner{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap;padding:10px 24px;border-bottom:1px solid var(--border);background:var(--surface);color:var(--muted);font-size:12px;line-height:1.8}.guest-banner-actions{display:flex;align-items:center;gap:10px 16px;flex-wrap:wrap}.guest-banner a{color:var(--text);white-space:nowrap}.guest-banner .guest-login-link{display:inline-flex;align-items:center;justify-content:center;min-height:34px;padding:5px 12px;border-radius:7px;background:var(--accent-action);color:var(--action-text);font-weight:500}.guest-login-link:hover{background:var(--accent-hover)}@media(max-width:767px){.guest-banner{padding:10px 18px;font-size:11px}.guest-banner-actions>a{min-height:36px;display:inline-flex;align-items:center}}</style>
