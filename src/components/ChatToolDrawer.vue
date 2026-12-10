<script setup lang="ts">
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {ExternalLink,FileText,X} from 'lucide-vue-next';
import {workspaceApi as api,type ResearchSource} from '../workspaceApi';
import {selectionForSend} from '../personalModels';
import {accountUser} from '../accountState';

const props=defineProps<{setId:string}>();
const emit=defineEmits<{attach:[source:ResearchSource,replaces?:string];question:[]}>();
type Mode='page'|'web'|'usage';
type Page={source:ResearchSource;text:string;pages:number[];selected_quote?:string};
type Usage={at:string;kind:string;payer:string;units:Record<string,number|string|boolean|null>};
const labels:Record<string,string>={input_tokens:'输入 Token',output_tokens:'输出 Token',safety_tokens:'其中审核 Token',pages:'页',estimated_pages:'页（本地估计）',milliseconds:'毫秒录音',characters:'计费字符',tool_search:'次内置搜索',tool_fetch:'次内置抓取',tool_image_search:'次内置搜图',requests:'次独立调用'};
const dialog=ref<HTMLDialogElement>(),mode=ref<Mode>('page'),page=ref<Page>(),number=ref(1),quote=ref(''),busy=ref(false),error=ref('');
const records=ref<Usage[]>([]),results=ref<ResearchSource[]>([]),query=ref(''),kind=ref<'search'|'fetch'>('search');
const root=computed(()=>'/study-sets/'+encodeURIComponent(props.setId)+'/chat-tools');
let version=0,sourceId='',openedId='';
const original=computed(()=>page.value?.source.has_original?'/api/v1/study-sets/'+encodeURIComponent(props.setId)+'/note-materials/'+encodeURIComponent(page.value.source.id)+'/original#page='+number.value:'');
const highlighted=computed(()=>{
  const text=page.value?.text||'',selected=page.value?.selected_quote||'';
  const index=selected?text.indexOf(selected):-1;
  return index<0?null:{before:text.slice(0,index),selected,after:text.slice(index+selected.length)};
});
function close(){++version;dialog.value?.close();busy.value=false;}
function open(which:Mode){
  ++version;mode.value=which;error.value='';busy.value=false;page.value=undefined;quote.value='';results.value=[];records.value=[];
  if(!dialog.value?.open)dialog.value?.showModal();
}
async function run<T>(action:()=>Promise<T>,done:(result:T)=>void){
  const id=++version;busy.value=true;error.value='';
  try{const result=await action();if(id===version)done(result);}
  catch(e){if(id===version)error.value=(e as Error).message;}
  finally{if(id===version)busy.value=false;}
}
async function loadPage(n:number){
  number.value=n;quote.value='';page.value=undefined;
  await run(()=>api<Page>(root.value+'/sources/'+encodeURIComponent(sourceId)+'/page/'+n),result=>{page.value=result;quote.value=result.selected_quote||'';});
}
function showPage(id:string,n=1){sourceId=id;openedId=id;open('page');void loadPage(n);}
function showUsage(){open('usage');void run(()=>api<Usage[]>(root.value+'/usage'),rows=>{records.value=rows;});}
function showWeb(){open('web');query.value='';}
function attach(source:ResearchSource,replaces?:string){emit('attach',source,replaces);emit('question');close();}
async function choosePage(){
  await run(()=>api<ResearchSource>(root.value+'/sources/'+sourceId+'/select','POST',{page:number.value,quote:quote.value.trim()}),source=>attach(source,openedId));
}
async function rescan(){
  await run(async()=>api<ResearchSource>(root.value+'/sources/'+sourceId+'/ocr','POST',{page:number.value,model_selection:await selectionForSend()}),
    source=>{sourceId=source.id;void loadPage(number.value);});
}
async function lookup(value=query.value,action=kind.value){
  await run(async()=>api<ResearchSource[]>(root.value+'/web','POST',{kind:action,value,model_selection:await selectionForSend()}),rows=>{results.value=rows;if(!rows.length)error.value='没有检索到相关网页。';});
}
function selectedText(){const text=window.getSelection()?.toString()||'';if(text&&page.value?.text.includes(text))quote.value=text.slice(0,6500);}
watch([()=>props.setId,()=>accountUser.value?.id],close,{flush:'sync'});onBeforeUnmount(close);
defineExpose({showPage,showUsage,showWeb});
</script>
<template>
 <dialog ref="dialog" class="cloud-tool-dialog" @close="version++;busy=false" @click="($event.target===dialog)&&close()">
  <header><h2>{{mode==='page'?'讲义原页':mode==='usage'?'DeepSeek 用量':'查找网页资料'}}</h2><button type="button" class="icon-button" aria-label="关闭工具" @click="close"><X :size="20"/></button></header>
  <section v-if="mode==='page'&&page">
   <h3><FileText :size="17"/> {{page.source.title}}</h3>
   <div class="cloud-actions"><label>页码 <select :value="number" :disabled="busy" @change="loadPage(Number(($event.target as HTMLSelectElement).value))"><option v-for="n in page.pages" :key="n" :value="n">第 {{n}} 页</option></select></label>
    <a v-if="original" :href="original" target="_blank" rel="noopener">打开原文件 <ExternalLink :size="13"/></a></div>
   <pre tabindex="0" class="cloud-excerpt" @mouseup="selectedText" @keyup="selectedText"><template v-if="highlighted">{{highlighted.before}}<mark>{{highlighted.selected}}</mark>{{highlighted.after}}</template><template v-else>{{page.text||'尚未提取到文字，可重新识别这一页。'}}</template></pre>
   <label>引用选段 <textarea v-model="quote" maxlength="6500" rows="2" placeholder="划选或粘贴本页原文，留空则引用整页"></textarea></label>
   <div class="cloud-actions"><button type="button" class="button primary" :disabled="busy||!page.text" @click="choosePage">{{quote?'引用选段追问':'引用本页追问'}}</button><button type="button" v-if="page.source.has_original&&(page.source.mime==='application/pdf'||page.source.mime?.startsWith('image/'))" :disabled="busy" @click="rescan">重新识别本页</button>
   <button v-if="page.source.original_id||page.pages.length>1" type="button" :disabled="busy" @click="run(()=>api<Page>(root+'/sources/'+(page!.source.original_id||sourceId)+'/page/1'),p=>attach(p.source,openedId))">问整份文件</button></div>
  </section>
  <section v-if="mode==='web'"><form @submit.stop.prevent="lookup()"><label>操作<select v-model="kind"><option value="search">搜索公开网页</option><option value="fetch">读取指定链接</option></select></label><label>{{kind==='search'?'搜索词':'公开网址'}}<input v-model.trim="query" required :maxlength="kind==='search'?128:2000"></label><button class="button primary" :disabled="busy||!query">查找</button></form>
   <article v-for="s in results" :key="s.id"><a :href="s.url" target="_blank" rel="noopener noreferrer">{{s.title}}</a><p>{{s.summary}}</p><button v-if="s.content_chars" type="button" @click="attach(s)">带入对话</button><button v-else type="button" :disabled="busy" @click="lookup(s.url,'fetch')">读取正文</button></article>
   <small>按成功请求计费，命中缓存免扣。本次查找只在这里执行一次。</small>
  </section>
  <section v-if="mode==='usage'"><p>本学习集最近 100 笔。审核 Token 已包含在输出中。</p><article v-for="(r,i) in records" :key="i"><strong>{{r.kind}}</strong> · {{r.payer}} <small>{{new Date(r.at).toLocaleTimeString()}}</small><p><template v-for="(v,k) in r.units" :key="k"><span v-if="labels[k]&&v!=null">{{v}} {{labels[k]}}　</span></template>{{r.units.cached?'命中缓存':''}}</p></article><p v-if="!busy&&!records.length">还没有云端用量记录。</p></section>
  <p v-if="busy" role="status">正在处理…</p><p v-if="error" role="alert">{{error}}</p>
 </dialog>
