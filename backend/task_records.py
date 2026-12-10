"""Explicit task creation and factual effort/date receipts; no model calls."""
from datetime import date as CalendarDate
from pydantic import Field, StrictInt, model_validator
from .contracts import Revision,StrictModel
from . import db, storage, scheduling, workflow
from .planner import today, uid, snapshot


class Quantity(StrictModel):
    value: StrictInt = Field(ge=1)
    unit: str = Field(min_length=1,max_length=8)


class Completion(Revision):
    set_id: str = Field(min_length=1)
    done: bool


class Create(Revision):
    set_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default='', max_length=2000)
    date: CalendarDate | None = None
    selected_date: CalendarDate | None = None
    unscheduled: bool = False
    minutes: StrictInt = Field(default=30, ge=1)
    module_id: str | None = None
    phase_id: str | None = None
    course_node_id: str | None = None
    quantity: Quantity | None = None

    @model_validator(mode='after')
    def intentional(self):
        if not self.title.strip():raise ValueError('请填写任务名称')
        if self.unscheduled and self.date:raise ValueError('待办任务不能同时指定日期')
        return self


def scheduled_dates(state, task):
    dates=sorted({a['date'] for a in state.get('allocations',[]) if a['task_id']==task['id'] and a.get('date')})
    return dates or ([task['date']] if task.get('date') else [])


def reported_checkin(row):
    """A task checkbox records completion only, never a new difficulty rating."""
    return {**row,'difficulty':None} if row.get('difficulty_reported') is False else dict(row)


def latest_user_notes(checkins):
    """Checkbox receipts and empty submissions do not replace a user's feedback."""
    notes={}
    for row in checkins:
        note=str(row.get('note') or '').strip()
        if not note or row.get('source')=='task_checkbox' or note=='从每周任务清单更新完成状态':continue
        notes[row['task_id']]=reported_checkin(row)
    return notes


def effort_facts(state, tasks=None):
    from collections import defaultdict
    dates=defaultdict(set)
    for a in state.get('allocations',[]):
        if a.get('date'):dates[a['task_id']].add(a['date'])
    return [dict(task_id=t['id'],task_scheduled_dates=sorted(dates[t['id']]) or ([t['date']] if t.get('date') else []),status=t['status'],
        recorded_actual_minutes=t.get('actual_minutes',0),estimated_remaining_minutes=0 if t['status']=='done' else None if t.get('estimate_known') is False else t['minutes'],
        estimate_semantics='estimated_future_effort_not_elapsed_total',completion_source='user_confirmation',
        notice='预计后续投入独立于已记录累计用时；不能再减去累计用时，不能按用时推定完成。') for t in (tasks if tasks is not None else state['tasks'])]


def create(con, gid, value):
    state=db.goal_read(con,gid)
    if state['goal']['study_set_id']!=value.set_id:
        from fastapi import HTTPException
        raise HTTPException(404,'目标不属于当前学习集')
    storage.require_active_set(con,value.set_id);workflow.revision(state,value.expected_revision)
    if value.module_id and value.module_id not in {m['id'] for m in state.get('modules',[])}:
        raise ValueError('科目不属于当前目标')
    if value.course_node_id and not state.get('course_catalog'):
        raise ValueError('章节不属于当前目标')
    day=None if value.unscheduled else str(value.date or value.selected_date or max(today(),CalendarDate.fromisoformat(state['goal']['start_date'])))
    task=dict(id=uid(),title=value.title.strip(),description=value.description.strip() or value.title.strip(),date=day,minutes=value.minutes,
        status='pending',actual_minutes=0,kind='learn',phase=0,dependencies=[],manual_task=True,
        unscheduled=value.unscheduled,date_origin='explicit_todo' if value.unscheduled else 'user' if value.date else 'selected' if value.selected_date else 'default',
        module_id=value.module_id,phase_id=value.phase_id,course_node_id=value.course_node_id)
    if value.phase_id:
        phase=next((p for p in state.get('stages',[]) if p['id']==value.phase_id),None)
        if not phase:raise ValueError('阶段不属于当前目标')
        task['phase']=state['stages'].index(phase)+1
    if value.quantity:task['quantity']=value.quantity.model_dump()
    state['tasks'].append(task)
    if day:
        state['allocations'].append(dict(id=uid(),task_id=task['id'],date=day,date_origin=task['date_origin'],minutes=value.minutes,
            order=max((a['order'] for a in state['allocations']),default=-1)+1,locked=False))
    scheduling.validate(con,state,allow_overdue=True,validate_dates={day} if day else set())
    state['revision']+=1
    state['versions'].append({**snapshot(state,'手动新增任务'),'allocations':state['allocations'].copy()})
    db.goal_save(con,state)
    storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
    return state,task


def complete(con,gid,tid,value):
    from fastapi import HTTPException
    from . import plan_queries
    header=plan_queries.overview(con,gid)
    if header['goal']['study_set_id']!=value.set_id:raise HTTPException(404,'任务不属于当前学习集')
    storage.require_active_set(con,value.set_id);workflow.revision(header,value.expected_revision)
    detail=plan_queries.task_detail(con,gid,tid);task=detail['task']
    status='done' if value.done else 'pending'
    if task['status']!=status:
        checkin=dict(id=uid(),task_id=tid,date=str(today()),recorded_on=str(today()),task_scheduled_dates=sorted({a['date'] for a in detail['allocations']}) or ([task['date']] if task.get('date') else []),
            status=status,actual_minutes=task['actual_minutes'],before_minutes=task['actual_minutes'],difficulty=None,
            note='',difficulty_reported=False,source='task_checkbox')
        task,header=plan_queries.append_checkin(con,gid,tid,value.expected_revision,status,task['actual_minutes'],checkin)
    return dict(task=task,goal_revision=header['revision'],goal_id=gid,set_id=value.set_id)
