<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue';
import {renderAiMessage} from '../aiMessageRenderer';
import 'katex/dist/katex.min.css';
import '../styles/ai-message.css';
const props=defineProps<{content:string;streaming?:boolean}>();
const emit=defineEmits<{rendered:[]}>();
const html=ref('');let timer:ReturnType<typeof setTimeout>|undefined,last=0;
function render(){timer=undefined;html.value=renderAiMessage(props.content);last=Date.now();emit('rendered');}
watch(()=>[props.content,props.streaming] as const,()=>{
 if(timer){clearTimeout(timer);timer=undefined;}
 if(!props.streaming||!html.value||Date.now()-last>=100)render();
 else timer=setTimeout(render,100-(Date.now()-last));
},{immediate:true});
onBeforeUnmount(()=>{if(timer)clearTimeout(timer);});
</script>
<template><div class="ai-message-content" v-html="html"/></template>
