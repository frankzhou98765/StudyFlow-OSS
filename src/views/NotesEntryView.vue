<script setup lang="ts">
import {computed,onMounted,ref} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {BookOpen,ChevronRight,Plus} from 'lucide-vue-next';
import {workspaceApi,type StudySet} from '../workspaceApi';
const route=useRoute(),router=useRouter(),sets=ref<StudySet[]>([]),name=ref(''),busy=ref(false),error=ref('');
const shared=computed(()=>[route.query.url,route.query.text].filter(v=>typeof v==='string').join(' ').match(/https?:\/\/[^\s【】]+/)?.[0]||'');
function enter(id:string){void router.replace({name:'study-notes',params:{setId:id},query:shared.value?{videoShare:shared.value.slice(0,2000)}:{}});}
async function load(){busy.value=true;error.value='';try{const data=await workspaceApi<StudySet[]>('/study-sets');sets.value=data.filter(s=>!s.archived);if(sets.value.length===1)enter(sets.value[0].id);}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
async function create(){if(!name.value.trim()||busy.value)return;busy.value=true;try{const data=await workspaceApi<StudySet>('/study-sets','POST',{name:name.value.trim()});enter(data.id);}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
onMounted(load);
</script>
<template><section class="notes-entry"><h1>学习笔记</h1><p>{{shared?'选择要接收这段视频的学习集。':'选择学习集，查看或记录笔记。'}}</p><p v-if="error" class="workspace-error" role="alert">{{error}} <button class="text-link" @click="load">重试</button></p>
 <div class="panel"><button v-for="s in sets" :key="s.id" class="set-row" @click="enter(s.id)"><BookOpen :size="17"/><b>{{s.name}}</b><ChevronRight :size="16"/></button>
 <p v-if="busy" role="status">正在读取…</p><form v-if="!busy&&!sets.length&&!error" @submit.prevent="create"><label>学习集名称<input v-model="name" maxlength="80" required placeholder="例如：数据分析入门"></label><button class="button primary" :disabled="!name.trim()"><Plus :size="16"/>创建学习集</button></form></div></section></template>
<style scoped>.notes-entry{max-width:760px;margin:auto}.notes-entry>p{color:var(--muted);margin:7px 0 16px}.notes-entry .panel{padding:16px}.set-row{display:flex;align-items:center;gap:10px;text-align:left;width:100%;padding:14px 8px;border-bottom:1px solid var(--border)}.set-row b{flex:1}.set-row:hover{background:var(--surface-muted)}.notes-entry label{display:grid;gap:7px;margin-bottom:12px}.notes-entry input{padding:9px;background:var(--surface-muted);color:var(--text);border:1px solid var(--border);border-radius:7px}</style>
