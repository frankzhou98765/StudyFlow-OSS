"""Optional teaching review of a specific draft. Never publishes a plan."""
import asyncio
import json
from hashlib import sha256
from copy import deepcopy
from datetime import date, timedelta

import httpx
from fastapi import HTTPException

from . import db, learning_proposals as plans, llm, storage, workflow
from . import proposal_teaching_review as teaching

MAX_FIELDS = 12
MAX_TEXT = 2400
MAX_CALLS = 3
TIMEOUT = 45


def targets(session, proposal):
    baseline = None
    ref = proposal.get('revision_source')
    if ref:
        original = next((p for p in session['learning_proposals'] if p['id'] == ref['proposal_id']), None)
        if original:
            versions = [original, *original.get('revisions', [])]
            baseline = next((v['data'] for v in versions if v['revision'] == ref['revision']
                             and workflow.digest(v['data']) == ref['content_hash']), None)
    paths = proposal.get('review_paths')
    if paths is None:return teaching.fields(proposal['data'], baseline)
    entries = []
    for path in paths:
        value = proposal['data']
        try:
            for part in path:value=value[part]
        except (IndexError, KeyError, TypeError):continue
        if isinstance(value,str):entries.append(dict(path=path,text=value))
    return entries


def start(con, sid, pid, value):
    session, proposal = plans.owned(con, sid, pid)
    storage.require_active_set(con, session['set_id'])
    workflow.revision(proposal, value.expected_revision)
    if proposal['status'] != 'draft':
        raise HTTPException(409, '请在待保存草案中复核任务内容')
    if llm.mode() != 'llm':
        raise HTTPException(409, '当前演示模式未接入教学复核')
    prior = proposal.get('draft_review', {})
    if prior.get('operation_id'):
        previous = storage.get(con, 'operations', prior['operation_id'])
        if previous['status'] in ('queued', 'running') or prior.get('status')=='complete':
            return previous
    entries = targets(session, proposal)
    op = workflow.enqueue(con, 'proposal_review', pid, dict(session_id=sid, proposal_id=pid, draft_revision=proposal['revision'],
                            content_hash=workflow.digest(proposal['data'])))
    proposal['draft_review'] = {**prior, 'status':'running', 'total':len(entries), 'operation_id':op['id']}
    storage.put(con, 'sessions', session)
    return op


def current(con, op):
    session, proposal = plans.owned(con, op['inputs']['session_id'], op['entity'])
    storage.require_active_set(con, session['set_id'])
    if (proposal['status'] != 'draft' or proposal['revision'] != op['inputs']['draft_revision']
            or proposal.get('draft_review', {}).get('operation_id') != op['id']
            or workflow.digest(proposal['data']) != op['inputs']['content_hash']):
        raise HTTPException(409, '草案已变化，本次复核已停止')
    return session, proposal


def chunk(entries, cursor, limit):
    selected = []
    length = 0
    for item in entries[cursor:cursor + limit]:
        if selected and length + len(item['text']) > MAX_TEXT:
            break
        selected.append(item)
        length += len(item['text'])
    return selected


def location(data, item):
    path = item['path']
    if path[0] == 'days':
        day = data['days'][path[1]]
        when = date.fromisoformat(data['window_start']) + timedelta(days=day['day'])
        return f'{when} 第 {path[3]+1} 项任务' if len(path)>3 else f'{when} 每日说明'
    return f'重复安排第 {path[1]+1} 项'


def evidence_for(session, data, items):
    goal = data['goal']
    context = dict(goal=goal, modules=[m['name'] for m in data['modules']], window_start=data['window_start'],
                   tasks=[dict(location=location(data,item), text=item['text']) for item in items])
    evidence = {'proposal_context':dict(kind='proposal_context_not_execution',value=context)}
    if session.get('summary'):
        evidence['confirmed_conditions'] = dict(kind='session_context',value=session['summary'])
    history = [m for m in session.get('messages',[]) if m.get('role')=='user' and
               m.get('goal_id')==session.get('active_goal_id') and m.get('delivery_status') not in ('failed','cancelled')]
    if history:evidence['user_current'] = dict(kind='user_message',value=history[-1]['content'][:2000])
    ids = session.get('research_source_ids',[])
    if ids:
        from . import research
        with db.atomic() as con:
            for index,sid in enumerate(ids[:3]):
                source = research.owned(con,session['set_id'],sid)
                evidence[f'source_{index}'] = dict(kind='matched_source_excerpt_not_execution',
                    value=dict(title=source['title'],content=(source.get('content') or '')[:1200]))
    return evidence


async def assess(op, items, evidence):
    texts = [json.dumps(dict(field=i, **item), ensure_ascii=False) for i,item in enumerate(items)]
    units = [dict(id=f'p{i:03d}-'+sha256(text.encode()).hexdigest()[:10],text=text)
             for i,text in enumerate(texts)]
    candidate = '\n\n'.join(unit['text'] for unit in units)
    verdict = await asyncio.wait_for(teaching.review.judge_teaching(op, candidate, evidence,
                     context_instruction=teaching.CONTEXT, candidate_segments=units), TIMEOUT)
    return verdict['assessment']['issues'], dict(zip((u['id'] for u in units),items))


