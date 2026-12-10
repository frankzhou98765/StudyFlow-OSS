import {onMounted,onUnmounted,shallowRef,shallowReactive} from 'vue';
import {accountUser} from './accountState';
import {userStorageKey} from './userStorage';
import {requireOwner,workspaceApi,WorkspaceApiError} from './workspaceApi';
import type {TaskDetail} from './planQueries';
import type {Task,Checkin,PlanAllocation} from './types';
import {planScope,noteTask} from './planCache';
import {dailySession,invalidateDailyPages,noteDailyCompletion} from './dailyCache';
type Receipt={goalId:string;revision:number;scheduleChanged?:boolean;task?:Task;checkin?:Checkin;allocations?:PlanAllocation[]};
type Intent={goalId:string;taskId:string;done:boolean;id:string;order:number;pending:boolean};
type Activity={setId?:string;source?:symbol;receipt?:Receipt;intent?:Intent};
type Completion=Pick<TaskDetail,'task'|'goal_revision'>;
type TaskRow={goal_id:string;task_id:string;set_id:string;goal_revision?:number};
const changed=shallowRef<Activity>({});
const goalWrites=new Map<string,Promise<Completion>>();
const intents=shallowReactive(new Map<string,Intent>());
let order=0;
function intentKey(setId:string,goalId:string,taskId:string){return JSON.stringify([accountUser.value?.id||'',setId,goalId,taskId]);}
export function taskStatus(setId:string,goalId:string,taskId:string,status:Task['status']):Task['status']{
  const intent=intents.get(intentKey(setId,goalId,taskId));
  return intent?.pending?(intent.done?'done':'pending'):status;
}
let channel:BroadcastChannel|null=null,subscribers=0;
export function useTaskActivity(){
  onMounted(()=>{subscribers++;if(!channel&&typeof BroadcastChannel!=='undefined'){channel=new BroadcastChannel(userStorageKey('zhixu.task-activity'));channel.onmessage=e=>{if(e.data.owner===(accountUser.value?.id||''))receive(e.data);};}});
  onUnmounted(()=>{if(--subscribers===0){channel?.close();channel=null;}});
  return changed;
}
function receive(change:Activity){
  if(change.intent&&change.setId){
    const intent=change.intent,key=intentKey(change.setId,intent.goalId,intent.taskId),prior=intents.get(key);
    order=Math.max(order,intent.order);
    if(!prior||intent.order>prior.order||intent.order===prior.order&&intent.id>=prior.id)intents.set(key,intent);
  }
  if(change.receipt&&change.setId){
    const {goalId,revision,task,checkin,allocations}=change.receipt;
    noteTask(planScope(change.setId,goalId),revision,task,checkin,allocations);
    if(change.intent&&task)noteDailyCompletion(change.setId,goalId,task,revision);
    else invalidateDailyPages(change.setId);
  }else if(!change.intent){
    invalidateDailyPages(change.setId);
  }
  changed.value=change;
}
export function publishTaskActivity(setId?:string,source?:symbol,receipt?:Receipt,intent?:Intent){
  receive({setId,source,receipt,intent});
  channel?.postMessage({setId,receipt,intent,owner:accountUser.value?.id||''});
}
export class UnverifiedCompletion extends Error {}
async function saveCompletion(row:TaskRow,done:boolean,owner:string,revision?:number):Promise<Completion>{
  const path=`/goals/${row.goal_id}/tasks/${row.task_id}`;
  requireOwner(owner);
  if(revision===undefined)revision=(await workspaceApi<TaskDetail>(path)).goal_revision;
  for(let attempt=0;;attempt++){
    const body={set_id:row.set_id,expected_revision:revision,done},key=crypto.randomUUID();
    const send=()=>{requireOwner(owner);return workspaceApi<Completion>(path+'/completion','POST',body,key);};
    try{
      try{return await send();}
      catch(error){if(error instanceof WorkspaceApiError&&error.status<500)throw error;}
      // A lost reply may follow a committed write. Replay that exact action's receipt.
      try{return await send();}
      catch(error){
        if(error instanceof WorkspaceApiError&&error.status<500)throw error;
        requireOwner(owner);
        try{return await workspaceApi<TaskDetail>(path);}
        catch{requireOwner(owner);throw new UnverifiedCompletion('暂时无法核对打卡结果。');}
      }
    }catch(error){
      if(!(error instanceof WorkspaceApiError)||error.status!==409||attempt>=2)throw error;
      requireOwner(owner);
      revision=(await workspaceApi<TaskDetail>(path)).goal_revision;
    }
  }
}
export async function completeTask(row:TaskRow,done:boolean,source?:symbol){
  const owner=accountUser.value?.id||'',goalKey=JSON.stringify([owner,row.set_id,row.goal_id]);
  const intent:Intent={goalId:row.goal_id,taskId:row.task_id,done,id:crypto.randomUUID(),order:order=Math.max(Date.now(),order+1),pending:true};
  publishTaskActivity(row.set_id,source,undefined,intent);
  const previous=goalWrites.get(goalKey);
  const save=async()=>{
    const prior=previous?await previous.catch(()=>null):undefined;
    const revision=prior?Math.max(prior.goal_revision,row.goal_revision??0):previous?undefined:row.goal_revision;
    return saveCompletion(row,done,owner,revision);
  };
  // Queue the lock now, including clicks behind an earlier local write.
  const write=navigator.locks?navigator.locks.request('zhixu.completion.'+goalKey,save):save();
  goalWrites.set(goalKey,write);
  try{
    const result=await write;
    requireOwner(owner);
    publishTaskActivity(row.set_id,source,{goalId:row.goal_id,revision:result.goal_revision,task:result.task},{...intent,pending:false});
    return result;
  }catch(error){
    if((accountUser.value?.id||'')===owner){
      if(error instanceof UnverifiedCompletion)dailySession(row.set_id).unverified.add(row.goal_id+'/'+row.task_id);
      publishTaskActivity(row.set_id,source,undefined,{...intent,pending:false});
    }
    throw error;
  }finally{
    if(goalWrites.get(goalKey)===write)goalWrites.delete(goalKey);
  }
}
