import {selectionForSend,type ModelSelection} from '../personalModels';
import type {ProgressMode} from '../progressPreview';
import {userStorage,userStorageKey} from '../userStorage';
import {pendingImages} from '../chatFiles';
import { computed, effectScope, inject, onScopeDispose, provide, ref, watch, type InjectionKey } from 'vue';
import { useRouter } from 'vue-router';
import { bootstrap, workspaceApi, waitOperation, WorkspaceApiError, type Session, type Summary, type Stage, type Operation, type ChatQuestion, type QuestionAnswer, type CardAnswer, type ChatSearchMode, type ChatImage } from '../workspaceApi';
import {useConversationHistory} from './useConversationHistory';
import {publishTaskActivity} from '../taskActivity';
import type { State, Draft, FeedbackAdjustment } from '../types';
import type { CourseMaterial } from '../courseTypes';
import type { createLearningWorkspace } from './useLearningWorkspace';
type Intent='create_plan'|'adjust_plan';
export type ChatProposal=Draft&FeedbackAdjustment&{status:string;base_revision:number;conversation_id?:string};
type Pending={
  sid:string;key:string;opId?:string;retry?:boolean;repairTaskId?:string;draftId?:string|null;imageCount?:number;sendError?:string;
  body:{
    content:string;client_message_id:string;expected_revision:number;model_selection?:ModelSelection;start?:{set_id:string;intent?:Intent;goal_id?:string};
    flash_qa?:boolean;answer?:QuestionAnswer;answers?:CardAnswer[];web_enabled?:boolean;search_mode?:ChatSearchMode;source_ids?:string[];
  };
};
type Workspace=ReturnType<typeof createLearningWorkspace>;
const copy=<T>(value:T):T=>JSON.parse(JSON.stringify(value));
function saved(key:string){try{return userStorage.getItem(key)||'';}catch{return '';}}
function store(key:string,value:string){try{if(value)userStorage.setItem(key,value);else userStorage.removeItem(key);}catch{}}
function createConversations(w:Workspace){
  const router=useRouter();
  function scope(setId:string){
    const session=ref<Session|null>(null),message=ref(''),summary=ref<Summary|null>(null),stages=ref<Stage[]>([]),instruction=ref('');
    const intent=ref<Intent>('create_plan'),busy=ref(false),loading=ref(true),error=ref(''),notice=ref(''),operation=ref<Operation|null>(null),proposals=ref<ChatProposal[]>([]),currentDay=ref('');
    const prefix='zhixu.chat.'+setId+'.';
    const previousSearch=saved(prefix+'search');
    const searchMode=ref<ChatSearchMode>(previousSearch==='academic'||previousSearch==='web'||previousSearch==='off'?previousSearch:saved(prefix+'web')==='on'?'web':'off');
    const attachedSources=ref<string[]>([]),images=ref<ChatImage[]>([]);
    try{const value=JSON.parse(saved(prefix+'sources')||'[]');if(Array.isArray(value))attachedSources.value=[...new Set(value.filter((id:unknown):id is string=>typeof id==='string'))];}catch{}
    watch(searchMode,v=>store(prefix+'search',v),{flush:'sync'});watch(attachedSources,v=>store(prefix+'sources',JSON.stringify(v)),{deep:true});
    watch([()=>session.value?.id,w.setId],()=>{images.value=[];},{flush:'sync'});
    const pending=ref<Pending|null>(null),legacyProposals=ref<ChatProposal[]>([]),unsentDrafts=ref<Pending[]>([]);
    const summaryDirty=computed(()=>!!session.value&&JSON.stringify(summary.value)!==JSON.stringify(session.value.summary));
    const activeOperation=computed(()=>!!operation.value&&['queued','running'].includes(operation.value.status));
    const officialGoalId=computed(()=>w.sets.value.find(set=>set.id===setId)?.official_goal_id);
    const adjustmentGoalId=computed(()=>officialGoalId.value||(session.value&&'active_goal_id' in session.value?session.value.active_goal_id||undefined:session.value?.intent==='adjust_plan'?session.value.target_goal_id:session.value?.goal_id||session.value?.context_goal_id||undefined));
    const canWrite=computed(()=>!!session.value&&session.value.status!=='cancelled'&&(session.value.status!=='completed'||!!adjustmentGoalId.value));
    let initialization:Promise<void>|null=null;
    let epoch=0;
    const rootId=computed(()=>session.value?.history_root_id||session.value?.parent_session_id||session.value?.id||'');
    const history=useConversationHistory(setId,()=>rootId.value,detach);
    const sessions=history.items;
    function refreshLists(){return guarded(history.refresh());}
    async function guarded<T>(request:Promise<T>){
      const version=epoch;
      try{return await request;}
      finally{if(version!==epoch)throw new Error('当前会话已切换');}
    }
    function api<T>(...args:Parameters<typeof workspaceApi>){return guarded(workspaceApi<T>(...args));}
    function inputKey(id=session.value?.id||'new'){return prefix+'input.'+id;}
    let draftId:string|null=null,restoringDraft=false;
    function persistDraft(){store(inputKey(),message.value);store(inputKey()+'.edit',JSON.stringify({id:draftId,content:message.value}));}
    function markDraftEdited(){draftId=crypto.randomUUID();persistDraft();}
    watch(message,()=>{if(!restoringDraft)markDraftEdited();},{flush:'sync'});
    function restoreDraft(text=saved(inputKey()),id:string|null=null){
      restoringDraft=true;message.value=text;draftId=id;restoringDraft=false;persistDraft();
    }
    function loadDraft(){
      const text=saved(inputKey());let id:string|null=null;
      try{const values=JSON.parse(saved(prefix+'unsent.'+session.value?.id)||'[]');unsentDrafts.value=Array.isArray(values)?values.filter(p=>p.sid===session.value?.id&&typeof p.body?.content==='string'):[];}catch{unsentDrafts.value=[];}
      try{const edit=JSON.parse(saved(inputKey()+'.edit'));if(edit?.content===text&&typeof edit.id==='string')id=edit.id;}catch{}
      // Plain-text clients did not record editing identity. Keep that provenance
      // until an actual edit, so accepted-message residue can still migrate.
      restoreDraft(text,id);
    }
    function clearAcknowledged(p:Pending){
      if(session.value?.id!==p.sid||p.body.answers!==undefined&&p.draftId===undefined)return;
      const same=p.draftId?draftId===p.draftId:draftId===null&&message.value.trim()===p.body.content;
      if(same){images.value=[];message.value='';}
    }
    function adopt(s:Session){
      if(s.set_id!==setId)throw Error('会话不属于当前学习集');
      if(history.hidden.has(s.history_root_id||s.parent_session_id||s.id))throw Error('这条会话已删除。');
      const same=session.value?.id===s.id,dirty=summaryDirty.value;
      const first=!session.value&&pending.value?.body.start&&pending.value.sid===s.id?pending.value:null;
      const text=message.value,edit=draftId;
      if(first&&!s.messages.some(m=>m.role==='user'&&m.client_message_id===first.body.client_message_id))throw Error('首条消息尚未确认，请重试发送。');
      session.value=s;intent.value=s.intent||'create_plan';
      if(!same||!dirty){summary.value=copy(s.summary);stages.value=copy(s.outline?.stages||[]);}
      store(prefix+'active',s.id);store('zhixu.session.v1.'+setId,s.id);
      if(!same)loadDraft();
      if(first){
        // An edit made during the first send belongs to the newly confirmed conversation.
        if(edit!==first.draftId&&!message.value)restoreDraft(text,edit);
        savePending();
        if(readPending('new')?.key===first.key)store(prefix+'pending.new','');
        if(saved(inputKey('new')+'.edit')===JSON.stringify({id:edit,content:text})){
          store(inputKey('new'),'');store(inputKey('new')+'.edit','');store(prefix+'new.intent','');
        }
      }
    }
    function welcome(){
      ++epoch;session.value=null;operation.value=null;pending.value=null;busy.value=false;error.value='';notice.value='';
      summary.value=null;stages.value=[];instruction.value='';intent.value='create_plan';proposals.value=[];legacyProposals.value=[];
      store(prefix+'active','$welcome');loadDraft();
      intent.value=saved(prefix+'new.intent')==='adjust_plan'?'adjust_plan':'create_plan';
      pending.value=readPending('new');
    }
    function detach(id:string){
      if(!session.value||rootId.value!==id)return ()=>{};
      const previous=session.value,previousPending=pending.value,previousOp=operation.value,working=busy.value;
      const previousSummary=summary.value,previousStages=stages.value,previousInstruction=instruction.value;
      const previousProposals=proposals.value,previousLegacy=legacyProposals.value;
      if(saved('zhixu.session.v1')===previous.id)store('zhixu.session.v1','');
      if(saved('zhixu.session.v1.'+setId)===previous.id)store('zhixu.session.v1.'+setId,'');
      welcome();const version=epoch,draft=message.value;
      return ()=>{
        if(epoch!==version||session.value||busy.value||message.value!==draft)return;
        adopt(previous);summary.value=previousSummary;stages.value=previousStages;instruction.value=previousInstruction;
        proposals.value=previousProposals;legacyProposals.value=previousLegacy;pending.value=previousPending;operation.value=previousOp;
        if(working)void select(previous.id);
      };
    }
    async function refreshSession(id=session.value?.id){
      if(!id)return;
      let value:Session;
      try{value=await api<Session>('/onboarding/'+encodeURIComponent(id)+'?set_id='+encodeURIComponent(setId));}
      catch(e){
        if(e instanceof WorkspaceApiError&&e.status===410&&(!session.value||session.value.id===id)){
          const first=readPending('new');
          if(first?.sid===id){
            store(prefix+'pending.new','');releaseImages(first);
            if(!session.value&&draftId===first.draftId)markDraftEdited();
          }
          welcome();
        }
        throw e;
      }
      adopt(value);
      const items=adjustmentGoalId.value?await api<ChatProposal[]>('/goals/'+adjustmentGoalId.value+'/proposals'):[];
      proposals.value=items.filter(p=>p.conversation_id===value.id);
      legacyProposals.value=items.filter(p=>!p.conversation_id&&p.status==='pending');
    }
    async function run(action:()=>Promise<void>,clearFeedback=true){if(busy.value)return;const version=epoch;busy.value=true;if(clearFeedback){error.value='';notice.value='';}try{await action();}catch(e){if(version===epoch)error.value=(e as Error).message;}finally{if(version===epoch)busy.value=false;}}
    function readPending(id:string){
      const raw=saved(prefix+'pending.'+id);
      if(!raw)return null;
      try{
        const p=JSON.parse(raw) as Pending;
        return (id==='new'?p.body.start?.set_id===setId:p.sid===id)?p:null;
      }catch{return null;}
    }
    async function tryRestore(id:string){
      try{await refreshSession(id);return true;}
      catch(e){if(e instanceof WorkspaceApiError&&[404,410].includes(e.status))return false;throw e;}
    }
    async function restoreEntry(){
      const active=saved(prefix+'active'),last=saved('zhixu.session.v1.'+setId),legacy=saved('zhixu.session.v1');
      const id=(active==='$welcome'?'':active)||last||sessions.value.find(row=>row.id===legacy)?.id;
      const legacyDraft=!active&&id?(saved('zhixu.unsent.v1.'+setId)||(legacy===id?saved('zhixu.unsent.v1'):'')):'';
      loadDraft();
      if(!active&&!last&&!message.value)restoreDraft(saved('zhixu.assistant.input.'+setId));
      intent.value=saved(prefix+'new.intent')==='adjust_plan'?'adjust_plan':'create_plan';
      if(!active||active==='$welcome'){
        pending.value=readPending('new');
        if(pending.value){await tryRestore(pending.value.sid);return;}
        if(message.value.trim())return;
      }
      if(id){
        const row=sessions.value.find(item=>item.id===id);
        const hasWork=row?.has_user_messages!==false||row.pending_draft||row.target_goal_id||row.status==='completed'
          ||legacyDraft||saved(inputKey(id))||readPending(id);
        if(hasWork&&await tryRestore(id)){
          if(legacyDraft&&!message.value)restoreDraft(legacyDraft);
          return;
        }
      }
      const latest=sessions.value.find(item=>item.has_user_messages&&item.id!==id);
      if(latest)await tryRestore(latest.id);
    }
    async function ensure(){
      if(initialization)return initialization;
      initialization=(async()=>{loading.value=true;error.value='';try{
        const boot=await bootstrap(false);currentDay.value=boot.today;await refreshLists();
        await restoreEntry();
        if(session.value)pending.value=readPending(session.value.id);
        else store(prefix+'active','$welcome');
        await run(async()=>{
          await recoverDelivery();
          const p=pending.value;
          if(p?.opId)resumeDelivery();
          else if(p?.imageCount){
            const originals=await originalImages(p).catch(()=>[]);
            if(pending.value===p&&w.setId.value===setId&&draftId===p.draftId)images.value=originals;
          }else await recoverPlanning(false);
        });
      }catch(e){error.value=(e as Error).message;initialization=null;}finally{loading.value=false;}})();
      return initialization;
    }
    async function enter(requested?:string){
      if(initialization&&!loading.value&&!requested&&session.value&&!busy.value&&!pending.value)await run(()=>history.refresh(),false);
      if(!loading.value&&!busy.value&&!session.value&&!pending.value&&!message.value.trim())initialization=null;
      await ensure();
      if(requested&&requested!==session.value?.id)await select(requested);
    }
    function newDraft(){
      if(busy.value||pending.value)return;
      if(session.value)welcome();
      else{error.value='';notice.value='';store(prefix+'active','$welcome');}
    }
    function resumeDelivery(){const sid=session.value?.id;setTimeout(()=>{if(session.value?.id===sid&&!busy.value)void run(performPending);},0);}
    async function select(id:string){await run(async()=>{await refreshSession(id);operation.value=null;pending.value=readPending(id);await recoverDelivery();if(pending.value?.opId)resumeDelivery();else await recoverPlanning(false);});}
    function sessionInput(type:Intent,targetGoalId?:string){
      const goal=type==='adjust_plan'?w.currentGoal.value:null,gid=targetGoalId||goal?.id;
      if(type==='adjust_plan'&&(!gid||(!targetGoalId&&goal?.study_set_id!==setId)))throw Error('请先在当前学习集中打开要调整的目标。');
      if(w.runtimeMode.value==='llm'){
        const context=targetGoalId||(w.currentGoal.value?.study_set_id===setId?w.currentGoal.value.id:undefined);
        return {set_id:setId,goal_id:context};
      }
      return {set_id:setId,intent:type,...(type==='adjust_plan'?{goal_id:gid}:{})};
    }
    async function makeSession(type:Intent,text='',targetGoalId?:string){
      if(pending.value)throw Error('请先重试或处理当前消息，再开始新对话。');
      adopt(await api<Session>(w.runtimeMode.value==='llm'?'/conversations':'/onboarding','POST',sessionInput(type,targetGoalId)));
      summary.value=copy(session.value!.summary);stages.value=[];message.value=text;markDraftEdited();instruction.value='';proposals.value=[];legacyProposals.value=[];
      await refreshLists();
      if(type==='adjust_plan')await refreshSession();
    }
    function prefill(text:string){if(message.value.trim()&&message.value.trim()!==text.trim()){notice.value='已保留未发送的内容，请先发送或清空后再选择快捷建议。';return;}message.value=text;}
    async function openAdjustment(goalId:string,text=''){
      await ensure();
      if(w.setId.value!==setId||w.currentGoal.value?.id!==goalId)return;
      if(busy.value||pending.value){notice.value='请先完成或重试当前消息，再切换调整目标；未发送内容已保留。';return;}
      await run(async()=>{
        if(w.runtimeMode.value==='llm'){
          const target=await api<Session>('/conversations','POST',{set_id:setId,goal_id:goalId,reuse_existing:true});
          operation.value=null;await refreshSession(target.id);await refreshLists();
          if(text)prefill(text);
          return;
        }
        const current=session.value;
        const matches=(s:{target_goal_id?:string})=>s.target_goal_id===goalId;
        const candidate=current&&matches(current)&&canWrite.value?current:sessions.value.find(s=>matches(s)&&!['completed','cancelled'].includes(s.status));
        if(candidate){operation.value=null;await refreshSession(candidate.id);const receipt=saved(prefix+'pending.'+candidate.id);pending.value=receipt?JSON.parse(receipt):null;}
        else await makeSession('adjust_plan','',goalId);
        if(text&&!pending.value)prefill(text);
      });
    }
    async function start(type:Intent='create_plan',text=session.value?'':message.value){await ensure();await run(()=>makeSession(type,text));}
    async function changeIntent(type:Intent){if(!session.value){intent.value=type;store(prefix+'new.intent',type);return;}if(type!==session.value.intent)await start(type,message.value);}
    function savePending(){store(prefix+'pending.'+(session.value?.id||'new'),pending.value?JSON.stringify(pending.value):'');}
    function saveUnsent(){store(prefix+'unsent.'+session.value?.id,unsentDrafts.value.length?JSON.stringify(unsentDrafts.value):'');}
    function retireUnaccepted(p:Pending){
      if(!unsentDrafts.value.some(d=>d.key===p.key)){unsentDrafts.value.push(copy(p));saveUnsent();}
      pending.value=null;savePending();operation.value=null;
      notice.value='对话已更新，上次未发送的内容已保留为草稿；请核对后再发送。';
    }
    function imageKey(p:Pending){return userStorageKey(prefix+p.sid+'.'+p.body.client_message_id);}
    let unacknowledged:{key:string;images:ChatImage[]}|undefined;
    async function originalImages(p:Pending){
      if(!p.imageCount)return [];
      const key=imageKey(p);
      const originals=unacknowledged?.key===key?unacknowledged.images:await pendingImages(key).catch(()=>[]);
      if(originals.length!==p.imageCount)throw Error('本机无法恢复这条未发送消息的图片，请重新选择后发送。');
      return originals;
    }
    function releaseImages(p:Pending){
      if(!p.imageCount)return;
      const key=imageKey(p);
      if(unacknowledged?.key===key)unacknowledged=undefined;
      void pendingImages(key,null).catch(()=>{});
    }
    async function restoreUnsent(index:number){
      const p=unsentDrafts.value[index];if(!p||busy.value||pending.value)return;
      if(message.value.trim()){notice.value='请先发送或清空当前内容，再恢复上次未发送的草稿。';return;}
      const id=session.value?.id;
      const originals=await originalImages(p).catch((e:Error)=>{notice.value=e.message;return [];});
      if(session.value?.id!==id||w.setId.value!==setId||busy.value||message.value.trim()||unsentDrafts.value[index]!==p)return;
      images.value=originals;message.value=p.body.content;
      searchMode.value=p.body.search_mode??(p.body.web_enabled===undefined?searchMode.value:p.body.web_enabled?'web':'off');attachedSources.value=copy(p.body.source_ids||[]);
      releaseImages(p);
      unsentDrafts.value.splice(index,1);saveUnsent();
    }
    function discardUnsent(index:number){const [p]=unsentDrafts.value.splice(index,1);if(p)releaseImages(p);saveUnsent();}
    async function track(op:Operation){const version=epoch;operation.value=op;return guarded(waitOperation(op,value=>{if(epoch===version)operation.value=value;}));}
    async function recoverPlanning(wait=true){
      if(!session.value||pending.value)return;
      const jobs=await api<Operation[]>('/onboarding/'+session.value.id+'/operations');
      const job=jobs.find(o=>['queued','running'].includes(o.status));
      if(job){const sid=session.value.id;operation.value=job;if(wait){await track(job);await refreshSession();await refreshLists();}else setTimeout(()=>{if(session.value?.id!==sid)return;void run(async()=>{await track(job);if(session.value?.id===sid)await refreshSession(sid);await refreshLists();});},0);}
      else if(jobs.length)operation.value=jobs[jobs.length-1];
    }
    async function resumePlanning(){await run(async()=>{const op=operation.value;if(!op)return;
      const next=['failed','cancelled'].includes(op.status)?await api<Operation>('/operations/'+op.id+'/retry','POST',{expected_revision:op.revision}):await api<Operation>('/operations/'+op.id);
      await track(next);await refreshSession();await refreshLists();
    });}
    function reconcileDelivery(){
      const p=pending.value,s=session.value;if(!p||!s||p.sid!==s.id)return;
      const accepted=s.messages.find(m=>m.role==='user'&&m.client_message_id===p.body.client_message_id);
      // With the same revision an absent message may be an unacknowledged send.
      // An expired revision cannot be submitted: archive its exact body instead.
      if(!accepted){if(p.body.expected_revision!==s.revision)retireUnaccepted(p);return;}
      releaseImages(p);
      const latest=[...s.messages].reverse().find(m=>m.role==='user');
      if(accepted===latest&&accepted.delivery_status==='sent'&&accepted.operation_id){
        // Still holding this tab's unacknowledged request: consume the saved result once,
        // including its goal link. A normal visit has no pending receipt to redirect.
        p.opId=accepted.operation_id;savePending();return;
      }
      if(accepted!==latest||accepted.delivery_status==='sent'){
        clearAcknowledged(p);pending.value=null;savePending();operation.value=null;
        notice.value='已同步当前对话，未发送的新内容已保留。';
      }else if(accepted.operation_id&&(!p.retry||p.opId||!['failed','cancelled'].includes(accepted.delivery_status||''))){
        // A lost acknowledgement or another tab's retry may already have an
        // operation. Observe that attempt instead of creating another request.
        p.opId=accepted.operation_id;savePending();
      }
    }
    async function recoverDelivery(){
      reconcileDelivery();
      if(pending.value||!canWrite.value)return;
      const s=session.value!,item=[...s.messages].reverse().find(m=>m.role==='user');
      if(!item?.operation_id||!item.client_message_id||item.delivery_status==='sent')return;
      const op=await api<Operation>('/operations/'+item.operation_id);operation.value=op;
      // Only untracked legacy text can be inferred to be accepted-message residue.
      // A recorded edit is a new draft even when its words match the transcript.
      if(draftId===null&&message.value.trim()===item.content)message.value='';
      if(['queued','running'].includes(op.status)){
        pending.value={sid:s.id,body:{content:item.content,client_message_id:item.client_message_id,expected_revision:s.revision,search_mode:item.search_mode,web_enabled:item.web_enabled,source_ids:item.source_ids,...(item.answer?{answer:item.answer}:{}),...(item.answers?{answers:item.answers}:{})},key:crypto.randomUUID(),opId:op.id};savePending();
      }else if(['failed','cancelled'].includes(op.status)){
        error.value=typeof op.error==='string'?op.error:op.error?.message||'上次回复未完成，消息已保存，可以重试。';
      }
    }
    async function performPending(){
      const p=pending.value;if(!p)return;
      const first=!session.value&&!!p.body.start;
      if(!first&&p.sid!==session.value?.id)return;
      const version=epoch;
      operation.value=null;
      try{
        const path='/onboarding/'+p.sid+(w.runtimeMode.value==='llm'?'/chat':'/messages');
        const originals=p.opId||p.retry?[]:await originalImages(p).catch(e=>{
          pending.value=null;savePending();throw e;
        });
        if(version!==epoch||pending.value!==p)return;
        const op=p.opId?await api<Operation>('/operations/'+p.opId):p.retry?await api<Operation>(path+'/'+encodeURIComponent(p.body.client_message_id)+'/retry','POST',{expected_revision:p.body.expected_revision,repair_task_id:p.repairTaskId},p.key):await api<Operation>(path,'POST',{...p.body,...(originals.length?{images:originals}:{})},p.key);
        if(op.entity&&op.entity!==p.sid&&op.inputs?.conversation_id!==p.sid)throw Error('生成任务不属于当前对话');
        p.opId=op.id;savePending();
        if(first||p.retry){await refreshSession(p.sid);await refreshLists();}
        releaseImages(p);
        clearAcknowledged(p);
        if(!p.retry&&JSON.stringify(attachedSources.value)===JSON.stringify(p.body.source_ids))attachedSources.value=[];
        await track(op);await refreshSession(p.sid);await refreshLists();
        pending.value=null;savePending();
      }catch(e){
        if(version!==epoch)return;
        p.sendError=(e as Error).message;savePending();
        if(!p.opId&&e instanceof WorkspaceApiError){
          let rejected=e.status===422||first&&[404,410].includes(e.status);
          if(first&&e.status===409)rejected=!await tryRestore(p.sid);
          if(rejected&&!p.retry){
            if(p.body.answers!==undefined){
              retireUnaccepted(p);notice.value='这份回答已保留，可以在原卡片修改后再发。';
            }else{
              if(draftId===p.draftId)images.value=await originalImages(p).catch(()=>[]);
              releaseImages(p);pending.value=null;savePending();
            }
          }else if(e.status===409){
            // A conflict may have an existing receipt. Read it before offering another send.
            if(!first)await refreshSession(p.sid);
            reconcileDelivery();
            if(pending.value!==p){error.value='';await recoverDelivery();if(pending.value?.opId)resumeDelivery();return;}
            if(p.opId){resumeDelivery();return;}
            if(p.retry){pending.value=null;savePending();}
          }
        }
        if(!p.opId&&!p.retry&&p.body.answers===undefined&&!message.value&&draftId===null)restoreDraft(p.body.content);
        const last=operation.value as Operation|null;
        if(p.body.flash_qa&&!p.retry&&!message.value&&/余额不足|402/.test(p.sendError||'')){
          restoreDraft(p.body.content,crypto.randomUUID());
          if(!attachedSources.value.length)attachedSources.value=copy(p.body.source_ids||[]);
        }
        if(last&&['failed','cancelled'].includes(last.status)){pending.value=null;savePending();try{await refreshSession(p.sid);}catch{/* The durable receipt allows a later refresh and in-place retry. */}}
        throw e;
      }
    }
    async function sendMessage(answer?:QuestionAnswer,answers?:CardAnswer[],cardText?:string,flashQa=false){await ensure();await run(async()=>{
      if(pending.value){await performPending();return;}
      const text=cardText??message.value.trim();if(!text)return;
      const originals=cardText===undefined?images.value.map(image=>({...image})):[];
      const tools={...(flashQa?{flash_qa:true}:{}),search_mode:searchMode.value,source_ids:cardText===undefined?copy(attachedSources.value):[]};
      const s=session.value;
      if(s&&!canWrite.value)throw Error('该对话已结束，请开始新对话。');
      // Sending a new edit is distinct from explicitly retrying a transcript
      // message, even when the words match and the selected sources differ.
      const mid=(!s&&draftId)||crypto.randomUUID();
      const p:Pending={
        sid:s?.id||mid.replaceAll('-',''),key:s?crypto.randomUUID():mid,draftId:cardText===undefined?draftId:undefined,
        body:{content:text,client_message_id:mid,expected_revision:s?.revision??1,...(!s?{start:sessionInput(intent.value)}:{}),
          ...(w.runtimeMode.value==='llm'?{...tools,model_selection:await selectionForSend()}:{}),...(answer?{answer}:{}),...(answers?{answers:copy(answers)}:{})}
      };
      if(originals.length&&w.runtimeMode.value==='llm'){
        p.imageCount=originals.length;
        const key=imageKey(p);unacknowledged={key,images:originals};
        await pendingImages(key,originals).catch(()=>{});
      }
      pending.value=p;savePending();await performPending();
    });}
    async function send(flashQa=false){await sendMessage(undefined,undefined,undefined,flashQa);}
    let supplementing=false;
    async function supplement(){
      const s=session.value,text=message.value.trim(),version=epoch;if(!s||!text||!activeOperation.value||supplementing)return;
      supplementing=true;
      try{
        const body={content:text,client_message_id:crypto.randomUUID(),expected_revision:s.revision,model_selection:await selectionForSend(),search_mode:searchMode.value,source_ids:copy(attachedSources.value)};
        const key=crypto.randomUUID(),submittedDraftId=draftId;
        const next=await api<Operation>('/onboarding/'+s.id+'/chat','POST',{...body,images:images.value,supersede:true},key);
        // Let the cancelled request finish its own receipt before adopting the
        // already-durable new message; stale callbacks cannot own the new turn.
        const deadline=Date.now()+10000;
        while(busy.value&&Date.now()<deadline)await new Promise(resolve=>setTimeout(resolve,50));
        if(version!==epoch)return;
        if(busy.value){notice.value='补充已收到，刷新后可继续查看新回复。';return;}
        await refreshSession(s.id);
        pending.value={sid:s.id,body,key,opId:next.id,draftId:submittedDraftId};savePending();
        await run(performPending);
      }catch(e){if(version===epoch)error.value=(e as Error).message;}
      finally{supplementing=false;}
    }

    async function answerQuestion(question:ChatQuestion,ids:string[]){
      if(busy.value||pending.value)return;
      const labels=question.options.filter(o=>ids.includes(o.id)).map(o=>o.label);
      const text=question.text+'：'+labels.join('、');
      if(message.value.trim()&&message.value.trim()!==text){notice.value='已保留未发送的内容，请先发送或清空，再提交选项。';return;}
      message.value=text;await sendMessage({question_id:question.id,option_ids:question.options.filter(o=>ids.includes(o.id)).map(o=>o.id)});
    }
    async function answerBatch({text,answers}:{text:string;answers:CardAnswer[]}){
      if(busy.value||pending.value||!text.trim())return;
      await sendMessage(undefined,answers,text);
    }
    async function retryMessage(mid:string,repairTaskId?:string){
      await ensure();await run(async()=>{
        if(pending.value){await performPending();return;}
        const s=session.value,item=s?.messages.find(m=>m.client_message_id===mid);
        if(!s||!item||!canWrite.value||item.expected_revision!==s.revision||!['failed','cancelled'].includes(item.delivery_status||''))return;
        pending.value={sid:s.id,body:{content:item.content,client_message_id:mid,expected_revision:s.revision,
          ...(w.runtimeMode.value==='llm'?{search_mode:item.search_mode,web_enabled:item.web_enabled,source_ids:item.source_ids||[]}:{}),
          ...(item.answer?{answer:item.answer}:{}),...(item.answers?{answers:copy(item.answers)}:{})},key:crypto.randomUUID(),retry:true,repairTaskId};
        savePending();await performPending();
      });
    }
    async function stop(){if(operation.value)try{operation.value=await api<Operation>('/operations/'+operation.value.id+'/cancel','POST',{expected_revision:operation.value.revision});}catch(e){error.value=(e as Error).message;}}
    async function confirmSummary(){await run(async()=>{adopt(await api<Session>('/onboarding/'+session.value!.id+'/summary','PATCH',{fields:summary.value,expected_revision:session.value!.revision}));summary.value=copy(session.value!.summary);notice.value='摘要已确认。下一步生成大纲，尚不会创建正式计划。';});}
    async function createOutline(completePlan=false,organizeCourses=false,materials:CourseMaterial[]=[]){await run(async()=>{await track(await api<Operation>('/onboarding/'+session.value!.id+'/outlines','POST',{expected_revision:session.value!.revision,instruction:instruction.value,complete_plan:completePlan,organize_courses:organizeCourses,materials}));await refreshSession();instruction.value='';});}
    async function saveOutline(){await run(async()=>{adopt(await api<Session>('/onboarding/'+session.value!.id+'/outline','PATCH',{stages:stages.value,expected_revision:session.value!.revision}));stages.value=copy(session.value!.outline!.stages);notice.value='已保存新大纲版本，请检查后重新确认。';});}
    async function confirmGenerate(options?:{calendarRevision:number;acknowledgePeriod:boolean;scheduleStart?:string;allowOverload?:boolean}){await run(async()=>{
      const s=session.value!,o=s.outline!;
      const c=await api<{confirmation_id:string;revision:number}>('/outlines/'+o.id+'/confirm','POST',{expected_revision:s.revision,outline_version:o.version,summary_revision:s.summary_revision,content_hash:o.content_hash,...(options?{calendar_revision:options.calendarRevision,acknowledge_period:options.acknowledgePeriod,schedule_start:options.scheduleStart,allow_overload:options.allowOverload||false}:{})});
      await refreshSession();const result=await track(await api<Operation>('/confirmations/'+c.confirmation_id+'/generate','POST',{expected_revision:c.revision}));await refreshSession();await refreshLists();
      const gid=result.result?.goal_id;if(gid&&session.value?.id===s.id){const value=await api<State>('/goals/'+gid+'/state');if(w.setId.value===setId&&value.goal.study_set_id===setId){w.receiveState(value);await guarded(w.refreshSets());await router.push({path:'/sets/'+setId+'/plan',query:{goal:gid}});}}
    });}
    async function cancel(){await run(async()=>{adopt(await api<Session>('/onboarding/'+session.value!.id+'/cancel','POST',{expected_revision:session.value!.revision}));notice.value='规划已取消，原计划保留。';});}
    async function resolveProposal(id:string,apply:boolean){await run(async()=>{
      const gid=adjustmentGoalId.value;if(!gid)throw Error('对话没有关联的学习目标');
      const before=await api<State>('/goals/'+gid+'/state');if(before.goal.study_set_id!==setId)throw Error('目标不属于当前学习集');
      const draft=[...proposals.value,...legacyProposals.value].find(d=>d.id===id);
      let value:State;
      try{
        value=await api<State>('/goals/'+gid+'/proposals/'+id+(apply?'/apply':'/cancel'),'POST',
          {expected_revision:before.revision,...(apply&&draft?.preview_hash?{preview_hash:draft.preview_hash}:{})},
          'chat-adjust-'+id+'-'+before.revision+'-'+(apply?'apply':'cancel'));
      }catch(e){
        const latest=await api<ChatProposal[]>('/goals/'+gid+'/proposals').catch(()=>[]);
        if(latest.find(d=>d.id===id)?.status!==(apply?'applied':'cancelled'))throw e;
        value=await api<State>('/goals/'+gid+'/state');
      }
      if(w.setId.value===setId&&w.currentGoal.value?.id===gid)w.receiveState(value);
      if(apply)publishTaskActivity(setId);
      await refreshSession();notice.value=apply?'调整已确认并保存新版本。':'已放弃这次调整，正式计划未改变。';
    });}
    async function previewProgress(mode:ProgressMode='overdue'){await ensure();await run(async()=>{
      const s=session.value,gid=adjustmentGoalId.value;
      if(!s||!gid)throw Error('请先打开需要调整的正式计划对话');
      if(pending.value)throw Error('请先完成或处理当前消息');
      const {prepareProgress}=await import('../progressPreview');
      const result=await guarded(prepareProgress(s,gid,setId,mode));adopt(result.session);await refreshSession();notice.value='重排草案已准备，确认后才修改正式计划。本次未调用模型。';
    });}
    async function refresh(){await run(async()=>{
      await refreshLists();
      if(!session.value&&pending.value?.body.start)await tryRestore(pending.value.sid);
      else await refreshSession();
      await recoverDelivery();
      if(pending.value?.opId)await performPending();else await recoverPlanning();
    });}
    return {setId,sessions,history,rootId,session,message,markDraftEdited,summary,stages,instruction,intent,busy,loading,error,notice,operation,pending,unsentDrafts,restoreUnsent,discardUnsent,proposals,legacyProposals,currentDay,summaryDirty,activeOperation,canWrite,adjustmentGoalId,searchMode,attachedSources,images,enter,newDraft,select,start,openAdjustment,prefill,changeIntent,send,supplement,answerQuestion,answerBatch,retryMessage,stop,confirmSummary,createOutline,saveOutline,confirmGenerate,cancel,resolveProposal,refresh,resumePlanning,run,acceptRevision:adopt,previewProgress};
  }
  const bins=new Map<string,ReturnType<typeof scope>>();
  const effects:ReturnType<typeof effectScope>[]=[];
  onScopeDispose(()=>effects.forEach(s=>s.stop()));
  return {get(id:string){if(!bins.has(id)){const effect=effectScope(true);effects.push(effect);bins.set(id,effect.run(()=>scope(id))!);}return bins.get(id)!;}};
}
const key:InjectionKey<ReturnType<typeof createConversations>>=Symbol('conversations');
export function provideConversations(w:Workspace){const value=createConversations(w);provide(key,value);return value;}
export function useConversation(id:string){const value=inject(key);if(!value)throw Error('Conversation provider missing');return value.get(id);}