</template>
<style scoped>
.cloud-tool-dialog{box-sizing:border-box;width:min(35rem,calc(100vw - 2rem));max-height:85dvh;overflow:auto;margin:auto;padding:1.25rem;color:var(--text,#252b27);background:var(--surface,#fff);border:1px solid #d7ded8;border-radius:14px;box-shadow:0 12px 55px #1835292b}
.cloud-tool-dialog::backdrop{background:#16282155}.cloud-tool-dialog header,.cloud-tool-dialog h3,.cloud-actions{display:flex;align-items:center;gap:.65rem}.cloud-tool-dialog header{justify-content:space-between}.cloud-tool-dialog h2{font-size:1.25rem;margin:0}.cloud-tool-dialog h3{font-size:1rem}.cloud-actions{flex-wrap:wrap;margin:.8rem 0}.cloud-tool-dialog label{display:grid;gap:.3rem;margin:.5rem 0}.cloud-tool-dialog textarea,.cloud-tool-dialog input,.cloud-tool-dialog select{font:inherit;padding:.4rem;border:1px solid #cbd4cd;border-radius:6px}.cloud-tool-dialog article{padding:.55rem 0;border-top:1px solid #e0e5e1}.cloud-tool-dialog article p{margin:.25rem 0}.cloud-excerpt{white-space:pre-wrap;word-break:break-word;font:inherit;max-height:30vh;overflow:auto;border-left:3px solid #7a9981;padding:.7rem;background:#f5f7f4}.cloud-excerpt mark{color:inherit;background:#f5df9b;border-radius:2px}.cloud-tool-dialog [role=alert]{color:#943a29}
</style>
