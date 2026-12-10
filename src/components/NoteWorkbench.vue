<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {ArrowLeft,Check,ListChecks,NotebookPen,RotateCcw,Video} from 'lucide-vue-next';
import {workspaceApi,type ResearchSource} from '../workspaceApi';
import type {LearningNote,NoteFields,NoteList,NoteMaterial,NoteSource,NoteSuggestion} from '../noteTypes';
import {bareLink,clock} from '../noteSources';
import {userStorage} from '../userStorage';
import {accountUser} from '../accountState';
import {currentModel,loadModels,selectionForSend} from '../personalModels';
import ModelPicker from './ModelPicker.vue';
import NoteCapture from './NoteCapture.vue';
import NoteSourceButton from './NoteSourceButton.vue';
import NoteSourcePeek from './NoteSourcePeek.vue';
type Stage=''|'library'|'media'|'chat'|'ink'|'ai'|'review';
const props=defineProps<{setId:string;form:NoteFields;note:LearningNote|null;sources:ResearchSource[]}>();
const emit=defineEmits<{stage:[v:Stage];source:[source:ResearchSource,links:NoteSource[],body:string];excerpt:[link:NoteSource];apply:[draft:NoteSuggestion];reviewed:[note:LearningNote];refresh:[]}>();
const page=ref<Stage>(''),peek=ref<NoteSource|null>(null),lookup=(id:string)=>props.sources.find(s=>s.id===id);
const err=ref(''),pending=ref(false),hint=ref(''),materialSearch=ref(''),initialMedia=ref<ResearchSource>();
const sharedUrl=ref('');function openShare(url:string){start('media');sharedUrl.value=url;}
const seededChat=ref<{id:string;index:number}|null>(null);
function openChat(id:string,index:number){start('chat');seededChat.value={id,index};}
const base=()=>'/study-sets/'+props.setId;
const materialChoices=computed(()=>props.sources.filter(s=>s.title.toLowerCase().includes(materialSearch.value.trim().toLowerCase())));
const candidate=ref<NoteSuggestion|null>(null),selected=ref<number[]>([]),draftText=ref(''),job=ref<{id:string;revision:number}|null>(null);
const reviewList=ref<LearningNote[]>([]),reviewNext=ref<number|null>(null),queued=ref(true),reviewNote=ref<LearningNote|null>(null),recall=ref(''),revealed=ref(false),finished=ref(false);
const railLinks=computed(()=>candidate.value?.sources||props.form.sources);
const leadVideo=computed(()=>railLinks.value.find(l=>lookup(l.source_id)?.kind==='video'));
const requestKey=computed(()=>'zhixu.note.organize.'+props.setId+'.'+(props.note?.id||'new'));
let generation=0;
function exit(){start('');}
function start(v:Stage){sharedUrl.value='';seededChat.value=null;++generation;page.value=v;emit('stage',v);err.value='';pending.value=false;hint.value='';peek.value=null;initialMedia.value=undefined;job.value=null;candidate.value=null;
 if(v==='ai'){draftText.value=props.form.body;selected.value=props.form.sources.map((_,i)=>i).slice(0,12);void recover();}
 if(v==='review'){queued.value=true;reviewNote.value=null;finished.value=false;void listReviews();}
 if(v==='library'){materialSearch.value='';emit('refresh');}}
function show(link:NoteSource){peek.value={...link};}
async function added(s:ResearchSource){const ticket=generation;pending.value=true;err.value='';try{
 const result=await workspaceApi<NoteMaterial>(base()+'/note-materials/'+s.id);if(ticket!==generation)return;
 const chars=Array.from(result.content);let links:NoteSource[];
 if(result.cues.length)links=result.cues.slice(0,12).map(c=>({source_id:s.id,page:null,second:c.second,offset:c.start,quote:chars.slice(c.start,Math.min(c.end,c.start+5000)).join('')}));
 else if(result.messages.length)links=result.messages.map(c=>({source_id:s.id,page:null,offset:c.start,quote:chars.slice(c.start,Math.min(c.end,c.start+5000)).join('')}));
 else links=[bareLink(s.id)];
 emit('source',s,links,result.content);exit();
 }catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}
async function sleep(){await new Promise(r=>setTimeout(r,500));}
type Job={id:string;revision:number;status:string;result:NoteSuggestion|null;error?:string|{message:string};progress?:{label:string}};
function signature(){return JSON.stringify([props.form.title,draftText.value,selected.value.map(i=>props.form.sources[i])]);}
function cacheJob(data:object|null){try{if(data)userStorage.setItem(requestKey.value,JSON.stringify(data));else userStorage.removeItem(requestKey.value);}catch{}}
async function poll(id:string,ticket:number){while(ticket===generation){const res=await workspaceApi<Job>('/operations/'+id+'?set_id='+props.setId);if(ticket!==generation)return;job.value={id,revision:res.revision};
 if(res.status==='succeeded'&&res.result){candidate.value=res.result;hint.value='';return;}
 if(['failed','cancelled','expired'].includes(res.status)){cacheJob(null);throw Error((typeof res.error==='string'?res.error:res.error?.message)||'本次整理已停止。');}
 hint.value=res.progress?.label||'正在整理所选内容…';await sleep();}}
