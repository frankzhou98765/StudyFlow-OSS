<script setup lang="ts">
import { ArrowRight, Square, Trash2, Undo2 } from 'lucide-vue-next';
import {NotebookPen as NoteActionIcon} from 'lucide-vue-next';
import {CircleAlert, RefreshCw, SquarePen} from 'lucide-vue-next';
import ModelPicker from './ModelPicker.vue';
import ChatToolDrawer from './ChatToolDrawer.vue';
import {useAnswerAudio} from '../composables/useAnswerAudio';
import {Headphones, Volume2, ReceiptText, Link2} from 'lucide-vue-next';
import ModelLogo from './ModelLogo.vue';
import {currentModel,depthLabels} from '../personalModels';
import ReadingDrawer from './ReadingDrawer.vue';
import ConversationHistory from './ConversationHistory.vue';
import SqliteExampleCard from './SqliteExampleCard.vue';
import PartialPlanAction from './PartialPlanAction.vue';
import LearningProposalCard from './LearningProposalCard.vue';
import ReportProblemDialog from './ReportProblemDialog.vue';
import {accountsEnabled} from '../accountState';
const reportOpen=ref(false);
const reportButton=ref<HTMLButtonElement|null>(null);
async function closeReport(){reportOpen.value=false;await nextTick();reportButton.value?.focus({preventScroll:true});}
import { computed, nextTick, onDeactivated, onMounted, onUnmounted, ref, useId, watch,defineAsyncComponent } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ArrowDown, ArrowUp, ArrowUpRight, BookOpen, ChartNoAxesCombined, Check, ChevronDown, FileText, Globe, GraduationCap, ImagePlus, List, LoaderCircle, MessageSquareWarning, Mic, MicOff, Phone, PhoneOff, Plus, SlidersHorizontal, Sparkles, X } from 'lucide-vue-next';
import { useConversation, type ChatProposal } from '../composables/useConversations';
import { useLearningWorkspace } from '../composables/useLearningWorkspace';
import { useChatVoice } from '../composables/useChatVoice';
import { useFocusTrap } from '../composables/useFocusTrap';
import PlanReview from './PlanReview.vue';
const AdjustmentProposal=defineAsyncComponent(()=>import('./AdjustmentProposal.vue'));
import ConversationQuestion from './ConversationQuestion.vue';
import ConversationQuestions from './ConversationQuestions.vue';
import PlanningRequest from './PlanningRequest.vue';
import ResearchSources from './ResearchSources.vue';
import SourceManager from './SourceManager.vue';
import AiMessageContent from './AiMessageContent.vue';
import AiProcessingCard from './AiProcessingCard.vue';
import {imageUrl,readFileBase64} from '../chatFiles';
import type {ChatImage,ChatSearchMode,ResearchSource} from '../workspaceApi';
const historyPanel=ref<InstanceType<typeof ConversationHistory>|null>(null);
const props=defineProps<{scopeSetId:string;compact?:boolean}>();
const c=useConversation(props.scopeSetId),w=useLearningWorkspace(),router=useRouter(),route=useRoute();
const {session,message,intent,busy,loading,error,notice,activeOperation,canWrite,adjustmentGoalId,proposals,legacyProposals,pending}=c;
const restoring=ref(true),waiting=computed(()=>loading.value||restoring.value);
const reviewOpen=ref(false),reviewRoot=ref<HTMLElement|null>(null),messagesRoot=ref<HTMLElement|null>(null);
const inputRoot=ref<HTMLTextAreaElement|null>(null),submitting=ref(false);
const flash=computed(()=>!props.compact&&currentModel.value?.id==='deepseek-flash');
const qa=ref(false),localSpeech=ref(false),cloudTools=ref<InstanceType<typeof ChatToolDrawer>>();
const audio=useAnswerAudio(props.scopeSetId);
const lastCloudAnswer=()=>session.value?.messages.filter(m=>m.role==='assistant').at(-1)?.cloud_answer;
const lastCloudSources=()=>lastCloudAnswer()?.source_ids||[];
const voice=useChatVoice(props.scopeSetId,()=>session.value?.id,insertDictation,()=>({cloud:flash.value&&!localSpeech.value,sourceIds:c.attachedSources.value.length?c.attachedSources.value:lastCloudSources()}));
function attachCloud(source:ResearchSource,replaces?:string){sourceItems.value=[source,...sourceItems.value.filter(s=>s.id!==source.id)];c.attachedSources.value=[...new Set([...c.attachedSources.value.filter(id=>id!==replaces&&id!==source.original_id),source.id])];qa.value=true;void focusInput();}
function cloudPage(id:string,n?:number){audio.stop();cloudTools.value?.showPage(id,n??sourceItems.value.find(s=>s.id===id)?.pages?.[0]?.page??1);}
function cloudMenu(kind:'usage'|'web'){hideTools(true);if(kind==='usage')cloudTools.value?.showUsage();else cloudTools.value?.showWeb();}
function changeSpeech(){voice.stop();localSpeech.value=!localSpeech.value;hideTools(true);}
function startVoice(call=false){audio.stop();if(call)void voice.startCall();else voice.dictation();}
const voiceStatus=computed(()=>{
  const phase=voice.phase.value,call=voice.mode.value==='call';
  if(call&&voice.muted.value&&phase==='listening')return '已连接 · 麦克风已静音';
  return {idle:'',permission:'等待麦克风权限…',connecting:'连接语音服务…',listening:call?'已连接 · 请说话':'正在听写 · 点击麦克风结束',recognizing:'正在识别语音…',thinking:'AI 正在回复…',speaking:'AI 正在说话'}[phase];
});
const planActionsId=useId(),planActionsTrigger=ref<HTMLButtonElement|null>(null),planActionsPanel=ref<HTMLElement|null>(null);
const toolsId=useId(),toolsTrigger=ref<HTMLButtonElement|null>(null),toolsPanel=ref<HTMLElement|null>(null);
const imageInput=ref<HTMLInputElement|null>(null),readingImages=ref(false),imageError=ref('');
const sourceItems=ref<ResearchSource[]>([]);
const searchLabels={web:'联网搜索',academic:'学术搜索'};
const modeLabel=computed(()=>c.searchMode.value==='off'?'':c.searchMode.value==='web'?'联网已开启':'学术搜索已开启');
let submission=0;
const atLatest=ref(true);
const natural=computed(()=>w.runtimeMode.value==='llm');
const streamText=computed(()=>{const op=c.operation.value;return op?.kind==='conversation'&&op.entity===session.value?.id&&(pending.value||['failed','cancelled'].includes(op.status))?op.partial_text:'';});
const researchOperation=computed(()=>{const op=c.operation.value;return op?.kind==='conversation'&&op.entity===session.value?.id&&op.status!=='succeeded'?op:null;});
let readyForUrl=false;
const target=computed(()=>w.goals.value.find(g=>g.id===adjustmentGoalId.value));
const planLinks=computed(()=>{
  const current=target.value?.study_set_id===props.scopeSetId?target.value:undefined;
  const saved=w.goals.value.find(g=>g.id===session.value?.goal_id&&g.id!==current?.id);
  return [current,saved].filter(g=>g!==undefined);
});
const hasCurrentGoal=computed(()=>w.currentGoal.value?.study_set_id===props.scopeSetId);
const topic=computed(()=>c.sessions.value.find(item=>item.id===c.rootId.value)?.title);
const canReview=computed(()=>!!session.value&&session.value.intent!=='adjust_plan'&&(!natural.value||!!session.value.outline||!session.value.context_goal_id&&!!session.value.summary.outcome));
const editable=computed(()=>!session.value||canWrite.value);
const canRetry=computed(()=>!busy.value&&!waiting.value&&editable.value&&(!!pending.value||!!(error.value&&message.value.trim())));
function describeError(detail=''){
  if(detail==='会话已结束'&&session.value?.status==='completed'&&canWrite.value&&c.operation.value?.kind==='conversation')return '上次续排处理中断，聊天仍可继续。请在原消息处点击“重试此消息”。';
  if(/缺少每日推进/.test(detail))return '方案中有多日重复的任务，尚未更新学习计划。请重试或调整方案中的具体学习内容。';
  if(/任务不属于对应阶段的时间或模块|不属于已确认的阶段范围|任务阶段无效/.test(detail))return '任务日期或科目与已确认的阶段不一致，原计划已保留。';
  if(/方案格式或时间安排未通过校验/.test(detail))return '学习方案未通过内容或时间安排校验，原计划已保留。可展开错误详情查看原因。';
  if(/Failed to fetch|NetworkError|fetch failed/i.test(detail))return '暂时连接不上服务，请检查连接后重试。';
  if(props.compact)return detail;
  if(/validation errors? for Summary|extra_forbidden|errors\.pydantic\.dev/i.test(detail))return 'AI 回复的内容格式暂时无法识别，请重试。';
  return detail;
}
const errorMessage=computed(()=>describeError(error.value));
const optimisticMessage=computed(()=>{
  const p=pending.value;
  if(!p)return '';
  if(!session.value)return p.body.start?p.body.content:'';
  return p.sid===session.value.id&&!session.value.messages.some(m=>m.client_message_id===p.body.client_message_id)?p.body.content:'';
});
// A newly created session has a stored introduction, but no conversation yet.
const showWelcome=computed(()=>!props.compact&&!waiting.value&&!proposals.value.length&&!session.value?.learning_proposals?.length&&!session.value?.messages.some(m=>m.role==='user')&&!pending.value&&!['completed','cancelled'].includes(session.value?.status||''));
const visibleMessages=computed(()=>showWelcome.value?[]:session.value?.messages||[]);
const processingOperation=computed(()=>{const op=c.operation.value;return op&&op.entity===session.value?.id&&op.processing_events?.length&&!visibleMessages.value.some(m=>m.processing?.id===op.id)?op:null;});
const lastUserMessage=computed(()=>[...(session.value?.messages||[])].reverse().find(m=>m.role==='user'));
const lastAssistant=computed(()=>[...(session.value?.messages||[])].reverse().find(m=>m.role==='assistant'&&!m.continues_questions&&(!session.value||!('active_goal_id' in session.value)||(m.goal_id??null)===(session.value.active_goal_id??null))));
function historicalProcessing(m:import('../workspaceApi').ChatMessage){
 const prior=m.processing,p=pending.value;if(!prior)return false;
 return !!(m.operation_id&&m.operation_id!==prior.id||m.role==='user'&&m.delivery_status==='sent'&&['failed','cancelled'].includes(prior.status)
  ||p&&p.sid===session.value?.id&&p.body.client_message_id===m.client_message_id&&p.opId&&p.opId!==prior.id);
}
function currentProcessing(prior:import('../workspaceApi').Processing){
 const current=c.operation.value;return current?.id===prior.id?{...prior,...current}:prior;
}
function questionAnswered(field:string){return !!field&&!!session.value?.memory?.facts[field];}
async function answerQuestion(question:import('../workspaceApi').ChatQuestion,ids:string[]){latest();await c.answerQuestion(question,ids);await focusInput();}
function resizeInput(){
  if(props.compact||!inputRoot.value)return;
  const input=inputRoot.value,style=getComputedStyle(input);
  input.style.height='auto';
  input.style.height=Math.min(Math.max(input.scrollHeight,parseFloat(style.minHeight)||58),parseFloat(style.maxHeight)||140)+'px';
}
function trackScroll(){
  const log=messagesRoot.value;
  if(log)atLatest.value=log.scrollHeight-log.scrollTop-log.clientHeight<48;
}
function trackDetails(){
  if(!props.compact)requestAnimationFrame(trackScroll);
}
function latest(){
  if(messagesRoot.value)messagesRoot.value.scrollTop=messagesRoot.value.scrollHeight;
  atLatest.value=true;
}
async function contentRendered(){if(atLatest.value){await nextTick();if(atLatest.value)latest();}}
async function focusInput(){await nextTick();resizeInput();inputRoot.value?.focus({preventScroll:true});}
function insertDictation(text:string){
  const input=inputRoot.value,current=message.value;
  const end=input?.selectionEnd??current.length;
  const before=current.slice(0,end),after=current.slice(end);
  const prefix=before&&!/\s$/.test(before)?before+' ':before;
  const suffix=after&&!/^\s/.test(after)?' '+after:after;
  const updated=prefix+text+suffix, sid=session.value?.id;
  message.value=updated;
  void nextTick(()=>{
    if(input?.isConnected&&session.value?.id===sid&&message.value===updated){
      input.focus({preventScroll:true});
      input.setSelectionRange(prefix.length+text.length,prefix.length+text.length);
    }
  });
}
async function quickPlan(type:'create_plan'|'adjust_plan'){
  if(busy.value||waiting.value||pending.value)return;
  qa.value=false;
  if(!session.value)await c.changeIntent(type);
  else if(!canWrite.value||!natural.value&&session.value.intent!==type)await c.start(type,message.value);
  if(error.value)return;
  c.prefill(type==='create_plan'?'我想制定学习计划，我的目标是：':'请结合当前任务和学习反馈，帮我调整学习计划。');
  await focusInput();
}
async function newConversation(){voice.stop();closeReview();c.newDraft();await focusInput();}
async function openPlanning(id:string){
  if(busy.value||pending.value){c.notice.value='请先处理当前消息，未发送内容已保留。';return;}
  await c.select(id);if(error.value)return;
  await router.push({path:'/sets/'+props.scopeSetId+'/chat',query:{session:id,review:'1'}});reviewOpen.value=true;
}
async function send(){
  if(submitting.value||readingImages.value||voice.mode.value==='dictation'||busy.value||waiting.value||!editable.value||(!message.value.trim()&&!pending.value))return;
  const current=++submission;submitting.value=true;
  latest();
  const text=message.value.trim();
  const native=!!(flash.value&&(qa.value||c.images.value.length||c.attachedSources.value.length||c.searchMode.value==='web'||/https?:\/\/|为什么|为何|请解释|是什么|怎么理解|如何理解/.test(text)||lastCloudAnswer()));
  try{await c.send(native);}finally{if(submission===current){submitting.value=false;await focusInput();}}
}
function onInputKey(event:KeyboardEvent){
  if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&event.keyCode!==229){event.preventDefault();void send();}
}
function full(review=false){void router.push({path:'/sets/'+props.scopeSetId+'/chat',query:{...(session.value?{session:session.value.id}:{}),...(review?{review:'1'}:{})}});}
function review(){if(props.compact)full(true);else reviewOpen.value=true;}
function closeReview(){reviewOpen.value=false;if(route.query.review){const query={...route.query};delete query.review;void router.replace({query});}}
function goalLink(id:string,setId=props.scopeSetId){return {path:'/sets/'+setId+'/plan',query:{goal:id}};}
function placePlanActions(){
  const trigger=planActionsTrigger.value,panel=planActionsPanel.value;
  if(!trigger||!panel?.matches(':popover-open'))return;
  const anchor=trigger.getBoundingClientRect(),box=panel.getBoundingClientRect();
  let top=anchor.bottom+6;
  if(top+box.height>innerHeight-8&&anchor.top-box.height-6>=8)top=anchor.top-box.height-6;
  panel.style.left=Math.max(8,Math.min(anchor.right-box.width,innerWidth-box.width-8))+'px';
  panel.style.top=Math.max(8,Math.min(top,innerHeight-box.height-8))+'px';
}
function hidePlanActions(restoreFocus=false){
  planActionsPanel.value?.hidePopover();
  if(restoreFocus)planActionsTrigger.value?.focus({preventScroll:true});
}
function placeTools(){
  const trigger=toolsTrigger.value,panel=toolsPanel.value;
  if(!trigger||!panel?.matches(':popover-open'))return;
  const anchor=trigger.getBoundingClientRect();
  panel.style.maxHeight=Math.max(0,anchor.top-14)+'px';
  const box=panel.getBoundingClientRect();
  panel.style.left=Math.max(8,Math.min(anchor.left,innerWidth-box.width-8))+'px';
  panel.style.top=Math.max(8,anchor.top-box.height-6)+'px';
}
function hideTools(restoreFocus=false){
  if(toolsPanel.value?.matches(':popover-open'))toolsPanel.value.hidePopover();
  if(restoreFocus)toolsTrigger.value?.focus({preventScroll:true});
}
function chooseSearch(mode:Exclude<ChatSearchMode,'off'>){
  c.searchMode.value=c.searchMode.value===mode?'off':mode;
  hideTools(true);
}
function chooseImages(){hideTools(true);imageInput.value?.click();}
let imageScope=0;
async function addImages(event:Event){
  const input=event.target as HTMLInputElement,files=Array.from(input.files||[]);
  input.value='';if(!files.length||readingImages.value)return;
  const current=imageScope;
  imageError.value='';readingImages.value=true;
  try{
    if(files.length+c.images.value.length>3)throw Error('每条消息最多添加 3 张图片');
    const additions:ChatImage[]=[];
    for(const file of files){
      if(!['image/png','image/jpeg','image/webp'].includes(file.type))throw Error('仅支持 PNG、JPEG 或 WebP 图片');
      if(!file.size||file.size>4*1024*1024)throw Error('单张图片最多 4 MB');
      const image={filename:file.name,mime_type:file.type,data:await readFileBase64(file)};
      const preview=new Image();preview.src=imageUrl(image);
      await preview.decode().catch(()=>{throw Error('图片无法预览，请重新选择');});
      if(preview.naturalWidth*preview.naturalHeight>20_000_000)throw Error('单张图片最多 2000 万像素');
      if(current!==imageScope)return;
      additions.push(image);
    }
    c.images.value=[...c.images.value,...additions];c.markDraftEdited();
  }catch(e){if(current===imageScope)imageError.value=(e as Error).message;}
  finally{if(current===imageScope)readingImages.value=false;}
}
function removeImage(index:number){c.images.value.splice(index,1);imageError.value='';c.markDraftEdited();}
function sourceTitle(id:string){return sourceItems.value.find(s=>s.id===id)?.title||'已选资料';}
function proposal(id?:string){return proposals.value.find(d=>d.id===id);}
function beforeBudget(d:ChatProposal){const state=w.currentPlan.value;return state?.goal.id===adjustmentGoalId.value&&state?.revision===d.base_revision?state.goal.daily_minutes:undefined;}
useFocusTrap(reviewOpen,reviewRoot,closeReview);
watch(()=>[session.value?.id,session.value?.messages.length,pending.value?.body.client_message_id,busy.value,streamText.value],async(values,previous)=>{
  const follow=atLatest.value||values[0]!==previous[0];
  await nextTick();
  if(follow)latest();
});
watch(message,async()=>{const follow=atLatest.value;await nextTick();resizeInput();if(follow)latest();});
function syncUrl(){
  if(props.compact||route.name!=='study-chat'||route.params.setId!==props.scopeSetId)return;
  const id=session.value?.id,query={...route.query};
  if(id===query.session)return;
  if(id)query.session=id;else{delete query.session;delete query.review;delete query.courses;}
  void router.replace({query});
}
watch(()=>session.value?.id,id=>{
  hidePlanActions();
  if(!id){++submission;submitting.value=false;reviewOpen.value=false;}
  if(readyForUrl)syncUrl();
});
watch([()=>session.value?.id,w.setId,()=>route.name],()=>{voice.stop();audio.stop();qa.value=false;},{flush:'sync'});
watch(currentModel,()=>{voice.stop();audio.stop();qa.value=false;localSpeech.value=false;});
watch([()=>session.value?.id,w.setId],()=>{++imageScope;readingImages.value=false;imageError.value='';hideTools();},{flush:'sync'});
watch(()=>[route.name,route.query.review,route.query.session,session.value?.id,restoring.value,canReview.value],()=>{
  if(!props.compact&&!restoring.value&&canReview.value&&route.name==='study-chat'&&route.params.setId===props.scopeSetId&&route.query.review==='1'&&(!route.query.session||route.query.session===session.value?.id))reviewOpen.value=true;
},{flush:'post'});
function resizeMenus(){placePlanActions();placeTools();}
onMounted(()=>window.addEventListener('resize',resizeMenus));
onDeactivated(()=>{voice.stop();audio.stop();});
onUnmounted(()=>{++imageScope;window.removeEventListener('resize',resizeMenus);});
onMounted(async()=>{try{const requested=route.query.session;await c.enter(!props.compact&&typeof requested==='string'?requested:undefined);readyForUrl=true;syncUrl();if(!props.compact&&route.query.review==='1'&&canReview.value)reviewOpen.value=true;}finally{restoring.value=false;await nextTick();resizeInput();latest();}});
</script>
<template>
  <section :class="['conversation-pane',{'conversation-compact':compact}]" :aria-label="compact?'侧栏学习对话':'完整学习对话'">
    <Teleport v-if="!compact&&topic&&!waiting&&!showWelcome&&route.name==='study-chat'&&route.params.setId===scopeSetId" defer to="#chat-topic-slot"><span :title="topic">{{ topic }}</span></Teleport>
    <Teleport defer to="#chat-toolbar-slot" :disabled="compact">
      <ConversationHistory ref="historyPanel" v-if="compact||route.name==='study-chat'&&route.params.setId===scopeSetId" :set-id="scopeSetId" :waiting="waiting" @new="newConversation" @switching="voice.stop()">
        <div v-if="!compact&&session&&!waiting&&(planLinks.length||canReview&&!showWelcome)" class="chat-plan-actions">
          <button ref="planActionsTrigger" type="button" class="chat-plan-trigger" :popovertarget="planActionsId" aria-haspopup="dialog">
            <BookOpen :size="16"/>计划操作<ChevronDown :size="13"/>
          </button>
          <div :id="planActionsId" ref="planActionsPanel" popover="auto" class="chat-plan-menu" role="dialog" aria-label="计划操作"
            @toggle="placePlanActions" @keydown.esc.stop.prevent="hidePlanActions(true)">
            <header v-if="planLinks.length"><small>关联计划</small><strong v-if="planLinks.length===1">{{ planLinks[0].title }}</strong></header>
            <RouterLink v-for="plan in planLinks" :key="plan.id" :to="goalLink(plan.id,plan.study_set_id)" @click="hidePlanActions()">
              <BookOpen :size="16"/><span>查看学习计划<template v-if="planLinks.length>1"> · {{ plan.title }}</template></span><ArrowUpRight :size="13"/>
            </RouterLink>
            <button v-if="canReview&&!showWelcome" type="button" @click="hidePlanActions(true); review()"><List :size="16"/>查看目标摘要与大纲</button>
            <button v-if="target?.study_set_id===scopeSetId&&canWrite" type="button" title="读取学习记录，本地计算日期"
              :disabled="busy||!!pending" @click="hidePlanActions(true); c.previewProgress()"><SlidersHorizontal :size="16"/>按进度预览重排</button>
          </div>
        </div>
      </ConversationHistory>
    </Teleport>
    <p v-if="compact" class="conversation-scope">当前学习集 · {{ w.sets.value.find(s=>s.id===scopeSetId)?.name }}</p>
    <RouterLink v-if="compact" :to="'/sets/'+scopeSetId+'/requirements'" class="requirements-chat-link">岗位／考研目标 · 整理并确认要求 <ArrowUpRight :size="13"/></RouterLink>
    <div v-if="compact" class="conversation-mode">{{ w.runtimeMode.value==='demo'?'演示规则 · 建计划问答仅支持 Python；可对已有计划生成调整草案。':'可以直接提问、讨论目标或补齐学习日安排。' }}</div>
    <div v-if="compact&&target" class="conversation-context">
      <p class="conversation-target"><span class="conversation-target-title" :title="target.title"><small>{{ natural?'关联计划':'正在调整' }}</small><strong>{{ target.title }}</strong></span><RouterLink :to="goalLink(target.id)">查看计划 <ArrowUpRight :size="12"/></RouterLink></p>
      <div v-if="canWrite" class="conversation-progress-action"><button class="text-link" aria-label="按进度预览重排" title="读取学习记录，本地计算日期" :disabled="busy||waiting||!!pending" @click="c.previewProgress()"><span>按进度预览重排</span></button><span>读取学习记录，本地计算日期</span></div>
    </div>
    <p v-if="waiting" class="conversation-notice" role="status">正在恢复学习对话…</p>
    <div v-if="error" class="workspace-error conversation-error" role="alert">
      <div class="conversation-error-body"><p><CircleAlert :size="17" aria-hidden="true"/><strong>{{ errorMessage }}</strong></p>
        <ReadingDrawer v-if="errorMessage!==error" title="错误详情" class="conversation-error-details">
          <template #trigger>查看错误详情</template>
          <div class="disclosure-error-summary"><CircleAlert :size="17" aria-hidden="true"/><strong>{{ errorMessage }}</strong></div><p>{{ error }}</p>
        </ReadingDrawer>
      </div><button data-action="load" v-action-pending="busy || waiting || submitting" class="action-control action-outline" type="button" :disabled="busy" @click="c.refresh"><RefreshCw :size="14" aria-hidden="true"/>刷新会话</button>
    </div>
    <p v-if="notice" class="workspace-notice conversation-notice" role="status">{{ notice }}</p>
    <details data-disclosure="inline" v-fold v-for="(draft,index) in c.unsentDrafts.value" :key="draft.key" class="conversation-unsent conversation-notice">
      <summary><SquarePen :size="16" aria-hidden="true" class="disclosure-icon"/>上次未发送的内容</summary><p>{{ draft.body.content }}</p>
      <p v-if="draft.sendError" class="chat-voice-error">{{ describeError(draft.sendError) }}</p>
      <button data-action="restore" class="text-link action-control action-outline" :disabled="busy||!!pending||!!message.trim()" @click="c.restoreUnsent(index)"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>恢复到输入框</button>
      <button data-action="remove" class="text-link action-control action-caution" :disabled="busy" @click="c.discardUnsent(index)"><Trash2 class="action-symbol" :size="15" aria-hidden="true"/>删除此草稿</button>
    </details>
    <div :class="compact?'conversation-scroll-inline':'conversation-scroll-area'">
    <div ref="messagesRoot" class="conversation-messages" role="log" aria-label="聊天记录" aria-live="polite" @scroll="trackScroll" @toggle.capture="trackDetails">
      <div v-if="showWelcome" class="conversation-welcome"><span class="conversation-avatar" aria-hidden="true"><BookOpen :size="24" :stroke-width="1.6"/></span><h2>你想学会什么？</h2><button class="chat-history-link" @click="historyPanel?.show()">查看历史会话 <ArrowUpRight :size="12"/></button><div class="conversation-prompts" aria-label="快捷操作"><button :disabled="busy||waiting" @click="quickPlan('create_plan')"><span class="prompt-icon"><BookOpen :size="16"/></span>创建学习计划</button><button v-if="hasCurrentGoal" :disabled="busy||waiting" @click="quickPlan('adjust_plan')"><span class="prompt-icon"><SlidersHorizontal :size="16"/></span>调整学习计划</button><RouterLink :to="'/sets/'+scopeSetId+'/stats'"><span class="prompt-icon"><ChartNoAxesCombined :size="16"/></span>查看学习进度</RouterLink><RouterLink :to="'/sets/'+scopeSetId+'/requirements'">整理目标要求</RouterLink></div></div>
      <div v-else-if="compact&&!session&&!waiting&&!pending" class="conversation-welcome"><span class="conversation-avatar"><Sparkles :size="30"/></span><h2>你好，我是知序 AI</h2><p>说说你的学习目标，<br>我们一起把它变成可以开始的计划。</p><div class="conversation-prompts"><button :disabled="busy" @click="quickPlan('create_plan')">建立学习计划</button><button v-if="hasCurrentGoal" :disabled="busy" @click="quickPlan('adjust_plan')">调整当前计划</button></div></div>
      <article v-for="(m,i) in visibleMessages" :key="(session?.id||'')+i" :class="['conversation-message',m.role,{'conversation-message-rich':m.learning_proposal_id||m.draft_id||m.questions?.length||m.planning_session_id}]">
        <span class="conversation-role"><BookOpen v-if="m.role==='assistant'&&!compact" :size="16" aria-hidden="true"/>{{ m.role==='user'?'你':'知序 AI' }}<small v-if="m.role==='assistant'&&m.model_selection" class="reply-model"><ModelLogo :provider="m.model_selection.provider"/>{{ m.model_selection.name }} · {{ depthLabels[m.model_selection.depth] }}</small><template v-if="m.delivery_status==='queued'||m.role==='user'&&pending&&pending.body.client_message_id===m.client_message_id&&busy"> · 等待回复</template><template v-else-if="m.delivery_status==='failed'||m.delivery_status==='cancelled'"> · 回复未完成</template></span>
        <AiProcessingCard v-for="(attempt,attemptIndex) in m.processing_attempts||[]" :key="attempt.id" :value="attempt" historical :attempt-number="attemptIndex+1"/>
        <AiProcessingCard v-if="m.processing" :value="currentProcessing(m.processing)" :historical="historicalProcessing(m)"/>
        <AiMessageContent v-if="m.role==='assistant'" :content="m.display_content??m.content" @rendered="contentRendered"/><p v-else>{{ m.display_content??m.content }}</p>
        <RouterLink v-if="!compact&&session&&(!m.delivery_status||m.delivery_status==='sent')&&(m.display_content||m.content)?.trim()" class="message-note-action" :to="{name:'study-notes',params:{setId:scopeSetId},query:{fromChat:session.id,message:i}}"><NoteActionIcon :size="14" aria-hidden="true"/>摘录到笔记</RouterLink>
        <ul v-if="m.images?.length" class="chat-sent-images" aria-label="本条消息的图片"><li v-for="(image,index) in m.images" :key="index">{{ image.filename }}</li></ul>
        <ConversationQuestions v-if="natural&&m.questions?.length" :key="session!.id+'.'+m.questions.map(q=>q.id).join('.')" :questions="m.questions" :session-id="session!.id" :active="m===lastAssistant&&canWrite" :busy="busy||waiting||!!pending" @answer="c.answerBatch" @custom="focusInput"/>
        <template v-else><ConversationQuestion v-for="q in m.questions||[]" :key="q.id" :question="q" :session-id="session!.id" :active="m===lastAssistant&&canWrite&&!adjustmentGoalId&&(!questionAnswered(q.field)||!!q.revisit)" :answered="questionAnswered(q.field)&&!q.revisit" :busy="busy||waiting||!!pending" @answer="answerQuestion(q,$event)" @custom="focusInput"/></template>
        <p v-if="m.delivery_status==='failed'&&m.processing?.error&&!historicalProcessing(m)" class="chat-voice-error">{{ describeError(typeof m.processing.error==='string'?m.processing.error:m.processing.error.message) }}</p>
        <template v-if="!busy&&!activeOperation&&canWrite&&m===lastUserMessage&&m.client_message_id&&m.expected_revision===session?.revision&&['failed','cancelled'].includes(m.delivery_status||'')">
          <ul v-if="m.processing?.pending_task_repairs?.length" class="chat-task-repairs" aria-label="待补写任务">
            <li v-for="item in m.processing.pending_task_repairs" :key="item.id">
              <strong>{{ item.date }} · {{ item.ref }}{{ item.topic?' · '+item.topic:'' }}</strong>
              <small>{{ item.errors.join(' ') }}</small>
              <button data-action="load" v-action-pending="busy || waiting || submitting" class="text-link action-control action-outline" :disabled="waiting" @click="c.retryMessage(m.client_message_id!,item.id)"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试此项</button>
            </li>
          </ul>
          <button data-action="load" v-action-pending="busy || waiting || submitting" class="text-link action-control action-outline" :disabled="waiting" @click="c.retryMessage(m.client_message_id)"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试此消息</button>
        </template>
        <template v-if="m.role==='user'&&m.operation_id&&session">
          <PartialPlanAction v-if="(c.operation.value?.id===m.operation_id?c.operation.value:m.processing)?.partial_plan&&!session.learning_proposals?.some(p=>p.partial_range&&p.operation_id===m.operation_id)" :job="(c.operation.value?.id===m.operation_id?c.operation.value:m.processing)!" :session-id="session.id" @updated="c.acceptRevision"/>
          <LearningProposalCard v-for="p in session.learning_proposals?.filter(p=>p.partial_range&&p.operation_id===m.operation_id)" :key="p.id" :proposal="p" :session-id="session.id" :set-id="scopeSetId" :collapse-saved="!compact" @updated="c.acceptRevision"/>
        </template>
        <AdjustmentProposal v-if="proposal(m.draft_id)" :set-id="scopeSetId" :goal-id="m.goal_id||adjustmentGoalId" :draft="proposal(m.draft_id)!" :busy="busy||waiting" :before-budget="beforeBudget(proposal(m.draft_id)!)" @resolve="c.resolveProposal" @refresh="c.refresh" @whole-shift="c.previewProgress('whole')" @phase-shift="c.previewProgress('phases')"/>
        <PlanningRequest v-if="m.planning_session_id&&m.planning_operation_id&&!m.learning_proposal_id" :session-id="m.planning_session_id" :operation-id="m.planning_operation_id" :set-id="scopeSetId" @open="openPlanning" @published="c.refresh"/>
        <RouterLink data-action="nav" v-if="m.saved_goal_id" :to="goalLink(m.saved_goal_id)" class="button secondary action-control action-link">查看学习计划<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink>
        <template v-for="p in session?.learning_proposals?.filter(p=>p.id===m.learning_proposal_id)||[]" :key="p.id"><LearningProposalCard :proposal="p" :session-id="session!.id" :set-id="scopeSetId" :busy="busy||waiting" :collapse-saved="!compact" @updated="c.acceptRevision"/></template>
        <template v-if="m.role==='assistant'&&m.sqlite_example"><SqliteExampleCard v-for="example in [m.sqlite_example,...(m.sqlite_example.additional_examples||[])]" :key="example.receipt_id" :value="example"/></template>
        <div v-if="!compact&&m.role==='assistant'&&m.operation_id&&(flash||m.cloud_answer)" class="cloud-answer-actions">
          <button v-for="r in m.cloud_answer?.references" :key="r.id+r.page" type="button" class="text-link" @click="cloudPage(r.id,r.page)"><FileText :size="14"/> {{r.title}} · 第 {{r.page}} 页</button>
          <a v-for="link in m.cloud_answer?.links" :key="link.url" :href="link.url" target="_blank" rel="noopener noreferrer">{{link.title}} ↗</a>
          <button v-if="flash&&session&&m.operation_id&&m.cloud_answer?.approved!==false&&(!m.model_selection||m.model_selection.provider==='deepseek')" type="button" class="text-link" @click="voice.stop();audio.toggle(session.id,m.operation_id)"><Volume2 :size="15"/>{{audio.active.value===m.operation_id?(audio.phase.value==='playing'?'暂停朗读':audio.phase.value==='paused'?'继续朗读':'取消朗读'):'朗读回答'}}</button>
        </div>
        <ResearchSources v-if="m.role==='assistant'" :sources="m.research_sources" :citations="m.citations" :events="m.research_events"/>
      </article>
      <article v-if="optimisticMessage" class="conversation-message user conversation-pending"><span class="conversation-role">你 · {{ busy?'发送中':'待重试' }}</span><p>{{ optimisticMessage }}</p><template v-if="!busy&&pending?.sendError"><p class="chat-voice-error">{{ describeError(pending.sendError) }}</p><button data-action="load" v-action-pending="busy || waiting || submitting" class="text-link action-control action-outline" @click="send"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试此消息</button></template></article>
      <AiProcessingCard v-if="processingOperation" :value="processingOperation"/>
      <button data-action="restore" v-if="!compact&&natural&&activeOperation" type="button" class="button secondary chat-supplement action-control action-outline" :disabled="!message.trim()" @click="c.supplement"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>补充条件并重新回答</button>
      <article v-if="streamText" class="conversation-message assistant conversation-stream"><span class="conversation-role">知序 AI · {{ activeOperation?'正在回复':'未完成的回复' }}</span><AiMessageContent :content="streamText" :streaming="activeOperation" @rendered="contentRendered"/></article>
      <ResearchSources v-if="researchOperation" :sources="researchOperation.research_sources" :events="researchOperation.research_events"/>
      <div v-if="compact&&session?.intent==='adjust_plan'&&!session.messages.some(m=>m.role==='user')" class="conversation-prompts adjustment-prompts" aria-label="调整建议"><button data-action="restore" class="action-control action-outline" v-for="text in ['每天只有 30 分钟，帮我调整计划','最近内容太难，想先复习一下','请帮我重新安排逾期任务']" :key="text" :disabled="busy||waiting||!!pending" @click="c.prefill(text)"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>{{ text }}</button></div>
      <section v-if="legacyProposals.length" class="legacy-proposals" aria-label="之前的待确认调整"><h3>之前的待确认调整</h3><p>来自原调整页面，尚未应用到计划。请核对后确认或放弃。</p><AdjustmentProposal v-for="d in legacyProposals" :set-id="scopeSetId" :goal-id="adjustmentGoalId" :key="d.id" :draft="d" show-summary :busy="busy||waiting" :before-budget="beforeBudget(d)" @resolve="c.resolveProposal" @refresh="c.refresh" @whole-shift="c.previewProgress('whole')" @phase-shift="c.previewProgress('phases')"/></section>
      <p v-if="busy||activeOperation" class="conversation-working" role="status"><LoaderCircle v-if="!processingOperation" class="chat-spinner" :size="15"/><span v-if="!processingOperation">{{ c.operation.value?.progress?.label||c.operation.value?.activity||(natural?'正在回复…':adjustmentGoalId?'正在生成调整草案…':'正在处理，请稍候…') }}</span><button data-action="load" v-action-pending="busy || waiting || submitting" class="action-control action-primary" v-if="activeOperation&&!busy" @click="c.refresh">查看生成进度</button><button data-action="stop" v-action-pending="busy || waiting || submitting" class="action-control action-outline" v-if="activeOperation" @click="c.stop"><Square class="action-symbol" :size="15" aria-hidden="true"/>停止生成</button></p>
      <button v-if="accountsEnabled&&session&&!compact&&!showWelcome" ref="reportButton" type="button" class="button chat-report-trigger" aria-haspopup="dialog" @click="reportOpen=true"><MessageSquareWarning :size="16" aria-hidden="true"/>反馈问题</button>
      <div v-if="compact&&canReview" class="conversation-review-link"><button class="button secondary" :disabled="waiting" @click="review">查看目标摘要与大纲 <ArrowUpRight :size="14"/></button><RouterLink data-action="nav" v-if="session?.goal_id" :to="goalLink(session.goal_id)" class="button primary action-control action-link">打开已生成计划<ArrowRight class="action-symbol" :size="15" aria-hidden="true"/></RouterLink><span v-if="session?.status==='cancelled'">此规划已取消，可新建对话继续。</span></div>
      <p v-if="!compact&&canReview&&session?.status==='cancelled'">此规划已取消，可新建对话继续。</p>
    </div>
    <button data-action="jump" v-if="!atLatest" type="button" class="conversation-latest action-control action-link" @click="latest"><ArrowDown :size="14"/>回到最新消息</button>
    </div>
    <footer class="conversation-compose">
      <p v-if="compact&&session?.status==='completed'&&adjustmentGoalId" class="conversation-continuation" role="status">{{ natural?'计划已生成，可以继续提问、讨论或要求重新规划。':'计划已生成，可以继续聊；调整会先以草案展示，确认后保存。' }}</p>
      <ChatToolDrawer v-if="!compact" ref="cloudTools" :set-id="scopeSetId" @attach="attachCloud" @question="qa=true"/>
      <form @submit.prevent="send">
        <p v-if="audio.error.value" class="chat-voice-error" role="alert">{{audio.error.value}}</p>
        <section v-if="!compact&&(voice.mode.value||voice.error.value||voice.notice.value)" class="chat-voice-status" aria-label="语音状态">
          <header v-if="voice.mode.value">
            <span role="status">{{ voiceStatus }}</span>
            <div v-if="voice.mode.value==='call'" class="chat-voice-controls">
              <button type="button" :aria-label="voice.muted.value?'取消静音':'静音'" :aria-pressed="voice.muted.value" :disabled="voice.phase.value==='permission'" @click="voice.toggleMute()"><MicOff v-if="voice.muted.value" :size="15"/><Mic v-else :size="15"/>{{ voice.muted.value?'取消静音':'静音' }}</button>
              <button type="button" class="chat-voice-hangup" @click="voice.stop('通话已挂断。')"><PhoneOff :size="15"/>挂断</button>
            </div>
          </header>
          <p v-if="voice.error.value" class="chat-voice-error" role="alert">{{ voice.error.value }}</p><button v-if="flash&&!localSpeech&&(voice.error.value||voice.notice.value.includes('余额不足'))" type="button" class="text-link" @click="changeSpeech">改用本机听写</button>
          <p v-if="voice.notice.value" role="status">{{ voice.notice.value }}</p>
          <p v-if="voice.heard.value">你说 · {{ voice.heard.value }}</p>
          <p v-if="voice.answer.value">知序 AI · {{ voice.answer.value }}</p>
        </section>
        <label :for="'chat-input-'+(compact?'panel-':'full-')+scopeSetId" class="sr-only">{{ compact?'告诉知序 AI 你的想法':'给知序 AI 发送消息' }}</label>
        <textarea :id="'chat-input-'+(compact?'panel-':'full-')+scopeSetId" ref="inputRoot" v-model="message" :disabled="waiting||!editable||(busy&&!pending)" :rows="compact?3:1" :maxlength="natural?undefined:2000" :placeholder="natural?(compact?'向知序 AI 提问，或说说你的学习目标…':'向知序 AI 提问，或说说学习目标…'):adjustmentGoalId?'继续描述要调整的地方，例如每天改成 100 分钟…':compact?'说说你的目标、基础，或想调整的地方…':'向知序 AI 描述你的学习目标，或想调整的地方…'" @input="c.markDraftEdited" @keydown="!compact&&onInputKey($event)"/>
        <p v-if="imageError" class="chat-image-error" role="alert">{{ imageError }}</p>
        <ul v-if="c.images.value.length||c.attachedSources.value.length" class="chat-compose-attachments" aria-label="本轮附件与资料">
          <li v-for="(image,index) in c.images.value" :key="'image'+index" class="chat-image-preview"><img :src="imageUrl(image)" :alt="image.filename"><button data-action="remove" class="action-control action-icon" type="button" :aria-label="'移除图片 '+image.filename" :disabled="!!pending||submitting" @click="removeImage(index)"><X :size="14"/></button></li>
          <li v-for="id in c.attachedSources.value" :key="id" class="chat-source-chip"><FileText :size="14"/><button type="button" v-if="flash" class="text-link" :aria-label="'选择引用页 '+sourceTitle(id)" @click="cloudPage(id)">{{sourceTitle(id)}} · 选页</button><span v-else :title="sourceTitle(id)">{{ sourceTitle(id) }}</span><button data-action="remove" class="action-control action-icon" type="button" :aria-label="'取消引用 '+sourceTitle(id)" :disabled="submitting" @click="c.attachedSources.value=c.attachedSources.value.filter(s=>s!==id)"><X :size="14"/></button></li>
        </ul>
        <button data-action="load" v-action-pending="busy || waiting || submitting" v-if="!compact&&canRetry" type="button" class="chat-compose-retry action-control action-outline" @click="send"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试发送</button>
        <div class="conversation-compose-tools">
          <button data-action="restore" v-if="compact&&natural&&activeOperation" type="button" class="button secondary action-control action-outline" :disabled="!message.trim()" @click="c.supplement"><Undo2 class="action-symbol" :size="15" aria-hidden="true"/>补充条件并重新回答</button>
          <div v-if="natural" class="chat-tools">
            <button ref="toolsTrigger" type="button" class="chat-tools-trigger" :popovertarget="toolsId" aria-label="对话工具" :disabled="waiting||!editable"><Plus :size="20"/></button>
            <button v-if="!compact" type="button" class="chat-voice-tool" aria-label="通话" title="通话" :disabled="!currentModel||!!voice.mode.value||waiting||busy||!!pending||!editable" @click="startVoice(true)"><Phone :size="15"/></button>
            <button v-if="qa&&flash" type="button" class="chat-search-chip" @click="qa=false">讲义答疑 <X :size="14"/></button>
            <button v-if="modeLabel" type="button" class="chat-search-chip" :aria-label="'关闭'+searchLabels[c.searchMode.value as 'web'|'academic']" @click="c.searchMode.value='off'">{{ modeLabel }} <X :size="14"/></button>
            <input ref="imageInput" type="file" accept="image/png,image/jpeg,image/webp" multiple hidden @change="addImages">
            <div :id="toolsId" ref="toolsPanel" popover="auto" class="chat-plan-menu chat-tools-menu" aria-label="对话工具菜单" @toggle="placeTools">
              <button type="button" :disabled="readingImages||!!pending||submitting" @click="chooseImages"><ImagePlus :size="17"/>添加图片</button>
              <button type="button" :aria-pressed="c.searchMode.value==='web'" @click="chooseSearch('web')"><Globe :size="17"/>联网搜索<Check v-if="c.searchMode.value==='web'" class="chat-tool-selected" :size="16"/></button>
              <button type="button" :aria-pressed="c.searchMode.value==='academic'" @click="chooseSearch('academic')"><GraduationCap :size="17"/>学术搜索<Check v-if="c.searchMode.value==='academic'" class="chat-tool-selected" :size="16"/></button>
              <template v-if="flash"><button type="button" :aria-pressed="qa" @click="qa=!qa;hideTools(true)"><BookOpen :size="17"/>讲义答疑<Check v-if="qa" :size="16"/></button><button type="button" @click="cloudMenu('web')"><Link2 :size="17"/>查找网页资料</button><button type="button" @click="cloudMenu('usage')"><ReceiptText :size="17"/>查看用量</button><button type="button" @click="changeSpeech"><Headphones :size="17"/>{{localSpeech?'切换 DeepSeek 语音':'切换本机语音'}}</button></template>
              <SourceManager :chat-document="flash" :set-id="scopeSetId" :selected="c.attachedSources.value" @update:selected="c.attachedSources.value=$event" @sources="sourceItems=$event"><template #trigger="{show}"><button type="button" @click="hideTools(true);show()"><FileText :size="17"/>资料</button></template></SourceManager>
            </div>
          </div>
          <span v-else-if="session?.status==='completed'&&adjustmentGoalId" class="conversation-purpose">调整已生成计划</span>
          <select v-else :value="session?.intent||intent" aria-label="对话用途" :disabled="busy||waiting||!!pending" @change="c.changeIntent(($event.target as HTMLSelectElement).value as 'create_plan'|'adjust_plan')"><option value="create_plan">创建学习计划</option><option v-if="hasCurrentGoal||session?.intent==='adjust_plan'" value="adjust_plan">调整当前计划</option></select>
          <div class="chat-voice-actions">
            <ModelPicker v-if="natural"/>
            <button v-if="!compact" type="button" class="chat-voice-tool" :aria-label="voice.mode.value==='dictation'?'结束听写':'麦克风听写'" :title="voice.mode.value==='dictation'?'结束听写':'麦克风听写'" :aria-pressed="voice.mode.value==='dictation'" :disabled="voice.mode.value==='call'||(!voice.mode.value&&(waiting||busy||!!pending||!editable))" @click="startVoice()"><Mic :size="18"/></button>
            <button class="conversation-send" aria-label="发送消息" :title="busy?'正在处理上一条消息':!editable?'此规划已取消，请新建对话':!message.trim()&&!pending?'输入消息后发送':'发送消息'" :aria-busy="busy||activeOperation" :disabled="(natural&&!currentModel&&!pending)||busy||waiting||readingImages||voice.mode.value==='dictation'||!editable||(!message.trim()&&!pending)"><LoaderCircle v-if="busy||activeOperation" class="chat-spinner" :size="19"/><ArrowUp v-else :size="17"/></button>
          </div>
        </div>
      </form>
      <div v-if="compact" class="conversation-compose-footer">
        <button data-action="load" v-action-pending="busy || waiting || submitting" class="action-control action-outline" v-if="canRetry" @click="send"><RefreshCw class="action-symbol" :size="15" aria-hidden="true"/>重试发送</button>
        <button data-action="nav" class="action-control action-link" @click="full()">展开完整对话 <ArrowUpRight :size="12"/></button><span>学习计划在查看并确认后保存。</span>
      </div>
    </footer>
  </section>
  <ReportProblemDialog v-if="reportOpen&&session" :session-id="session.id" @close="closeReport"/>
  <div v-if="reviewOpen&&!compact" class="conversation-review-backdrop" @click.self="closeReview"><section ref="reviewRoot" class="conversation-review-dialog" role="dialog" aria-modal="true" aria-label="目标摘要与大纲"><header><h2>目标摘要与大纲</h2><button class="icon-button" aria-label="关闭目标摘要与大纲" @click="closeReview"><X :size="19"/></button></header><p v-if="notice" class="workspace-notice" role="status">{{ notice }}</p><PlanReview :scope-set-id="scopeSetId"/></section></div>
</template>
<style scoped>.cloud-answer-actions{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1rem;margin-top:.45rem}.cloud-answer-actions a,.cloud-answer-actions button{font-size:.85rem;overflow-wrap:anywhere}.cloud-answer-actions button{display:inline-flex;align-items:center;gap:.3rem}.message-note-action{display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:3px 8px;color:var(--muted);font-size:12px;border-radius:6px}.message-note-action:hover,.message-note-action:focus-visible{background:var(--surface-muted);color:var(--success)}</style>
<style scoped>
.conversation-unsent p{white-space:pre-wrap;overflow-wrap:anywhere;max-height:10rem;overflow:auto}.conversation-unsent button{margin:8px 16px 0 0}
.chat-task-repairs{display:grid;gap:8px;margin:12px 0;padding:0;list-style:none}
.chat-task-repairs li{display:grid;justify-items:start;gap:3px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;overflow-wrap:anywhere}
.chat-task-repairs small{color:var(--muted)}
.conversation-progress-action{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 12px;font-size:12px}.conversation-progress-action .text-link{display:inline-flex;align-items:center;gap:6px}.conversation-progress-action>span{color:var(--muted)}.conversation-compact .conversation-progress-action{gap:5px 10px;margin-bottom:10px}
</style>
