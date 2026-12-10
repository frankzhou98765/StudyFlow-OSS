<script setup lang="ts">
import { Plus } from 'lucide-vue-next';
import {Info, List} from 'lucide-vue-next';
import { computed, ref, watch } from 'vue';
import { Search, Library } from 'lucide-vue-next';
import type { State } from '../types';
import { courseDirectory, matchingCourseNodes, courseSubjectName } from '../courseDirectory';
import CourseTreeNode from './CourseTreeNode.vue';
import TaskPreviewRow from './TaskPreviewRow.vue';
import PlanTaskRow from './PlanTaskRow.vue';
const props=defineProps<{state:State;filter?:string;preview?:boolean;query?:string}>();
const tree=computed(()=>courseDirectory(props.state));
const subject=ref('all'),branch=ref('all'),search=ref('');
watch(()=>props.query,value=>{if(value!==undefined)search.value=value;},{immediate:true});
const branches=computed(()=>subject.value==='all'?[]:(tree.value.children.get(subject.value)||[]).filter(n=>n.kind==='branch'));
const shown=computed(()=>branch.value!=='all'?tree.value.children.get(branch.value)||[]:subject.value==='all'?tree.value.roots:tree.value.children.get(subject.value)||[]);
const matches=computed(()=>matchingCourseNodes(tree.value,search.value));
const matchingShown=computed(()=>shown.value.filter(n=>matches.value.has(n.id)));
const visible=ref(30),unassignedVisible=ref(30);
watch([search,subject,branch],()=>{visible.value=30;});
const unassigned=computed(()=>tree.value.unassigned.filter(t=>(!search.value||[t.title,t.description].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))&&(props.filter==='done'?t.status==='done':props.filter==='pending'?t.status!=='done':true)));
watch(()=>props.state.goal.id,()=>{subject.value='all';branch.value='all';search.value='';});
watch(subject,()=>{branch.value='all';});
</script>
<template>
 <section class="course-directory" aria-label="课程目录与长期任务">
  <header class="course-directory-heading"><div><Library :size="19"/><h2>课程目录与长期任务</h2></div><span>{{ tree.roots.length }} 个科目 · {{ tree.nodes.filter(n=>n.kind==='chapter').length }} {{ tree.legacy?'个已有学习主题':'章' }}</span></header>
  <details data-disclosure="inline" v-if="state.course_catalog?.design" class="course-design" aria-label="规划思路与假设"><summary><Info :size="16" aria-hidden="true" class="disclosure-icon"/>查看规划思路与待核对信息</summary><p v-if="state.course_catalog.design.approach">{{ state.course_catalog.design.approach }}</p><ul><li v-for="(text,i) in [...(state.course_catalog.design.assumptions||[]),...(state.course_catalog.design.material_notes||[])]" :key="i">{{ text }}</li></ul><small>内容由模型根据目标与资料生成，目录及任务关联不代表完整性或来源适用性已核验。</small></details>
  <nav class="course-subjects" aria-label="学习科目"><button data-action="choice" class="action-control action-pill" :aria-pressed="subject==='all'" @click="subject='all'">全部科目</button><button data-action="choice" class="action-control action-pill" v-for="item in tree.roots" :key="item.id" :title="item.name" :aria-pressed="subject===item.id" @click="subject=item.id">{{ courseSubjectName(item.name) }}<small>{{ (tree.allTasks.get(item.id)||[]).length }}</small></button></nav>
  <nav v-if="branches.length" class="course-branches" aria-label="科目分支"><button data-action="choice" class="action-control action-pill" :aria-pressed="branch==='all'" @click="branch='all'">全部分支</button><button data-action="choice" class="action-control action-pill" v-for="item in branches" :key="item.id" :aria-pressed="branch===item.id" @click="branch=item.id">{{ item.name }}</button></nav>
  <div class="course-directory-tools"><label v-if="query===undefined"><Search :size="15"/><input v-model="search" placeholder="搜索章节、知识点或任务" aria-label="搜索课程目录"></label><span>{{ state.learning_proposal?'按学习模块与阶段查看；远期任务尚未细化':tree.legacy?'按原有任务整理；教材和完整章节仍待生成':state.course_catalog?.planning_method==='model'?'展开章节，查看具体活动、验收与安排':'展开教材和章节，查看学习、练习与复习任务' }}</span></div>
  <div :key="subject+branch" class="course-tree"><CourseTreeNode v-for="node in matchingShown.slice(0,visible)" :key="node.id" :node="node" :tree="tree" :matches="matches" :filter="filter||'all'" :search="search" :preview="preview"/></div>
  <button data-action="more" v-if="matchingShown.length>visible" class="button secondary course-load-more action-control action-link" @click="visible+=30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看目录（{{ visible }} / {{ matchingShown.length }}）</button><small v-else-if="matchingShown.length>30" class="action-list-total" role="status">已显示全部 {{ matchingShown.length }} 项</small>
  <p v-if="!matchingShown.length" class="course-source-note" role="status">当前科目或分支中没有匹配的章节与任务。</p>
  <details data-disclosure="section" v-fold v-if="unassigned.length" class="course-unassigned"><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>其他已有任务（{{ unassigned.length }}）</summary><template v-for="task in unassigned.slice(0,unassignedVisible)" :key="task.id"><TaskPreviewRow v-if="preview" :task="task"/><PlanTaskRow v-else :task="task" :dates="tree.datesByTask.get(task.id)||[]"/></template><button data-action="more" v-if="unassigned.length>unassignedVisible" class="button secondary action-control action-link" @click="unassignedVisible+=30"><Plus class="action-symbol" :size="15" aria-hidden="true"/>继续查看其他任务</button><small v-else-if="unassigned.length>30" class="action-list-total" role="status">已显示全部 {{ unassigned.length }} 项</small></details>
  <p class="course-directory-footnote">完成情况依据实际任务记录；知识点与任务的关联不等于已经掌握或官方考纲已核验。</p>
 </section>
</template>
