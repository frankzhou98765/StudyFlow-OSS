"""Account-local chat history. Visibility is independent of worker-owned session documents."""
import json
import re
from datetime import datetime, timezone
from fastapi import HTTPException
from pydantic import Field
from . import storage
from .contracts import StrictModel


class Deletion(StrictModel):
    deletion_id: str = Field(min_length=1, max_length=120)


def root(con, session):
    seen = {session['id']}
    while parent_id := session.get('parent_session_id'):
        if parent_id in seen:
            break
        row = con.execute('SELECT payload FROM sessions WHERE id=?', (parent_id,)).fetchone()
        if not row:
            break
        parent = json.loads(row[0])
        if parent['set_id'] != session['set_id']:
            break
        seen.add(parent_id)
        session = parent
    return session


def marker(con, sid):
    return storage.setting(con, 'chat_visibility:' + sid, {})


def visible(con, session):
    return not marker(con, root(con, session)['id']).get('deleted')


def require_visible(con, session):
    if not visible(con, session):
        raise HTTPException(410, '这条会话已删除。')


def text(value):
    return ' '.join(value.split()) if isinstance(value, str) else ''


def meaningful(message):
    content = text(message.get('display_content') or message.get('content'))
    if message.get('role') != 'user' or not re.search(r'\w', content):
        return ''
    if content.rstrip('。！？!?～~.').casefold() in {'你好', '您好', '嗨', '好', '好的', '嗯', '谢谢', '谢谢你', '收到', '继续', 'ok', 'hi', 'hello'}:
        return ''
    return content


def exchange_time(con, session):
    # Old transcripts can predate per-message timestamps. Their delivery receipts still carry real times.
    reply = False
    for message in reversed(session.get('messages', [])):
        if message.get('role') not in ('user', 'assistant') or not text(message.get('content')):
            continue
        if message.get('created_at'):
            return message['created_at']
        reply = reply or message['role'] == 'assistant'
        if operation_id := message.get('operation_id'):
            row = con.execute("""SELECT json_extract(payload,'$.created_at'), json_extract(payload,'$.finished_at')
                                 FROM operations WHERE id=?""", (operation_id,)).fetchone()
            if row and row[0]:
                return (row[1] if reply else None) or row[0]
    return session.get('created_at', '')


def summary(con, session, state):
    messages = [value for m in session.get('messages', []) if (value := meaningful(m))]
    named = text(session.get('user_title')) or text(session.get('title')) or text(session.get('name'))
    full_title = named or (messages[0] if messages else '新对话')
    preview = messages[-1] if messages else ''
    activity = exchange_time(con, session)
    if activity:
        try:
            stamp = datetime.fromisoformat(activity)
            activity = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            activity = ''
    if state.get('restored_at') and activity <= state['restored_at']:
        activity = state['last_exchange_at']
    return dict(id=session['id'], set_id=session['set_id'], title=full_title[:48],
                has_user_messages=any(m.get('role') == 'user' for m in session.get('messages', [])),
                preview='' if preview in (full_title, full_title[:48]) else preview[:160],
                last_exchange_at=activity, intent=session.get('intent'), status=session['status'],
                target_goal_id=session.get('target_goal_id'),
                pending_draft=any(p.get('status') == 'draft' and not p.get('superseded_by')
                                  for p in session.get('learning_proposals', [])))


def listing(con, set_id, compact):
    query = """SELECT s.payload, v.value FROM sessions s
               LEFT JOIN app_settings v ON v.key='chat_visibility:' || s.id
               WHERE coalesce(json_extract(v.value,'$.deleted'),0)=0
               AND NOT EXISTS (SELECT 1 FROM sessions p WHERE p.id=json_extract(s.payload,'$.parent_session_id')
                               AND json_extract(p.payload,'$.set_id')=json_extract(s.payload,'$.set_id'))"""
    args = ()
    if set_id is not None:
        query += " AND json_extract(s.payload,'$.set_id')=?"
        args = (set_id,)
    if compact:
        rows = (summary(con, json.loads(payload), json.loads(state) if state else {})
                for payload, state in con.execute(query + ' ORDER BY s.rowid DESC', args))
        return sorted(rows, key=lambda row: row['last_exchange_at'], reverse=True)
    rows = con.execute(query + ' ORDER BY s.rowid DESC LIMIT 100', args).fetchall()
    return [json.loads(payload) for payload, _ in reversed(rows)]


def owned(con, set_id, sid):
    session = storage.get(con, 'sessions', sid)
    if session['set_id'] != set_id or root(con, session)['id'] != sid:
        raise HTTPException(404, '会话不属于当前学习集的历史列表')
    storage.require_active_set(con, set_id)
    return session


def visibility(con, set_id, sid):
    owned(con, set_id, sid)
    return dict(id=sid, deleted=False) | marker(con, sid)


def change(con, set_id, sid, token, delete):
    session = owned(con, set_id, sid)
    state = marker(con, sid)
    if delete:
        if not state.get('deleted') and state.get('deletion_id') != token:
            state = dict(deleted=True, deletion_id=token, last_exchange_at=summary(con, session, state)['last_exchange_at'])
    elif state.get('deletion_id') != token:
        raise HTTPException(409, '会话删除状态已变化，请重新打开历史会话。')
    elif state['deleted']:
        state.update(deleted=False, restored_at=storage.now())
    storage.set_setting(con, 'chat_visibility:' + sid, state)
    return dict(id=sid, **state)
