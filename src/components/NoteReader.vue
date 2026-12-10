<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import {ArrowRight,ArrowUpRight,Check,Clapperboard,NotebookPen,Pencil,Play,RotateCcw} from 'lucide-vue-next';
import type {LearningNote,NoteSource} from '../noteTypes';
import type {ResearchSource} from '../workspaceApi';
import {clock,noteParagraphs,sourceKind} from '../noteSources';
import NoteSourceButton from './NoteSourceButton.vue';
const props=defineProps<{note:LearningNote;sources:ResearchSource[]}>();
const emit=defineEmits<{edit:[];review:[];peek:[link:NoteSource]}>();
const lookup=(id:string)=>props.sources.find(s=>s.id===id);
const paragraphs=computed(()=>noteParagraphs(props.note.body,props.note.passages));
const lead=computed(()=>props.note.sources.map(l=>lookup(l.source_id)).find(s=>s?.kind==='video'));
const clipLinks=computed(()=>props.note.sources.filter(l=>l.source_id===lead.value?.id&&l.second!=null).sort((a,b)=>a.second!-b.second!));
const others=computed(()=>props.note.sources.filter(l=>l.source_id!==lead.value?.id));
const original=computed(()=>lead.value&&(lead.value.has_original||lead.value.original_id)?'/api/v1/study-sets/'+props.note.set_id+'/note-materials/'+lead.value.id+'/original':'');
const leadLink=computed(()=>props.note.sources.find(l=>l.source_id===lead.value?.id));
const player=ref<HTMLVideoElement>(),at=ref(0),unplayable=ref(false);
watch(()=>[props.note.id,lead.value?.id],()=>{at.value=clipLinks.value[0]?.second||0;unplayable.value=false;},{immediate:true});
const selected=computed(()=>clipLinks.value.filter(l=>l.second!<=at.value).at(-1));
function jump(link:NoteSource){
 at.value=link.second??0;
 if(original.value&&player.value&&!unplayable.value){if(player.value.readyState)player.value.currentTime=at.value;}
 else emit('peek',link);
}
</script>
<template>
 <article class="note-reader">
  <div class="reader-meta"><component :is="lead?Clapperboard:NotebookPen"/> {{lead?'视频笔记':note.sources.length?sourceKind(lookup(note.sources[0].source_id)).label+'笔记':'文字笔记'}} · <time>{{new Date(note.updated_at).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}}</time><span><Check/>{{note.archived?'已归档':'已保存'}}</span></div>
  <header class="reader-heading"><h2>{{note.title}}</h2><button type="button" class="button secondary" @click="emit('edit')"><Pencil/>{{note.archived?'查看历史与恢复':'编辑笔记'}}</button></header>
  <section v-if="lead&&leadLink" class="lesson-block"><div class="reader-section-head"><h3>视频与操作步骤</h3><button type="button" class="quiet-action" @click="emit('peek',selected||leadLink!)"><ArrowUpRight/>打开原片</button></div>
   <div class="lesson-grid"><video v-if="original&&!unplayable" ref="player" controls playsinline preload="metadata" :src="original" :aria-label="lead.title" @loadedmetadata="player!.currentTime=at" @timeupdate="at=player!.currentTime" @error="unplayable=true"/>
    <button v-else class="linked-clip" type="button" @click="emit('peek',selected||leadLink!)"><Clapperboard/><b>{{lead.title}}</b><span><Play/>回看原片</span></button>
    <div v-if="clipLinks.length" class="reading-timeline"><button v-for="(l,i) in clipLinks" :key="i" type="button" :aria-pressed="selected===l" @click="jump(l)"><time>{{clock(l.second!)}}</time><span>{{l.quote||'回看此处'}}</span></button></div>
   </div>
  </section>
  <section class="read-copy"><h3>{{note.passages?.length?'整理后的笔记':'笔记正文'}}</h3><p v-for="(p,i) in paragraphs" :key="i">{{p.text}} <template v-for="j in p.refs" :key="j"><NoteSourceButton v-if="note.sources[j]" compact :link="note.sources[j]" :source="lookup(note.sources[j].source_id)" @click="emit('peek',note.sources[j])"/></template></p><p v-if="!paragraphs.length" class="studio-muted">尚未填写正文。</p></section>
  <section v-if="note.supplement" class="read-copy"><h3>我的补充</h3><p>{{note.supplement}}</p></section>
  <section v-if="others.length" class="read-copy"><h3>资料与出处</h3><div class="read-proofs"><NoteSourceButton v-for="(l,i) in others" :key="i" :link="l" :source="lookup(l.source_id)" @click="emit('peek',l)"/></div></section>
  <footer v-if="!note.archived" class="review-strip"><RotateCcw/><div><b>复习这篇笔记</b><p>{{note.question||'你还记得这篇笔记的要点吗？'}}</p></div><button type="button" class="button primary" @click="emit('review')">开始回忆<ArrowRight/></button></footer>
 </article>
</template>
