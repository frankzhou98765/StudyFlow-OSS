<script setup lang="ts">
import FoldTransition from '../components/FoldTransition.vue';
import { ArrowRight, ChevronDown, ExternalLink, RefreshCw, Square, Undo2, X } from 'lucide-vue-next';
import NumberStepper from '../components/NumberStepper.vue';
import {Layers3, SlidersHorizontal, SquarePen, List, FileText} from 'lucide-vue-next';
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue';
import {useRoute,useRouter} from 'vue-router';
import {ArrowLeft,Check,Plus,Save,Sparkles,Trash2} from 'lucide-vue-next';
import {workspaceApi,WorkspaceApiError,type Operation} from '../workspaceApi';
import type {RequirementProfile} from '../requirementsApi';
import TargetSummary from '../components/TargetSummary.vue';
import {origins,categories} from '../requirementsApi';
import {clone,fingerprint,newModule,newStage,type RouteContent,type RouteDraft} from '../routeApi';
const props=defineProps<{scopeSetId:string}>(),route=useRoute(),router=useRouter();
const base='/study-sets/'+props.scopeSetId;
const profiles=ref<RequirementProfile[]>([]),profileId=ref(''),items=ref<RouteDraft[]>([]),item=ref<RouteDraft|null>(null);
const content=ref<RouteContent|null>(null),model=ref<{ready:boolean;provider:string;model:string;mode:string}|null>(null);
const loading=ref(true),busy=ref(false),error=ref(''),notice=ref(''),ack=ref(false),instruction=ref('');
const operation=ref<Operation|null>(null),history=ref<RouteDraft['versions'][number]|null>(null);
const recovery=ref<{content:RouteContent;revision:number}|null>(null);
type Pending={path:string;method:string;body:unknown;key:string};
const pending=ref<Pending|null>(null);
const prefix='zhixu.routes.'+props.scopeSetId+'.';
let timer:ReturnType<typeof setTimeout>|undefined,disposed=false,selection=0;
const current=computed(()=>route.name==='study-route'&&route.params.setId===props.scopeSetId);
const profile=computed(()=>profiles.value.find(p=>p.id===profileId.value));
const source=computed(()=>item.value?.source_version.fields||profile.value?.fields);
const active=computed(()=>!!operation.value&&['queued','running'].includes(operation.value.status));
const locked=computed(()=>loading.value||busy.value||active.value||!!pending.value);
const stale=computed(()=>!!item.value&&!item.value.source_current);
const dirty=computed(()=>!!content.value&&fingerprint(content.value)!==fingerprint(item.value?.content));
const total=computed(()=>content.value?.stages.reduce((n,s)=>n+(Number(s.minutes)||0),0)||0);
const canConfirm=computed(()=>!!item.value?.content&&!dirty.value&&!stale.value&&!item.value.confirmation&&!item.value.issues.some(i=>i.blocking)&&!locked.value);
function localKey(){return prefix+(item.value?.id||'new.'+profileId.value);}
function persist(){if(loading.value||!content.value)return;try{localStorage.setItem(localKey(),JSON.stringify({content:content.value,revision:item.value?.revision||0}));}catch{notice.value='未提交内容暂不能保存到浏览器，请及时保存草案。';}}
watch(()=>fingerprint(content.value),()=>{ack.value=false;persist();});
function restore(){recovery.value=null;try{const raw=localStorage.getItem(localKey());if(!raw)return;const saved=JSON.parse(raw);if(saved.revision===(item.value?.revision||0)){content.value=saved.content;}else if(fingerprint(saved.content)!==fingerprint(item.value?.content))recovery.value=saved;}catch{notice.value='未能恢复本地内容，服务器保存的路线仍在。';}}
function keepPending(value:Pending|null){pending.value=value;try{if(value)localStorage.setItem(prefix+'pending',JSON.stringify(value));else localStorage.removeItem(prefix+'pending');}catch{}}
function adopt(value:RouteDraft){item.value=value;profileId.value=value.profile_id;content.value=value.content?clone(value.content):null;ack.value=false;history.value=null;items.value=[value,...items.value.filter(i=>i.id!==value.id)];}
async function syncUrl(){if(current.value&&item.value)await router.replace({query:{profile:profileId.value,draft:item.value.id}});}
async function run(action:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await action();}catch(e){error.value=(e as Error).message;}finally{busy.value=false;persist();}}
async function poll(){
 if(disposed||!operation.value||!active.value)return;
 try{const captured=operation.value.id;const value=await workspaceApi<Operation>('/operations/'+captured);if(disposed||operation.value?.id!==captured)return;error.value='';
  if(!['queued','running'].includes(value.status)){
   const oldRevision=item.value?.revision;
   if(item.value){const fresh=await workspaceApi<RouteDraft>(base+'/routes/'+item.value.id);if(disposed||operation.value?.id!==captured)return;adopt(fresh);if(value.status!=='succeeded'&&oldRevision===fresh.revision)restore();}
   operation.value=value;
   if(value.status==='succeeded'){notice.value='AI 路线草案已生成，请逐项核对后保存与确认。';persist();}
   else error.value=typeof value.error==='string'?value.error:value.error?.message||'生成已停止；原草案与正式计划仍然保留。';
  }else operation.value=value;
 }catch(e){error.value='读取生成进度失败，稍后自动重试。'+(e as Error).message;}
 if(!disposed&&active.value)timer=setTimeout(()=>void poll(),650);
}
async function readOperation(){operation.value=item.value?.operation_id?await workspaceApi<Operation>('/operations/'+item.value.operation_id):null;if(active.value)void poll();}
async function choose(id:string){if(locked.value)return;persist();loading.value=true;const seq=++selection;clearTimeout(timer);operation.value=null;error.value='';notice.value='';
 try{const value=await workspaceApi<RouteDraft>(base+'/routes/'+encodeURIComponent(id));if(seq!==selection||disposed)return;adopt(value);restore();await syncUrl();await readOperation();}catch(e){error.value=(e as Error).message;}finally{if(seq===selection)loading.value=false;}}
