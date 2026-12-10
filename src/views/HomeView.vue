<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, onUnmounted, ref, watch } from 'vue';
import { ArrowUpRight, BookOpen, ChevronLeft, ChevronRight, Layers3, LibraryBig, Plus, RefreshCw } from 'lucide-vue-next';
import { workspaceApi, type StudySet } from '../workspaceApi';
import LearningRhythm from '../components/LearningRhythm.vue';
import type { LearningRhythm as RhythmOverview } from '../rhythm';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import {beijingNow,dateLabel} from '../calendar';
import { useTaskFocus } from '../composables/useTaskFocus';
import {useTaskActivity} from '../taskActivity';
import {userStorage} from '../userStorage';
const focus=useTaskFocus();
const {activeSet,page}=useLearningWorkspace();
const taskActivity=useTaskActivity();

const items = ref<StudySet[]>([]);
const home=ref<HTMLElement|null>(null), scrollFloor=ref(0);
let viewport:HTMLElement|null=null;
const rhythmSetId=ref(''),todayPending=ref<number|null>(null),countRefresh=ref(0);
const today=beijingNow().day;
const rhythmSet=computed(()=>items.value.find(item=>item.id===rhythmSetId.value));
const setOptions = computed(() => {
  const counts = new Map<string, number>();
  for (const set of items.value) counts.set(set.name, (counts.get(set.name) || 0) + 1);
  const options = items.value.map(set => ({id:set.id, label: counts.get(set.name) === 1 ? set.name :
    [set.name, set.primary_goal_title || set.subject || set.created_at?.slice(0,10)].filter(Boolean).join(' · ')}));
  const labels=new Set<string>(), repeated=new Set<string>();
  for(const {label} of options){if(labels.has(label))repeated.add(label);labels.add(label);}
  return options.map(option=>repeated.has(option.label)?{...option,label:option.label+' · '+option.id.slice(-6)}:option);
});
const rhythmLabel=computed(()=>setOptions.value.find(option=>option.id===rhythmSetId.value)?.label||'');
function holdScrollSpace(){
  scrollFloor.value=Math.max(0,Math.ceil(viewport?.scrollTop??0));
}
function releaseScrollSpace(){
  if(viewport&&viewport.scrollTop<scrollFloor.value)scrollFloor.value=Math.max(0,Math.ceil(viewport.scrollTop));
}
function selectRhythmSet(id:string){
  if(!items.value.some(item=>item.id===id))return;
  // Keep only the scroll range needed at the current position when the next list is shorter.
  if(rhythmSetId.value&&rhythmSetId.value!==id)holdScrollSpace();
  rhythmSetId.value=id;
  try{userStorage.setItem('zhixu.home.rhythm-set',id);}catch{}
}
function restoreRhythmSet(){
  let saved='',recent='';
  try{saved=userStorage.getItem('zhixu.home.rhythm-set')||'';recent=userStorage.getItem('zhixu.set.active')||'';}catch{}
  const id=[rhythmSetId.value,saved,recent].find(id=>items.value.some(item=>item.id===id))||items.value[0]?.id;
  if(id)selectRhythmSet(id);
  else{rhythmSetId.value='';try{userStorage.removeItem('zhixu.home.rhythm-set');}catch{}}
}
const loading = ref(true), error = ref('');
const recentSets = computed(() => items.value.slice(0, 8));
const resumeSet = computed(() => items.value.find(item => item.id === activeSet.value?.id) ?? items.value[0]);
const track = ref<HTMLElement | null>(null);
const canScrollBack = ref(false), canScrollForward = ref(false);
const firstVisible=ref(1), lastVisible=ref(1);
let pageFrame=0;
const active=ref(false);
let generation = 0, observer: ResizeObserver | undefined;
const pendingSetId=computed(()=>active.value&&page.value==='home'&&!loading.value&&resumeSet.value?.goal_count?resumeSet.value.id:'');
watch([pendingSetId,countRefresh],async ([id],[previousId],onCleanup)=>{
  if(id!==previousId)todayPending.value=null;
  if(!id)return;
  let current=true;
  onCleanup(()=>{current=false;});
  try{
    const overview=await workspaceApi<RhythmOverview>('/learning-rhythm?set_id='+encodeURIComponent(id));
    if(current&&overview.set_id===id)todayPending.value=overview.tasks.total-overview.tasks.completed;
  }catch{/* The plan link remains available while the count is unavailable. */}
},{flush:'sync'});

