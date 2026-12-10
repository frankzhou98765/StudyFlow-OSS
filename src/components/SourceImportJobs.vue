<script setup lang="ts">
import {ref,watch,nextTick,onBeforeUnmount} from 'vue';
import {workspaceApi,type SourceImportJob,type ResearchSource} from '../workspaceApi';
const props=defineProps<{setId:string;refresh:number;tracked:string[]}>();
const emit=defineEmits<{completed:[id:string,source:ResearchSource];queued:[id:string];updated:[jobs:SourceImportJob[]];problem:[message:string]}>();
const items=ref<SourceImportJob[]>([]),error=ref(''),busy=ref(''),next=ref<number|null>(null);
let alive=true,timer:ReturnType<typeof setTimeout>|undefined,sequence=0;const emitted=new Set<string>();
async function load(more=false){
 const seq=++sequence;
 let observed:SourceImportJob[]=[];
 try{
  const result=await workspaceApi<{items:SourceImportJob[];next_offset:number|null}>(`/study-sets/${props.setId}/source-imports?offset=${more?next.value||0:0}`);
  if(!alive||seq!==sequence)return;
  const missing=props.tracked.filter(id=>!result.items.some(job=>job.id===id));
  observed=[...result.items,...await Promise.all(missing.map(id=>workspaceApi<SourceImportJob>('/operations/'+id)))];
  if(!alive||seq!==sequence)return;
  items.value=more?[...items.value,...result.items]:result.items;
  next.value=result.next_offset;
  error.value='';
  emit('updated',observed);
  for(const job of observed){
   if(!alive||seq!==sequence)break;
   if(job.status==='succeeded'&&job.result?.source&&!emitted.has(job.id)){
    emitted.add(job.id);
    emit('completed',job.id,job.result.source);
    await nextTick();
   }
  }
 }catch(e){if(alive&&seq===sequence)error.value=(e as Error).message;}
 finally{
  if(alive&&seq===sequence){
   clearTimeout(timer);
   if(observed.some(job=>job.status==='queued'||job.status==='running')||error.value)timer=setTimeout(()=>void load(),1200);
  }
 }
}
async function action(job:SourceImportJob,retry=false){if(busy.value)return;busy.value=job.id;error.value='';try{await workspaceApi(`/study-sets/${props.setId}/source-imports/${job.id}/${retry?'retry':'cancel'}`,'POST',{expected_revision:job.revision});if(retry)emit('queued',job.id);await load();}catch(e){const message=(e as Error).message;await load();emit('problem',message);}finally{busy.value='';}}
defineExpose({retry:(job:SourceImportJob)=>action(job,true)});
watch(()=>props.refresh,()=>void load(),{immediate:true});
onBeforeUnmount(()=>{alive=false;++sequence;clearTimeout(timer);});
</script>
<template>
 <section v-if="items.length||error" class="source-import-jobs" aria-label="资料导入任务">
  <h3>导入记录</h3><p class="source-import-hint">本地提取文字，不调用模型。刷新或重新打开资料窗口后可以继续查看。</p><p v-if="error" class="workspace-error" role="alert">{{ error }}</p>
  <article v-for="job in items" :key="job.id" :data-import-id="job.id"><strong>{{ job.inputs.title }}</strong><span role="status">{{ {queued:'等待导入',running:'正在提取',succeeded:'已导入',failed:'导入失败',cancelled:'已停止'}[job.status]||job.status }}<template v-if="job.status==='running'||job.status==='queued'"> · {{ job.progress?.label }}</template></span><p v-if="job.status==='failed'" role="alert">{{ typeof job.error==='string'?job.error:job.error?.message||'请检查文件后重试' }}</p><p v-if="job.result?.source">{{ job.result.source.content_chars }} 字符<template v-if="job.result.source.pages?.length"> · {{ job.result.source.pages.length }} 页</template> · 原文已保存在资料库</p><p v-if="job.status==='cancelled'" class="source-import-hint">停止后不会新增资料；正在进行的解析可能需要短时间退出。</p><div><button v-if="job.status==='queued'||job.status==='running'" type="button" class="text-link" :disabled="!!busy" @click="action(job)">停止导入</button><button v-if="job.status==='failed'||job.status==='cancelled'" type="button" class="text-link" :disabled="!!busy" @click="action(job,true)">重试导入</button></div></article>
  <button v-if="next!==null" type="button" class="text-link" @click="load(true)">继续查看导入记录</button>
 </section>
</template>
<style scoped>
.source-import-jobs{margin:20px 0;border-top:1px solid var(--border);padding-top:16px}.source-import-jobs h3{font-size:14px}.source-import-hint{font-size:11px;color:var(--muted);line-height:1.7}.source-import-jobs article{display:grid;gap:6px;padding:12px 0;border-bottom:1px solid var(--border);font-size:12px;overflow-wrap:anywhere}.source-import-jobs article>span{color:var(--muted)}.source-import-jobs p{margin:0;line-height:1.8}.source-import-jobs article>div{display:flex;gap:12px}
</style>