async function chooseProfile(id:string){if(locked.value)return;persist();profileId.value=id;item.value=null;content.value=null;operation.value=null;history.value=null;recovery.value=null;instruction.value='';error.value='';notice.value='';restore();if(current.value)await router.replace({query:{profile:id}});}
function manual(){if(locked.value||!profile.value?.confirmation)return;persist();item.value=null;operation.value=null;history.value=null;error.value='';notice.value='这是手动填写的路线，尚未调用 AI。';
 const m=newModule();m.kind=profile.value.fields.type==='postgraduate'?'subject':'technology';m.baseline=profile.value.fields.baseline.slice(0,300);
 content.value={title:profile.value.fields.title+' · 学习路线',overview:'',modules:[m],stages:[newStage(m.id)],cautions:[]};persist();
 if(current.value)void router.replace({query:{profile:profileId.value,new:'1'}});
}
async function execute(command:Pending){
 const reply=await workspaceApi<RouteDraft|{route:RouteDraft;operation:Operation|null}>(command.path,command.method,command.body,command.key);
 keepPending(null);
 if(command.path.endsWith('/routes/manual')){try{localStorage.removeItem(prefix+'new.'+profileId.value);}catch{}}
 if('route' in reply){adopt(reply.route);operation.value=reply.operation;}else adopt(reply);
 await syncUrl();persist();if(active.value)void poll();
}
async function mutate(path:string,method:string,body:unknown){const command={path,method,body,key:crypto.randomUUID()};keepPending(command);try{await execute(command);}catch(e){if(e instanceof WorkspaceApiError&&e.status<500)keepPending(null);throw e;}}
async function generate(){if(!profile.value?.confirmation||!model.value?.ready)return;await run(async()=>{await mutate(base+'/requirements/'+profileId.value+'/routes','POST',{expected_revision:profile.value!.revision,confirmation_id:profile.value!.confirmation!.id,instruction:instruction.value});});}
async function save(){if(!content.value||!profile.value?.confirmation)return;const isNew=!item.value;await run(async()=>{await mutate(isNew?base+'/requirements/'+profileId.value+'/routes/manual':base+'/routes/'+item.value!.id,isNew?'POST':'PATCH',isNew?{expected_revision:profile.value!.revision,confirmation_id:profile.value!.confirmation!.id,content:content.value}:{expected_revision:item.value!.revision,content:content.value});notice.value='路线草案已保存；正式学习计划没有改变。';});}
async function confirm(){if(!canConfirm.value||!ack.value)return;await run(async()=>{await mutate(base+'/routes/'+item.value!.id+'/confirm','POST',{expected_revision:item.value!.revision,content_hash:item.value!.content_hash,acknowledge_limits:ack.value});notice.value='路线版本已确认；后续将接入排期校验，本次没有创建任务。';});}
async function regenerate(){if(!item.value||locked.value||dirty.value)return;await run(async()=>{await mutate(base+'/routes/'+item.value!.id+'/generate','POST',{expected_revision:item.value!.revision});});}
async function stop(){if(!operation.value)return;await run(async()=>{operation.value=await workspaceApi<Operation>('/operations/'+operation.value!.id+'/cancel','POST',{expected_revision:operation.value!.revision});notice.value='已停止生成；正式计划没有改变。';});}
async function retryReceipt(){if(loading.value)return;if(pending.value)await run(async()=>{try{await execute(pending.value!);notice.value='已恢复上次操作的结果。';}catch(e){if(e instanceof WorkspaceApiError&&e.status<500)keepPending(null);throw e;}});}
function addStage(moduleId:string){
  if(!content.value)return;
  const stage=newStage(moduleId);content.value.stages.push(stage);
  void nextTick(()=>document.getElementById('route-stage-name-'+stage.id)?.focus());
}
function addModule(){
  if(!content.value)return;
  const module=newModule();content.value.modules.push(module);content.value.stages.push(newStage(module.id));
  void nextTick(()=>document.getElementById('route-module-name-'+module.id)?.focus());
}
function removeModule(id:string){if(!content.value)return;const stageIds=content.value.stages.filter(s=>s.module_id===id).map(s=>s.id);content.value.modules=content.value.modules.filter(m=>m.id!==id);content.value.stages=content.value.stages.filter(s=>s.module_id!==id);for(const s of content.value.stages)s.dependencies=s.dependencies.filter(id=>!stageIds.includes(id));}
function removeStage(id:string){if(!content.value)return;content.value.stages=content.value.stages.filter(s=>s.id!==id);for(const s of content.value.stages)s.dependencies=s.dependencies.filter(d=>d!==id);}
const clearRequested=ref(false);
watch([content,profileId],()=>{clearRequested.value=false;});
function clearManual(){clearRequested.value=false;if(item.value||locked.value)return;try{localStorage.removeItem(localKey());}catch{}content.value=null;notice.value='已清空这份未保存的手动填写。';}
async function reloadSaved(){if(!item.value||busy.value||loading.value)return;const id=item.value.id;keepPending(null);loading.value=true;error.value='';notice.value='';try{const fresh=await workspaceApi<RouteDraft>(base+'/routes/'+id);adopt(fresh);await readOperation();notice.value='已读取服务器草案。';}catch(e){error.value=(e as Error).message;}finally{loading.value=false;persist();}}
onMounted(async()=>{try{
 const raw=localStorage.getItem(prefix+'pending');if(raw)pending.value=JSON.parse(raw);
 [profiles.value,items.value,model.value]=await Promise.all([workspaceApi<RequirementProfile[]>(base+'/requirements'),workspaceApi<RouteDraft[]>(base+'/routes'),workspaceApi<NonNullable<typeof model.value>>('/model-status')]);
 profileId.value=typeof route.query.profile==='string'?route.query.profile:profiles.value.find(p=>p.confirmation)?.id||profiles.value[0]?.id||'';
 const requested=typeof route.query.draft==='string'?route.query.draft:route.query.new==='1'?null:items.value.find(i=>i.profile_id===profileId.value)?.id;
 if(requested){adopt(await workspaceApi<RouteDraft>(base+'/routes/'+encodeURIComponent(requested)));await syncUrl();await readOperation();}else if(!profiles.value.some(p=>p.id===profileId.value)&&profileId.value)throw Error('目标要求不属于当前学习集');
 restore();
 }catch(e){error.value=(e as Error).message;}finally{loading.value=false;}});