async function load(refresh=false) {
  const current = ++generation, background=refresh&&!loading.value&&!error.value;
  if(!background){loading.value=true;error.value='';}
  try {
    const result = await workspaceApi<StudySet[]>('/study-sets?sort=recent&archived=false');
    if (current === generation) {
      items.value = result.filter(item => !item.archived);restoreRhythmSet();
      if(background)countRefresh.value++;
    }
  } catch (e) {
    if (current === generation&&!background) { items.value = []; error.value = (e as Error).message; }
  } finally {
    if (current === generation) { loading.value = false; await nextTick(); updateScroll(); }
  }
}

function updateScroll() {
  const el=track.value;
  const edge=el?parseFloat(getComputedStyle(el).paddingInlineStart)+2:2;
  canScrollBack.value=!!el && el.scrollLeft>edge;
  canScrollForward.value=!!el && el.scrollWidth-el.clientWidth-el.scrollLeft>edge;
  if (!el || !el.children.length) return;
  const viewport=el.getBoundingClientRect();
  const visible=Array.from(el.children).flatMap((card,index)=>{
    const box=card.getBoundingClientRect();
    return Math.min(viewport.right,box.right)-Math.max(viewport.left,box.left)>box.width*.5 ? [index+1] : [];
  });
  if(visible.length){firstVisible.value=visible[0];lastVisible.value=visible[visible.length-1];}
}
function stopPaging() {
  cancelAnimationFrame(pageFrame);pageFrame=0;
  if(track.value) delete track.value.dataset.paging;
}
function scrollSets(direction:number) {
  const el=track.value;
  if(!el || !el.children.length) return;
  stopPaging();
  const columns=Number(getComputedStyle(el).getPropertyValue('--home-columns'))||1;
  const cards=Array.from(el.children);
  const first=cards[0].getBoundingClientRect().left;
  const index=Math.min(Math.max(0,cards.length-columns),Math.max(0,firstVisible.value-1+direction*columns));
  const start=el.scrollLeft;
  const target=index===Math.max(0,cards.length-columns)?el.scrollWidth-el.clientWidth:cards[index].getBoundingClientRect().left-first;
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){el.scrollLeft=target;updateScroll();return;}
  el.dataset.paging='';
  const since=performance.now();
  const frame=(now:number)=>{
    const progress=Math.min(1,(now-since)/180);
    el.scrollLeft=start+(target-start)*(1-Math.pow(1-progress,3));
    if(progress<1) pageFrame=requestAnimationFrame(frame);
    else {stopPaging();updateScroll();}
  };
  pageFrame=requestAnimationFrame(frame);
}
function planPath(item: StudySet) { return '/sets/' + encodeURIComponent(item.id) + '/plan'; }
function resumeLabel(item: StudySet) {
  if(!item.goal_count)return '开始规划';
  return item.task_count&&item.completed_count===item.task_count?'回顾计划':'继续学习';
}
function visitedLabel(value: string | null) {
  if (!value) return '还未打开，从这里开始';
  return '上次访问 ' + new Date(value).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' });
}

watch([track,active], ([element,visible]) => {
  observer?.disconnect();
  if (element && visible) { observer = new ResizeObserver(updateScroll); observer.observe(element); }
  updateScroll();
}, { flush: 'post' });
watch(focus.changeCount,()=>{if(active.value&&focus.session.value?.outcome==='accepted')void load(true);});
watch(taskActivity,change=>{if(active.value&&(!change.intent||change.receipt))void load(true);});
onActivated(() => {
  viewport=home.value?.closest('main')??null;
  viewport?.addEventListener('scroll',releaseScrollSpace,{passive:true});
  void load();active.value=true;
});
onDeactivated(() => {
  viewport?.removeEventListener('scroll',releaseScrollSpace);viewport=null;scrollFloor.value=0;
  active.value=false;++generation;stopPaging();observer?.disconnect();
});
onUnmounted(() => {stopPaging();observer?.disconnect();});
</script>

