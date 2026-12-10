<script setup lang="ts">
import {userStorage} from '../userStorage';
import {ref,useId,watch} from 'vue';
import type {ChatQuestion} from '../workspaceApi';
const props=defineProps<{question:ChatQuestion;sessionId:string;active:boolean;busy:boolean;answered:boolean}>();
const emit=defineEmits<{answer:[ids:string[]];custom:[]}>();
const group=useId(),selected=ref<string[]>([]);
const storageKey=()=>`zhixu.question.${props.sessionId}.${props.question.id}`;
function restore(){try{const value=JSON.parse(userStorage.getItem(storageKey())||'[]');selected.value=Array.isArray(value)?value.filter(id=>props.question.options.some(o=>o.id===id)):[];}catch{selected.value=[];}}
watch(()=>props.question.id,restore,{immediate:true});
watch(selected,value=>{try{userStorage.setItem(storageKey(),JSON.stringify(value));}catch{}},{deep:true});
function choose(id:string){selected.value=props.question.type==='multiple'?(selected.value.includes(id)?selected.value.filter(key=>key!==id):[...selected.value,id]):[id];}
</script>
<template>
 <section class="conversation-question" :class="{'question-history':!active}" :aria-label="question.text" :data-question-field="question.field">
  <fieldset :disabled="busy||!active"><legend>{{question.text}}<small>{{answered?'已回答':!active?'历史问题':question.type==='multiple'?'可多选':question.type==='single'?'单选':'自由回答'}}</small></legend>
   <div v-if="active&&question.options.length" class="question-options">
    <label v-for="option in question.options" :key="option.id" :class="{'option-selected':selected.includes(option.id)}"><input :type="question.type==='multiple'?'checkbox':'radio'" :name="group" :value="option.id" :checked="selected.includes(option.id)" @change="choose(option.id)"><span>{{option.label}}</span></label>
   </div>
   <div v-if="active" class="question-actions"><button v-if="question.options.length" type="button" class="question-submit" :disabled="busy||!selected.length" @click="emit('answer',[...selected])">提交回答</button><button type="button" class="question-custom" :aria-label="question.options.length?'自己输入':'在输入框回答'" @click="emit('custom')">{{question.options.length?'自己输入':'在输入框回答'}} ↗</button></div>
  </fieldset>
 </section>
</template>