watch(()=>route.query.draft,id=>{if(current.value&&!locked.value&&typeof id==='string'&&id!==item.value?.id)void choose(id);});
onUnmounted(()=>{persist();disposed=true;selection++;clearTimeout(timer);});
</script>
<template>
 <div class="route-view curriculum-planner">
  <header class="page-heading"><div><h1>规划学习路线</h1><p v-if="source" class="page-subtitle">依据已确认的目标要求 v{{ item?.source_version.number||profile?.confirmation?.number }}</p></div><div class="heading-actions">
    <RouterLink data-action="nav" class="button secondary action-control action-link" :to="'/sets/'+scopeSetId+'/requirements'+(profileId?'?profile='+profileId:'')"><ArrowLeft :size="15"/>返回目标要求</RouterLink>
    <a v-if="item?.content" class="button primary" href="#route-confirmation"><Check :size="15"/>确认路线</a>
  </div></header>
  <p v-if="loading" role="status">正在读取学习路线…</p>
  <div v-if="error" class="workspace-error" role="alert">{{ error }}</div><p v-if="notice" class="workspace-notice" role="status">{{ notice }}</p>
  <div v-if="pending" class="requirements-recovery"><p>上次操作结果尚未确认，重试会使用同一凭证，避免重复生成。</p><button data-action="load" v-action-pending="busy || loading" class="button primary action-control action-outline" :disabled="busy||loading" @click="retryReceipt"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试上次操作</button><button data-action="recover" v-action-pending="busy || loading" v-if="item" class="button secondary action-control action-outline" :disabled="busy||loading" @click="reloadSaved"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>读取服务器草案</button><button data-action="dismiss" v-else class="text-link action-control action-link" :disabled="busy||loading" @click="keepPending(null)"><X class="action-symbol" :size="15" aria-hidden="true"/>结束重试，保留填写</button></div>
  <div v-if="recovery" class="requirements-recovery"><p>服务器已有新修订，旧的本地填写仍保留，可取回后人工核对。</p><button data-action="recover" class="button secondary action-control action-outline" :disabled="locked" @click="content=clone(recovery!.content);recovery=null;notice='已取回本地旧草案，可与服务器版本核对。'"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>取回本地旧草案</button></div>
  <div class="workspace-columns"><div>
  <details data-disclosure="section" v-fold class="route-switch"><summary><Layers3 :size="16" aria-hidden="true" class="disclosure-icon"/>切换目标或已保存路线</summary>
  <div v-if="!loading" class="route-toolbar"><label>目标要求<select data-action="pick" v-select-menu :value="profileId" :disabled="locked" @change="chooseProfile(($event.target as HTMLSelectElement).value)"><option value="" disabled>请选择目标要求</option><option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.fields.title||'未命名目标' }} · {{ p.confirmation?'已确认 v'+p.confirmation.number:'待确认' }}</option></select></label><label v-if="items.some(i=>i.profile_id===profileId)">已保存路线<select data-action="pick" v-select-menu :value="item?.id||''" :disabled="locked" @change="choose(($event.target as HTMLSelectElement).value)"><option value="" disabled>选择路线</option><option v-for="r in items.filter(i=>i.profile_id===profileId)" :key="r.id" :value="r.id">{{ r.content?.title||'生成中的路线' }} · {{ r.confirmation?'已确认':'草案' }}</option></select></label></div></details>
  <div v-if="!loading&&!profile?.confirmation&&!item" class="panel route-empty"><Sparkles :size="28"/><h2>先明确并确认目标要求</h2><p>路线将依据你确认的岗位技能、考试科目和学习基础生成。</p><RouterLink data-action="nav" class="button primary action-control action-link" :to="'/sets/'+scopeSetId+'/requirements'+(profileId?'?profile='+profileId:'')">整理目标要求<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink></div>
  <details data-disclosure="section" v-fold v-else-if="!loading" class="panel route-start" :open="!content||active||stale"><summary><SlidersHorizontal :size="16" aria-hidden="true" class="disclosure-icon"/>路线来源与生成</summary>
   <div class="route-section-heading"><div><h2>{{ source?.title }}</h2><p>依据要求版本 v{{ item?.source_version.number||profile?.confirmation?.number }} · 每天 {{ source?.daily_minutes }} 分钟 · {{ source?.available_from }} — {{ source?.period_end }}</p></div><span class="requirements-badge">{{ model?.ready?model.provider+' · '+model.model:'AI 尚未启用' }}</span></div>
   <p v-if="!model?.ready" class="route-boundary">还未配置真实模型。可以先手动编辑路线；AI 生成需在服务端填写密钥、切换模型模式并重启。</p>
   <label v-if="!item">希望如何规划（可选）<textarea v-model="instruction" rows="2" maxlength="2000" :disabled="locked" placeholder="例如：先补基础，再用项目验证；这些想法不会覆盖已确认要求。"></textarea></label>
   <div class="route-actions"><button data-action="load" v-action-pending="busy || loading" v-if="!item" class="button primary action-control action-primary" :disabled="locked||!model?.ready||!profile?.confirmation||!!content" @click="generate"><Sparkles :size="15"/>生成 AI 路线草案</button><button data-action="form" v-if="!item&&!content" class="button secondary action-control action-outline" :disabled="locked||!profile?.confirmation" @click="manual"><Plus :size="15"/>手动编辑路线</button><button data-action="confirm" v-if="!item&&content" class="button secondary action-control action-caution" :disabled="locked" @click="clearRequested=true"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>清空手动草案</button><span v-if="clearRequested" class="requirements-recovery" role="group" aria-label="确认清空手动路线"><span>将清空当前未保存的模块和阶段。</span><button type="button" class="button secondary" @click="clearRequested=false">保留草案</button><button type="button" class="button set-delete-action" @click="clearManual">确认清空</button></span><button data-action="load" v-action-pending="busy || loading" v-if="item&&model?.ready" class="button secondary action-control action-primary" :disabled="locked||dirty||stale" @click="regenerate"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>{{ item.content?'重新生成草案':'重试 AI 生成' }}</button><button data-action="form" v-if="item" class="button secondary action-control action-outline" :disabled="locked" @click="chooseProfile(profileId)">新建路线</button></div>
   <div v-if="active" class="route-progress" role="status"><Sparkles :size="17"/>正在生成学习路线，刷新后仍可查看进度。<button data-action="stop" v-action-pending="busy" class="button secondary action-control action-outline" :disabled="busy" @click="stop"><Square class="action-symbol" :size="15" aria-hidden="true"/>停止生成</button></div>
   <p v-if="stale" class="route-stale" role="alert">目标要求已变化，这份路线保留为旧版。请返回要求页重新确认，再新建路线。</p>
  </details>
  <form v-if="content" @submit.prevent="save"><fieldset :disabled="locked||stale">
   <section class="panel route-summary"><div class="route-section-heading"><h2>路线草案</h2><span class="requirements-badge">{{ item?.origin==='model'?'AI 建议':'手动填写' }} · {{ dirty?'有未保存修改':item?.confirmation?'已确认 v'+item.confirmation.number:'待确认' }}</span></div><label>路线名称<input v-model="content.title" maxlength="150" required></label><label>规划思路<textarea v-model="content.overview" rows="3" maxlength="2000" required></textarea></label><div class="route-totals"><span>预计投入 <strong>{{ total }} 分钟</strong></span><span>模块 {{ content.modules.length }} 个</span><span>阶段 {{ content.stages.length }} 个</span><span v-if="item">本期理论上限 {{ item.theoretical_capacity }} 分钟</span></div><p class="requirements-help">此处未扣除其他计划、日历占用和缓冲时间，不能视为已通过排期。估计和顺序属于规划建议。</p></section>
   <section class="panel route-milestones"><h2>阶段与里程碑</h2>
     <ol>
       <li v-for="(stage,index) in content.stages" :key="stage.id">
         <span class="plan-step-number">{{ index+1 }}</span>
         <div><strong>{{ stage.name||'未命名阶段' }}</strong><p>{{ stage.outcome }}</p></div>
         <small>{{ stage.minutes }} 分钟</small>
       </li>
     </ol>
   </section>
   <details data-disclosure="section" v-fold class="route-edit" :open="!item"><summary><SquarePen :size="16" aria-hidden="true" class="disclosure-icon"/>编辑学习模块与阶段</summary>
   <article v-for="(m,index) in content.modules" :key="m.id" class="panel route-module" :aria-label="'路线模块 '+(index+1)">
    <div class="route-section-heading"><span class="requirements-index">{{ String(index+1).padStart(2,'0') }}</span><h2>{{ m.name||'新的学习模块' }}</h2><button data-action="remove" class="icon-button action-control action-icon" type="button" :disabled="content.modules.length===1" :aria-label="'删除模块 '+(index+1)" @click="removeModule(m.id)"><Trash2 :size="16"/></button></div>
    <div class="curriculum-grid"><label>模块名称<input :id="'route-module-name-'+m.id" v-model="m.name" maxlength="100" required></label><label>模块类型<select data-action="pick" v-select-menu v-model="m.kind"><option value="technology">技术</option><option value="subject">科目</option></select></label><label>优先级<select data-action="pick" v-select-menu v-model="m.priority"><option value="high">高</option><option value="normal">普通</option><option value="low">低</option></select></label><label>当前基础<textarea v-model="m.baseline" rows="2" maxlength="300" required></textarea></label></div>
    <label>为什么学这个模块<textarea v-model="m.rationale" rows="2" maxlength="1000" required></textarea></label><label>需要补齐的能力<textarea v-model="m.gap" rows="2" maxlength="600" required></textarea></label>
    <details data-disclosure="inline" class="route-evidence" open><summary><List :size="16" aria-hidden="true" class="disclosure-icon"/>对应目标要求（{{ m.requirement_ids.length }}）</summary><p class="requirements-help">勾选原要求建立关联；没有关联的模块会作为额外建议，不会新增官方事实。</p><label v-for="r in source?.requirements" :key="r.id" class="route-check"><input data-action="check" v-model="m.requirement_ids" type="checkbox" :value="r.id"><span>{{ categories[r.category] }} · {{ r.code }} {{ r.name }}<small>{{ origins[r.origin] }} · {{ r.content }}</small></span></label><details data-disclosure="inline" v-for="r in source?.requirements.filter(r=>m.requirement_ids.includes(r.id)&&r.quote)" :key="r.id" class="route-quote"><summary><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>原文依据 · {{ r.name }}</summary><blockquote>{{ r.quote }}</blockquote><p>{{ source?.sources.find(s=>s.id===r.source_id)?.title }} · {{ source?.sources.find(s=>s.id===r.source_id)?.year }}</p><a data-action="external" class="action-control action-link" v-if="source?.sources.find(s=>s.id===r.source_id)?.url" :href="source.sources.find(s=>s.id===r.source_id)!.url" target="_blank" rel="noopener noreferrer">查看用户提供的来源<ExternalLink class="action-symbol" :size="13" aria-hidden="true"/></a></details></details>
    <section v-for="s in content.stages.filter(s=>s.module_id===m.id)" :key="s.id" class="route-stage" :aria-label="'学习阶段 '+s.name">
     <div class="route-section-heading"><h3>{{ s.name||'新的学习阶段' }}</h3><button data-action="remove" type="button" class="icon-button action-control action-icon" :aria-label="'删除阶段 '+(s.name||'未命名')" @click="removeStage(s.id)"><Trash2 :size="14"/></button></div>
     <div class="curriculum-grid"><label>阶段名称<input :id="'route-stage-name-'+s.id" v-model="s.name" maxlength="100" required></label><label>预计投入（分钟）<NumberStepper><input data-action="number" v-model.number="s.minutes" type="number" min="5" max="480" step="1" required></NumberStepper></label><label>学习方式<select data-action="pick" v-select-menu v-model="s.kind"><option value="learn">学习与练习</option><option value="practice">项目实践</option><option value="review">复习巩固</option></select></label></div><label>学习成果／练习项目<textarea v-model="s.outcome" rows="2" maxlength="500" required></textarea></label><label>完成标准<textarea v-model="s.acceptance" rows="2" maxlength="1000" required></textarea></label>
    </section><button data-action="add" type="button" class="button secondary action-control action-outline" :disabled="content.stages.length>=20" @click="addStage(m.id)"><Plus :size="14"/>添加学习阶段</button>
   </article>
   <button data-action="add" type="button" class="button secondary action-control action-outline" :disabled="content.modules.length>=12||content.stages.length>=20" @click="addModule"><Plus :size="15"/>添加学习模块</button>
   <section class="panel route-summary"><h2>限制与待确认事项</h2><label>补充说明（每行一条，最多 12 条）<textarea :value="content.cautions.join('\n')" rows="3" @input="content.cautions=($event.target as HTMLTextAreaElement).value.split('\n').filter(Boolean)"></textarea></label><p>系统尚未独立核验用户资料；学习路线不保证录取或录用。确认后也不会在本批自动新增任务。</p></section></details>
   <div class="route-actions"><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" type="submit"><Save :size="15"/>保存路线草案</button></div>
  </fieldset></form>
  <section v-if="item" id="route-confirmation" class="panel route-review" aria-label="路线确认"><h2>检查并确认路线</h2><ul v-if="item.issues.length"><li v-for="issue in item.issues" :key="issue.message" :class="issue.blocking?'route-stale':''">{{ issue.message }}</li></ul><p v-if="dirty">先保存修改，再确认路线版本。</p><label class="route-check"><input data-action="check" v-model="ack" type="checkbox" :disabled="!canConfirm"><span>我已核对路线与要求，知晓来源未独立核验、尚未排期，预计投入属于规划建议。</span></label><button data-action="save" v-action-pending="busy" class="button primary action-control action-primary" :disabled="!canConfirm||!ack" @click="confirm"><Check :size="15"/>{{ item.confirmation?'路线已确认 v'+item.confirmation.number:'确认路线版本' }}</button><button data-action="recover" v-action-pending="busy || loading" v-if="!active" class="text-link action-control action-outline" :disabled="busy" @click="reloadSaved"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>读取服务器草案</button><p v-if="item.metrics" class="requirements-help">模型 {{ item.metrics.model }} · 本次调用 {{ (item.metrics.elapsed_ms/1000).toFixed(1) }} 秒<span v-if="item.metrics.usage.total_tokens!==undefined"> · {{ item.metrics.usage.total_tokens }} tokens</span>；实际费用以服务商账单为准。</p><p class="requirements-help">下一批连接排期校验；本页仅确认路线，已有任务、日历和学习记录保持原样。</p></section>
  <section v-if="item?.versions.length" class="panel route-history"><h2>路线确认历史</h2><div class="route-actions"><div v-for="v in item.versions" :key="v.id" class="version-row"><button data-action="fold" :aria-expanded="history?.id===v.id" :aria-controls="'route-version-'+v.id" class="button secondary action-control action-outline" @click="history=history?.id===v.id?null:v"><Layers3 class="action-symbol" :size="15" aria-hidden="true"/>路线版本 {{ v.number }}<ChevronDown class="action-chevron" :size="14" aria-hidden="true"/></button><FoldTransition><article v-if="history && history.id===v.id" :id="'route-version-'+v.id"><h3>{{ history.content.title }} · v{{ history.number }}</h3><p>{{ history.content.overview }}</p><ul><li v-for="s in history.content.stages" :key="s.id">{{ s.name }} · {{ s.minutes }} 分钟 · {{ s.acceptance }}</li></ul><p>依据要求确认版本 {{ item.source_version.number }}，保存于 {{ history.confirmed_at.slice(0,10) }}。</p></article></FoldTransition></div></div></section>
  </div><TargetSummary v-if="source" :fields="source"/></div>
 </div>
</template>
