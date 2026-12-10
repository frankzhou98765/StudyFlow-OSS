"""Protect generated drafts from newer confirmed conversation conditions."""
import hashlib
from fastapi import HTTPException
from . import storage,chat_context


def signature(session):
    facts={k:{f:v.get(f) for f in ('value','source')} for k,v in session.get('assistant_facts',{}).items() if v.get('source')=='user'}
    payload=dict(goal_id=chat_context.goal_id(session),facts=facts,answers=session.get('question_answers',{}),sources=sorted(session.get('research_source_ids',[])))
    return hashlib.sha256(storage.dumps(payload).encode()).hexdigest()


def source(con,session):
    if not session.get('parent_session_id'):return session
    parent=storage.get(con,'sessions',session['parent_session_id'])
    if parent['set_id']!=session['set_id']:raise HTTPException(409,'草案来源不属于当前学习集')
    return parent


def check_parent(con,session):
    if session.get('parent_conditions') and signature(source(con,session))!=session['parent_conditions']:
        raise HTTPException(409,'原聊天的条件已变化，请在原聊天按最新条件重新生成；旧草案保留，不会覆盖新条件')


def check_draft(con,session,proposal):
    expected=proposal.get('condition_signature') or session.get('parent_conditions')
    current=source(con,session)
    if expected and signature(current)!=expected:
        raise HTTPException(409,'聊天条件已变化，请修改草案以符合最新条件或重新生成后再保存')
    if current['id']!=session['id'] and any(o['entity']==current['id'] and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
        raise HTTPException(409,'原聊天的新消息仍在处理，请等待回复完成后再核对保存')
