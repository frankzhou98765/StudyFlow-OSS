"""Attributed goal memory and explicit conversation links in each tenant store."""
from copy import deepcopy
from fastapi import HTTPException
from . import db, storage


def goal_id(session):
    if 'active_goal_id' in session:
        return session['active_goal_id']
    ids = {session.get(k) for k in ('goal_id', 'target_goal_id', 'context_goal_id') if session.get(k)}
    return next(iter(ids)) if len(ids) == 1 else None


def ambiguous_legacy(session):
    return 'active_goal_id' not in session and len({session.get(k) for k in ('goal_id', 'target_goal_id', 'context_goal_id') if session.get(k)}) > 1


def discussion_conditions(session,profile,facts,*,state=None,answers=None):
    """A model-bound view, never a mutation of the complete planning profile."""
    known={};suggested={};answers=answers or {}
    same=bool(state and goal_id(session)==state['goal']['id'] and state['goal'].get('study_set_id')==session['set_id'])
    published=deepcopy((state['goal'].get('summary') or {}) if same else {})
    if same:
        goal=state['goal']
        published.update(daily_budget=goal['daily_minutes'],start_date=goal['start_date'],deadline=goal['end_date'])
        for key in ('weekday_minutes','weekday_minutes_from','availability_history'):
            if goal.get(key) is not None:published[key]=deepcopy(goal[key])
    for field,value in profile.items():
        fact=facts.get(field,{})
        if fact.get('goal_id') and fact['goal_id']!=goal_id(session):continue
        if answers.get(field,{}).get('status')=='undecided':continue
        if fact.get('source')=='user' and fact.get('value')==value:
            known[field]=deepcopy(fact)
        elif same and field in published and published[field]==value:
            known[field]=dict(value=deepcopy(value),source='published_plan',goal_id=state['goal']['id'],goal_revision=state['revision'])
        elif fact.get('source')=='suggested':suggested[field]=deepcopy(fact)
        elif not fact and session.get('sources',{}).get(field)=='user':
            known[field]=dict(value=deepcopy(value),source='user',evidence='原会话已记录的用户条件')
    for field,fact in facts.items():
        if field in profile or answers.get(field,{}).get('status')=='undecided':continue
        if fact.get('goal_id') and fact['goal_id']!=goal_id(session):continue
        if fact.get('source') in ('user','published_plan'):known[field]=deepcopy(fact)
        elif fact.get('source')=='suggested':suggested[field]=deepcopy(fact)
    visible_goal={k:deepcopy(v['value']) for k,v in known.items() if k in profile}
    if 'weekday_minutes' in known and profile.get('availability_history'):visible_goal['availability_history']=deepcopy(profile['availability_history'])
    return dict(goal=visible_goal,confirmed_conditions=known,
                suggested_conditions=suggested,unconfirmed_fields=[k for k in profile if k not in known and k not in suggested],
                historical_views_are_confirmation=False,
                history_role='原历史消息、推理和旧工具视图保留原记录，不是当前确认依据；旧工具中的默认值或助手建议不能据此变成用户旧条件或既有安排。当前confirmed_conditions和正式计划收据分别说明真实来源。')


def condition_update(before,after,requested):
    """Describe first provision separately from changing a known condition."""
    result={}
    for field in sorted(requested):
        current=after['confirmed_conditions'].get(field)
        if current:
            previous=before['confirmed_conditions'].get(field)
            item=dict(status='first_provided' if not previous else 'unchanged' if previous['value']==current['value'] else 'changed',
                      value=deepcopy(current['value']),source=current['source'])
            if previous and previous['value']!=current['value']:
                item.update(previous_value=deepcopy(previous['value']),previous_source=previous['source'])
            result[field]=item
        elif field in after['suggested_conditions']:
            result[field]=dict(status='suggested',**deepcopy(after['suggested_conditions'][field]))
    return result


def owned_goal(con, session, gid):
    state = db.goal_read(con, gid)
    if state['goal']['study_set_id'] != session['set_id']:
        raise HTTPException(404, '目标不属于当前学习集')
    return state


def memory(con, gid):
    return deepcopy(storage.setting(con, 'chat.goal.' + gid, {})) if gid else {}