async function recover(){let data:{id:string;signature:string}|null=null;try{data=JSON.parse(userStorage.getItem(requestKey.value)||'null');}catch{}if(data?.id&&data.signature===signature()){const ticket=generation;pending.value=true;try{await poll(data.id,ticket);}catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}}
async function organize(){if(pending.value)return;const ticket=generation,scope=signature();pending.value=true;err.value='';hint.value='正在提交整理范围…';try{
 if(selected.value.length>12)throw Error('每次最多选择 12 个出处。');
 if(accountUser.value&&accountUser.value.kind!=='guest')await loadModels();
 if(ticket!==generation)return;
 const choice=accountUser.value?.kind!=='guest'&&currentModel.value?await selectionForSend():null;
 let previous:{key?:string;signature?:string}|null=null;try{previous=JSON.parse(userStorage.getItem(requestKey.value)||'null');}catch{}
 const key=previous?.signature===scope&&previous.key?previous.key:crypto.randomUUID();cacheJob({key,signature:scope});
 const op=await workspaceApi<Job>(base()+'/note-organization','POST',{title:props.form.title,body:draftText.value,sources:selected.value.map(i=>props.form.sources[i]),...(choice?{model_selection:choice}:{})},key);
 if(ticket!==generation)return;cacheJob({id:op.id,key,signature:scope});await poll(op.id,ticket);
 }catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}
async function stop(){if(!job.value)return;try{await workspaceApi('/operations/'+job.value.id+'/cancel','POST',{expected_revision:job.value.revision});}catch(e){err.value=(e as Error).message;}}
function adopt(){if(candidate.value){emit('apply',candidate.value);cacheJob(null);exit();}}
async function listReviews(more=false){const ticket=++generation;pending.value=true;err.value='';try{const data=await workspaceApi<NoteList>(base()+'/notes?review_only='+queued.value+'&offset='+(more?reviewNext.value||0:0));if(ticket===generation){reviewList.value=more?[...reviewList.value,...data.items]:data.items;reviewNext.value=data.next_offset;}}
 catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}
const recallKey=(n:LearningNote)=>'zhixu.note.recall.'+props.setId+'.'+n.id;
async function begin(n:LearningNote){const ticket=++generation;pending.value=true;err.value='';try{const full=await workspaceApi<LearningNote>(base()+'/notes/'+n.id);if(ticket!==generation)return;reviewNote.value=full;revealed.value=false;finished.value=false;try{recall.value=userStorage.getItem(recallKey(full))||'';}catch{recall.value='';}}
 catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}
function rememberRecall(){if(reviewNote.value)try{userStorage.setItem(recallKey(reviewNote.value),recall.value);}catch{}}
async function grade(mastered:boolean){const n=reviewNote.value;if(!n||pending.value)return;const ticket=generation;pending.value=true;err.value='';try{const saved=await workspaceApi<LearningNote>(base()+'/notes/'+n.id+'/review','POST',{expected_revision:n.revision,answer:recall.value,mastered});if(ticket!==generation)return;
 try{userStorage.removeItem(recallKey(n));}catch{}emit('reviewed',saved);reviewNote.value=null;finished.value=true;hint.value=mastered?'已标记掌握。':'已保留在待复习中。';await listReviews();}
 catch(e){if(ticket===generation)err.value=(e as Error).message;}finally{if(ticket===generation)pending.value=false;}}
