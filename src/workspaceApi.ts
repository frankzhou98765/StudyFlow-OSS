import type { SqliteExample } from './sqliteExample';
import type { State, CurriculumModule } from './types';
import type { ProposalRecord } from './learningProposal';
import {accountUser,sameWorkspace} from './accountState';
import type { PlanningScope, TargetContext } from './planningTypes';
import type { CourseCatalog, CourseMaterial } from './courseTypes';
export type ChatSearchMode='off'|'web'|'academic';
export interface NoteOriginal {kind?:'audio'|'video'|'chat';has_original?:boolean;original_id?:string|null;mime?:string;session_id?:string}
export interface ChatImage {filename:string;mime_type:string;data:string}
export interface ResearchSource extends NoteOriginal {id:string;set_id:string;title:string;url:string;year:number|null;published_at:string|null;retrieved_at:string;applicability:string;origin:string;status:string;summary:string;content_chars:number;filename?:string;paper_number?:number;pages?:{page:number;start:number;end:number;ocr?:boolean}[]}
export interface SourceCitation {source_id:string;quote:string;applicability:string}
export interface ResearchEvent {action:string;status:string;message?:string;cached?:boolean;elapsed_ms?:number}
export interface StudySet {
  id:string; name:string; subject:string; description:string; archived:boolean; revision:number;
  deletion_pending?:boolean;
  created_at:string; updated_at:string|null; last_visited_at:string|null; archived_at:string|null;
  official_goal_id?:string|null; primary_goal_id:string|null; primary_goal_title:string|null; goal_count:number;
  task_count:number; completed_count:number; progress_percent:number|null; last_studied_at:string|null;
}
export interface GoalItem { expected_completion_date?:string; id:string; title:string; study_set_id:string; participates:boolean; revision:number; task_count:number; done:number; start_date?:string; end_date?:string }
export interface Summary { subject:string; outcome:string; baseline:string; start_date:string; deadline:string; available_weekdays:number[]; daily_budget:number; buffer_percent:number; preferred_method:string;fixed_deadline?:string|null;fixed_deadline_label?:string }
export interface ChatQuestion {id:string;field:string;text:string;type:'single'|'multiple'|'text';options:{id:string;label:string;kind?:'choice'|'other'|'undecided';exclusive?:boolean}[];revisit?:boolean;allow_custom?:boolean}
export interface QuestionAnswer {question_id:string;option_ids:string[]}
export interface CardAnswer extends QuestionAnswer {custom_text:string}
export interface ChatReference {id:string;title:string;page:number;quote:string;original:boolean}
export interface ChatMessage {cloud_answer?:{approved:boolean;links:{url:string;title:string}[];references:ChatReference[];source_ids:string[]};model_selection?:{model:string;name:string;provider:string;depth:import('./personalModels').Depth};continues_questions?:boolean;goal_id?:string|null;sqlite_example?:SqliteExample;processing?:Processing;processing_attempts?:Processing[];saved_goal_id?:string;learning_proposal_id?:string;role:string;content:string;web_enabled?:boolean;search_mode?:ChatSearchMode;images?:Omit<ChatImage,'data'>[];source_ids?:string[];research_sources?:ResearchSource[];research_events?:ResearchEvent[];citations?:SourceCitation[];display_content?:string;questions?:ChatQuestion[];answer?:QuestionAnswer;answers?:CardAnswer[];draft_id?:string;planning_session_id?:string;planning_operation_id?:string;client_message_id?:string;operation_id?:string;expected_revision?:number;delivery_status?:'queued'|'sent'|'failed'|'cancelled'}
export interface ConversationMemory {facts:Record<string,{value:unknown;source:string;evidence:string}>;clarifications?:{daily_budget?:{kind:string;text:string;value?:number}}}
export interface Stage { id:string; name:string; outcome:string; acceptance:string; minutes:number; dependencies:string[]; kind:'learn'|'practice'|'review';module_id?:string|null;not_before?:string;due_date?:string;course_node_id?:string|null;requirement_ids?:string[] }
export interface Outline { id:string; version:number; content_hash:string; summary_revision:number; total_minutes:number; stages:Stage[];modules?:CurriculumModule[];planning_scope?:PlanningScope;target_context?:TargetContext;course_catalog?:CourseCatalog }
export interface Session {parent_session_id?:string;history_root_id?:string;active_goal_id?:string|null;linked_goal_ids?:string[];learning_proposals?:ProposalRecord[]; context_goal_id?:string;assistant_protocol?:number;assistant_facts?:Record<string,{value:unknown;source:string;evidence:string}>;replacement_goal_id?:string;id:string; set_id:string; intent?:'create_plan'|'adjust_plan';target_goal_id?:string; revision:number; summary_revision:number; summary_confirmed:boolean; summary:Summary; sources:Record<string,string>; details?:Record<string,string>;memory?:ConversationMemory; messages:ChatMessage[]; outline:Outline|null; outlines:Outline[]; confirmation:{id:string;hash:string;calendar_revision?:number}|null; goal_id:string|null; status:string }
export interface ModelUsage {requests:number;completed:number;failed:number;cancelled:number;in_progress:number;usage_known:number;unknown_usage:number;prompt_tokens:number;completion_tokens:number;prompt_cache_hit_tokens:number;cache_usage_known:number;elapsed_ms:number;retries?:number}
export interface ProcessingEvent {id:string;seq:number;attempt:number;key:string;title:string;status:string;started_at:number;ended_at:number|null}
export interface Processing {generated_plan?:boolean;error?:string|{message:string}|null;planning_route?:{title:string;start:string;end:string;stages:{name:string;focus:string}[]};progress?:{done:number;total:number;label:string};revision?:number;partial_plan?:{ready:number;requested:number};pending_task_repairs?:{id:string;ref:string;date:string;topic:string;errors:string[]}[];validation_failures?:{attempt:number;category:string;message:string;window_start?:string;window_days?:number;at:string}[];scope_set_id?:string;id:string;status:string;processing_events?:ProcessingEvent[];processing_seq?:number;processing_started_at?:number;processing_finished_at?:number;processing_outcome?:string;model_usage?:ModelUsage}
export interface Operation extends Processing { model_usage?:ModelUsage;research_sources?:ResearchSource[];research_events?:ResearchEvent[];partial_text?:string;activity?:string;id:string; revision:number; status:string; kind?:string;progress?:{done:number;total:number;label:string}; entity?:string;inputs?:{conversation_id?:string;organize_courses?:boolean;materials?:CourseMaterial[]};result:{session_id?:string;goal_id?:string;created_plan?:boolean;added_study_days?:number;proposal_id?:string;draft?:unknown}|null; error:string|{message:string}|null }
export type SourceImportJob = Operation & {inputs:{title:string; filename:string; bytes?:number}; result:{source:ResearchSource}|null};
export interface Allocation {subject?:string;steps?:{content:string;minutes?:number|null}[];learning_topic?:string;proposal_block?:boolean; estimate_known?:boolean; reserved_minutes?:number; time_pending_reason?:string; manual_time?:boolean; time_origin?:'explicit'|'estimated'|'automatic';forecast?:boolean; id:string; task_id:string; date:string; minutes:number; start_time?:string|null; end_time?:string|null; goal_id:string; goal_title:string; title:string; status:string; revision:number; order:number; step?:string; acceptance?:string;description?:string;participates?:boolean }
export interface CalendarEvent { id:string; title:string; type:string; date:string; goal_id:string|null; start_time:string|null; end_time:string|null; minutes:number; review_deadline:string|null; set_id?:string }
export interface CalendarVersions { revision:number; directory_revision:string; plan_revision:string }
export interface CalendarData extends CalendarVersions { allocations:Allocation[]; events:CalendarEvent[]; daily_budget:number }
export interface Bootstrap { state:State|null;active_goal?:{id:string;study_set_id:string}|null; mode:'demo'|'llm'; token:string; today:string; daily_budget:number; calendar_revision:number }
let token='';
let tokenRefresh:Promise<Bootstrap>|null=null;
export class WorkspaceApiError extends Error { constructor(message:string,public status:number,public details?:{date?:string}){super(message);} }
export class WorkspaceTimeout extends Error {}
export function requireOwner(owner:string) {
  if(!sameWorkspace(owner))throw new WorkspaceApiError('登录账号已变更，本次操作未继续，请重新打开当前学习空间后再保存。',401);
}
async function refreshToken(owner:string,rejectedToken:string) {
  requireOwner(owner);
  // Concurrent writes may already have refreshed the rejected credential.
  if(token&&token!==rejectedToken)return;
  if(!tokenRefresh)tokenRefresh=bootstrap(false).finally(()=>{tokenRefresh=null;});
  await tokenRefresh;
  requireOwner(owner);
}
export async function workspaceApi<T>(path:string,method='GET',body?:unknown,key:string=crypto.randomUUID(),headers?:(value:Headers)=>void):Promise<T> {
  return request<T>(path,method,body===undefined?undefined:JSON.stringify(body),key,headers);
}
export function uploadSourceFile(setPath:string,file:File,fields:unknown,key:string):Promise<SourceImportJob> {
  const metadata=new Blob([JSON.stringify(fields)]);
  return request(setPath+'/source-imports/upload','POST',new Blob([metadata,file]),key,undefined,metadata.size);
}
async function request<T>(path:string,method:string,serialized:BodyInit|undefined,key:string,headers?:(value:Headers)=>void,metadataBytes?:number):Promise<T> {
  const owner=accountUser.value?.id||'',writing=!['GET','HEAD','OPTIONS'].includes(method);
  if (!token && writing) await refreshToken(owner,'');
  requireOwner(owner);
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),path.includes('/chat-tools/')?205000:metadataBytes?180000:method==='POST'&&path.endsWith('/sources')?40000:15000);
  try {
    for(let attempt=0;attempt<2;attempt++) {
      requireOwner(owner);
      const sentToken=token;
      // Pin every request to its original workspace, including local mode. A
      // cookie/account change must never redirect an old draft to another user.
      const reply=await fetch('/api/v1'+path,{method,headers:{'Content-Type':metadataBytes?'application/octet-stream':'application/json',
        ...(metadataBytes?{'X-Source-Metadata-Bytes':String(metadataBytes)}:{}),'X-Session-Token':sentToken,'Idempotency-Key':key,'X-Request-ID':crypto.randomUUID(),'X-Workspace-User':owner||'local'},body:serialized,signal:controller.signal});
      const payload=await reply.json();
      requireOwner(owner);
      if (!reply.ok) {
        if(reply.status===401&&accountUser.value)window.dispatchEvent(new Event('zhixu.auth-required'));
        const err=payload.error||payload.detail;
        const message=typeof err==='string'?err:Array.isArray(err)?err.map(x=>x.msg).join('；'):err?.message||'请求未保存，请重试';
        // This exact rejection happens before any business write. Permission,
        // login, network and ambiguous server failures are never auto-replayed.
        if(writing&&attempt===0&&reply.status===403&&message==='会话校验失败，请刷新页面后重试') {
          await refreshToken(owner,sentToken);
          continue;
        }
        throw new WorkspaceApiError(message,reply.status,err?.details);
      }
      headers?.(reply.headers);
      return payload.data;
    }
    throw new Error('会话更新后仍无法保存，草稿已保留，请重试。');
  } catch(e){
    if(controller.signal.aborted)throw new WorkspaceTimeout(metadataBytes?'文件上传超时，请重试。':'请求超过15秒没有响应，请重试；已保存的生成进度不会丢失。');
    throw e;
  } finally { clearTimeout(timeout); }
}
export async function bootstrap(includeState=true) { const result=await workspaceApi<Bootstrap>('/bootstrap'+(includeState?'':'?include_state=false')); token=result.token; return result; }
export async function waitOperation(operation:Operation,update?:(value:Operation)=>void):Promise<Operation> {
  let current=operation;
  // The existing query route is the recovery path if SSE is unavailable.
  // A subscription only observes this operation; it cannot enqueue work.
  if(current.kind==='conversation'&&current.processing_events&&['queued','running'].includes(current.status)){
    const owner=accountUser.value?.id||'';let idle:ReturnType<typeof setTimeout>|undefined,lastActivity=Date.now(),stalled=false,cursor='';
    let activitySignature=JSON.stringify([current.status,current.revision,current.processing_seq,current.partial_text]);
    for(let connection=0;connection<2&&['queued','running'].includes(current.status);connection++){
    const controller=new AbortController();
    const reset=()=>{if(idle)clearTimeout(idle);idle=setTimeout(()=>controller.abort(),25000);};
    const ownerWatch=setInterval(()=>{if((accountUser.value?.id||'')!==owner)controller.abort();if(Date.now()-lastActivity>120000){stalled=true;controller.abort();}},200);
    let reader:ReadableStreamDefaultReader<Uint8Array>|undefined;
    try{
      reset();const reply=await fetch('/api/v1/operations/'+current.id+'/events?'+new URLSearchParams({after_seq:cursor,...(current.scope_set_id?{set_id:current.scope_set_id}:{})}),{headers:{Accept:'text/event-stream','X-Workspace-User':owner||'local'},signal:controller.signal});requireOwner(owner);
      if(reply.status===401)throw new WorkspaceApiError('登录已失效，请重新登录。',401);
      if(reply.ok&&reply.headers.get('Content-Type')?.includes('text/event-stream')&&reply.body){
        reader=reply.body.getReader();const decoder=new TextDecoder();let buffer='';
        while(true){
          const chunk=await reader.read();requireOwner(owner);if(chunk.done)break;reset();buffer+=decoder.decode(chunk.value,{stream:true}).replace(/\r\n/g,'\n');
          let end:number;while((end=buffer.indexOf('\n\n'))>=0){const packet=buffer.slice(0,end);buffer=buffer.slice(end+2);
            if(/^event: (unauthorized|unavailable)$/m.test(packet))throw new WorkspaceApiError('当前会话不可用，请重新打开学习空间。',401);
            if(!/^event: operation$/m.test(packet))continue;
            const data=packet.split('\n').filter(l=>l.startsWith('data: ')).map(l=>l.slice(6)).join('\n');
            const next=JSON.parse(data) as Operation;if(next.id!==current.id)continue;
            cursor=packet.split('\n').find(l=>l.startsWith('id: '))?.slice(4)||cursor;
            current={...current,...next};update?.(current);
            const signature=JSON.stringify([current.status,current.revision,current.processing_seq,current.partial_text]);if(signature!==activitySignature){lastActivity=Date.now();activitySignature=signature;}
            if(!['queued','running'].includes(current.status))break;
          }
          if(!['queued','running'].includes(current.status))break;
        }
      }
    }catch(e){requireOwner(owner);if(e instanceof WorkspaceApiError&&e.status===401){window.dispatchEvent(new Event('zhixu.auth-required'));throw e;}}
    finally{controller.abort();if(reader)await reader.cancel().catch(()=>{});if(idle)clearTimeout(idle);clearInterval(ownerWatch);}
    if(stalled)throw new Error('生成进度超过两分钟没有变化。草案已保留，可继续查看进度或停止后重试。');
    }
    // Fetch the authoritative terminal record too: SSE deliberately omits private inputs/errors.
    current=await workspaceApi<Operation>('/operations/'+current.id+(current.scope_set_id?'?set_id='+encodeURIComponent(current.scope_set_id):''));update?.(current);
  }
  let lastChange=Date.now(),signature=JSON.stringify([current.status,current.revision,current.progress,current.processing_seq,current.partial_text,current.activity]);
  while (current.status==='queued'||current.status==='running') {
    update?.(current);
    await new Promise(resolve=>setTimeout(resolve,500));
    current=await workspaceApi<Operation>('/operations/'+current.id+(current.scope_set_id?'?set_id='+encodeURIComponent(current.scope_set_id):''));
    const next=JSON.stringify([current.status,current.revision,current.progress,current.processing_seq,current.partial_text,current.activity]);
    if(next!==signature){signature=next;lastChange=Date.now();}
    if(Date.now()-lastChange>120000)throw new Error('生成进度超过两分钟没有变化。草案已保留，可继续查看进度或停止后重试。');
  }
  update?.(current);
  if(current.status==='failed') throw new Error(typeof current.error==='string'?current.error:current.error?.message||'生成失败，请重试');
  if(current.status==='cancelled') throw new Error('已停止生成，正式计划未改变');
  return current;
}
