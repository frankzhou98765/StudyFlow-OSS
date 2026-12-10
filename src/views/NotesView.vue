<script setup lang="ts">
import {ChevronRight} from 'lucide-vue-next';
import {computed,defineAsyncComponent,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import NoteHome from '../components/NoteHome.vue';
import NoteEditor from '../components/NoteEditor.vue';
import NoteWorkbench from '../components/NoteWorkbench.vue';
import {bareLink,position,sameAnchor} from '../noteSources';
import {workspaceApi,type ResearchSource} from '../workspaceApi';
import type {LearningNote,NoteFields,NoteList,NoteSource,NoteSuggestion} from '../noteTypes';
import type {State,Task} from '../types';
import {userStorage} from '../userStorage';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import '../styles/note-studio.css';

const SourceManager=defineAsyncComponent(()=>import('../components/SourceManager.vue'));
const props=defineProps<{scopeSetId:string}>(),route=useRoute(),router=useRouter(),w=useLearningWorkspace();
const bench=ref<InstanceType<typeof NoteWorkbench>>(),manager=ref<InstanceType<typeof SourceManager>>(),stage=ref('');
const notes=ref<LearningNote[]>([]),reading=ref<LearningNote|null>(null),selected=ref<LearningNote|null>(null),sources=ref<ResearchSource[]>([]);
const counts=ref({active:0,archived:0,review:0}),total=ref(0),next=ref<number|null>(null),query=ref(''),filter=ref<'active'|'review'|'archived'>('active'),sourceId=ref('');
const stageTitles:Record<string,string>={library:'课本与资料',media:'视频与录音',chat:'对话转笔记',ink:'手写批注',ai:'AI 整理',review:'复习笔记'};
const started=ref(false),loaded=ref(false),loading=ref(false),editing=ref(false),busy=ref(false),error=ref(''),notice=ref(''),draftTitle=ref('');
const form=ref<NoteFields>(empty()),baseline=ref(''),tasks=ref<Task[]>([]),history=ref<LearningNote[]>([]);
const appendChoices=ref<LearningNote[]>([]),appendNext=ref<number|null>(null);
const goals=computed(()=>w.goals.value.filter(g=>g.study_set_id===props.scopeSetId));
const editorTitle=computed(()=>selected.value?.archived?'归档笔记':selected.value||form.value.sources.length||form.value.supplement||form.value.passages?.length?'编辑笔记':'新建笔记');
const setName=computed(()=>w.sets.value.find(s=>s.id===props.scopeSetId)?.name||'');
const ids=computed(()=>editing.value?[...new Set(form.value.sources.map(s=>s.source_id))]:[]);
const dirty=computed(()=>editing.value&&JSON.stringify(form.value)!==baseline.value);
const base=()=>'/study-sets/'+encodeURIComponent(props.scopeSetId);
let live=true,epoch=0,listTicket=0,detailTicket=0,readTicket=0,taskTicket=0,targetTicket=0,locationTicket=0,hydrateLock=false;
let scope='',timer:ReturnType<typeof setTimeout>|undefined;
function empty():NoteFields{return {title:'',body:'',goal_id:null,task_id:null,sources:[],question:'',in_review:false,supplement:'',passages:[]};}
function draftKey(id:string|null=null){return 'zhixu.note.draft.'+props.scopeSetId+'.'+(id||'new');}
function stored(id:string|null=null):NoteFields|null{
 try{const d=JSON.parse(userStorage.getItem(draftKey(id))||'null');if(d&&typeof d.body==='string'&&typeof d.title==='string'&&Array.isArray(d.sources))return {...empty(),...d};}catch{}
 return null;
}
function draftLabel(){const d=stored();draftTitle.value=d&&(d.title.trim()||d.body.trim()||d.supplement?.trim()||d.question?.trim()||d.in_review||d.sources.length||d.goal_id)?d.title.trim()||'未命名笔记':'';}
function remember(){
 if(!editing.value||hydrateLock||selected.value?.archived||!live)return;
 try{const key=draftKey(selected.value?.id);if(dirty.value)userStorage.setItem(key,JSON.stringify(form.value));else userStorage.removeItem(key);}
 catch{notice.value='浏览器无法暂存草稿，请及时保存笔记。';}
}
watch(form,remember,{deep:true,flush:'sync'});
function hydrate(data:NoteFields,note:LearningNote|null){
 hydrateLock=true;selected.value=note;editing.value=true;
 const fields={...empty(),title:data.title,body:data.body,goal_id:data.goal_id,task_id:data.task_id,question:data.question||'',in_review:!!data.in_review,supplement:data.supplement||'',passages:data.passages||[],sources:data.sources};
 baseline.value=JSON.stringify(fields);form.value=JSON.parse(baseline.value);
 const draft=note?.archived?null:stored(note?.id);if(draft&&JSON.stringify(draft)!==baseline.value){form.value=draft;notice.value='已恢复这份笔记的未保存草稿。';}
 history.value=[];appendChoices.value=[];appendNext.value=null;hydrateLock=false;void loadTasks();
}
async function loadTasks(){
 const seq=++taskTicket,gid=form.value.goal_id;tasks.value=[];if(!gid)return;
 try{const s=await workspaceApi<State>('/goals/'+gid+'/state');if(seq===taskTicket&&s.goal.study_set_id===props.scopeSetId)tasks.value=s.tasks;}
 catch(e){if(seq===taskTicket)error.value=(e as Error).message;}
}
async function loadSources(){const g=epoch;try{const s=await workspaceApi<ResearchSource[]>(base()+'/sources');if(live&&g===epoch)sources.value=s;}catch(e){if(live&&g===epoch)error.value=(e as Error).message;}}
async function readNote(n:Pick<LearningNote,'id'>){
 const t=++readTicket,g=epoch;
 try{const full=await workspaceApi<LearningNote>(base()+'/notes/'+n.id);if(live&&g===epoch&&t===readTicket&&!editing.value)reading.value=full;}
 catch(e){if(live&&t===readTicket)error.value=(e as Error).message;}
}
async function load(more=false){
 const t=++listTicket,g=epoch;loading.value=true;
 const params=new URLSearchParams({q:query.value,archived:String(filter.value==='archived'),review_only:String(filter.value==='review'),offset:String(more?next.value||0:0)});
 if(sourceId.value)params.set('source_id',sourceId.value);
 try{const data=await workspaceApi<NoteList>(base()+'/notes?'+params);
  if(!live||t!==listTicket||g!==epoch)return;
  counts.value=data.counts;notes.value=more?[...notes.value,...data.items]:data.items;total.value=data.total;next.value=data.next_offset;loaded.value=true;
  if(!editing.value&&!more&&!route.query.write&&!route.query.task){
   const linked=route.query.note;
   const chosen=data.items.find(n=>n.id===linked)||data.items.find(n=>n.id===reading.value?.id)||data.items[0];
   if(chosen&&chosen.id!==reading.value?.id)await readNote(chosen);else if(!chosen){++readTicket;reading.value=null;}
  }
 }catch(e){if(live&&t===listTicket)error.value=(e as Error).message;}
 finally{if(t===listTicket)loading.value=false;}
}
async function locate(write:'new'|'edit'|null,id?:string,replace=false){
 if(!live||route.name!=='study-notes'||route.params.setId!==props.scopeSetId)return;
 const q={...route.query};for(const k of ['write','note','fromChat','message','videoShare','task','goal'])delete q[k];
 if(write)q.write=write;if(id)q.note=id;
 const to={path:route.path,query:q};if(router.resolve(to).fullPath!==route.fullPath)await router[replace?'replace':'push'](to);
}
function newFields(){
 const f=empty();
 if(typeof route.query.goal==='string'&&goals.value.some(g=>g.id===route.query.goal)){
  f.goal_id=route.query.goal;f.task_id=typeof route.query.task==='string'?route.query.task:null;
 }
 return f;
}
async function create(){
 if(busy.value)return;remember();++detailTicket;++readTicket;error.value='';notice.value='';hydrate(newFields(),null);
 await locate('new');
}
async function open(n:Pick<LearningNote,'id'>,navigate=true){
 if(busy.value)return;remember();const t=++detailTicket,g=epoch;++readTicket;error.value='';notice.value='';
 try{const data=await workspaceApi<LearningNote>(base()+'/notes/'+n.id);if(!live||g!==epoch||t!==detailTicket)return;
  hydrate(data,data);if(navigate)await locate('edit',data.id);
 }catch(e){if(t===detailTicket)error.value=(e as Error).message;}
}
function closeEditor(){
 remember();++taskTicket;++detailTicket;editing.value=false;selected.value=null;form.value=empty();draftLabel();
}
async function home(){
 if(busy.value)return;error.value='';notice.value='';const previous=selected.value;closeEditor();
 if(previous)reading.value=previous;await locate(null,previous?.id,true);await load();
}
async function choose(n:LearningNote){await readNote(n);if(reading.value?.id===n.id)await locate(null,n.id,true);}
function chooseGoal(){form.value.task_id=null;void loadTasks();}
async function ensureEditor(){if(!editing.value||selected.value?.archived)await create();}
async function addSource(s:ResearchSource,links:NoteSource[],body:string){
 const g=epoch;await ensureEditor();if(!live||g!==epoch||!editing.value)return;
 sources.value=[s,...sources.value.filter(source=>source.id!==s.id)];
 for(const link of links){if(!form.value.sources.some(v=>sameAnchor(v,link)))form.value.sources.push(link);}
 if(!form.value.title.trim())form.value.title=s.title;
 const text=body.trim();if(text&&form.value.body.length+text.length+2<=200000)form.value.body=[form.value.body,text].filter(Boolean).join('\n\n');
 notice.value='资料已加入草稿，可编辑或进行 AI 整理。';
}
async function excerpt(link:NoteSource){const s=sources.value.find(s=>s.id===link.source_id);if(s)await addSource(s,[link],link.quote);}
async function changeSource(id:string,checked:boolean){
 const g=epoch;await ensureEditor();if(!live||g!==epoch||!editing.value)return;
 const old=form.value.sources;

 const next=checked?(old.some(s=>s.source_id===id)?old:[...old,bareLink(id)]):old.filter(s=>s.source_id!==id);
 form.value.passages=(form.value.passages||[]).map(p=>({...p,refs:p.refs.map(i=>old[i]?next.findIndex(l=>sameAnchor(l,old[i])):-1).filter(i=>i>=0)})).filter(p=>p.refs.length);
 form.value.sources=next;
}
function apply(d:NoteSuggestion){
 const steps=d.steps.map((s,i)=>({text:(i+1)+'. '+s.text.trim().replace(/\s*\r?\n\s*/g,' '),refs:s.refs.map(j=>form.value.sources.findIndex(l=>sameAnchor(l,d.sources[j]))).filter(j=>j>=0)}));
 form.value.title=d.title;form.value.body=steps.map(s=>s.text).join('\n\n');form.value.passages=steps.filter(s=>s.refs.length);form.value.question=d.question;form.value.in_review=true;notice.value='整理建议已放入草稿。';
}
async function targets(q:string,more=false){
 const t=++targetTicket;try{const r=await workspaceApi<NoteList>(base()+'/notes?q='+encodeURIComponent(q)+'&offset='+(more?appendNext.value||0:0));
 if(live&&t===targetTicket){appendChoices.value=more?[...appendChoices.value,...r.items]:r.items;appendNext.value=r.next_offset;}}
 catch(e){if(live&&t===targetTicket)error.value=(e as Error).message;}
}
async function save(appendId?:string){
 if(busy.value||!editing.value||selected.value?.archived)return;
 const target=appendId?appendChoices.value.find(n=>n.id===appendId):null;if(appendId&&!target)return;
 const note=selected.value,g=epoch,key=draftKey(note?.id);busy.value=true;error.value='';
 try{const f=form.value;const links=f.sources.map(s=>({...s,page:s.page?Number(s.page):null}));
  const data=target?{expected_revision:target.revision,body:f.body,sources:links,question:f.question,in_review:f.in_review,supplement:f.supplement,passages:f.passages}:{...f,sources:links,...(note?{expected_revision:note.revision}:{})};
  const saved=await workspaceApi<LearningNote>(base()+'/notes'+(target?'/'+target.id+'/append':note?'/'+note.id:''),note&&!target?'PATCH':'POST',data);
  if(!live||g!==epoch)return;
  editing.value=false;try{userStorage.removeItem(key);}catch{}closeEditor();
  reading.value=saved;filter.value='active';query.value='';sourceId.value='';
  notice.value=target?'已追加到「'+saved.title+'」。':'笔记已保存。';await locate(null,saved.id,true);await load();
 }catch(e){if(live&&g===epoch)error.value=(e as Error).message;}finally{if(g===epoch)busy.value=false;}
}
async function toggleArchive(){
 const n=selected.value;if(!n||busy.value)return;if(dirty.value){error.value='请先保存当前修改，再归档笔记。';return;}
 const g=epoch;busy.value=true;error.value='';
 try{const v=await workspaceApi<LearningNote>(base()+'/notes/'+n.id+'/archive','POST',{archived:!n.archived,expected_revision:n.revision});
 if(!live||g!==epoch)return;closeEditor();reading.value=v;filter.value=v.archived?'archived':'active';query.value='';sourceId.value='';notice.value=v.archived?'已归档，正文和历史继续保留。':'笔记已恢复。';await locate(null,v.id,true);await load();}
 catch(e){if(live&&g===epoch)error.value=(e as Error).message;}finally{if(g===epoch)busy.value=false;}
}
async function readHistory(){const n=selected.value;if(!n)return;try{const vals=await workspaceApi<LearningNote[]>(base()+'/notes/'+n.id+'/history');if(live&&selected.value?.id===n.id)history.value=vals;}catch(e){if(live)error.value=(e as Error).message;}}
function download(){const n=selected.value;if(!n)return;const parts=['# '+n.title,n.body,n.supplement?'## 我的补充\n'+n.supplement:'',n.question?'## 自测问题\n'+n.question:'',...n.citations.map(c=>c.title+' · '+position(c,sources.value.find(s=>s.id===c.source_id))+(c.url?' '+c.url:'')+(c.quote?'\n> '+c.quote:''))];
 const url=URL.createObjectURL(new Blob([parts.filter(Boolean).join('\n\n')],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=n.title.replace(/[<>:"/\\|?*]/g,'_')+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),0);
}
function reviewed(n:LearningNote){if(reading.value?.id===n.id)reading.value=n;void load();}
function upload(images=false){if(images)manager.value?.showImages();else manager.value?.show();}
watch([query,filter,sourceId],()=>{if(!started.value)return;clearTimeout(timer);timer=setTimeout(()=>{void load();},160);});
watch(()=>[props.scopeSetId,route.fullPath],async()=>{
 if(route.name!=='study-notes'||route.params.setId!==props.scopeSetId)return;
 const t=++locationTicket;
 if(scope!==props.scopeSetId){
  scope=props.scopeSetId;++epoch;editing.value=false;selected.value=null;reading.value=null;loaded.value=false;notes.value=[];sources.value=[];query.value='';filter.value='active';sourceId.value='';error.value='';notice.value='';stage.value='';draftLabel();started.value=true;
  await Promise.all([load(),loadSources()]);if(!live||t!==locationTicket)return;
 }
 const q=route.query;
 if(typeof q.videoShare==='string'||typeof q.fromChat==='string'){await nextTick();if(typeof q.videoShare==='string')bench.value?.openShare(q.videoShare);else bench.value?.openChat(String(q.fromChat),Number(q.message??-1));return;}
 if(stage.value)bench.value?.start('');
 if(q.write==='new'||(q.task&&!q.note)){if(!editing.value||selected.value){remember();hydrate(newFields(),null);}return;}
 if(q.write==='edit'&&typeof q.note==='string'){if(!editing.value||selected.value?.id!==q.note)await open({id:q.note},false);return;}
 if(editing.value)closeEditor();
 if(typeof q.note==='string'&&reading.value?.id!==q.note)await readNote({id:q.note});
},{immediate:true});
onBeforeUnmount(()=>{remember();live=false;++epoch;++listTicket;++detailTicket;++readTicket;++targetTicket;++taskTicket;clearTimeout(timer);});
</script>
<template>
 <div class="notes-page note-studio">
  <p v-if="error" class="workspace-error" role="alert">{{error}} <button v-if="!editing&&!stage" type="button" class="quiet-action" @click="error='';load();loadSources()">重新读取</button></p>
  <p v-if="notice&&!stage" class="workspace-notice" role="status">{{notice}}</p>
  <Teleport v-if="editing||stage" to="#note-breadcrumb-slot"><span class="note-current"><button type="button" aria-label="返回学习笔记首页" :disabled="busy" @click="bench?.start('');home()">学习笔记</button><ChevronRight :size="13"/>{{stage?stageTitles[stage]:editorTitle}}</span></Teleport>
  <SourceManager ref="manager" :key="scopeSetId" :set-id="scopeSetId" :selected="ids" usage="notes" @note-selection="changeSource" @sources="sources=$event"><template #trigger><span hidden></span></template></SourceManager>
  <NoteWorkbench ref="bench" :key="scopeSetId" :set-id="scopeSetId" :form="form" :note="editing?selected:reading" :sources="sources" @stage="stage=$event" @source="addSource" @excerpt="excerpt" @apply="apply" @reviewed="reviewed" @refresh="loadSources"/>
  <div v-show="!stage">
   <NoteEditor v-if="editing" :key="selected?.id||'new'" v-model="form" :set-name="setName" :title="editorTitle" :note="selected" :sources="sources" :goals="goals" :tasks="tasks" :busy="busy" :dirty="dirty" :has-targets="counts.active>0" :append-choices="appendChoices" :has-more-targets="appendNext!==null" :history="history"
     @home="home" @save="save()" @append="save" @archive="toggleArchive" @download="download" @history="readHistory" @capture="bench?.start($event)" @peek="bench?.show($event)" @upload="upload" @goal="chooseGoal" @targets="targets"/>
   <NoteHome v-else-if="loaded" :set-id="scopeSetId" :set-name="setName" :sources="sources" :notes="notes" :reading="reading" :counts="counts" :total="total" :loading="loading" :more="next!==null" :draft="draftTitle"
    v-model:query="query" v-model:filter="filter" v-model:source-id="sourceId" @create="create" @upload="upload()" @stage="bench?.start($event)" @read="choose" @edit="open" @review="bench?.reviewOne($event)" @peek="bench?.show($event)" @more="load(true)"/>
   <p v-else-if="loading" class="studio-muted" role="status">正在读取学习笔记…</p>
  </div>
 </div>
</template>
