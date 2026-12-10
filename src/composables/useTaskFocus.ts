import {taskTitle} from '../taskSteps';
import {accountUser} from '../accountState';
import {planScope} from '../planCache';
import {publishTaskActivity} from '../taskActivity';
import {userStorageKey} from '../userStorage';
import {useTimerPreferences} from './useTimerPreferences';
import { computed, inject, onMounted, onUnmounted, provide, ref, watch, type InjectionKey } from 'vue';
import { workspaceApi, type StudySet } from '../workspaceApi';
import { focusElapsed, focusClock, type FocusSession, type FocusReply, type FocusTarget } from '../focus';
import type { State } from '../types';
import type {PlanOverview,TaskDetail,CheckinReceipt} from '../planQueries';
import type { createLearningWorkspace } from './useLearningWorkspace';

function createTaskFocus(workspace:ReturnType<typeof createLearningWorkspace>) {
  const session=ref<FocusSession|null>(null), target=ref<FocusTarget|null>(null), open=ref(false), choosing=ref(false);
  const busy=ref(false), error=ref(''), syncError=ref(''), info=ref(''), tick=ref(performance.now());
  const context=ref<Pick<State,'goal'|'revision'|'tasks'>|null>(null), contextError=ref(''), contextLoading=ref(false), changeCount=ref(0);
  const preparing=ref(false);
  const preferences=useTimerPreferences(()=>channel?.postMessage('preferences'));
  const {settings}=preferences;
  const review=ref({status:'pending' as 'pending'|'partial'|'done',actual_minutes:0,note:''});
  const taskLabel=ref<{goal:string;task:string;title:string;context?:string}|null>(null);
  const displayTitle=computed(()=>target.value?.title||(task.value?taskTitle(task.value):session.value?.task_id===taskLabel.value?.task&&session.value?.goal_id===taskLabel.value?.goal?taskLabel.value?.title:taskTitle({title:session.value?.task_title||''})));
  const displayContext=computed(()=>target.value?.context||(session.value?.task_id===taskLabel.value?.task&&session.value?.goal_id===taskLabel.value?.goal?taskLabel.value?.context:task.value?[task.value.subject,task.value.date].filter(Boolean).join(' · '):''));
  watch(()=>accountUser.value?.id,()=>taskLabel.value=null);
  const added=ref(false);
  let syncedAt=performance.now(), reads=0, contextReads=0, targetReads=0, interval:ReturnType<typeof setInterval>|undefined;
  let channel:BroadcastChannel|undefined;
  const elapsed=computed(()=>session.value?focusElapsed(session.value,tick.value-syncedAt):0);
  const expired=computed(()=>!!session.value&&session.value.status==='running'&&elapsed.value>=(session.value.phase==='focus'?session.value.planned_seconds:session.value.break_seconds));
  const status=computed(()=>expired.value?(session.value?.phase==='focus'?'review':'finished'):session.value?.status);
  const countdown=computed(()=>session.value?focusClock((session.value.phase==='focus'?session.value.planned_seconds:session.value.break_seconds)-elapsed.value):'25:00');
  const label=computed(()=>status.value==='review'?'待确认':status.value==='finished'?(session.value?.phase==='break'?'休息结束':'已记录'):status.value==='paused'?'已暂停':session.value?.phase==='break'?'休息中':'专注中');
  const reviewSeconds=computed(()=>session.value?.focus_seconds||Math.floor(elapsed.value));
  const task=computed(()=>context.value?.tasks.find(t=>t.id===session.value?.task_id));
  function receive(value:FocusReply) { if(value.session?.task_id&&target.value?.task_id===value.session.task_id&&target.value.goal_id===value.session.goal_id)taskLabel.value={goal:value.session.goal_id,task:value.session.task_id,title:target.value.title,context:target.value.context};session.value=value.session;syncedAt=performance.now();tick.value=syncedAt;syncError.value=''; }
  async function sync() {
    const generation=++reads;
    try { const value=await workspaceApi<FocusReply>('/focus');if(generation===reads&&!busy.value)receive(value); }
    catch { if(generation===reads)syncError.value='计时暂未同步，请检查连接后重试。'; }
  }
  function broadcast() { channel?.postMessage('changed');changeCount.value++; }
  function statisticsChanged(setId:string,goalId:string,startDate?:string){
    const view=planScope(setId,goalId).statistics;
    if(startDate&&view.data){
      view.data={...view.data,start_date:startDate};
      if(view.readChanges===view.changes)view.readChanges++;
    }
    view.changes++;
    channel?.postMessage({type:'statistics',setId,goalId});
  }
  async function mutate(path:string,body:unknown) {
    if(busy.value)return;
    busy.value=true;error.value='';++reads;
    try {
      const key=crypto.randomUUID();
      let value:FocusReply&{state?:State;overview?:CheckinReceipt};
      try { value=await workspaceApi(path,'POST',body,key); }
      catch(e) {
        // A lost reply may already be committed; reuse the same receipt, never a new key.
        if(!(e instanceof TypeError)&&!(e instanceof DOMException&&e.name==='AbortError'))throw e;
        value=await workspaceApi(path,'POST',body,key);
      }
      receive(value);target.value=null;choosing.value=false;broadcast();
      if(value.overview)workspace.receiveCheckinReceipt(value.overview);
      if(value.state)workspace.receiveState(value.state);
      const snapshot=value.overview||value.state;
      if(snapshot)publishTaskActivity(snapshot.goal.study_set_id,undefined,{goalId:snapshot.goal.id,revision:snapshot.revision,task:value.overview?.updated_task,checkin:value.overview?.last_checkin});
      return true;
    } catch(e) { error.value=(e as Error).message; }
    finally { busy.value=false;await sync(); }
  }
  async function requestStart(value:FocusTarget) {
    const generation=++targetReads;
    preparing.value=true;target.value=null;choosing.value=false;error.value='';info.value='';open.value=true;
    try {
      await sync();
      if(generation!==targetReads)return;
      if(session.value&&status.value!=='finished'){info.value='请先处理当前这一轮，再开始其他任务。';return;}
      const gid=value.goal_id;
      const [plan,detail]=await Promise.all([
        workspace.currentPlan.value?.goal.id===gid?workspace.currentPlan.value:workspaceApi<PlanOverview>(`/goals/${gid}/overview`),
        value.task_id?workspaceApi<TaskDetail>(`/goals/${gid}/tasks/${value.task_id}`):null,
      ]);
      const sid=plan.goal.study_set_id;
      const group=workspace.sets.value.find(s=>s.id===sid)||await workspaceApi<StudySet>('/study-sets/'+sid);
      if(generation!==targetReads)return;
      const modules=plan.modules||[],id=detail?.task.module_id||value.module_id||(!modules.length?'goal:'+gid:undefined);
      const index=modules.findIndex(m=>m.id===id);
      target.value={...value,set_id:sid,set_name:group.name,module_id:id,module_index:index<0?modules.length:index,
        module_name:index>=0?modules[index].name:modules.length?'未归属':plan.goal.subject||plan.goal.title,
        course_node_id:detail?.task.course_node_id||undefined};
    }catch(e){if(generation===targetReads)error.value=(e as Error).message;}
    finally{if(generation===targetReads)preparing.value=false;}
  }
  async function start() {
    if(!target.value||(!target.value.module_id&&!target.value.task_id)||preparing.value||preferences.pending.value||!preferences.ready.value||preferences.error.value)return;
    const {goal_id,set_id,task_id,module_id,course_node_id}=target.value;
    const {mode,color,focus_minutes,break_minutes}=settings.value;
    await mutate('/focus',{goal_id,set_id,task_id,module_id,course_node_id,mode,color,focus_minutes,break_minutes});
  }
  const settingsRequested=ref(false);
  function showPreferences(){show();settingsRequested.value=!session.value;}
  function show() {
    settingsRequested.value=false;
    ++targetReads;preparing.value=false;
    if(session.value||target.value?.set_id!==workspace.activeSet.value?.id)target.value=null;
    choosing.value=false;error.value='';info.value='';open.value=true;void sync();
  }
  function chooseTask() {
    show();choosing.value=!session.value||status.value==='finished';
  }
  async function action(action:string) {
    if(!session.value)return;
    await mutate(`/focus/${session.value.id}/actions`,{action,expected_revision:session.value.revision});
    if(!session.value)open.value=false;
  }
  async function readTask(reset=true) {
    if(!session.value)return;
    const sid=session.value.id,gid=session.value.goal_id,generation=++contextReads;
    contextLoading.value=true;contextError.value='';
    try {
      const tid=session.value.task_id;
      const [overview,detail]=await Promise.all([workspaceApi<PlanOverview>(`/goals/${gid}/overview`),tid?workspaceApi<TaskDetail>(`/goals/${gid}/tasks/${tid}`):Promise.resolve(null)]);
      if(generation!==contextReads||session.value?.id!==sid)return;
      if(overview.goal.id!==gid||overview.goal.study_set_id!==session.value.set_id)throw new Error('学习归属已变化，请重新读取。');
      if(detail&&detail.goal_revision!==overview.revision)throw new Error('学习进度已变化，请重新读取后确认。');
      context.value={goal:overview.goal,revision:overview.revision,tasks:detail?[detail.task]:[]};
      if(!session.value.task_id)return;
      const t=detail?.task;
      if(!t)throw new Error('原任务已不可用，请保留或放弃本轮记录。');
      taskLabel.value={goal:gid,task:t.id,title:taskTitle(t),context:[t.subject||overview.modules?.find(m=>m.id===t.module_id)?.name,...(detail?.allocations||[]).map(a=>a.date+(a.start_time&&a.end_time?' '+a.start_time+'–'+a.end_time:''))].filter(Boolean).join(' · ')};
      if(reset){review.value={...review.value,status:t.status,actual_minutes:t.actual_minutes};added.value=false;}
    } catch(e) {if(generation===contextReads)contextError.value=(e as Error).message;}
    finally {if(generation===contextReads)contextLoading.value=false;}
  }
  function addMinutes() {if(!added.value&&task.value){review.value.actual_minutes+=Math.floor(reviewSeconds.value/60);added.value=true;}}
  async function confirm() {
    if(session.value?.status!=='review'||!context.value||contextError.value||contextLoading.value)return;
    const before=session.value;
    const saved=await mutate(`/focus/${before.id}/review?compact=true`,{expected_revision:before.revision,...(before.task_id?{goal_revision:context.value.revision,...review.value}:{})});
    if(saved)statisticsChanged(before.set_id,before.goal_id);
    if(saved&&!session.value){
      info.value='本轮专注已保存';
      target.value={goal_id:before.goal_id,set_id:before.set_id,set_name:before.set_name,title:before.module_name||'未归属',
        module_name:before.module_name,module_id:before.module_id||undefined,module_index:before.module_index};
    }
  }
  watch([open,()=>session.value?.id,status],()=>{
    if(open.value&&!target.value&&session.value&&(session.value.task_id||status.value==='review'))void readTask(status.value==='review');
  });
  watch(()=>session.value?.id,id=>{context.value=null;contextError.value='';added.value=false;review.value={status:'pending',actual_minutes:0,note:''};if(id){choosing.value=false;target.value=null;}});
  watch(open,value=>{if(!value){++targetReads;preparing.value=false;}});
  watch(expired,value=>{if(value)void sync();});
  function visible() {if(!document.hidden)void sync();}
  onMounted(()=>{
    void sync();void preferences.load();
    interval=setInterval(()=>{tick.value=performance.now();if(!document.hidden&&Math.floor(tick.value/1000)%5===0)void sync();},1000);
    if(typeof BroadcastChannel!=='undefined'){
      channel=new BroadcastChannel(userStorageKey('zhixu.task-focus'));
      channel.onmessage=({data})=>{
        if(data==='preferences')void preferences.load();
        else if(data?.type==='statistics'&&typeof data.setId==='string'&&typeof data.goalId==='string')planScope(data.setId,data.goalId).statistics.changes++;
        else{void sync();changeCount.value++;}
      };
    }
    document.addEventListener('visibilitychange',visible);window.addEventListener('online',visible);
  });
  onUnmounted(()=>{clearInterval(interval);++reads;++contextReads;channel?.close();document.removeEventListener('visibilitychange',visible);window.removeEventListener('online',visible);});
  return {displayTitle,displayContext,session,target,open,choosing,preparing,busy,error,syncError,info,preferences,settings,review,added,elapsed,status,countdown,label,reviewSeconds,task,context,contextError,contextLoading,changeCount,statisticsChanged,requestStart,start,show,showPreferences,settingsRequested,chooseTask,action,sync,readTask,addMinutes,confirm};
}
const focusKey:InjectionKey<ReturnType<typeof createTaskFocus>>=Symbol('task-focus');
export function provideTaskFocus(workspace:ReturnType<typeof createLearningWorkspace>) {const value=createTaskFocus(workspace);provide(focusKey,value);return value;}
export function useTaskFocus() {const value=inject(focusKey);if(!value)throw new Error('Task focus provider missing');return value;}
