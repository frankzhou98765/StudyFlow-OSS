<script setup lang="ts">
import { ExternalLink, Plus } from 'lucide-vue-next';

import { computed, ref, watch } from 'vue';
import { BookOpen, ChevronRight, FolderOpen } from 'lucide-vue-next';
import type { CourseNode } from '../courseTypes';
import type { courseDirectory } from '../courseDirectory';
import TaskPreviewRow from './TaskPreviewRow.vue';
import PlanTaskRow from './PlanTaskRow.vue';
import { matchesPlanStatus, tasksByFirstDate } from '../studyPlan';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
const {displayDate}=useLearningWorkspace();
const props=defineProps<{node:CourseNode;tree:ReturnType<typeof courseDirectory>;matches:Set<string>;filter:string;search:string;preview?:boolean}>();
const tasks=computed(()=>props.tree.allTasks.get(props.node.id)||[]);
const done=computed(()=>tasks.value.filter(t=>t.status==='done').length);
const source=computed(()=>props.tree.sources.get(props.node.source_id||''));
const requirements=computed(()=>props.tree.requirements.get(props.node.id)||[]);
const children=computed(()=>(props.tree.children.get(props.node.id)||[]).filter(n=>props.matches.has(n.id)));
const childLimit=ref(30),taskLimit=ref(30);
const filteredTasks=computed(()=>tasks.value.filter(t=>matchesPlanStatus(t,props.filter)));
watch([()=>props.search,()=>props.filter],()=>{childLimit.value=30;taskLimit.value=30;});
const opened=ref(!!props.search||props.node.kind==='subject'||props.node.kind==='book');
watch(()=>props.search,value=>{opened.value=!!value||props.node.kind==='subject'||props.node.kind==='book';});
</script>
<template>
 <details data-disclosure="tree" v-fold.tree v-if="matches.has(node.id)" class="course-tree-node" :class="'course-'+node.kind" :data-course-node="node.id" :open="opened" @toggle="opened=($event.target as HTMLDetailsElement).open">
  <summary><ChevronRight class="course-chevron" :size="15"/><BookOpen v-if="node.kind==='book'||node.kind==='chapter'" :size="17"/><FolderOpen v-else :size="17"/><span class="course-node-caption"><strong>{{ node.name }}</strong><small v-if="node.edition">{{ node.edition }}</small></span><span class="course-node-count">{{ done }} / {{ tasks.length }} 项<span> · {{ tasks.reduce((n,t)=>n+t.minutes,0).toLocaleString() }} 分钟</span></span></summary>
  <div v-if="opened" class="course-node-body">
   <p v-if="node.outcome" class="course-objective">{{ node.outcome }}</p>
   <p v-if="node.kind==='book'" class="course-source-note"><template v-if="source"><a data-action="external" class="action-control action-link" v-if="/^https?:\/\//.test(source.url)" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}<ExternalLink class="action-symbol" :size="13" aria-hidden="true"/></a><span v-else>{{ source.title }}</span> · 已提供资料，尚未联网核验</template><template v-else>教材建议 · 书目和版本待确认</template></p>
   <div v-if="requirements.length" class="course-requirements"><span>本章知识点</span><ul><li v-for="r in requirements" :key="r.id">{{ r.title }}<small>{{ r.source_id?' · 有提供的原文引用':' · 模型建议，待核对' }}</small><blockquote v-if="r.quote">{{ r.quote }}</blockquote></li></ul></div>
   <CourseTreeNode v-for="child in children.slice(0,childLimit)" :key="child.id" :node="child" :tree="tree" :matches="matches" :filter="filter" :search="search" :preview="preview"/>
   <button data-action="more" v-if="children.length>childLimit" class="button secondary course-load-more action-control action-link" :aria-label="'继续查看'+node.name+'的目录'" @click="childLimit+=30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看目录（{{ childLimit }} / {{ children.length }}）</button><small v-else-if="children.length>30" class="action-list-total" role="status">已显示全部 {{ children.length }} 项</small>
   <template v-if="node.kind==='chapter'">
    <template v-if="preview"><TaskPreviewRow v-for="task in filteredTasks.slice(0,taskLimit)" :key="task.id" :task="task"/></template>
    <section v-else v-for="[date,items] in tasksByFirstDate(filteredTasks.slice(0,taskLimit),t=>tree.datesByTask.get(t.id)?.[0]||t.date||'')" :key="date" class="plan-group-date">
     <h4>{{ date?displayDate(date,true):'待安排日期' }}</h4>
     <PlanTaskRow v-for="task in items" :key="task.id" date-list :task="task" :date="date" :dates="tree.datesByTask.get(task.id)||[]"/>
    </section>
    <button data-action="more" v-if="filteredTasks.length>taskLimit" class="button secondary course-load-more action-control action-link" @click="taskLimit+=30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看任务（{{ taskLimit }} / {{ filteredTasks.length }}）</button><small v-else-if="filteredTasks.length>30" class="action-list-total" role="status">已显示全部 {{ filteredTasks.length }} 项</small>
    <p v-if="!filteredTasks.length" class="course-source-note">没有符合当前状态筛选的任务。</p>
   </template>
  </div>
 </details>
</template>
