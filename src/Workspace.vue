<script setup lang="ts">
import {computed,defineAsyncComponent,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {ArrowLeft,Check,ChevronRight,Cpu,Database,Info,Layers,MessagesSquare,ShieldCheck,SlidersHorizontal,SunMoon,X} from 'lucide-vue-next';
import {accountUser,accountsEnabled} from './accountState';
import {theme,setTheme,themeOptions} from './theme';
import {useLearningWorkspace} from './composables/useLearningWorkspace';
import {useTaskFocus} from './composables/useTaskFocus';
import {useReminders} from './composables/useReminders';
import {workspaceApi} from './workspaceApi';
import type {State} from './types';
import SettingsLearning from './components/SettingsLearning.vue';
const ModelKeysSettings=defineAsyncComponent(()=>import('./components/ModelKeysSettings.vue'));
const AccountSettings=defineAsyncComponent(()=>import('./components/AccountSettings.vue'));
const RuntimePanel=defineAsyncComponent(()=>import('./components/RuntimePanel.vue'));
const SettingsHelp=defineAsyncComponent(()=>import('./components/SettingsHelp.vue'));
const {activeSet,currentGoal,resetDemo,runtimeMode,busy}=useLearningWorkspace();
const route=useRoute(),router=useRouter(),focus=useTaskFocus(),reminders=useReminders();
const categories=[
  {id:'learn',name:'学习偏好',icon:SlidersHorizontal},{id:'models',name:'模型与密钥',icon:Cpu},
  {id:'appearance',name:'外观设置',icon:SunMoon},{id:'security',name:'账号与安全',icon:ShieldCheck},
  {id:'data',name:'数据管理',icon:Database},{id:'help',name:'帮助与反馈',icon:MessagesSquare}
];
const visibleCategories=computed(()=>categories.filter(c=>(c.id!=='models'||accountUser.value?.kind!=='guest')&&(c.id!=='security'||accountsEnabled.value)));
const direct=computed(()=>route.name==='settings');
const section=computed(()=>direct.value?route.query.section:route.query.settings);
const category=computed(()=>section.value==='about'?'about':visibleCategories.value.find(c=>c.id===section.value)?.id||'learn');
const title=computed(()=>category.value==='about'?'关于知序':categories.find(c=>c.id===category.value)!.name);
const index=computed(()=>!section.value||section.value==='index');
const panel=ref<HTMLDialogElement|null>(null),scroller=ref<HTMLElement|null>(null),back=ref<HTMLButtonElement|null>(null);
const systemMedia=matchMedia('(prefers-color-scheme:dark)'),systemDark=ref(systemMedia.matches);
const mobileMedia=matchMedia('(max-width:767px)'),mobile=ref(mobileMedia.matches);
const updateMedia=()=>{systemDark.value=systemMedia.matches;mobile.value=mobileMedia.matches;};
const actualTheme=computed(()=>theme.value==='system'?(systemDark.value?'深色':'浅色'):theme.value==='dark'?'深色':'浅色');
const suspended=computed(()=>focus.open.value||reminders.open.value);
let resumeAt:HTMLElement|null=null;
function syncDialog(){
  const node=panel.value;if(!node)return;
  if(suspended.value){if(node.open){resumeAt=document.activeElement as HTMLElement;node.close();}}
  else if(!node.open){node.showModal();(resumeAt?.isConnected?resumeAt:node.querySelector<HTMLElement>('[aria-current=page]'))?.focus({preventScroll:true});resumeAt=null;}
}
watch(suspended,syncDialog,{flush:'sync'});
onMounted(()=>{syncDialog();systemMedia.addEventListener('change',updateMedia);mobileMedia.addEventListener('change',updateMedia);});
onBeforeUnmount(()=>{panel.value?.close();systemMedia.removeEventListener('change',updateMedia);mobileMedia.removeEventListener('change',updateMedia);});
async function select(id:string){
  const query={...route.query};if(direct.value){if(id==='index')delete query.section;else query.section=id;}else query.settings=id;
  if(id!=='help')delete query.report;
  await router.replace({path:route.path,query,hash:direct.value?'':route.hash});
  if(scroller.value)scroller.value.scrollTop=0;
  if(mobile.value)await nextTick(()=>{(id==='index'?panel.value?.querySelector<HTMLElement>('[aria-current=page]'):back.value)?.focus({preventScroll:true});});
}
function close(){
  if(!direct.value&&history.state?.settingsOverlay){router.back();return;}
  if(direct.value){void router.replace('/');return;}
  const query={...route.query};delete query.settings;delete query.report;void router.replace({path:route.path,query,hash:route.hash.startsWith('#account-')?'':route.hash});
}
function escape(event:Event){if(event.target!==panel.value)return;event.preventDefault();if(mobile.value&&!index.value)void select('index');else close();}
function backdrop(event:MouseEvent){
  if(event.target!==panel.value||!panel.value)return;
  const b=panel.value.getBoundingClientRect();if(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom)close();
}
const space=computed(()=>accountUser.value?.kind==='guest'?'游客体验空间':accountsEnabled.value?'私人学习空间':'本机个人空间');
const health=ref<{status:string;runtime?:{source_commit?:string}}|null>(null),healthError=ref(''),diagnostics=ref(false),exportError=ref('');
async function loadHealth(){
  healthError.value='';try{const response=await fetch('/api/health',{cache:'no-store',signal:AbortSignal.timeout(8000)});if(!response.ok)throw Error('读取失败');health.value=await response.json();}
  catch{health.value=null;healthError.value='暂时无法读取服务状态。';}
}
watch(category,c=>{if(c==='about')void loadHealth();else diagnostics.value=false;},{immediate:true});
const goalId=computed(()=>currentGoal.value?.id||activeSet.value?.official_goal_id||activeSet.value?.primary_goal_id);
const exporting=ref(false);
async function exportGoal(){
  if(!goalId.value||exporting.value)return;exporting.value=true;exportError.value='';
  try{const record=await workspaceApi<State>('/goals/'+encodeURIComponent(goalId.value)+'/state');const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='知序-当前目标记录.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  catch(e){exportError.value=(e as Error).message;}finally{exporting.value=false;}
}
</script>
<template>
  <dialog ref="panel" :class="['settings-center',{'settings-index':index}]" aria-label="设置中心" @cancel="escape" @click="backdrop">
    <div class="settings-layout">
      <aside class="settings-rail"><header><h1>设置</h1><button class="settings-glyph rail-close" aria-label="关闭设置" @click="close"><X/></button></header>
        <nav aria-label="设置分类"><button v-for="c in visibleCategories" :key="c.id" :class="{'help-category':c.id==='help'}" :aria-current="category===c.id?'page':undefined" @click="select(c.id)"><component :is="c.icon"/>{{ c.name }}<ChevronRight class="rail-arrow"/></button></nav>
        <button class="settings-about" :aria-current="category==='about'?'page':undefined" @click="select('about')"><Info/>关于知序<ChevronRight/></button>
      </aside>
      <section class="settings-detail"><header><button ref="back" class="settings-glyph detail-back" aria-label="返回设置分类" @click="select('index')"><ArrowLeft/></button><h2>{{ title }}</h2><button class="settings-glyph" aria-label="关闭设置" @click="close"><X/></button></header>
        <div ref="scroller" class="settings-scroll" data-select-boundary>
          <SettingsLearning v-if="category==='learn'"/>
          <ModelKeysSettings v-else-if="category==='models'" class="settings-card"/>
          <template v-else-if="category==='appearance'">
            <section class="settings-card"><h3>主题模式</h3><p>选择这个浏览器里知序的显示方式。</p><div class="settings-themes"><button v-for="opt in themeOptions" :key="opt.id" :data-theme-option="opt.id" :aria-pressed="theme===opt.id" @click="setTheme(opt.id)"><span class="theme-mini" aria-hidden="true"><i/><i/></span><span class="theme-caption">{{ opt.name }}<Check v-if="theme===opt.id" :size="15"/></span></button></div></section>
            <section class="settings-card"><h3>当前显示</h3><div class="pref-row"><b>外观模式</b><span>{{ themeOptions.find(t=>t.id===theme)?.name }}</span></div><div class="pref-row"><b>实际显示</b><span>{{ actualTheme }}</span></div></section>
          </template>
          <AccountSettings v-else-if="category==='security'"/>
          <template v-else-if="category==='data'"><RuntimePanel mode="export"/><section class="settings-card"><h3>学习空间</h3><div class="pref-row"><b>空间类型</b><span>{{ space }}</span></div><div class="pref-row"><b>时间基准</b><span>北京时间 · UTC+8</span></div></section></template>
          <SettingsHelp v-else-if="category==='help'"/>
          <template v-else-if="category==='about'"><div class="settings-about-brand"><Layers/><div><h3>知序</h3><p>StudyFlow · 智能学习规划</p></div></div>
            <section class="settings-card"><h3>服务与版本</h3><div class="pref-row"><b>运行版本</b><code>{{ health?.runtime?.source_commit?.slice(0,7)||'版本暂不可用' }}</code></div><div class="pref-row"><b>服务状态</b><span>{{ healthError||(health?.status==='ok'?'运行正常':'正在读取…') }}</span></div><button v-if="healthError" class="settings-link" @click="loadHealth">重试</button><button class="pref-row pref-action" :aria-expanded="diagnostics" @click="diagnostics=!diagnostics"><b>运行诊断</b><span>{{ diagnostics?'收起':'查看状态' }}<ChevronRight/></span></button><RuntimePanel v-if="diagnostics" mode="status"/></section>
            <section class="settings-card"><h3>学习工具</h3><p>{{ runtimeMode==='llm'?'真实模型模式':'演示模式' }}</p><details><summary>载入新的 Python 示例</summary><p>将在这个空间中创建一个示例学习目标。</p><button class="button secondary" :disabled="busy" @click="resetDemo">确认载入示例</button></details><button v-if="goalId" class="pref-row pref-action" :disabled="exporting" @click="exportGoal"><b>导出当前目标记录</b><ChevronRight/></button><p v-if="exportError" role="alert">{{ exportError }}</p></section>
          </template>
        </div>
      </section>
    </div>
  </dialog>
</template>
