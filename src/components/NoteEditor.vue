<script setup lang="ts">
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {Archive,ArrowLeft,AudioLines,BookOpen,CheckCheck,ChevronRight,CircleCheck,Download,Highlighter,Image as ImageIcon,Library,ListChecks,Mic,Notebook,Paperclip,PenLine,Save,SlidersHorizontal,Type,Upload} from 'lucide-vue-next';
import type {Goal,Task} from '../types';
import type {LearningNote,NoteFields,NoteSource} from '../noteTypes';
import type {ResearchSource} from '../workspaceApi';
import {noteParagraphs} from '../noteSources';
import ReadingDrawer from './ReadingDrawer.vue';
import NoteToolPanel from './NoteToolPanel.vue';
import NoteSourceButton from './NoteSourceButton.vue';
const form=defineModel<NoteFields>({required:true});
const props=defineProps<{title:string;setName:string;note:LearningNote|null;sources:ResearchSource[];goals:Pick<Goal,'id'|'title'>[];tasks:Task[];busy:boolean;dirty:boolean;hasTargets:boolean;appendChoices:LearningNote[];hasMoreTargets:boolean;history:LearningNote[]}>();
const emit=defineEmits<{home:[];save:[];capture:[name:'ink'|'media'|'library'|'ai'];upload:[images:boolean];peek:[l:NoteSource];goal:[];targets:[q:string,more:boolean];append:[id:string];archive:[];download:[];history:[]}>();
const screen=window.matchMedia('(max-width:700px)'),mobile=ref(screen.matches);
const resize=()=>{mobile.value=screen.matches;panel.value='';};screen.addEventListener('change',resize);
onBeforeUnmount(()=>screen.removeEventListener('change',resize));
const panel=ref(''),raw=ref(false),bodyInput=ref<HTMLTextAreaElement>(),search=ref(''),findTarget=ref(''),target=ref(''),appendMode=ref(false);
const version=ref<LearningNote|null>(null);
const locked=computed(()=>!!props.note?.archived||props.busy);
const filled=computed(()=>!!(props.note||form.value.sources.length||form.value.supplement||form.value.passages?.length));
const saveOptions=computed(()=>!props.note&&(filled.value||(props.hasTargets&&!!form.value.body.trim())));
const cited=computed(()=>noteParagraphs(form.value.body,form.value.passages));
const rendered=computed(()=>!raw.value&&cited.value.some(p=>p.refs.length));
const taskList=computed(()=>{
 const matches=props.tasks.filter(t=>!search.value||t.title.toLowerCase().includes(search.value.toLowerCase())).slice(0,50);
 const chosen=props.tasks.find(t=>t.id===form.value.task_id);
 return chosen&&!matches.includes(chosen)?[chosen,...matches]:matches;
});
const sourceCount=computed(()=>new Set(form.value.sources.map(s=>s.source_id)).size);
const validAppend=computed(()=>!!target.value&&!!(form.value.body.trim()||form.value.sources.length||form.value.supplement?.trim()));
watch(()=>props.note?.id,()=>{raw.value=false;version.value=null;});
function act(name:'ink'|'media'|'library'|'ai'){panel.value='';emit('capture',name);}
function upload(images=false){panel.value='';emit('upload',images);}
function showText(){raw.value=true;requestAnimationFrame(()=>bodyInput.value?.focus());}
function appendSelect(){appendMode.value=true;emit('targets',findTarget.value,false);}
function save(){if(locked.value)return;if(appendMode.value){if(validAppend.value)emit('append',target.value);}else if(form.value.title.trim())emit('save');}
function dropAnchor(index:number){
 delete form.value.sources[index].offset;
 form.value.passages=(form.value.passages||[]).map(p=>({...p,refs:p.refs.filter(i=>i!==index)})).filter(p=>p.refs.length);
}
const toolList=[{icon:Upload,color:'mint',title:'上传文件',hint:'PPT、Word、PDF、图片或录音',name:'upload'},
 {icon:Library,color:'ochre',title:'从资料库添加',hint:'选择本学习集已有的资料',name:'library'},
 {icon:Highlighter,color:'lilac',title:'插入手写批注',hint:'把笔迹和文字放进同一篇笔记',name:'ink'}] as const;
