<script setup lang="ts">
import ActionSurface from '../components/ActionSurface.vue';
import { computed, nextTick, onActivated, onDeactivated, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Search, Plus, LibraryBig, MoreHorizontal, Pencil, Archive, ArchiveRestore, ArrowUpRight, X, LoaderCircle, Pause, Play, FolderOpen, Trash2, RefreshCw, Clock3, CheckCircle2, CircleAlert, Cpu, CodeXml, Braces, Table2 } from 'lucide-vue-next';
import { workspaceApi, WorkspaceApiError, type StudySet, type GoalItem, type CalendarData, type Allocation } from '../workspaceApi';
import { addDays, beijingNow, dateLabel } from '../calendar';
import { publishTaskActivity, useTaskActivity } from '../taskActivity';
import { studySetWeek, studySetLabels, taskDuration } from '../studySetSchedule';
import { accountUser } from '../accountState';
import StudySetAgenda from '../components/StudySetAgenda.vue';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { useFocusTrap } from '../composables/useFocusTrap';
const router=useRouter(),route=useRoute();
const {refreshSets,ensureSummaries,forgetStudySet,sets,goals}=useLearningWorkspace();
const search=ref(''),sort=ref('recent'),showArchived=ref(false);
const today=ref(beijingNow().day), allocations=shallowRef<Allocation[]|null>(null), calendarError=ref('');
const plans=computed(()=>{
  const byId=new Map(goals.value.map(g=>[g.id,g]));
  const result=new Map<string,GoalItem>();
  for(const set of sets.value){
    const id=set.official_goal_id===undefined?set.primary_goal_id:set.official_goal_id;
    const plan=id?byId.get(id):undefined;
    if(!set.archived && plan?.study_set_id===set.id)result.set(set.id,plan);
  }
  return result;
});
const currentSets=computed(()=>sets.value.filter(s=>!s.archived));
const scheduledCount=computed(()=>Array.from(plans.value.values()).filter(p=>p.participates!==false).length);
const duplicateNames=computed(()=>{
  const seen=new Set<string>(),duplicates=new Set<string>();
  for(const s of currentSets.value){if(seen.has(s.name))duplicates.add(s.name);seen.add(s.name);}
  return duplicates;
});
const week=computed(()=>studySetWeek(today.value,sets.value,plans.value,allocations.value||[]));
const labels=computed(()=>studySetLabels(sets.value));
const rowNotice=ref<{id:string;message:string;failed:boolean}|null>(null);
const source=Symbol('study-sets'),activity=useTaskActivity();
function bookIcon(s:StudySet){
  const subject=[s.subject,s.primary_goal_title,s.name].join(' ');
  if(/c\+\+|\bcpp\b/i.test(subject))return Braces;
  if(/数据分析|表格/.test(subject))return Table2;
  if(/python|\bpy\b|编程/i.test(subject))return CodeXml;
  if(/操作系统|组成原理/.test(subject))return Cpu;
  return LibraryBig;
}
function coverIndex(id:string){
  let hash=0;
  for(const char of id)hash=(hash*31+char.charCodeAt(0))|0;
  return Math.abs(hash)%5;
}
function when(day:string){return day===today.value?'今天':day===addDays(today.value,1)?'明天':dateLabel(day);}
const items=computed(()=>{
  const term=search.value.trim().toLocaleLowerCase();
  const result=sets.value.filter(s=>s.archived===showArchived.value&&[s.name,s.description,s.subject,s.primary_goal_title].join(' ').toLocaleLowerCase().includes(term));
  const key=(s:StudySet)=>sort.value==='name'?s.name.toLocaleLowerCase():sort.value==='created'?s.created_at:s.last_visited_at||s.created_at;
  const direction=sort.value==='name'?1:-1;
  return result.sort((a,b)=>direction*(key(a)<key(b)?-1:key(a)>key(b)?1:a.id.localeCompare(b.id)))
    .map(s=>({s,plan:plans.value.get(s.id),next:week.value.next.get(s.id),cover:coverIndex(s.id)}));
});
const loading=ref(true),saving=ref(false),error=ref(''),notice=ref(''),menu=ref('');
const editor=ref<{id:string;revision:number;name:string;subject:string;description:string}|null>(null);
const archiveTarget=ref<StudySet|null>(null),dialog=ref<HTMLElement|null>(null);
const deleteTarget=ref<{item:StudySet;key:string}|null>(null);
const cancelDelete=ref<HTMLButtonElement|null>(null),archiveTab=ref<HTMLButtonElement|null>(null);
const deleteTitle=computed(()=>deleteTarget.value?`彻底删除『${deleteTarget.value.item.name}』？`:'');
const dialogOpen=computed(()=>!!editor.value||!!archiveTarget.value||!!deleteTarget.value);
let generation=0,calendarRead=0,active=false,timer:ReturnType<typeof setInterval>;
let openingFromLink=false;
try{const saved=localStorage.getItem('zhixu.sets.sort');if(saved&&['recent','created','name'].includes(saved))sort.value=saved;}catch{}
function close(){if(!saving.value){editor.value=null;archiveTarget.value=null;deleteTarget.value=null;error.value='';}}
useFocusTrap(dialogOpen,dialog,close,()=>cancelDelete.value||dialog.value?.querySelector<HTMLInputElement>('input[autofocus]')||null);
async function loadCalendar(){
  const read=++calendarRead,day=beijingNow().day;
  if(day!==today.value){today.value=day;allocations.value=null;}
  calendarError.value='';
  try{
    const data=await workspaceApi<CalendarData>(`/calendar?start=${day}&end=${addDays(day,6)}&include_paused=true`);
    if(read===calendarRead)allocations.value=data.allocations;
  }catch(e){if(read===calendarRead){allocations.value=null;calendarError.value=(e as Error).message;}}
}
async function load(fresh=false){
  const current=++generation;loading.value=true;error.value='';
  try{
    await Promise.all([fresh?refreshSets():ensureSummaries(),loadCalendar()]);
  }catch(e){if(current===generation)error.value=(e as Error).message;}
  finally{if(current===generation)loading.value=false;}
}
function openEditor(item?:StudySet){menu.value='';error.value='';notice.value='';editor.value=item?{id:item.id,revision:item.revision,name:item.name,subject:item.subject,description:item.description}:{id:'',revision:0,name:'',subject:'',description:''};}
async function openRequestedEditor(){
  if(openingFromLink||route.name!=='sets'||route.query.create!=='1')return;
  openingFromLink=true;
  try{
    const query={...route.query};delete query.create;
    await router.replace({path:route.path,query});await nextTick();
    if(route.name!=='sets')return;
    document.querySelector<HTMLButtonElement>('.create-set')?.focus();
    openEditor();
  }finally{openingFromLink=false;}
}
async function save(){
  if(!editor.value||saving.value)return;
  const form=editor.value;
  if(!form.name.trim()){error.value='请填写学习集名称。';return;}
  saving.value=true;error.value='';
  try{
    const fields={name:form.name.trim(),subject:form.subject.trim(),description:form.description.trim()};
    await workspaceApi('/study-sets'+(form.id?'/'+form.id:''),form.id?'PATCH':'POST',form.id?{...fields,expected_revision:form.revision}:fields);
    editor.value=null;notice.value=form.id?'学习集已更新。':'学习集已创建，打开它即可开始规划。';
    if(!form.id){search.value='';showArchived.value=false;}
    await refreshSets();
  }catch(e){error.value=(e as Error).message;}
  finally{saving.value=false;}
}
function confirmArchive(item:StudySet){menu.value='';error.value='';archiveTarget.value=item;}
async function archive(){
  if(!archiveTarget.value||saving.value)return;
  saving.value=true;error.value='';
  try{
    const item=archiveTarget.value;
    await workspaceApi('/study-sets/'+item.id,'PATCH',{archived:!item.archived,expected_revision:item.revision});
    archiveTarget.value=null;notice.value=item.archived?'学习集已恢复，任务排期保持暂停，可按预算重新启用。':'已归档，学习记录完整保留。';
    await refreshSets();
    await nextTick();document.querySelector<HTMLButtonElement>('.create-set')?.focus();
  }catch(e){error.value=(e as Error).message;}
  finally{saving.value=false;}
}
function confirmDelete(item:StudySet){
  if(saving.value)return;
  error.value='';notice.value='';
  deleteTarget.value={item,key:crypto.randomUUID()};
}
async function deleteSet(){
  if(!deleteTarget.value||saving.value)return;
  const {item,key}=deleteTarget.value;
  saving.value=true;error.value='';
  try{
    await workspaceApi(`/study-sets/${item.id}`,'DELETE',{expected_revision:item.revision},key);
    forgetStudySet(item.id);
    deleteTarget.value=null;
    notice.value='学习集已彻底删除';
    await refreshSets();
    await nextTick();archiveTab.value?.focus();
  }catch(e){error.value=(e as Error).message;}
  finally{saving.value=false;}
}
async function toggleGoal(event:MouseEvent,plan:GoalItem){
  if(saving.value)return;
  const trigger=event.currentTarget as HTMLButtonElement,id=plan.study_set_id;
  const removed=week.value.days[0].tasks.filter(t=>t.set.id===id);
  const minutes=removed.reduce((sum,t)=>sum+t.minutes,0);
  saving.value=true;rowNotice.value=null;error.value='';menu.value='';
  try{
    const receipt=await workspaceApi<Pick<GoalItem,'id'|'revision'|'participates'>>(`/goals/${plan.id}/participation?compact=true`,'PATCH',
      {participates:plan.participates===false,expected_revision:plan.revision});
    goals.value=goals.value.map(g=>g.id===receipt.id?{...g,...receipt}:g);
    publishTaskActivity(id,source);
    if(active){
      const impact=removed.length ? `已从今日待学移出 ${removed.length} 项${removed.every(t=>t.estimated)?'（'+minutes+' 分钟）':''}。` : '已暂停排期。';
      rowNotice.value={id,failed:false,message:receipt.participates?'已恢复排期，原计划的任务重新计入安排。':impact+'任务与学习记录已保留。'};
    }
  }catch(e){
    const date=e instanceof WorkspaceApiError?e.details?.date:undefined;
    if(active)rowNotice.value={id,failed:true,message:(date?date+' · ':'')+(e as Error).message};
  }finally{
    if(active)await load(true);
    saving.value=false;
    await nextTick();
    if(active&&trigger.isConnected&&document.activeElement===document.body)trigger.focus({preventScroll:true});
  }
}
async function toggleMenu(event:MouseEvent,id:string){
  const anchor=(event.currentTarget as HTMLButtonElement).parentElement;
  menu.value=menu.value===id?'':id;
  if(!menu.value)return;
  await nextTick();
  anchor?.querySelector<HTMLButtonElement>('[role=menuitem]:not(:disabled)')?.focus();
}
function closeMenu(event:Event){
  menu.value='';
  (event.currentTarget as HTMLElement).closest('.set-menu-anchor')?.querySelector('button')?.focus();
}
function leaveMenu(event:FocusEvent,id:string){
  if(menu.value===id&&!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node|null))menu.value='';
}
function moveMenuFocus(event:KeyboardEvent){
  const buttons=Array.from((event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
  const index=buttons.indexOf(document.activeElement as HTMLButtonElement);
  const step=event.key==='ArrowDown'?1:-1;
  buttons[(index+step+buttons.length)%buttons.length]?.focus();
}
function openCard(event:MouseEvent,item:StudySet){if(!item.archived&&!(event.target as Element).closest('button,a,input,select,summary,details'))void router.push('/sets/'+item.id+'/plan');}

watch([sort,showArchived],()=>{try{localStorage.setItem('zhixu.sets.sort',sort.value);}catch{}});
watch(()=>route.query.create,()=>{void openRequestedEditor();});
function refreshVisible(){if(active&&!saving.value&&!dialogOpen.value)void load(true);}
watch(()=>accountUser.value?.id,()=>{
  ++calendarRead;allocations.value=null;rowNotice.value=null;
  if(active)void load(true);
},{flush:'sync'});
watch(activity,change=>{if(change.source!==source&&(!change.intent||change.receipt))refreshVisible();});
onActivated(()=>{
  active=true;void load(allocations.value!==null);void openRequestedEditor();
  window.addEventListener('focus',refreshVisible);
  timer=setInterval(()=>{if(today.value!==beijingNow().day)refreshVisible();},60000);
});
onDeactivated(()=>{
  active=false;++generation;++calendarRead;clearInterval(timer);window.removeEventListener('focus',refreshVisible);
  menu.value='';editor.value=null;archiveTarget.value=null;deleteTarget.value=null;error.value='';rowNotice.value=null;
});

</script>

<template>
  <div class="study-sets-view" @click="menu=''">
    <div class="page-heading sets-heading">
      <div class="sets-title"><h1>我的学习集</h1></div>
      <button data-action="open" class="button primary create-set action-control action-primary" @click="openEditor()"><Plus :size="17"/>创建学习集</button>
      <div class="sets-summary"><span>{{ currentSets.length }} 个学习集</span><i aria-hidden="true"/><span><b/>{{ scheduledCount }} 个排期中</span><span><b class="paused"/> {{ plans.size-scheduledCount }} 个已暂停</span></div>
    </div>
    <p v-if="notice" class="workspace-notice" role="status">{{ notice }}</p>
    <div v-if="error&&!dialogOpen" class="workspace-error" role="alert">{{ error }}<button data-action="load" v-action-pending="loading" class="action-control action-outline" @click="load(true)"><RefreshCw :size="15"/>重新加载</button></div>
    <div class="sets-overview">
      <section class="sets-directory" aria-label="学习集目录">
        <div class="sets-toolbar">
          <div class="sets-list-label" role="group" aria-label="学习集状态">
            <button aria-label="使用中" :aria-pressed="!showArchived" @click="showArchived=false">使用中 <small>{{ currentSets.length }}</small></button>
            <button ref="archiveTab" :aria-pressed="showArchived" @click="showArchived=true">已归档</button>
          </div>
          <div class="sets-tools-right">
            <label class="sets-search"><Search :size="16"/><input v-model="search" placeholder="搜索学习集" aria-label="搜索学习集"><button v-if="search" aria-label="清空搜索" @click="search=''"><X :size="15"/></button></label>
            <label class="sets-sort"><select data-action="pick" v-select-menu v-model="sort" aria-label="学习集排序"><option value="recent">最近访问</option><option value="created">创建时间</option><option value="name">名称</option></select></label>
          </div>
        </div>
        <div v-if="loading&&!items.length&&!sets.length" class="empty-inline"><LoaderCircle class="spin" :size="21"/>正在读取学习集…</div>
        <div v-else-if="!items.length&&!error" class="sets-empty"><FolderOpen :size="40"/><h2>{{ search?'没有找到相关学习集':showArchived?'没有已归档的学习集':'从一个想学会的东西开始' }}</h2><p>{{ search?'换个关键词，或清空搜索再看看。':showArchived?'归档的学习集会保留全部学习记录。':'创建学习集，把目标、计划和学习记录放在一起。' }}</p><button data-action="clear" v-if="search" class="button secondary action-control action-outline" @click="search=''"><X :size="15"/>清空搜索</button><button data-action="open" v-else-if="!showArchived" class="button primary action-control action-primary" @click="openEditor()"><Plus :size="15"/>创建第一个学习集</button></div>
        <div v-else class="study-set-grid" :aria-busy="loading">
          <div class="sets-columns sets-row-grid" aria-hidden="true"><span>学习集</span><span>下一项任务</span><span>已完成 / 总任务</span><span>排期状态</span><span>操作</span></div>
          <article v-for="{s,plan,next,cover} in items" :key="s.id" class="study-set-card set-card" :class="{archived:s.archived,changed:rowNotice?.id===s.id}" @click="openCard($event,s)">
            <div class="sets-row-grid sets-record">
              <div class="sets-identity">
                <span :class="['sets-book','cover-'+cover]" aria-hidden="true"><component :is="bookIcon(s)" :size="22"/></span>
                <div class="sets-identity-copy">
                  <h2 class="set-card-title" :title="s.name" :aria-label="s.name"><RouterLink v-if="!s.archived" :to="'/sets/'+s.id+'/plan'" :aria-label="'打开学习集：'+s.name"><span>{{ s.name }}</span><ArrowUpRight :size="14" aria-hidden="true"/></RouterLink><span v-else>{{ s.name }}</span></h2>
                  <small :title="labels.get(s.id)">{{ labels.get(s.id) }}</small>
                </div>
              </div>
              <div class="sets-next">
                <small class="sets-mobile-label">下一项</small>
                <template v-if="next"><strong :title="next.title">{{ next.title }}</strong><small class="sets-task-time" :class="{today:next.date===today}"><Clock3 :size="13"/>{{ when(next.date) }} {{ next.time || '时刻待定' }} · {{ taskDuration(next) }}</small></template>
                <span v-else>{{ s.archived?'已归档':!plan?'暂无计划':plan.participates===false?'未计入近期安排':calendarError?'安排暂不可用':!allocations?'正在读取…':'7 天内暂无安排' }}</span>
              </div>
              <div class="set-progress-area">
                <template v-if="s.task_count"><span><small class="sets-mobile-label">已完成 </small><b>{{ s.completed_count.toLocaleString('zh-CN') }}</b> / {{ s.task_count.toLocaleString('zh-CN') }}</span>
                  <div class="set-progress-track" role="progressbar" aria-label="任务进度" :aria-valuenow="s.progress_percent??0" aria-valuemin="0" aria-valuemax="100"><span :style="{width:(s.progress_percent??0)+'%'}"/></div>
                </template><span v-else>—</span>
              </div>
              <span class="sets-state" :class="{on:plan&&plan.participates!==false,off:plan?.participates===false}"><i v-if="plan"/>{{ s.deletion_pending?'删除待完成':s.archived?'已归档':!plan?'未建计划':plan.participates===false?'已暂停':'排期中' }}</span>
              <div class="sets-row-action">
                <button v-if="plan" class="sets-participation" :class="{resume:plan.participates===false}" :disabled="saving" @click.stop="toggleGoal($event,plan)">
                  <Play v-if="plan.participates===false" :size="15"/><Pause v-else :size="15"/>{{ plan.participates===false?'恢复排期':'暂停排期' }}
                </button>
                <button v-else-if="s.archived&&!s.deletion_pending" class="sets-participation" @click.stop="confirmArchive(s)"><ArchiveRestore :size="15"/>恢复学习集</button>
                <RouterLink v-else-if="!s.archived" class="sets-participation" :to="'/sets/'+s.id+'/chat'"><Plus :size="15"/>创建计划</RouterLink>
              </div>
              <div class="set-menu-anchor" @click.stop @focusout="leaveMenu($event,s.id)" @keydown.esc.stop.prevent="closeMenu">
                <button class="icon-button" :aria-label="'学习集操作：'+s.name" :aria-expanded="menu===s.id" aria-haspopup="menu" @click="toggleMenu($event,s.id)"><MoreHorizontal :size="18" aria-hidden="true"/></button>
                <div v-if="menu===s.id" class="set-card-menu" role="menu" :aria-label="s.name+'的操作'" @keydown.up.down.prevent="moveMenuFocus">
                  <button v-if="!s.deletion_pending" role="menuitem" @click="closeMenu($event);openEditor(s)"><Pencil :size="15"/>编辑学习集</button>
                  <button v-if="!s.deletion_pending" role="menuitem" @click="closeMenu($event);confirmArchive(s)"><ArchiveRestore v-if="s.archived" :size="15"/><Archive v-else :size="15"/>{{ s.archived?'恢复学习集':'归档学习集' }}</button>
                  <hr v-if="s.archived&&!s.deletion_pending" class="set-menu-divider" role="separator">
                  <button v-if="s.archived" class="set-delete-menu" role="menuitem" :disabled="saving" @click="closeMenu($event);confirmDelete(s)"><Trash2 :size="15"/>彻底删除</button>
                </div>
              </div>
            </div>
            <p v-if="rowNotice?.id===s.id" class="sets-row-note" :class="{failed:rowNotice.failed}" :role="rowNotice.failed?'alert':'status'" @click.stop>
              <CircleAlert v-if="rowNotice.failed" :size="16"/><CheckCircle2 v-else :size="16"/>{{ rowNotice.message }}
            </p>
          </article>
        </div>
      </section>
      <StudySetAgenda :days="week.days" :scale-minutes="week.scaleMinutes" :labels="labels" :duplicate-names="duplicateNames" :waiting="allocations===null || (loading&&!sets.length)" :error="calendarError" @retry="load(true)"/>
    </div>
    <ActionSurface><div v-if="dialogOpen" class="modal-backdrop" @click.self="close"><section ref="dialog" class="modal set-editor" role="dialog" aria-modal="true" :aria-label="deleteTitle||(editor?(editor.id?'编辑学习集':'创建学习集'):(archiveTarget?.archived?'恢复学习集':'归档学习集'))" :aria-describedby="deleteTarget?'set-delete-warning':undefined"><button data-action="close" class="icon-button modal-close action-control action-icon" aria-label="关闭对话框" :disabled="saving" @click="close"><X :size="20"/></button>
      <form v-if="editor" @submit.prevent="save"><h2>{{ editor.id?'编辑学习集':'创建学习集' }}</h2><label>学习集名称<input v-model="editor.name" required maxlength="100" placeholder="例如：Python 项目实践" autofocus></label><label>学习方向（可选）<input v-model="editor.subject" maxlength="80" placeholder="例如：编程、英语、考研数学"></label><label>学习集描述（可选）<textarea v-model="editor.description" rows="3" maxlength="500" placeholder="想学会什么，或为什么开始？"/></label><p v-if="error" class="workspace-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button type="button" class="button secondary" :disabled="saving" @click="close">取消</button><button class="button primary" :disabled="saving"><LoaderCircle v-if="saving" class="spin" :size="16"/><Plus v-else-if="!editor.id" :size="15"/>{{ saving?'正在保存…':editor.id?'保存学习集':'创建学习集' }}</button></footer></form>
      <div v-else-if="archiveTarget" class="archive-confirm"><span class="set-cover-icon"><Archive :size="24"/></span><h2>{{ archiveTarget.archived?'恢复学习集':'归档学习集' }}</h2><strong>{{ archiveTarget.name }}</strong><p>{{ archiveTarget.archived?'恢复后可继续查看和编辑。任务排期保持暂停，请按可用预算重新启用。':'归档后将从列表隐藏，并暂停学习计划的任务排期和未完成生成操作。' }}</p><p>计划、任务、打卡、聊天和历史版本完整保留；已有考试事件继续保留。</p><p v-if="error" class="workspace-error" role="alert">{{ error }}</p><div class="set-actions"><button class="button secondary" :disabled="saving" @click="close">取消</button><button class="button primary" :disabled="saving" @click="archive">{{ saving?'正在处理…':archiveTarget.archived?'确认恢复':'确认归档' }}</button></div></div>
      <div v-else-if="deleteTarget" class="set-delete-confirm">
        <div class="set-delete-heading">
          <span class="set-cover-icon"><Trash2 :size="22" aria-hidden="true"/></span>
          <h2>{{ deleteTitle }}</h2>
        </div>
        <p id="set-delete-warning">该学习集的计划、任务、学习记录、聊天、笔记和资料将被删除。此操作无法撤销。</p>
        <p v-if="error" class="workspace-error" role="alert">{{ error }}</p>
        <footer class="dialog-actions">
          <button ref="cancelDelete" class="button secondary" :disabled="saving" @click="close">取消</button>
          <button class="button set-delete-action" :disabled="saving" @click="deleteSet">
            <LoaderCircle v-if="saving" class="spin" :size="16" aria-hidden="true"/>
            {{ saving?'正在删除…':'彻底删除' }}
          </button>
        </footer>
      </div>
    </section></div></ActionSurface>
  </div>
</template>