def reserve_calls(op, count):
    # A crashed worker may have already sent a billed request under this job.
    with db.atomic() as con:
        job = storage.get(con,'operations',op['id'])
        if job['status']!='running' or job.get('owner')!=op['owner']:
            raise HTTPException(409,'复核已停止')
        checkpoint = job.setdefault('checkpoint',{})
        used = checkpoint.get('draft_review_calls',0)
        if used+count>MAX_CALLS:return False
        checkpoint['draft_review_calls'] = used+count
        storage.put(con,'operations',job)
        return True


def carried_findings(old, data):
    entries = teaching.fields(data)
    remaining = []
    for finding in old.get('issues',[]):
        for item in entries:
            if item['text']==finding['text'] and item['path']==finding['path']:
                updated = {**finding,**item,'location':location(data,item)}
                if updated not in remaining:remaining.append(updated)
    return remaining


async def compute(op):
    with db.atomic() as con:
        session, proposal = current(con, op)
    entries = targets(session, proposal)
    state = deepcopy(proposal['draft_review'])
    cursor = state.get('checked', 0)
    limit = state.get('batch_limit', MAX_FIELDS)
    calls = 0
    while calls < MAX_CALLS:
        if cursor == len(entries):
            break
        items = chunk(entries, cursor, limit)
        if not reserve_calls(op,1):break
        calls += 1
        evidence = evidence_for(session, proposal['data'], items)
        try:
            issues, lookup = await assess(op, items, evidence)
        except (TimeoutError, ValueError, httpx.HTTPError) as error:
            if isinstance(error.__cause__, llm.OutputCapacityError) and len(items) > 1:
                limit = max(1, len(items)//2)
                state['batch_limit'] = limit
                continue
            state['status'] = 'interrupted'
            return state
        findings = state.setdefault('issues', [])
        corrections = {}
        if issues and calls + 2 <= MAX_CALLS and all(i['resolution']=='reauthor' for i in issues) and reserve_calls(op,2):
            # Offer a verified text-only change. The learner controls applying it.
            from .teaching_answers import preserve_user_material
            calls += 2
            try:
                raw = await asyncio.wait_for(teaching.author(op,evidence['proposal_context']['value'],lookup,
                                            {'issues':issues},evidence), TIMEOUT)
                revised = teaching.merged_patch(proposal['data'],lookup,issues,raw)
                amended = []
                for key in dict.fromkeys(i['segment_id'] for i in issues):
                    original = lookup[key]
                    text = revised
                    for part in original['path']:text=text[part]
                    preserve_user_material(original['text'],text,evidence)
                    amended.append(dict(path=original['path'],text=text))
                second, _ = await assess(op,amended,evidence_for(session,revised,amended))
                if not second:corrections = {tuple(i['path']):i['text'] for i in amended}
            except (TimeoutError, ValueError, httpx.HTTPError):
                pass  # Keep the original, verified finding when repair is inconclusive.
        for issue in issues:
            item = lookup[issue['segment_id']]
            findings[:] = [f for f in findings if f['path']!=item['path'] or f['reason']!=issue['reason']]
            findings.append(dict(**item, location=location(proposal['data'],item),
                                 reason=issue['reason'], suggestion=corrections.get(tuple(item['path'])),
                                 needs_evidence=issue['resolution']=='needs_evidence'))
        cursor += len(items)
        state.update(checked=cursor, batch_limit=limit)
        # Commit each finished slice under its lease. Restart resumes after it.
        with db.atomic() as con:
            job = storage.get(con, 'operations', op['id'])
            if job['status'] != 'running' or job.get('owner') != op['owner']:
                raise HTTPException(409, '复核已停止')
            live, draft = current(con, op)
            draft['draft_review'] = deepcopy(state)
            storage.put(con, 'sessions', live)
    state['status'] = 'complete' if cursor == len(entries) else 'partial'
    return state


def apply(con, op, result):
    session, proposal = current(con, op)
    proposal['draft_review'] = result
    storage.put(con, 'sessions', session)
    return dict(session_id=session['id'], proposal_id=proposal['id'])


def invalidate(session, proposal, data):
    if not proposal.get('draft_review'):
        return
    old_targets = targets(session,proposal)
    old = proposal.pop('draft_review')
    prior_verified = {tuple(i['path']):i['text'] for i in old_targets[:old.get('checked',0)]}
    previous_paths = proposal.get('review_paths')
    if previous_paths is not None:
        prior_verified.update({tuple(i['path']):i['text'] for i in teaching.fields(proposal['data']) if i['path'] not in previous_paths})
    same_context = all(data.get(k)==proposal['data'].get(k) for k in ('goal','modules','stages','window_start','source_context'))
    proposal['review_paths'] = [i['path'] for i in teaching.fields(data,proposal['data'])]
    for i in teaching.fields(data):
        if (not same_context or prior_verified.get(tuple(i['path']))!=i['text']) and i['path'] not in proposal['review_paths']:
            proposal['review_paths'].append(i['path'])
    # Editing a different field must not erase an unresolved factual error.
    remaining = carried_findings(old,data) if same_context else []
    total=len(proposal['review_paths'])
    proposal['draft_review'] = dict(status='partial' if total else 'complete',total=total,checked=0,issues=remaining)
