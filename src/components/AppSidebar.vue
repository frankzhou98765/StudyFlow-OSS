<script setup lang="ts">
import { computed, nextTick, ref, watch, onMounted, onUnmounted } from 'vue';
import { useRoute } from 'vue-router';
import { MessageCircle, Layers, House, LibraryBig, CalendarDays, ListTree, NotebookPen, ChartNoAxesCombined, PanelLeftClose, PanelLeftOpen, ChevronsUpDown, Settings, SunMoon, MessagesSquare, ShieldCheck, ChevronRight, ChevronLeft, LogOut, Check, X, LogIn, UserPlus } from 'lucide-vue-next';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import StudySetSwitcher from './StudySetSwitcher.vue';
import FocusWidget from './FocusWidget.vue';
import { theme, setTheme, themeOptions } from '../theme';
import {accountUser,accountsEnabled,registrationOpen,signOut} from '../accountState';
import { guestLoginPath, guestRegisterPath } from '../publicEntry';
const accountError=ref('');
async function logout(){try{accountError.value='';await signOut();}catch{accountError.value='退出未完成，请重试。';}}
const props=defineProps<{collapsed:boolean;mobile:boolean}>();
const emit=defineEmits<{toggle:[];navigated:[];settings:[section:string]}>();
const {activeSet,setId}=useLearningWorkspace();
const route=useRoute(), userMenu=ref(false);
const userTrigger=ref<HTMLButtonElement|null>(null),userPanel=ref<HTMLElement|null>(null);
const themeOpen=ref(false), fly=ref<HTMLElement|null>(null), appearance=ref<HTMLButtonElement|null>(null);
const short=ref(innerHeight<=560), inline=computed(()=>props.mobile||short.value);
const name=computed(()=>accountUser.value?.name||'学习者');
const space=computed(()=>accountUser.value?.kind==='guest'?'游客体验空间':accountsEnabled.value?'私人学习空间':'本机个人空间');
const currentTheme=computed(()=>themeOptions.find(option=>option.id===theme.value)!.name);
const flyPosition=ref({left:'0px',top:'0px'});
const menuPosition=ref({left:'12px',top:'12px'});
function placeMenu(){
  const panel=userPanel.value,trigger=userTrigger.value;if(!panel?.matches(':popover-open')||!trigger)return;
  short.value=innerHeight<=560;
  if(props.mobile){panel.style.maxHeight='';return;}
  const anchor=trigger.getBoundingClientRect();
  // Keep the avatar reachable even when the menu needs an internal scrollbar.
  panel.style.maxHeight=Math.max(0,anchor.top-20,innerHeight-anchor.bottom-20)+'px';
  const box=panel.getBoundingClientRect();
  let top=anchor.top-box.height-8;
  if(top<12&&anchor.bottom+box.height+8<=innerHeight-12)top=anchor.bottom+8;
  menuPosition.value={left:Math.max(12,Math.min(props.collapsed?anchor.right+10:anchor.left,innerWidth-box.width-12))+'px',top:Math.max(12,Math.min(top,innerHeight-box.height-12))+'px'};
  if(themeOpen.value&&!inline.value&&fly.value&&appearance.value){
    const rect=appearance.value.getBoundingClientRect(),width=fly.value.offsetWidth;
    const left=parseFloat(menuPosition.value.left);
    flyPosition.value={left:(left+box.width+width+8<=innerWidth-8?left+box.width+6:Math.max(8,left-width-6))+'px',top:Math.max(8,Math.min(rect.top-4,innerHeight-fly.value.offsetHeight-8))+'px'};
  }
}
function closeUserMenu(restoreFocus=false){
  if(userPanel.value?.matches(':popover-open'))userPanel.value.hidePopover();userMenu.value=false;
  themeOpen.value=false;
  if(restoreFocus)userTrigger.value?.focus();
}
function dismissSheet(event:MouseEvent){
  if(props.mobile&&event.target===userPanel.value){event.stopPropagation();closeUserMenu(true);}
}
function onMenuToggle(){
  userMenu.value=userPanel.value?.matches(':popover-open')||false;
  if(userMenu.value){placeMenu();userPanel.value?.querySelector<HTMLElement>('.account-settings-entry')?.focus({preventScroll:true});}else themeOpen.value=false;
}
async function toggleThemes(value:boolean){
  themeOpen.value=value;await nextTick();placeMenu();
  (value?fly.value?.querySelector<HTMLButtonElement>('[aria-pressed=true]'):appearance.value)?.focus({preventScroll:true});
}
function menuKeys(event:KeyboardEvent){
  if(!userMenu.value)return;
  if(event.key==='Escape'||event.key==='ArrowLeft'&&themeOpen.value){
    event.preventDefault();event.stopPropagation();if(themeOpen.value)void toggleThemes(false);else closeUserMenu(true);return;
  }
  if(event.key==='ArrowRight'&&event.target===appearance.value){event.preventDefault();void toggleThemes(true);return;}
  if(!['ArrowDown','ArrowUp','Home','End','Tab'].includes(event.key))return;
  const parent=themeOpen.value?fly.value:userPanel.value;
  const buttons=Array.from(parent?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href]')||[]).filter(b=>b.getClientRects().length);
  if(!buttons.length)return;
  event.preventDefault();const i=buttons.indexOf(document.activeElement as HTMLElement);
  const step=event.key==='ArrowUp'||event.shiftKey?-1:1;
  buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(i+step+buttons.length)%buttons.length].focus();
}
const menuSize=new ResizeObserver(placeMenu);
onMounted(()=>{if(userTrigger.value)menuSize.observe(userTrigger.value);if(userPanel.value)menuSize.observe(userPanel.value);window.addEventListener('resize',placeMenu);window.addEventListener('scroll',placeMenu,true);});
onUnmounted(()=>{closeUserMenu();menuSize.disconnect();window.removeEventListener('resize',placeMenu);window.removeEventListener('scroll',placeMenu,true);});
watch(()=>route.path,()=>closeUserMenu());
watch(()=>[props.collapsed,props.mobile],()=>closeUserMenu());
const globalLinks=[{path:'/',label:'主页',icon:House},{path:'/sets',label:'我的学习集',icon:LibraryBig},{path:'/calendar',label:'日历',icon:CalendarDays}];
const workspaceLinks=[{path:'plan',label:'学习计划',icon:ListTree},{path:'daily',label:'每日任务',icon:CalendarDays},{path:'chat',label:'AI 对话',icon:MessageCircle},{path:'notes',label:'学习笔记',icon:NotebookPen},{path:'stats',label:'学习统计',icon:ChartNoAxesCombined}];
function workspaceLink(id:string,page:string){
  const path='/sets/'+id+'/'+page;
  if(page!=='stats'||setId.value!==id)return path;
  if(route.name==='study-stats')return route.fullPath;
  return typeof route.query.goal==='string'?{path,query:{goal:route.query.goal}}:path;
}
function settings(section='index'){closeUserMenu();emit('settings',section);}
</script>
<template>
  <div class="sidebar-brand-row">
    <RouterLink data-action="nav" @click="emit('navigated')" to="/" class="v2-brand action-embedded" aria-label="知序主页"><span class="v2-brand-mark"><Layers :size="20"/></span><span class="sidebar-brand-copy">知序<span class="brand-version">STUDYFLOW</span></span></RouterLink>
    <button class="side-icon collapse-control" :aria-label="mobile?'关闭导航':collapsed?'展开左侧导航':'收起左侧导航'" :aria-expanded="!collapsed" aria-controls="app-sidebar" @click="emit('toggle')"><X v-if="mobile" :size="18"/><PanelLeftOpen v-else-if="collapsed" :size="17"/><PanelLeftClose v-else :size="17"/></button>
  </div>
  <div class="sidebar-scroll">
    <p class="sidebar-label" :aria-hidden="collapsed">学习空间</p>
    <nav aria-label="主导航" class="global-navigation"><RouterLink @click="emit('navigated')" v-for="item in globalLinks" :key="item.path" :to="item.path==='/calendar' && route.path===item.path ? route.fullPath : item.path" :aria-label="item.label" :title="collapsed?item.label:undefined" :class="['side-link',{selected:route.path===item.path}]"><component :is="item.icon" :size="19"/><span class="side-link-label" :aria-hidden="collapsed">{{ item.label }}</span></RouterLink></nav>
    <div class="workspace-navigation">
      <StudySetSwitcher :collapsed="collapsed" :mobile="mobile" @navigated="emit('navigated')"/>
      <nav v-if="activeSet&&!activeSet.archived" aria-label="学习集导航"><RouterLink @click="emit('navigated')" v-for="item in workspaceLinks" :key="item.path" :to="workspaceLink(activeSet.id,item.path)" :aria-label="item.label" :title="collapsed?item.label:undefined" :class="['side-link',{selected:!!setId&&(route.path.endsWith('/'+item.path)||(item.path==='chat'&&['study-requirements','study-route'].includes(String(route.name))))}]"><component :is="item.icon" :size="18"/><span class="side-link-label" :aria-hidden="collapsed">{{ item.label }}</span></RouterLink></nav>
      <p v-else-if="!collapsed" class="sidebar-hint">打开学习集，继续你的学习。</p>
    </div>
  </div>
  <FocusWidget v-if="!mobile" variant="collapsed"/>
  <div class="user-area" @keydown="menuKeys">
    <div id="account-menu" ref="userPanel" popover="auto" role="dialog" class="user-menu" aria-label="账户与外观" :style="menuPosition" @toggle="onMenuToggle" @click="dismissSheet">
      <div class="account-menu-content"><span class="account-grip" aria-hidden="true"/>
      <div v-show="!inline||!themeOpen">
        <div class="account-ident">
          <button class="account-profile" @click="settings(accountsEnabled?'security':'data')"><span class="user-avatar">{{ name.slice(0,1) }}</span><span><strong>{{ name }}</strong><small>{{ space }}</small></span><ChevronRight :size="15"/></button>
          <button v-if="mobile" class="account-close" aria-label="关闭账号菜单" @click="closeUserMenu(true)"><X :size="18"/></button>
        </div>
        <div v-if="accountUser?.kind==='guest'" class="account-menu-group">
          <RouterLink :to="guestLoginPath(route.fullPath)" @click="closeUserMenu();emit('navigated')"><LogIn/>登录已有账号</RouterLink>
          <RouterLink v-if="registrationOpen" :to="guestRegisterPath(route.fullPath)" @click="closeUserMenu();emit('navigated')"><UserPlus/>注册并保留学习记录</RouterLink>
        </div>
        <div class="account-menu-group">
          <button class="account-settings-entry" @click="settings()"><Settings/>设置</button>
          <button ref="appearance" aria-label="外观" aria-controls="account-appearance" :aria-expanded="themeOpen" @click="toggleThemes(!themeOpen)"><SunMoon/>外观<small>{{ currentTheme }}</small><ChevronRight class="account-caret"/></button>
          <button @click="settings('help')"><MessagesSquare/>帮助与反馈</button>
        </div>
        <div v-if="accountsEnabled" class="account-menu-group">
          <RouterLink v-if="['owner','admin'].includes(accountUser?.role||'')" to="/admin" @click="closeUserMenu();emit('navigated')"><ShieldCheck/>管理后台</RouterLink>
          <button @click="logout"><LogOut/>{{ accountUser?.kind==='guest'?'结束游客体验':'退出登录' }}</button>
        </div>
        <p v-if="accountError" role="alert">{{ accountError }}</p>
      </div>
      <div v-if="themeOpen" id="account-appearance" ref="fly" :class="['account-themes',{'account-themes-inline':inline}]" :style="inline?undefined:flyPosition" role="group" aria-label="选择外观">
        <button v-if="inline" class="appearance-back" @click="toggleThemes(false)"><ChevronLeft/>外观</button>
        <button v-for="item in themeOptions" :key="item.id" :aria-pressed="theme===item.id" @click="setTheme(item.id);toggleThemes(false)"><component :is="item.icon"/>{{ item.name }}<Check v-if="theme===item.id" class="appearance-check"/></button>
      </div>
      </div>
    </div>
    <button ref="userTrigger" class="user-toggle" aria-label="账户与设置" aria-haspopup="dialog" aria-controls="account-menu" popovertarget="account-menu" :aria-expanded="userMenu"><span class="user-avatar">{{ name.slice(0,1) }}</span><span class="user-copy" :aria-hidden="collapsed"><strong>{{ name }}</strong><small>{{ space }}</small></span><ChevronsUpDown :size="15" :aria-hidden="collapsed" class="user-chevron"/></button>
  </div>
</template>
