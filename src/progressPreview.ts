import {workspaceApi as api,type Session} from './workspaceApi';
import type {State} from './types';
export type ProgressMode='overdue'|'whole'|'phases';
export async function prepareProgress(session:Session,gid:string,setId:string,mode:ProgressMode){
 const state=await api<State>('/goals/'+encodeURIComponent(gid)+'/state');
 if(state.goal.study_set_id!==setId)throw Error('学习目标不属于当前学习集');
 const result=await api<{context:{snapshot_id:string}}>('/goals/'+encodeURIComponent(gid)+'/feedback-context?set_id='+encodeURIComponent(setId));
 return api<{session:Session}>('/goals/'+encodeURIComponent(gid)+'/feedback-adjustments','POST',{
  expected_revision:state.revision,set_id:setId,session_id:session.id,session_revision:session.revision,snapshot_id:result.context.snapshot_id,origin:'manual',phase_policy:mode==='phases'?'shift_estimates':'keep',whole_plan_shift:mode!=='overdue',
  suggestion:{title:mode==='overdue'?'按当前进度重排':'预览整体改期',reason:'按当前完成情况和可学习日期重新安排未完成任务，保留预计工作量、已完成记录与固定时段。',basis_ids:['progress:current'],changes:[]}
 });
}