<template>
  <div ref="home" class="home-view" :style="scrollFloor?{minHeight:'calc(100% + '+scrollFloor+'px)'}:undefined">
    <header class="page-heading"><div><h1>主页</h1><p class="page-subtitle">{{ dateLabel(today,true) }}</p></div></header>
    <section v-if="!loading&&!error&&resumeSet" class="home-continue" aria-label="继续学习">
      <RouterLink data-action="nav" :to="planPath(resumeSet)" class="home-resume-card action-embedded" :aria-label="resumeLabel(resumeSet)+'：'+resumeSet.name">
        <div>
          <span class="home-resume-label">继续学习</span>
          <h2>{{ resumeSet.name }}</h2>
          <p>{{ resumeSet.primary_goal_title || resumeSet.description || '尚未生成学习计划' }}</p>
          <span class="button primary"><BookOpen :size="15"/>{{ resumeSet.goal_count?'打开学习计划':'开始规划' }}</span>
        </div>
        <div v-if="todayPending!==null" class="home-resume-count"><span>今天待完成</span><strong>{{ todayPending }} 项</strong><span>{{ dateLabel(today,true) }}</span></div>
      </RouterLink>
    </section>

    <section class="home-library" aria-labelledby="home-library-title" :aria-busy="loading">
      <div class="home-section-heading">
        <h2 id="home-library-title">我的学习集</h2>
        <RouterLink data-action="nav" to="/sets" class="home-text-link action-control action-link">查看全部 <ArrowUpRight :size="15" /></RouterLink>
      </div>

      <div v-if="loading" class="home-loading" role="status">
        <span class="sr-only">正在读取学习集…</span>
        <span v-for="index in 4" :key="index" class="home-skeleton" aria-hidden="true" />
      </div>
      <div v-else-if="error" class="home-state home-error" role="alert">
        <LibraryBig :size="30" aria-hidden="true" /><h3>暂时无法读取学习集</h3>
        <p>{{ error }}</p><button data-action="load" v-action-pending="loading" class="button secondary action-control action-outline" @click="load()"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重新加载学习集</button>
      </div>
      <template v-else-if="items.length">
        <ul ref="track" class="home-set-track" aria-label="最近学习集" @scroll.passive="updateScroll" @wheel.passive="stopPaging" @pointerdown.passive="stopPaging">
          <li v-for="(item, index) in recentSets" :key="item.id">
            <RouterLink data-action="nav" :to="planPath(item)" class="home-set-card action-embedded" :aria-label="'打开学习集：' + item.name">
              <span class="set-cover-icon"><LibraryBig :size="17"/></span>
              <div class="home-set-name"><h3 :title="item.name">{{ item.name }}</h3></div>
              <p class="home-set-description" :title="item.description || item.primary_goal_title || ''">{{ item.description || item.primary_goal_title || '从一个目标开始，慢慢找到自己的节奏。' }}</p>
              <div class="home-set-meta"><span>{{ visitedLabel(item.last_visited_at) }}</span><span>打开 <ArrowUpRight :size="13"/></span></div>
            </RouterLink>
          </li>
        </ul>
        <div class="home-carousel-footer"><span aria-live="polite" aria-atomic="true">{{ firstVisible }}–{{ lastVisible }} / {{ items.length>8 ? '最近 8 个 · 共 '+items.length+' 个学习集' : items.length+' 个学习集' }}</span><div v-if="canScrollBack || canScrollForward" aria-label="学习集翻页"><button data-action="rail" class="icon-button action-control action-icon" aria-label="向前查看学习集" :disabled="!canScrollBack" @click="scrollSets(-1)"><ChevronLeft :size="17" /></button><button data-action="rail" class="icon-button action-control action-icon" aria-label="向后查看学习集" :disabled="!canScrollForward" @click="scrollSets(1)"><ChevronRight :size="17" /></button></div></div>
      </template>
      <div v-else class="home-state">
        <span class="home-empty-symbol" aria-hidden="true"><LibraryBig :size="29" /></span>
        <h3>从一个想学会的东西开始</h3>
        <p>创建学习集，把目标、计划和每一次进步收在一起。<br>已有学习集归档后，可在“我的学习集”中恢复。</p>
        <RouterLink data-action="modalnav" class="button primary action-control action-primary" to="/sets?create=1"><Plus :size="16" />创建第一个学习集</RouterLink>
      </div>
    </section>

    <LearningRhythm v-if="!error&&rhythmSet" :set-id="rhythmSet.id" :set-name="rhythmLabel" @before-display="holdScrollSpace">
      <template #selection="{reading}">
        <div class="rhythm-selection" :class="{'is-reading':reading}">
          <Layers3 :size="16" aria-hidden="true"/>
          <label class="sr-only" for="home-rhythm-set">查看学习集</label>
          <select data-action="pick" v-select-menu id="home-rhythm-set" :value="rhythmSetId" @change="selectRhythmSet(($event.target as HTMLSelectElement).value)">
            <button type="button"><span>{{ rhythmLabel }}</span></button>
            <option v-for="option in setOptions" :key="option.id" :value="option.id">{{ option.label }}</option>
          </select>
          <span v-if="reading" class="rhythm-read-feedback" aria-hidden="true"><i></i><span>正在读取 {{ rhythmLabel }}…</span></span>
        </div>
      </template>
    </LearningRhythm>
    <RouterLink v-if="items.length" to="/sets?create=1" class="home-text-link">创建新的学习集 <Plus :size="14"/></RouterLink>
  </div>
</template>
