"""Restore historical planning choices as a new, explicit progress-bound draft."""
from copy import deepcopy
from datetime import date
from types import SimpleNamespace
from pydantic import Field
from fastapi import HTTPException
from . import db, storage, workflow, task_estimates, feedback_adjustments as feedback
from .contracts import Revision


class Prepare(Revision):
    set_id: str
    daily_minutes: int | None = Field(default=None, ge=1, le=1440, strict=True)
    end_date: date | None = None
    allow_overload: bool | None = Field(default=None, strict=True)


FIELDS=('title','description','minutes','kind','completion_standard')


def version(state,version_id):
    item=next((v for v in state['versions'] if v['id']==version_id),None)
    if item is None:raise HTTPException(404,'版本不属于当前目标')
    if boundary:=state.get('consolidation_version_id'):
        after=False
        for v in state['versions']:
            if v['id']==boundary:after=True
            if v['id']==version_id:
                if not after:raise HTTPException(409,'这是归并前的历史版本，仅供追溯。请基于当前正式计划预览修改。')
                break
    return item


def prepare(con,state,version_id,request):
    item=version(state,version_id);data=feedback.context(con,state)
    storage.require_active_set(con,state['goal']['study_set_id'])
    gid=state['goal']['id'];original={t['id']:t for t in state['tasks']};historical={t['id']:t for t in item['tasks']}
    session=next((s for s in storage.all_records(con,'sessions') if s.get('restoration_goal_id')==gid and s['status']!='cancelled'),None)
    if session is None:
        session=workflow.new_session(state['goal']['study_set_id'])
        session.update(intent='adjust_plan',context_goal_id=gid,target_goal_id=gid,restoration_goal_id=gid,messages=[])
        storage.put(con,'sessions',session)
    phases={p['id']:p for p in state['stages']};changes=[];unavailable=[];skipped=[]
    for tid,task in historical.items():
        current=original.get(tid)
        if current and current['status']=='done':skipped.append(tid);continue
        if amount := task_estimates.missing_task_minutes(task):
            task = {**task, 'minutes': amount}
        if current:
            fields={key:deepcopy(task.get(key)) for key in FIELDS}
            fields={k:v for k,v in fields.items() if current.get(k)!=v}
            if fields:changes.append(dict(op='update',id=tid,fields=fields,reason=f'恢复 V{item["number"]} 的学习内容与预计投入，当前学习事实和归属保留。',basis_ids=['task:'+tid]))
        elif task.get('status')=='done':
            # A historical completion is not a new future task.
            skipped.append(tid)
        else:
            phase=phases.get(task.get('phase_id'))
            orphan=any(c['task_id']==tid for c in state['checkins']) or any(f['task_id']==tid for f in data['focus'])
            if not phase or orphan or any(task.get(k)!=phase.get(k) for k in ('module_id','course_node_id','requirement_ids') if task.get(k)):
                unavailable.append(dict(id=tid,title=task['title'],reason='历史任务的课程归属或学习记录需核对，未自动恢复'));continue
            fields={k:deepcopy(task[k]) for k in FIELDS if k in task}
            changes.append(dict(op='add',id=tid,phase_id=phase['id'],fields=fields,reason=f'恢复 V{item["number"]} 的未完成活动。',basis_ids=['progress:current']))
    payload=dict(title=f'恢复 V{item["number"]} 的后续学习安排',reason=f'从历史版本 V{item["number"]} 准备恢复；未完成任务重新排期，保留当前已完成记录、新增任务、固定时段及当前任务日期窗口。',basis_ids=['progress:current'],
                 daily_minutes=request.daily_minutes or item['daily_minutes'],end_date=(request.end_date.isoformat() if request.end_date else item['end_date']),changes=changes)
    if request.allow_overload is not None:payload['allow_overload']=request.allow_overload
    suggestion=feedback.Suggestion.model_validate(payload)
    result=feedback.prepare(con,state,session,SimpleNamespace(snapshot_id=data['snapshot_id'],origin='manual',suggestion=suggestion),attach_message=False)
    draft=result['draft']
    if draft.get('restoration'):return result
    draft['restoration']=dict(version_id=item['id'],number=item['number'],created_at=item['created_at'],version_hash=workflow.digest(item),
                              retained_task_ids=[t['id'] for t in state['tasks'] if t['id'] not in historical],protected_completed_ids=skipped,unavailable_tasks=unavailable)
    if unavailable:
        draft.update(can_apply=False,blocking_reason='部分历史任务的课程归属或学习记录需核对，当前恢复草案不能应用')
    draft['trace'].append(f'历史来源 V{item["number"]}；当前新增任务和课程关联继续保留，历史日期不直接覆盖今日以后的排期')
    draft['preview_hash']=workflow.digest({k:v for k,v in draft.items() if k!='preview_hash'})
    db.goal_save(con,state)
    session['messages'].append(dict(role='assistant',created_at=storage.now(),content=payload['reason'],draft_id=draft['id']))
    session['revision']+=1;storage.put(con,'sessions',session)
    return dict(draft=draft,session=session)
