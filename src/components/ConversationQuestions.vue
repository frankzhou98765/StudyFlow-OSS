<script setup lang="ts">
import {computed,useId} from 'vue';
import type {ChatQuestion,CardAnswer} from '../workspaceApi';
import {useQuestionDraft} from '../composables/useQuestionDraft';
const props=defineProps<{questions:ChatQuestion[];sessionId:string;active:boolean;busy:boolean}>();
const emit=defineEmits<{answer:[value:{text:string;answers:CardAnswer[]}];custom:[]}>();
const answers=useQuestionDraft(props.sessionId,props.questions),group=useId();
const submitted=computed<CardAnswer[]>(()=>props.questions.flatMap(q=>{
 const a=answers.value[q.id]!;const ids=q.options.filter(o=>a.ids.includes(o.id)).map(o=>o.id),custom=a.custom.trim();
 return ids.length||custom?[{question_id:q.id,option_ids:ids,custom_text:custom}]:[];
}));
const text=computed(()=>submitted.value.map(a=>{const q=props.questions.find(q=>q.id===a.question_id)!;const values=q.options.filter(o=>a.option_ids.includes(o.id)).map(o=>o.label);if(a.custom_text)values.push(a.custom_text);return q.text+'：'+values.join('、');}).join('\n'));
function choose(q:ChatQuestion,id:string,checked:boolean){
 const a=answers.value[q.id]!,option=q.options.find(o=>o.id===id)!;
 if(!checked){a.ids=a.ids.filter(x=>x!==id);return;}
 a.ids=q.type!=='multiple'||option.exclusive||option.kind==='undecided'?[id]:[...a.ids.filter(x=>x!==id&&!q.options.some(o=>o.id===x&&(o.exclusive||o.kind==='undecided'))),id];
}
function submit(){if(props.active&&!props.busy)emit('answer',{text:text.value||'先跳过，继续',answers:submitted.value});}
</script>
<template>
 <form class="conversation-question-batch" :class="{'question-history':!active}" aria-label="回答本轮问题" :aria-busy="busy" @submit.prevent="submit">
  <h3 v-if="active" class="question-batch-heading">确认学习条件</h3>
  <fieldset v-for="q in questions" :key="q.id" :disabled="!active||busy" :data-question-field="q.field">
   <legend>{{ q.text }} <small>{{ !active?'历史问题':q.type==='multiple'?'可多选':q.type==='single'?'单选':'填写' }}</small></legend>
   <div v-if="q.options.length" class="question-options"><label v-for="option in q.options" :key="option.id" :class="{'option-selected':answers[q.id]?.ids.includes(option.id)}"><input :type="q.type==='multiple'?'checkbox':'radio'" :name="group+'-'+q.id" :value="option.id" :checked="answers[q.id]?.ids.includes(option.id)" @change="choose(q,option.id,($event.target as HTMLInputElement).checked)"><span>{{ option.label }}</span></label></div>
   <label v-if="active" class="question-custom-answer"><span>{{ q.options.length?'补充或自行填写':'你的回答' }}</span><input v-model="answers[q.id]!.custom" :aria-label="'自行回答：'+q.text" maxlength="2000" placeholder="也可以直接输入你的想法"></label>
  </fieldset>
  <div v-if="active" class="question-actions"><button class="question-submit" :disabled="busy">{{ busy?'正在提交…':submitted.length?'发送并继续':'先跳过，继续' }}</button><button type="button" class="question-custom" @click="emit('custom')">在聊天框回答 ↗</button><span class="question-answer-count">已回答 {{ submitted.length }} / {{ questions.length }}</span></div>
 </form>
</template>
