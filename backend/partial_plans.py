"""Materialize the durable prefix of a stopped planning operation on request."""
from datetime import date, timedelta
from fastapi import HTTPException
from . import availability, planning_ranges, chat_consistency, chat_context, db, learning_proposals as plans
from . import operation_progress, proposal_batches, storage, workflow


def checkpoint(op):
    cp = op.get('checkpoint') or {}
    if op['kind'] == 'outline' and 'initial_state' in cp:
        return cp['window'], cp['inner'].get('pieces', [])
    if op['kind'] == 'conversation' and op['inputs'].get('next_window') and cp.get('signature') == proposal_batches.signature(op):
        return op['inputs']['next_window'], cp.get('pieces', [])
    return {}, []


def available(op):
    cp=op.get('checkpoint') or {}
    if cp.get('content_version'):
        from .learning_content import range_progress
        progress=range_progress(cp)
        if 0<progress['done']<progress['total'] and op['status']!='succeeded':
            return dict(ready=progress['done'],requested=progress['total'])
        return None
    window, pieces = checkpoint(op)
    count = sum(piece['window_days'] for piece in pieces)
    if window and 0 < count < window['days'] and op['status'] != 'succeeded':
        return dict(ready=count, requested=window['days'])


def open_prefix(con, oid, value):
    op = storage.get(con, 'operations', oid)
    session = storage.get(con, 'sessions', op['entity'])
    storage.require_active_set(con, session['set_id'])
    existing = next((p for p in session.get('learning_proposals', []) if p.get('operation_id')==oid
                     and p.get('partial_range')), None)
    info = available(op)
    if existing and (not info or existing['partial_range']['ready']==info['ready']):
        return existing
    workflow.revision(op, value.expected_revision)
    if not info:
        raise HTTPException(409, '暂无可单独预览的已完成日期')
    inputs = op['inputs']
    workflow.revision(session, inputs['expected_revision'])
    chat_consistency.check_parent(con, session)
    cp=op.get('checkpoint') or {}
    from . import calendar_times
    compact=bool(cp.get('content_version'))
    window,pieces=(cp['window'],[]) if compact else checkpoint(op)
    initial=op['kind']=='outline' or compact and not inputs.get('next_window')
    spec=inputs.get('content_request') or {}
    if initial:
        state=None if compact else cp['initial_state']
    else:
        state=chat_context.owned_goal(con,session,chat_context.goal_id(session))
        if not compact or not calendar_times.goal_matches(state,inputs['goal_revision']):workflow.revision(state,inputs['goal_revision'])
    if op['kind']=='conversation':
        if not calendar_times.calendar_matches(con,inputs['calendar_revision']):raise HTTPException(409,'日历已变化，请重新生成')
        if state and 'goal_memory_revision' in inputs and chat_context.memory(con,state['goal']['id']).get('revision',0)!=inputs['goal_memory_revision']:
            raise HTTPException(409,'学习条件已变化，请重新生成')
    if compact:
        from .learning_content import build
        data=build({**cp,'_state':state},info['ready'])
    else:data=proposal_batches.merge_pieces(state,window,pieces)
    plans.check_conditions(data,spec.get('profile') or session.get('assistant_goal') or session['summary'],spec.get('facts') or session.get('assistant_facts',{}))
    start = date.fromisoformat(window['start'])
    end = start + timedelta(days=info['ready']-1)
    scope = dict(scope='custom',start_date=str(start),end_date=str(end),days=info['ready'])
    requested_scope = session.get('planning_scope_request') or {}
    if requested_scope.get('day_unit')=='study':
        scope['day_unit']='study'
    record = plans.record(session,data,target=None if initial else state['goal']['id'],
                          base_revision=None if initial else state['revision'],scope_request=scope)
    record.update(operation_id=oid,confirmation_preview=True,replace_existing=window.get('replace_existing',False),
                  condition_signature=chat_consistency.signature(chat_consistency.source(con,session)),
                  partial_range=dict(**info, next_start=str(end+timedelta(days=1)),
                                     requested_end=str(start+timedelta(days=info['requested']-1))))
    if 'preserved_dates' in window:record['fill_gaps']=True
    if compact and spec.get('replace_current') and chat_context.goal_id(session):
        record.update(replacement_goal_id=chat_context.goal_id(session),replacement_goal_revision=inputs['goal_revision'])
    if session.get('replacement_goal_id'):
        original = db.goal_read(con,session['replacement_goal_id'])
        workflow.revision(original, session['replacement_goal_revision'])
        if original['goal']['study_set_id']!=session['set_id']:
            raise HTTPException(409,'原计划不属于当前学习集')
        record.update(replacement_goal_id=original['goal']['id'],replacement_goal_revision=original['revision'])
    storage.put(con,'sessions',session)
    if op['status'] in ('queued','running'):
        op.update(status='cancelled',revision=op['revision']+1,finished_at=storage.now())
        operation_progress.finish(op,'cancelled')
        storage.put(con,'operations',op)
        workflow.message_delivery(con,op,'cancelled')
        operation_progress.attach(con,op)
    return record


def continue_saved(con, sid, pid, value):
    session, draft = plans.owned(con,sid,pid)
    storage.require_active_set(con,session['set_id'])
    tail = draft.get('partial_range')
    if not tail or draft['status']!='saved':
        raise HTTPException(409,'请先确认需要单独保存的日期')
    gid = draft['goal_id']
    state = chat_context.owned_goal(con,session,gid)
    workflow.revision(state,value.expected_revision)
    start, end = date.fromisoformat(tail['next_start']), date.fromisoformat(tail['requested_end'])
    unit = draft['planning_scope_request'].get('day_unit','calendar')
    days = (end-start).days+1
    profile = chat_context.planning_availability(con,state)
    if unit=='study':
        original_goal = draft['data']['goal']
        days = sum(availability.is_study(original_goal,start+timedelta(days=i)) for i in range(days))
        if not days:raise HTTPException(409,'剩余范围内没有学习日，请核对日期')
    request = planning_ranges.Request(expected_revision=value.expected_revision,scope='custom',time_reference='explicit',
               start_date=start,end_date=end if unit=='calendar' else None,days=days,day_unit=unit,action='fill_gaps')
    _, scope = planning_ranges.resolve(state,request,profile)
    if scope['end_date']!=str(end):raise HTTPException(409,'可学习的日期已变化，请重新选择剩余范围')
    return planning_ranges.prepare(con,gid,request)
