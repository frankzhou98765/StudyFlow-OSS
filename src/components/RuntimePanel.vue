<script setup lang="ts">
import {Download,List} from 'lucide-vue-next';
import {ref,onMounted} from 'vue';
import {workspaceApi} from '../workspaceApi';
import {accountHeaders,accountUser} from '../accountState';
const props=defineProps<{mode:'export'|'status'}>();
interface Runtime{counts:Record<string,number>;worker:{status:string};queue:{kind:string;status:string;count:number}[];model_usage:{requests:number;usage_known:number;unknown_usage:number;total_tokens:number;failed:number}}
const value=ref<Runtime|null>(null),loading=ref(false),busy=ref(''),error=ref(''),notice=ref('');
async function load(){loading.value=true;error.value='';try{value.value=await workspaceApi<Runtime>('/runtime');}catch(e){error.value=(e as Error).message;}finally{loading.value=false;}}
async function download(kind:'learning'|'diagnostics'){
 if(busy.value)return;busy.value=kind;error.value='';notice.value='';
 try{const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),60000);let blob:Blob;try{const response=await fetch('/api/v1/'+(kind==='learning'?'workspace/export':'diagnostics/export'),{headers:accountHeaders(),signal:controller.signal});
   if(!response.ok){if(response.status===401&&accountUser.value)window.dispatchEvent(new Event('zhixu.auth-required'));throw Error('下载未完成，请重新登录或稍后重试。');}blob=await response.blob();
  }finally{clearTimeout(timer);}
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=kind==='learning'?'知序-完整学习数据.zip':'知序-诊断信息.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);notice.value=kind==='learning'?'学习数据包已下载，请妥善保存。':'诊断信息已下载，可用于排查问题。';
 }catch(e){error.value=(e as Error).name==='AbortError'?'导出暂时没有完成，请稍后重试。':(e as Error).message;}finally{busy.value='';}
}
onMounted(()=>{if(props.mode==='status')void load();});
</script>
<template>
 <section class="settings-card runtime-panel" aria-label="学习数据与服务状态">
  <h3 v-if="mode==='export'">空间数据</h3><header v-else><div><h3>运行诊断</h3><p>保存一份完整记录，也能查看当前处理状态。</p></div><button class="button secondary" :disabled="loading" @click="load">{{ loading?'正在读取…':'刷新服务状态' }}</button></header>
  <p v-if="error" role="alert" class="workspace-error">{{ error }}</p><p v-if="notice" role="status" class="workspace-notice">{{ notice }}</p>
  <template v-if="value"><dl class="runtime-facts"><div><dt>后台处理</dt><dd>{{ {available:'运行正常',unavailable:'暂时不可用',disabled:'当前未启用'}[value.worker.status]||'待核对' }}</dd></div><div><dt>学习目标</dt><dd>{{ value.counts.goals }}</dd></div><div><dt>学习笔记与资料</dt><dd>{{ value.counts.learning_notes }} 篇 · {{ value.counts.research_sources }} 份</dd></div></dl><p v-if="value.worker.status==='unavailable'" class="runtime-hint">后台最近没有响应。已接收的生成任务会保留，服务恢复后可继续查看。</p><p class="runtime-hint">已记录 {{ value.model_usage.requests }} 次模型请求，其中 {{ value.model_usage.usage_known }} 次提供用量，共 {{ value.model_usage.total_tokens.toLocaleString() }} tokens<span v-if="value.model_usage.unknown_usage">；另有 {{ value.model_usage.unknown_usage }} 次用量未知</span>。实际账单以模型服务方为准。</p><details data-disclosure="inline" v-fold v-if="value.queue.length"><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>查看任务处理记录</summary><ul><li v-for="row in value.queue" :key="row.kind+row.status">{{ {conversation:'聊天',source_import:'资料导入',generate:'计划生成',outline:'大纲',message:'规划问答',proposal:'调整',route:'学习路线'}[row.kind]||'学习操作' }} · {{ {queued:'等待处理',running:'处理中',succeeded:'已完成',failed:'失败',cancelled:'已停止'}[row.status]||row.status }}：{{ row.count }}</li></ul></details></template>
  <template v-if="mode==='export'">
    <div class="pref-row"><div><b>学习数据包</b><p>学习集、计划、笔记、资料与对话 · ZIP</p></div><button class="button secondary" aria-label="下载学习数据" :disabled="!!busy" @click="download('learning')"><Download :size="14"/>{{ busy==='learning'?'正在导出…':'导出数据' }}</button></div>
    <div class="pref-row"><div><b>诊断信息</b><p>服务状态、请求统计与模型用量 · JSON</p></div><button class="button secondary" aria-label="下载诊断信息" :disabled="!!busy" @click="download('diagnostics')"><Download :size="14"/>{{ busy==='diagnostics'?'正在整理…':'导出诊断' }}</button></div>
  </template>
 </section>
</template>
<style scoped>
.runtime-panel{grid-column:1/-1;min-width:0;padding:24px}.runtime-panel header{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.runtime-panel h2{font-size:20px;margin:0 0 8px}.runtime-panel p{font-size:12px;line-height:1.9;color:var(--muted)}.runtime-facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:24px 0}.runtime-facts>div{padding:16px;background:var(--surface-muted);border-radius:12px}.runtime-facts dt{color:var(--muted);font-size:12px}.runtime-facts dd{font-size:17px;margin:10px 0 0}.runtime-panel details{font-size:12px;margin:20px 0}.runtime-panel summary{cursor:pointer}.runtime-panel ul{line-height:2}.runtime-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px;padding-top:18px;margin-top:18px;border-top:1px solid var(--border)}.runtime-actions h3{font-size:15px;margin:0}.runtime-actions .button{margin-top:12px}.runtime-panel .workspace-error{color:var(--danger)}@media(max-width:700px){.runtime-panel{padding:18px}.runtime-facts,.runtime-actions{grid-template-columns:1fr;gap:12px}.runtime-facts{margin:18px 0}.runtime-actions{gap:24px}}
</style>
