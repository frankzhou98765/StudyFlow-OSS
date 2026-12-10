<script setup lang="ts">
import ReadingDrawer from './ReadingDrawer.vue';
import {computed} from 'vue';
import type {ResearchSource,SourceCitation,ResearchEvent} from '../workspaceApi';
const props=withDefaults(defineProps<{sources?:ResearchSource[];citations?:SourceCitation[];events?:ResearchEvent[]}>(),{sources:()=>[],citations:()=>[],events:()=>[]});
const sources=computed(()=>props.sources.filter((s,i,all)=>props.citations.some(c=>c.source_id===s.id)||!all.slice(i+1).some(t=>t.url&&t.url===s.url&&t.content_chars>=s.content_chars)));
function safe(url:string){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?url:undefined;}catch{return undefined;}}
// Display Markdown punctuation escapes as text; stored excerpts remain verbatim.
function readable(text:string){return text.replace(/\\([\\`*_{}\[\]()#+\-.!>~|,:])/g,'$1');}
</script>
<template>
 <section v-if="events.length||sources.length" class="research-sources" aria-label="资料检索与引用">
  <ol v-if="events.length" class="research-events" aria-label="检索进度"><li v-for="(event,i) in events" :key="i"><span>{{ event.action }} · {{ event.status==='running'?'进行中':event.status==='failed'?'未完成':'完成' }}{{ event.cached?'（缓存）':'' }}</span><small v-if="event.message">{{ event.message }}</small></li></ol>
  <ReadingDrawer title="资料来源与原文引用" v-if="sources.length" :preview="sources.some(s=>s.paper_number)"><template #trigger>{{ sources.some(s=>s.paper_number)?'论文与资料来源 '+sources.length+' 项':citations.length?'原文引用 '+citations.length+' 项':'查看资料来源 '+sources.length+' 项' }}</template>
   <article v-for="source in sources" :key="source.id" class="research-source-card">
    <a data-action="external" class="action-control action-link" v-if="safe(source.url)" :href="safe(source.url)" target="_blank" rel="noopener noreferrer"><template v-if="source.paper_number">【论文{{ source.paper_number }}】</template>{{ source.title }} ↗</a><strong v-else>{{ source.title }}</strong>
    <small v-if="source.origin==='paper'">{{ source.year }} · {{ source.summary?'依据摘要':'仅题录' }} · Crossref</small>
    <small v-else>{{ source.status==='snippet'?'仅搜索摘要，尚未读取正文':source.origin==='file'?'文件文字已提取':source.origin==='paste'?'用户提供原文':'网页正文已获取' }} · 材料年份：{{ source.year||'待核对' }}</small>
    <small v-if="source.published_at">网页发布时间：{{ source.published_at.slice(0,10) }}（不等同适用年份）</small>
    <p v-if="source.summary">{{ source.summary }}</p>
    <div v-for="(citation,i) in citations.filter(c=>c.source_id===source.id)" :key="i"><blockquote>{{ readable(citation.quote) }}</blockquote><small>适用说明（待核对）：{{ citation.applicability||'尚未确认' }}</small></div>
    <small v-if="source.origin!=='paper'">获取时间：{{ source.retrieved_at.slice(0,16).replace('T',' ') }} UTC · 原文匹配不代表官方完整性已核验</small>
   </article>
  </ReadingDrawer>
 </section>
</template>
