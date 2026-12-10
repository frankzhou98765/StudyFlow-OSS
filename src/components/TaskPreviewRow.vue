<script setup lang="ts">
import FoldTransition from './FoldTransition.vue';
import {computed,ref} from 'vue';
import {ChevronDown,ChevronUp,Clock3} from 'lucide-vue-next';
import {taskPresentation,taskHasDetails,type TaskText} from '../taskSteps';
import TaskContent from './TaskContent.vue';
const props=defineProps<{task:TaskText;context?:string;open?:boolean}>();
const expanded=ref(props.open??false),raw=ref(false),p=computed(()=>taskPresentation(props.task));
const hasDetails=computed(()=>taskHasDetails(props.task,p.value));
</script>
<template>
 <div class="task-preview-row"><div class="task-preview-heading"><span class="task-preview-name"><strong>{{ p.title }}</strong><small v-if="context">{{ context }}</small></span><small v-if="task.completion_standard&&task.minutes" class="card-time"><Clock3 :size="14"/>{{ task.minutes }} 分钟</small><button v-if="hasDetails&&!task.completion_standard" type="button" class="task-expand" :aria-expanded="expanded" :aria-label="(expanded?'收起：':'展开：')+p.title" @click="expanded=!expanded">{{ p.steps?p.steps.length+' 个步骤':'查看详情' }}<ChevronUp v-if="expanded" :size="14"/><ChevronDown v-else :size="14"/></button></div><FoldTransition :disabled="!!task.completion_standard"><TaskContent v-if="task.completion_standard||expanded&&hasDetails" :task="task" v-model:raw="raw"/></FoldTransition></div>
</template>
<style>
.task-preview-row{min-width:0;padding:6px 0}.task-preview-heading{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-height:32px}.task-preview-name>strong{font-size:15px;font-weight:550;line-height:1.5;overflow-wrap:anywhere}.task-preview-name{display:inline-flex;align-items:baseline;flex-wrap:wrap;gap:8px}.task-preview-name>small,.task-preview-heading>small{font-size:12px;color:var(--muted)}.task-preview-row>.task-content{margin:4px 0 0 0}
</style>