function changeSet(){start('');}watch(()=>props.setId,changeSet);onBeforeUnmount(()=>{generation++;});
function reviewOne(n:LearningNote){start('review');void begin(n);}
defineExpose({start,show,openChat,openShare,reviewOne});
</script>
<template>
 <section v-if="page" class="note-lab"><header v-if="!['chat','media','ink'].includes(page)" class="lab-head"><div><h2>{{{library:'从资料创建笔记',ai:'AI 整理笔记',review:'复习笔记'}[page as 'library'|'ai'|'review']}}</h2><p v-if="page==='ai'">先核对步骤和出处，再决定是否采用。</p></div><button type="button" class="button secondary" @click="exit"><ArrowLeft :size="15"/>返回笔记</button></header>
 <p v-if="err" role="alert" class="workspace-error">{{err}}</p>
 <NoteCapture v-if="page==='chat'||page==='media'||page==='ink'" :key="page" :set-id="setId" :mode="page" :initial="initialMedia" :shared-url="sharedUrl" :session-id="seededChat?.id" :message-index="seededChat?.index" @added="added" @close="exit"/>
 <div v-if="page==='library'" class="lab-card"><label>查找资料<input v-model="materialSearch" placeholder="输入资料名称"></label><p v-if="!materialChoices.length" class="muted">这里还没有匹配的资料。可以从笔记首页上传文件。</p><div v-for="s in materialChoices" :key="s.id" class="lib-row"><NoteSourceButton row :source="s" :link="bareLink(s.id)" @click="show(bareLink(s.id))"/><button v-if="s.kind==='video'||s.kind==='audio'" class="button secondary" type="button" @click="start('media');initialMedia=s">补充字幕</button></div></div>
 <template v-if="page==='ai'"><div class="lab-grid"><article class="lab-card draft-paper"><div class="paper-strip"><NotebookPen :size="16"/>整理建议 <small>{{candidate?'待确认':'选择整理范围'}}</small></div>
 <template v-if="candidate"><h3 class="draft-title">{{candidate.title}}</h3><ol><li v-for="(step,i) in candidate.steps" :key="i"><p>{{step.text}}</p><div class="proofs"><NoteSourceButton v-for="j in step.refs" :key="j" :link="candidate.sources[j]" :source="lookup(candidate.sources[j].source_id)" @click="show(candidate.sources[j])"/></div></li></ol><div class="quiz"><b>留给复习的问题</b><p>{{candidate.question}}</p></div><p v-if="candidate.demo" class="muted">演示模式 · 根据本次输入摘录</p><footer><button class="button secondary" @click="cacheJob(null);exit()">保留我的原稿</button><button class="button primary" @click="adopt"><Check :size="15"/>采用建议</button></footer></template>
 <template v-else><label>本次整理的原稿<textarea v-model="draftText" rows="7" :disabled="pending"></textarea></label><small class="muted">仅处理本框和勾选的出处，总计最多 16,000 字。未选段的单份资料取开头最多 2,000 字。</small><div class="proof-select" v-for="(l,i) in form.sources" :key="i"><label><input v-model="selected" type="checkbox" :disabled="pending" :value="i">{{lookup(l.source_id)?.title||'关联资料'}}</label><NoteSourceButton :link="l" :source="lookup(l.source_id)" @click="show(l)"/></div>
 <footer><ModelPicker v-if="accountUser&&accountUser.kind!=='guest'"/><span v-if="pending" role="status">{{hint}}</span><button v-if="pending&&job" class="button secondary" type="button" @click="stop">停止整理</button><button v-if="!pending" type="button" class="button primary" :disabled="!draftText.trim()&&!selected.length" @click="organize"><ListChecks :size="16"/>开始整理</button></footer></template></article>
 <aside class="lab-card sources-rail"><h3>引用的资料</h3><button v-if="leadVideo" type="button" class="lead-video" :aria-label="'回看视频 '+(leadVideo.second!=null?clock(leadVideo.second):'原片')" @click="show(leadVideo)"><video v-if="lookup(leadVideo.source_id)?.has_original||lookup(leadVideo.source_id)?.original_id" :src="'/api/v1'+base()+'/note-materials/'+leadVideo.source_id+'/original#t='+(leadVideo.second||0.1)" muted playsinline preload="metadata" aria-hidden="true"/><span><Video :size="22"/>教程视频</span><strong>{{lookup(leadVideo.source_id)?.title}}</strong><time v-if="leadVideo.second!=null">{{clock(leadVideo.second)}}</time></button><NoteSourceButton v-for="(l,i) in railLinks.filter(x=>x!==leadVideo)" :key="i" row :source="lookup(l.source_id)" :link="l" @click="show(l)"/><p v-if="!form.sources.length" class="muted">本次使用笔记原稿。</p><h4>我原来写的</h4><blockquote>{{form.body||'尚未填写正文'}}</blockquote></aside></div></template>
 <template v-if="page==='review'"><div v-if="!reviewNote" class="lab-card"><div class="review-tabs"><button type="button" :aria-pressed="queued" @click="queued=true;listReviews()">待复习</button><button type="button" :aria-pressed="!queued" @click="queued=false;listReviews()">全部笔记</button></div><p v-if="finished" role="status">{{hint}}</p><p v-if="!reviewList.length&&!pending" class="muted">{{queued?'暂无待复习笔记。可从「全部笔记」开始。':'还没有可以复习的笔记。'}}</p><button v-for="n in reviewList" :key="n.id" type="button" class="review-row" @click="begin(n)"><span>{{n.title}}</span><RotateCcw :size="16"/></button><button v-if="reviewNext!=null" class="button secondary" @click="listReviews(true)">加载更多</button></div>
 <div v-else class="lab-grid"><article class="lab-card"><p class="muted">{{reviewNote.title}}</p><h3>{{reviewNote.question||'你还记得这篇笔记的要点吗？'}}</h3><label>我的回答<textarea v-model="recall" rows="4" maxlength="10000" @input="rememberRecall"></textarea></label><button v-if="!revealed" type="button" class="button primary" @click="revealed=true">核对答案</button><template v-else><h4>笔记中的答案</h4><p class="pre">{{reviewNote.body||'这篇笔记没有正文，可核对资料出处。'}}</p><template v-if="reviewNote.supplement"><h4>我的补充</h4><p class="pre">{{reviewNote.supplement}}</p></template><footer><button type="button" class="button secondary" :disabled="pending" @click="grade(false)">再练一次</button><button type="button" class="button primary" :disabled="pending" @click="grade(true)">已掌握</button></footer></template></article><aside v-if="revealed" class="lab-card sources-rail"><h3>回看出处</h3><NoteSourceButton v-for="(l,i) in reviewNote.sources" :key="i" row :link="l" :source="lookup(l.source_id)" @click="show(l)"/><p v-if="!reviewNote.sources.length" class="muted">这篇笔记尚无关联资料。</p></aside></div></template></section>
 <NoteSourcePeek v-if="peek" :set-id="setId" :link="peek" :allow-select="page==='library'||(!page&&!note?.archived)" :return-label="page==='ai'?'返回整理稿':page==='review'?'返回复习':'返回笔记'" @close="peek=null" @select="link=>{emit('excerpt',link);if(page==='library')exit();}"/>
