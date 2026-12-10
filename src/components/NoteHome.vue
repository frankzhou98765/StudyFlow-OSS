<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {AudioLines,BookOpen,ChevronRight,Clapperboard,Library,List,MessagesSquare,Pencil,Plus,RotateCcw,Search,Upload} from 'lucide-vue-next';
import {bareLink,sourceKind} from '../noteSources';
import type {LearningNote,NoteList,NoteSource} from '../noteTypes';
import type {ResearchSource} from '../workspaceApi';
import NoteReader from './NoteReader.vue';
const props=defineProps<{setId:string;setName:string;sources:ResearchSource[];notes:LearningNote[];reading:LearningNote|null;counts:NoteList['counts'];total:number;more:boolean;loading:boolean;draft:string}>();
const query=defineModel<string>('query',{required:true}),filter=defineModel<'active'|'review'|'archived'>('filter',{required:true}),sourceId=defineModel<string>('sourceId',{required:true});
const emit=defineEmits<{create:[];upload:[];stage:[name:'library'|'media'|'chat'|'review'];read:[n:LearningNote];edit:[n:LearningNote];review:[n:LearningNote];peek:[link:NoteSource];more:[]}>();
const empty=computed(()=>!props.counts.active&&!props.counts.archived&&!query.value&&!sourceId.value&&filter.value==='active');
const mobileIndex=ref(false);
watch(()=>props.setId,()=>mobileIndex.value=false);
const shortcuts=[
 {name:'教程视频',description:'B 站链接或本地视频',icon:Clapperboard,action:'media',tone:'mint'},
 {name:'课本批注',description:'选择原文，写下理解',icon:BookOpen,action:'library',tone:'ochre'},
 {name:'对话转笔记',description:'摘录对话中的问答',icon:MessagesSquare,action:'chat',tone:'lilac'},
 {name:'语音笔记',description:'上传录音或直接录制',icon:AudioLines,action:'media',tone:'teal'}
] as const;
function select(n:LearningNote){mobileIndex.value=false;emit('read',n);}
function typeOf(n:LearningNote){const link=n.sources.find(l=>props.sources.find(s=>s.id===l.source_id)?.kind==='video')||n.sources[0];return link?sourceKind(props.sources.find(s=>s.id===link.source_id)).label+'笔记':'文字笔记';}
</script>
<template>
 <section class="note-home">
  <header class="studio-head"><div><h1>学习笔记</h1><p>{{setName}} · {{empty?'0 篇笔记':counts.active+' 篇使用中 · '+counts.review+' 篇待复习'}}</p></div>
   <div class="studio-actions"><button v-if="empty" class="button secondary" @click="emit('stage','library')"><Library/>资料库</button>
   <template v-else><button class="button secondary desktop-action" @click="emit('stage','review')"><RotateCcw/>开始复习</button><button class="button secondary" @click="emit('create')"><Plus/>{{draft?'继续草稿':'新建笔记'}}</button><button class="button primary desktop-action" @click="emit('upload')"><Upload/>上传文件</button></template></div>
  </header>
  <div v-if="empty" class="onboarding">
   <article class="studio-card empty-paper"><div class="empty-illustration" aria-hidden="true"><i class="back"></i><i class="front"><b></b><span></span><span></span><span></span></i><Pencil/></div>
    <h2>{{draft?'继续上次没写完的笔记':'这里还没有笔记'}}</h2><p>{{draft?'「'+draft+'」已暂存在这个浏览器。':'直接写下自己的理解，也可以从一段课本原文开始。'}}</p>
    <div class="studio-actions"><button class="button primary" @click="emit('create')"><component :is="draft?Pencil:Plus"/>{{draft?'继续草稿':'写第一篇笔记'}}</button><button class="button secondary" @click="emit('upload')"><Upload/>上传资料</button></div>
   </article>
   <aside class="studio-card shelf"><header><h2>学习集里的资料</h2><small>{{sources.length}} 份</small></header>
    <button v-for="s in sources.slice(0,3)" :key="s.id" class="studio-row" @click="emit('peek',bareLink(s.id))"><video v-if="s.kind==='video'&&(s.has_original||s.original_id)" muted playsinline preload="metadata" :src="'/api/v1/study-sets/'+setId+'/note-materials/'+s.id+'/original#t=0.1'" aria-hidden="true"/>
     <i v-else class="studio-token" :class="s.kind?'mint':'ochre'"><component :is="sourceKind(s).icon"/></i><span><b>{{s.title}}</b><small>{{sourceKind(s).label}}{{s.pages?.length?' · '+s.pages.length+(/\.pptx$/i.test(s.filename||'')?' 张':' 页'):''}}</small></span><ChevronRight/></button>
    <p v-if="!sources.length" class="shelf-empty">上传课本、课件或录音后，可以在这里打开原文。</p>
   </aside>
  </div>
  <h2 v-if="empty" class="from-content">从已有内容创建</h2>
  <nav class="note-shortcuts studio-card" :class="{populated:!empty,'directory-shortcuts':mobileIndex||!reading}" aria-label="创建笔记的方式">
   <button v-for="s in shortcuts" :key="s.name" class="studio-row" @click="emit('stage',s.action)"><i class="studio-token" :class="s.tone"><component :is="s.icon"/></i><span><b>{{s.name}}</b><small>{{s.description}}</small></span><ChevronRight/></button>
  </nav>
  <div v-if="!empty" class="reading-layout" :class="{browsing:mobileIndex||!reading}">
   <aside class="studio-card notes-index" aria-label="学习笔记列表">
    <header><h2>我的笔记</h2><button class="quiet-action" @click="emit('stage','library')"><Library/>资料库</button></header>
    <div class="mobile-index-actions"><button type="button" class="quiet-action" @click="emit('stage','review')"><RotateCcw/>开始复习</button><button type="button" class="quiet-action" @click="emit('upload')"><Upload/>上传文件</button></div>
    <label class="index-search"><Search :size="15"/><input v-model="query" aria-label="搜索学习笔记" maxlength="200" placeholder="搜索标题或正文"></label>
    <div class="index-tabs" aria-label="笔记状态"><button v-for="tab in (['active','review','archived'] as const)" :key="tab" :aria-pressed="filter===tab" @click="filter=tab">{{{active:'使用中',review:'待复习 '+counts.review,archived:'已归档'}[tab]}}</button></div>
    <div class="index-meta"><small>{{total}} 篇笔记</small><select v-model="sourceId" aria-label="按来源筛选"><option value="">全部来源</option><option v-for="s in sources" :key="s.id" :value="s.id">{{s.title}}</option></select></div>
    <button v-for="n in notes" :key="n.id" class="note-item" :aria-pressed="reading?.id===n.id" @click="select(n)"><small>{{typeOf(n)}} <time>{{new Date(n.updated_at).toLocaleDateString('zh-CN')}}</time></small><b>{{n.title}}</b><span>{{n.excerpt||'尚无正文'}}</span></button>
    <p v-if="!notes.length" class="index-empty">{{loading?'正在读取…':query||sourceId?'没有匹配的笔记。':filter==='archived'?'没有已归档的笔记。':filter==='review'?'暂无待复习笔记。':'没有使用中的笔记。'}}</p>
    <button v-if="more" type="button" class="quiet-action" :disabled="loading" @click="emit('more')">继续加载笔记</button>
   </aside>
   <div v-if="reading" class="reader-wrap studio-card"><button class="mobile-directory" @click="mobileIndex=true"><List :size="16"/>笔记目录<ChevronRight :size="14"/>{{total}} 篇</button>
    <NoteReader :key="reading.id" :note="reading" :sources="sources" @edit="emit('edit',reading)" @peek="emit('peek',$event)" @review="emit('review',reading)"/>
   </div>
  </div>
 </section>
</template>