def planning_budget(con,state):
    record=memory(con,state['goal']['id']);fact=record.get('facts',{}).get('daily_budget',{})
    current=state['goal'].get('summary',{}).get('daily_budget',state['goal']['daily_minutes'])
    if fact.get('source')=='user' and record.get('base_profile',{}).get('daily_budget',current)==current:return fact['value']
    return state['goal']['daily_minutes']


def planning_availability(con,state):
    record=memory(con,state['goal']['id']);profile=record.get('profile') or state['goal'].get('summary') or {}
    return {key:deepcopy(profile[key]) for key in ('weekday_minutes','weekday_minutes_from','availability_history','available_weekdays') if key in profile}


def remember(con, session, message_id=None):
    gid = goal_id(session)
    if not gid:
        return
    state=owned_goal(con, session, gid)
    record = memory(con, gid)
    facts = deepcopy(session.get('assistant_facts', {}))
    previous = record.get('facts', {})
    changed = False
    for field, fact in facts.items():
        # Recalled facts retain their original source; merely reading them is
        # not a new confirmation and must not give an old value higher priority.
        old = previous.get(field)
        if old and all(old.get(k) == fact.get(k) for k in ('value', 'source', 'evidence')):
            facts[field] = deepcopy(old)
            continue
        fact.setdefault('source_session_id', session['id'])
        fact.setdefault('source_message_id', message_id)
        fact.update(goal_id=gid, updated_at=storage.now())
        if old:
            fact['supersedes'] = {k: deepcopy(old.get(k)) for k in ('value', 'source_session_id', 'source_message_id', 'updated_at')}
        changed = True
    profile=deepcopy(state['goal'].get('summary') or session['summary'])
    for field,fact in facts.items():
        if field in profile and fact.get('source')=='user':profile[field]=deepcopy(fact['value'])
    for key in ('weekday_minutes','weekday_minutes_from','availability_history'):
        if key in session.get('assistant_goal',{}):profile[key]=deepcopy(session['assistant_goal'][key])
    changed = changed or any(record.get(field, default) != value for field, value, default in (
        ('profile', profile, {}),
        ('source_ids', list(session.get('research_source_ids', [])), []),
        ('question_answers', session.get('question_answers', {}), {}),
    ))
    record.update(version=1, goal_id=gid, set_id=session['set_id'], facts=facts,
                  profile=profile,source_ids=list(session.get('research_source_ids',[])),
                  question_answers=deepcopy(session.get('question_answers', {})),base_profile=deepcopy(state['goal'].get('summary',{})),
                  revision=record.get('revision', 0) + int(changed or not record))
    record.setdefault('primary_session_id', session.get('parent_session_id') or session['id'])
    record['session_ids'] = list(dict.fromkeys([*record.get('session_ids', []), session['id']]))
    storage.set_setting(con, 'chat.goal.' + gid, record)
    session['assistant_facts'] = facts
    session['goal_memory_revision']=record['revision']


def attach(con, session, gid):
    """Select an explicit goal without changing ownership of earlier messages."""
    state = owned_goal(con, session, gid)
    old_gid = goal_id(session)
    for message in session['messages']:
        message.setdefault('goal_id',old_gid)
    if old_gid and old_gid != gid:
        remember(con, session)
    if not memory(con,gid):
        from .chat_migration import ensure_goal
        ensure_goal(con,gid)
    record = memory(con, gid)
    if record.get('base_profile'):
        current=state['goal'].get('summary',{})
        changed={k:v for k,v in current.items() if k in record['base_profile'] and record['base_profile'][k]!=v}
        if changed:
            for k,v in changed.items():
                old=record.get('facts',{}).get(k)
                record.setdefault('facts',{})[k]=dict(value=deepcopy(v),source='published_plan',goal_id=gid,goal_revision=state['revision'],evidence='正式计划已更新',supersedes=old)
                record.setdefault('profile',{})[k]=deepcopy(v)
            record.update(base_profile=deepcopy(current),revision=record['revision']+1)
            storage.set_setting(con,'chat.goal.'+gid,record)
    if old_gid != gid:
        session.pop('assistant_goal', None)
        session.pop('assistant_goal_revision', None)
        session['assistant_facts'] = {}
        session['question_answers'] = {}
        session['details'] = {}
        session['research_source_ids']=[]
        session['memory']={}
    session.update(active_goal_id=gid, context_goal_id=gid, assistant_protocol=1)
    session['linked_goal_ids'] = list(dict.fromkeys([*session.get('linked_goal_ids', []), gid]))
    if record and not (old_gid==gid and session.get('assistant_goal') and session.get('goal_memory_revision')==record['revision']):
        session['assistant_facts'] = deepcopy(record.get('facts', {}))
        session['assistant_goal'] = deepcopy(record.get('profile') or state['goal']['summary'])
        session['assistant_goal_revision'] = state['revision']
        session['question_answers'] = deepcopy(record.get('question_answers', {}))
        session['research_source_ids']=list(dict.fromkeys([*session.get('research_source_ids',[]),*record.get('source_ids',[])]))
        session['goal_memory_revision']=record['revision']
    return session