</script>
<template>
 <form class="note-editor" aria-label="编辑学习笔记" @submit.prevent="save" @keydown.ctrl.s.prevent="save" @keydown.meta.s.prevent="save">
  <header class="studio-head"><div><h1>{{title}}</h1><p class="editor-subtitle"><span :title="setName">{{setName}}</span><span>·</span><span>{{note?.archived?'只读':dirty?'草稿已暂存':note?'已保存':'文字笔记'}}</span></p></div>
   <div class="studio-actions"><button type="button" class="button secondary back" aria-label="笔记首页" :disabled="busy" @click="emit('home')"><ArrowLeft/><span>笔记首页</span></button><button v-if="!note?.archived&&(form.body.trim()||sourceCount)" type="button" class="button secondary" :disabled="busy" @click="act('ai')"><ListChecks/>AI 整理</button>
   <button v-if="!note?.archived" class="button primary" :disabled="busy||(appendMode?!validAppend:!form.title.trim())"><Save/>{{busy?'正在保存…':appendMode?'确认追加':'保存笔记'}}</button></div>
  </header>
  <div class="writer-grid"><article class="studio-card writing-paper">
   <h2>{{filled?'笔记内容':'开始记录'}}</h2>
   <fieldset :disabled="locked"><label class="editor-field"><b>标题</b><input v-model="form.title" aria-label="笔记标题" maxlength="200" placeholder="给这次理解起个名字"></label>
    <div v-if="!note?.archived" class="input-tabs" aria-label="笔记输入方式"><button type="button" class="active" @click="showText"><Type/>文字</button><button type="button" @click="act('ink')"><PenLine/>手写</button><button type="button" @click="upload(true)"><ImageIcon/>图片</button><button type="button" @click="act('media')"><Mic/>录音</button></div>
    <div class="editor-field"><div class="field-title"><b>{{form.passages?.length?'整理后的正文':'正文'}}</b><button v-if="rendered&&!locked" type="button" class="quiet-action" @click="showText">编辑正文</button><button v-else-if="!rendered&&cited.some(p=>p.refs.length)" type="button" class="quiet-action" @click="raw=false">核对出处</button></div>
     <div v-if="rendered" class="cited-body"><p v-for="(p,i) in cited" :key="i">{{p.text}} <template v-for="j in p.refs" :key="j"><NoteSourceButton v-if="form.sources[j]" compact :link="form.sources[j]" :source="sources.find(s=>s.id===form.sources[j].source_id)" @click="emit('peek',form.sources[j])"/></template></p></div>
     <textarea v-else ref="bodyInput" v-model="form.body" class="write-body" aria-label="笔记正文" rows="7" maxlength="200000" placeholder="输入自己的理解，也可以粘贴讲义中的文字。"></textarea>
    </div>
   </fieldset>
   <div v-if="mobile" class="mobile-tools"><button v-if="!note?.archived" type="button" class="quiet-action" @click="panel='insert'"><Paperclip/>插入资料</button><button v-if="sourceCount" type="button" class="quiet-action" @click="panel='sources'"><BookOpen/>查看出处 · {{sourceCount}}</button><button v-else type="button" class="quiet-action" @click="panel='relation'"><SlidersHorizontal/>关联与复习</button></div>
   <fieldset :disabled="locked"><label v-if="filled" class="editor-field"><b>我的补充</b><textarea v-model="form.supplement" rows="2" maxlength="20000" placeholder="写下自己的理解"></textarea></label>
    <label class="editor-field"><b>自测问题 <small v-if="!filled">选填</small></b><textarea v-model="form.question" aria-label="自测问题" rows="1" maxlength="2000" placeholder="复习时，想先问自己什么？"></textarea></label>
   </fieldset>
   <footer class="edit-foot"><span><component :is="dirty?CheckCheck:Notebook"/>{{note?.archived?'已归档':dirty?'草稿已暂存':'草稿暂存在当前浏览器'}}</span><span>{{Array.from(form.body).length}} 字</span></footer>
  </article>
  <aside class="writer-side">
   <div v-if="mobile&&(filled||saveOptions)" class="mobile-options"><button v-if="saveOptions" type="button" @click="panel='save'"><CircleCheck/>{{appendMode?'追加到已有笔记':'新建一篇'}}</button><button v-if="sourceCount" type="button" @click="panel='relation'"><SlidersHorizontal/>{{form.in_review?'已加入待复习':'关联与复习'}}</button></div>
   <NoteToolPanel v-if="saveOptions" :mobile="mobile" :open="panel==='save'" title="保存方式" @close="panel=''">
    <div class="save-options"><button type="button" :aria-pressed="!appendMode" @click="appendMode=false">新建一篇</button><button type="button" :disabled="!hasTargets" :aria-pressed="appendMode" @click="appendSelect">追加到已有笔记</button></div>
    <small v-if="!hasTargets">这是当前学习集里的第一篇笔记。</small>
    <template v-if="appendMode"><label class="editor-field">查找目标笔记<input v-model="findTarget" @input="emit('targets',findTarget,false)"></label><label class="editor-field">目标笔记<select v-model="target" aria-label="目标笔记"><option value="">请选择</option><option v-for="n in appendChoices" :key="n.id" :value="n.id">{{n.title}}</option></select></label><button v-if="hasMoreTargets" class="quiet-action" type="button" @click="emit('targets',findTarget,true)">更多笔记</button></template>
   </NoteToolPanel>
   <NoteToolPanel v-if="!note?.archived&&(!filled||mobile||!sourceCount)" :mobile="mobile" :open="panel==='insert'" title="插入资料" :icon="Paperclip" @close="panel=''">
    <button v-for="item in toolList" :key="item.name" type="button" class="studio-row" :aria-label="item.title" :disabled="busy" @click="item.name==='upload'?upload():act(item.name)"><i class="studio-token" :class="item.color"><component :is="item.icon"/></i><span><b>{{item.title}}</b><small>{{item.hint}}</small></span><ChevronRight/></button>
   </NoteToolPanel>
   <NoteToolPanel v-if="sourceCount" :mobile="mobile" :open="panel==='sources'" title="资料与出处" @close="panel=''">
    <div class="editor-sources"><div v-for="(link,i) in form.sources" :key="i"><NoteSourceButton row :link="link" :source="sources.find(s=>s.id===link.source_id)" @click="emit('peek',link)"/>
     <details v-if="!note?.archived" class="anchor-edit"><summary>编辑引用</summary><label class="editor-field">引用原文（可选）<textarea v-model="link.quote" rows="2" maxlength="5000" @input="dropAnchor(i)"></textarea></label><label v-if="sources.find(s=>s.id===link.source_id)?.pages?.length||link.page" class="editor-field">PDF 页码（可选）<input v-model.number="link.page" type="number" min="1" @input="dropAnchor(i)"></label></details></div></div>
    <div v-if="!locked" class="source-actions"><button type="button" class="quiet-action" @click="upload()"><Upload/>上传文件</button><button type="button" class="quiet-action" @click="act('library')"><Library/>从资料库添加</button></div>
   </NoteToolPanel>
   <NoteToolPanel :mobile="mobile" :open="panel==='relation'" title="关联与复习" :icon="SlidersHorizontal" @close="panel=''"><fieldset :disabled="locked"><label class="editor-field">学习目标<select v-model="form.goal_id" aria-label="关联学习目标" @change="emit('goal')"><option :value="null">选择学习目标</option><option v-for="g in goals" :key="g.id" :value="g.id">{{g.title}}</option></select></label>
    <label v-if="form.goal_id&&tasks.length>8" class="editor-field">查找任务<input v-model="search" placeholder="按任务名称查找"></label><label class="editor-field">学习任务<select v-model="form.task_id" aria-label="关联学习任务" :disabled="!form.goal_id"><option :value="null">{{form.goal_id?'选择学习任务':'先选择学习目标'}}</option><option v-for="t in taskList" :key="t.id" :value="t.id">{{t.title}}</option></select></label><label class="checkline"><input v-model="form.in_review" type="checkbox">加入待复习</label></fieldset>
   </NoteToolPanel>
   <section v-if="note" class="studio-card note-management"><button type="button" class="quiet-action" @click="emit('download')"><Download/>导出笔记</button><button type="button" class="quiet-action" :disabled="busy" @click="emit('archive')"><Archive/>{{note.archived?'恢复笔记':'归档笔记'}}</button>
    <ReadingDrawer title="笔记历史" class="notes-history" @opened="emit('history');version=null"><template #trigger>查看笔记历史（{{note.version_count}}）</template><button v-for="n in history" :key="n.revision" type="button" class="button secondary" @click="version=n">版本 {{n.revision}}</button><article v-if="version"><h3>{{version.title}} · V{{version.revision}}</h3><p>{{version.body}}</p><p v-if="version.supplement">{{version.supplement}}</p><NoteSourceButton v-for="(l,i) in version.sources" :key="i" :link="l" :source="sources.find(s=>s.id===l.source_id)" @click="emit('peek',l)"/></article></ReadingDrawer>
   </section>
  </aside></div>
 </form>
</template>