</template>
<style scoped>
.lead-video{position:relative;isolation:isolate;overflow:hidden;padding:16px;display:grid;align-content:end;gap:8px;min-height:125px;border-radius:9px;background:#254b3d;color:#fff;text-align:left}.lead-video>video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:-2}.lead-video::before{content:'';position:absolute;inset:0;background:linear-gradient(0deg,#143a2ee8,transparent);z-index:-1}.lead-video>span{display:flex;align-items:center;gap:8px;font-size:12px}.lead-video strong{padding-right:45px}.lead-video time{position:absolute;right:12px;bottom:15px;padding:2px 5px;border-radius:4px;background:#18382d;font-size:12px}.note-lab{margin:10px 0 18px}.lab-head,.lab-card footer,.proof-select,.review-tabs,.lib-row{display:flex;align-items:center;gap:10px}.lab-head{justify-content:space-between;margin:0 0 18px}.lab-head h2{font-size:24px}.lab-head p,.muted{font-size:13px;color:var(--muted);line-height:1.7}.lab-card{border:1px solid var(--border);background:var(--surface);border-radius:13px;padding:21px;min-width:0}.lab-grid{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(245px,.9fr);gap:18px;align-items:start}.lab-card label{display:grid;gap:7px;margin:12px 0;font-size:13px}.lab-card input:not([type=checkbox]),.lab-card textarea{border:1px solid var(--border);border-radius:7px;padding:9px;background:var(--surface-muted);color:var(--text);width:100%;font:inherit}.lab-card footer{border-top:1px solid var(--border);margin-top:16px;padding-top:13px;justify-content:flex-end;flex-wrap:wrap}.lab-card h3{font-size:18px;margin:0 0 12px}.lab-card h4{margin:15px 0 7px}.draft-paper{overflow:hidden}.paper-strip{display:flex;gap:8px;align-items:center;color:var(--success);border-bottom:1px solid var(--border);padding:0 0 12px;margin-bottom:15px}.paper-strip small{margin-left:auto;color:var(--muted)}.lab-card .draft-title{font-size:28px;font-family:Georgia,'SimSun',serif}.draft-paper ol{padding-left:25px}.draft-paper li{padding:10px 0;border-top:1px solid var(--border)}.draft-paper li p,.pre,.sources-rail blockquote{white-space:pre-wrap;line-height:1.75;overflow-wrap:anywhere}.proofs{display:flex;flex-wrap:wrap;gap:6px;margin-top:5px}.sources-rail{display:grid;gap:7px}.sources-rail blockquote,.quiz{border-left:3px solid var(--success);padding:9px 12px;background:var(--surface-muted);margin:0}.proof-select{justify-content:space-between}.proof-select label{display:flex;align-items:center}.lib-row{margin:7px 0}.review-tabs button,.review-row{min-height:42px;padding:6px 10px}.review-tabs [aria-pressed=true]{background:var(--success-soft);color:var(--success);border-radius:7px}.review-row{display:flex;justify-content:space-between;text-align:left;width:100%;border-bottom:1px solid var(--border)}.review-row:hover{background:var(--surface-muted)}@media(max-width:800px){.lab-grid{grid-template-columns:1fr}.lab-card{padding:15px}}
</style>