def select(con,session,gid):
    if gid:return attach(con,session,gid)
    from . import workflow
    old=goal_id(session)
    if old:remember(con,session)
    for m in session['messages']:m.setdefault('goal_id',old)
    fresh=workflow.new_session(session['set_id'])
    for field in ('summary','sources','details','question_answers'):
        session[field]=deepcopy(fresh.get(field,{}))
    session.update(active_goal_id=None,context_goal_id=None,assistant_facts={},research_source_ids=[],memory={},status='active')
    session.pop('assistant_goal',None);session.pop('assistant_goal_revision',None)
    return session


def root_session(con, session):
    visited = set()
    while session.get('parent_session_id') and session['id'] not in visited:
        visited.add(session['id'])
        try:parent = storage.get(con, 'sessions', session['parent_session_id'])
        except HTTPException as exc:
            if exc.status_code!=404:raise
            break
        if parent['set_id'] != session['set_id'] or parent['status'] == 'cancelled' or ambiguous_legacy(parent):
            break
        session = parent
    return session


def for_goal(con, state):
    """Plan actions reuse a reliably linked chat; titles are never join keys."""
    from . import workflow, conversation_history
    gid = state['goal']['id']; set_id = state['goal']['study_set_id']
    record = memory(con, gid)
    preferred = [record.get('primary_session_id'), (state.get('proposal_origin') or {}).get('session_id')]
    sessions = storage.all_records(con, 'sessions')
    candidates = [s for sid in preferred if sid for s in sessions if s['id'] == sid]
    candidates += [s for s in reversed(sessions) if gid in {goal_id(s), *s.get('linked_goal_ids', [])}]
    for candidate in candidates:
        if candidate['set_id'] != set_id or candidate['status'] == 'cancelled' or ambiguous_legacy(candidate) or not conversation_history.visible(con,candidate):
            continue
        session = root_session(con, candidate)
        attach(con, session, gid)
        storage.put(con, 'sessions', session)
        return session
    session = workflow.new_session(set_id)
    attach(con, session, gid)
    session['messages'] = [dict(role='assistant', content='可以继续讨论这个目标，我会承接已确认的条件。', goal_id=gid)]
    storage.put(con, 'sessions', session)
    return session


def linked_history(con, session, mid=None):
    """Return visible, attributed history from explicit same-goal links only."""
    from . import conversation_history
    gid = goal_id(session)
    current = [dict(m, source_session_id=session['id']) for m in session['messages']
               if m.get('client_message_id') != mid and m.get('delivery_status') not in ('queued', 'failed', 'cancelled')
               and ('active_goal_id' not in session or m.get('goal_id')==gid)]
    if not gid:
        return current
    owned_goal(con, session, gid)
    rows = []
    for other in storage.all_records(con, 'sessions'):
        if other['id'] == session['id'] or other['set_id'] != session['set_id'] or ambiguous_legacy(other):
            continue
        belongs = gid in {goal_id(other), *other.get('linked_goal_ids', [])}
        if not belongs:
            continue
        if not conversation_history.visible(con,other):
            continue
        mixed = len(other.get('linked_goal_ids', [])) > 1
        for message in other['messages']:
            if message.get('delivery_status') in ('queued', 'failed', 'cancelled'):
                continue
            if message.get('goal_id', None if mixed else goal_id(other)) != gid:
                continue
            rows.append(dict(message, source_session_id=other['id']))
    return [*rows, *current]
