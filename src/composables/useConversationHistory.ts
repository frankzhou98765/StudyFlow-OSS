import {computed,onScopeDispose,reactive,ref} from 'vue';
import {workspaceApi,WorkspaceApiError} from '../workspaceApi';
import {userStorage,userStorageKey} from '../userStorage';

export interface HistoryItem {
  id:string;set_id:string;title:string;preview:string;last_exchange_at:string;
  status:string;intent?:string;target_goal_id?:string;pending_draft?:boolean;has_user_messages:boolean;
}
type Receipt={id:string;deletion_id:string;deleted:boolean};
type Action={item:HistoryItem;token:string;order:number;phase:'deleting'|'deleted'|'restoring'|'delete-error'|'restore-error';error:string};

export function useConversationHistory(setId:string,selected:()=>string,detach:(id:string)=>()=>void){
  const rows=ref<HistoryItem[]>([]),hidden=reactive(new Set<string>()),actions=ref<Action[]>([]);
  const items=computed(()=>rows.value.filter(row=>!hidden.has(row.id)));
  const timers=new Map<string,ReturnType<typeof setTimeout>>();
  const eventKey='zhixu.chat.'+setId+'.visibility';
  let read=0,order=0;
  async function refresh(){
    const seq=++read,previous=selected();
    const list=await workspaceApi<HistoryItem[]>('/onboarding?set_id='+encodeURIComponent(setId)+'&view=history');
    if(seq!==read)return;
    rows.value=list.filter(row=>row.set_id===setId);
    for(const row of rows.value)if(!actions.value.some(a=>a.item.id===row.id&&a.phase==='deleting'))hidden.delete(row.id);
    if(previous&&previous===selected()&&!rows.value.some(row=>row.id===previous))detach(previous);
  }
  function dismiss(id:string){
    clearTimeout(timers.get(id));timers.delete(id);
    actions.value=actions.value.filter(a=>a.item.id!==id);
  }
  function upsert(item:HistoryItem){
    rows.value=[...rows.value.filter(r=>r.id!==item.id),item].sort((a,b)=>b.last_exchange_at.localeCompare(a.last_exchange_at));
  }
  function announce(id:string,deleted:boolean){
    try{userStorage.setItem(eventKey,JSON.stringify({id,deleted,event:crypto.randomUUID()}));}catch{/* Storage may be disabled. */}
  }
  function remote(event:StorageEvent){
    if(event.key!==userStorageKey(eventKey)||!event.newValue)return;
    let change;try{change=JSON.parse(event.newValue);}catch{return;}
    if(typeof change.id!=='string'||typeof change.deleted!=='boolean')return;
    ++read;dismiss(change.id);
    if(change.deleted){hidden.add(change.id);detach(change.id);}
    else hidden.delete(change.id);
    void refresh().catch(()=>{});
  }
  window.addEventListener('storage',remote);
  onScopeDispose(()=>{window.removeEventListener('storage',remote);timers.forEach(clearTimeout);});

  async function mutate(action:Action,remove:boolean){
    const path='/study-sets/'+encodeURIComponent(setId)+'/conversations/'+encodeURIComponent(action.item.id);
    const send=()=>workspaceApi<Receipt>(path+(remove?'/delete':'/restore'),'POST',{deletion_id:action.token},action.token);
    try{return await send();}
    catch(e){if(e instanceof WorkspaceApiError&&e.status<500)throw e;}
    try{return await send();}
    catch(error){
      const actual=await workspaceApi<Receipt>(path+'/visibility');
      if(actual.deleted===remove&&actual.deletion_id===action.token)return actual;
      throw error;
    }
  }
  async function remove(item:HistoryItem){
    let action=actions.value.find(a=>a.item.id===item.id);
    if(action&&action.phase!=='delete-error')return;
    if(!action){actions.value.push({item,token:crypto.randomUUID(),order:++order,phase:'deleting',error:''});action=actions.value.at(-1)!;}
    action.phase='deleting';action.error='';++read;hidden.add(item.id);
    const rollback=detach(item.id);
    try{
      const receipt=await mutate(action,true);
      if(!actions.value.includes(action))return;
      if(!receipt.deleted)throw Error('这条会话已恢复。');
      ++read;rows.value=rows.value.filter(r=>r.id!==item.id);
      action.token=receipt.deletion_id;action.phase='deleted';announce(item.id,true);
      timers.set(item.id,setTimeout(()=>dismiss(item.id),10000));
    }catch(e){
      if(!actions.value.includes(action))return;
      ++read;hidden.delete(item.id);upsert(item);rollback();
      action.phase='delete-error';action.error=(e as Error).message;
    }
  }
  async function restore(action:Action){
    if(!['deleted','restore-error'].includes(action.phase))return;
    clearTimeout(timers.get(action.item.id));action.phase='restoring';action.error='';
    try{
      const receipt=await mutate(action,false);
      if(!actions.value.includes(action))return;
      if(receipt.deleted)throw Error('会话仍处于删除状态。');
      ++read;hidden.delete(action.item.id);upsert(action.item);dismiss(action.item.id);announce(action.item.id,false);
      void refresh().catch(()=>{});
    }catch(e){action.phase='restore-error';action.error=(e as Error).message;}
  }
  return {items,hidden,actions,refresh,remove,restore,dismiss};
}
