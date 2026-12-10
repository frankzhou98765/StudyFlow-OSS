"""Permanently remove one archived set and finish its managed file cleanup."""
import json
import sqlite3

from fastapi import HTTPException

from . import calendar_times, chat_migration, db, diagnostics, mutation_receipts, source_uploads, storage, workflow


PENDING = 'study_set.deletion:'
SET_TABLES = ('sessions', 'learning_notes', 'requirement_profiles', 'route_drafts', 'research_sources', 'web_cache')


def pending_sets(con):
    return [json.loads(row[0])['set'] for row in con.execute(
        'SELECT value FROM app_settings WHERE key GLOB ?', (PENDING + '*',))]


def delete_ids(con, table, ids):
    con.executemany(f'DELETE FROM {table} WHERE id=?', ((key,) for key in ids))


def consolidation_sources(con, sid):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='plan_consolidation_sources'").fetchone():
        return {}
    records = dict(con.execute('SELECT source_goal_id,payload FROM plan_consolidation_sources WHERE study_set_id=?', (sid,)))
    con.execute('''DELETE FROM plan_consolidation_tasks WHERE source_goal_id IN
        (SELECT source_goal_id FROM plan_consolidation_sources WHERE study_set_id=?)''', (sid,))
    con.execute('DELETE FROM plan_consolidation_sources WHERE study_set_id=?', (sid,))
    con.execute('DELETE FROM plan_consolidation_journal WHERE study_set_id=?', (sid,))
    return records


def remove_operations(con, scope):
    rows = con.execute('''SELECT id,json_extract(payload,'$.kind'),
        json_extract(payload,'$.checkpoint.upload.id'),json_extract(payload,'$.checkpoint.released_upload_id'),
        json_extract(payload,'$.entity'),json_extract(payload,'$.scope_set_id'),json_extract(payload,'$.inputs.set_id'),
        json_extract(payload,'$.inputs.session_id'),json_extract(payload,'$.inputs.conversation_id'),
        json_extract(payload,'$.inputs.goal_id'),json_extract(payload,'$.inputs.target_goal_id'),
        json_extract(payload,'$.inputs.proposal_id') FROM operations''')
    operations, files, retained_files = set(), set(), set()
    for oid, kind, upload_id, released_id, *owners in rows:
        owned = not scope.isdisjoint(owners)
        if owned:
            operations.add(oid)
        if kind == 'source_import':
            (files if owned else retained_files).update(k for k in (upload_id, released_id) if k)
    files.difference_update(retained_files)
    for file_id in files:
        source_uploads.path_for(file_id)
    delete_ids(con, 'operations', operations)
    return operations, files


def detach(value):
    return {**value, 'set_id': None, 'goal_id': None,
            **({'set_name': '个人安排'} if 'set_name' in value else {})}


def remove_calendar_links(con, sid, goal_ids, allocation_ids):
    def owned(value):
        return value.get('set_id') == sid or value.get('goal_id') in goal_ids

    detached_events, detached, retired = set(), set(), set()
    for event in storage.all_records(con, 'events'):
        if owned(event):
            storage.put(con, 'events', detach(event))
            detached_events.add(event['id'])
    detached.update(detached_events)
    for table in ('reminders', 'reminder_deliveries'):
        remove = set()
        for item in storage.all_records(con, table):
            if item.get('kind') == 'event' and item.get('source_id') in detached_events:
                storage.put(con, table, detach(item))
                detached.add(item['id'])
            elif owned(item) or item.get('reminder_id') in retired or item.get('source_id') in allocation_ids:
                remove.add(item['id'])
        delete_ids(con, table, remove)
        retired.update(remove)
    return detached, retired


def clear_settings(con, sid, goals, sessions, timers):
    keys = [prefix + key for prefix, ids in (('chat.goal.', goals), ('clock_retry_after:', goals), ('focus.statistics.start:', goals),
            ('chat.summary.', sessions), ('chat_visibility:', sessions)) for key in ids]
    con.executemany('DELETE FROM app_settings WHERE key=?', ((key,) for key in keys))
    if storage.setting(con, 'active_focus_id') in timers:
        storage.set_setting(con, 'active_focus_id', None)
    if storage.setting(con, 'active_goal_id') in goals:
        next_goal = con.execute('''SELECT g.public_id FROM goals g JOIN study_sets s ON s.id=g.study_set_id
            WHERE json_extract(s.payload,'$.archived')=0 ORDER BY g.id DESC LIMIT 1''').fetchone()
        storage.set_setting(con, 'active_goal_id', next_goal[0] if next_goal else None)
    pending = storage.setting(con, calendar_times.QUEUE, {})
    if not goals.isdisjoint(pending):
        storage.set_setting(con, calendar_times.QUEUE, {k:v for k,v in pending.items() if k not in goals})
    budgets = storage.setting(con, 'chat.shared_budgets', [])
    kept = []
    for group in budgets:
        if group.get('set_id') == sid:
            continue
        members = [gid for gid in group['goal_ids'] if gid not in goals]
        if members == group['goal_ids']:
            kept.append(group)
        elif len(members) >= 2:
            kept.append({**group, 'goal_ids': members,
                         'priorities': [p for p in group['priorities'] if p['goal_id'] in members]})
    if kept != budgets:
        storage.set_setting(con, 'chat.shared_budgets', kept)
    journal = storage.setting(con, chat_migration.KEY)
    if journal:
        changes = [entry for entry in journal['changes'] if entry['key'] not in keys]
        skipped = [entry for entry in journal['skipped'] if entry['session_id'] not in sessions]
        if changes != journal['changes'] or skipped != journal['skipped']:
            storage.set_setting(con, chat_migration.KEY, {**journal, 'changes': changes, 'skipped': skipped})


def refers_to(value, scope, key=''):
    if isinstance(value, dict):
        return any(refers_to(child, scope, name) for name, child in value.items())
    if isinstance(value, list):
        return any(refers_to(child, scope, key) for child in value)
    return isinstance(value, str) and value in scope and (key in ('id', 'entity') or key.endswith(('_id', '_ids')))


def clear_receipts(con, scope, detached):
    # A hash-only receipt prevents a delayed retry of a create from recreating content.
    for (raw,) in con.execute('SELECT payload FROM receipts'):
        receipt = json.loads(raw)
        if 'body_hash' in receipt:
            if receipt.get('goal_id') in scope:
                storage.put(con, 'receipts', {**receipt, 'goal_id': None})
            continue
        if receipt.get('removed'):
            continue
        value = mutation_receipts.result(receipt)
        if not refers_to(value, scope):
            continue
        keep = {key:receipt[key] for key in ('id', 'input_hash', 'created_at')}
        if isinstance(value, dict) and isinstance(value.get('id'), str) and value['id'] in detached:
            storage.put(con, 'receipts', mutation_receipts.encode({**keep, 'result': detach(value)}))
        else:
            storage.put(con, 'receipts', {**keep, 'removed': True})


def begin(con, sid, expected):
    if deletion := storage.setting(con, PENDING + sid):
        workflow.revision(deletion['set'], expected)
        return dict(id=sid, deleted=True)
    item = storage.get(con, 'study_sets', sid)
    workflow.revision(item, expected)
    if not item['archived']:
        raise HTTPException(409, '请先归档学习集，再彻底删除')
    con.execute('PRAGMA secure_delete=ON')

    states = dict(con.execute('SELECT public_id,payload FROM goals WHERE study_set_id=?', (sid,)))
    states.update(consolidation_sources(con, sid))
    goals = set(states)
    tasks, allocations = set(), set()
    for raw in states.values():
        state = json.loads(raw)
        for ledger in (state, *state.get('versions', [])):
            tasks.update(t['id'] for t in ledger.get('tasks', []))
            allocations.update(a['id'] for a in ledger.get('allocations', []))
    scope = {sid, *goals, *tasks, *allocations}
    proposals = con.execute('''SELECT json_extract(p.value,'$.id') FROM sessions s,
        json_each(s.payload,'$.learning_proposals') p WHERE json_extract(s.payload,'$.set_id')=?''', (sid,))
    scope.update(pid for pid, in proposals if pid)
    removed = {table: {key for key, in con.execute(
        f"DELETE FROM {table} WHERE json_extract(payload,'$.set_id')=? RETURNING id", (sid,))}
        for table in SET_TABLES}
    sessions = removed['sessions']
    scope.update(*removed.values())
    timers = {item['id'] for item in storage.all_records(con, 'focus_sessions')
              if item.get('set_id') == sid or item.get('goal_id') in goals or item.get('task_id') in tasks}
    delete_ids(con, 'focus_sessions', timers)
    scope.update(timers)
    operations, files = remove_operations(con, scope)
    detached, retired = remove_calendar_links(con, sid, goals, allocations)
    clear_receipts(con, scope | operations | retired, detached)
    con.execute('DELETE FROM goals WHERE study_set_id=?', (sid,))
    con.execute('DELETE FROM study_sets WHERE id=?', (sid,))
    clear_settings(con, sid, goals, sessions, timers)
    storage.set_setting(con, 'calendar_revision', storage.setting(con, 'calendar_revision', 1) + 1)

    # Keep just the archived card and cleanup identifiers across a crash or a failed unlink.
    card = {k:item.get(k) for k in ('id', 'name', 'archived', 'revision', 'created_at', 'archived_at', 'last_visited_at')}
    card.update(subject='', description='', deletion_pending=True)
    storage.set_setting(con, PENDING + sid, dict(set=card, files=sorted(files), sessions=sorted(sessions), operations=sorted(operations)))
    return dict(id=sid, deleted=True)


def finish(sid):
    with db.atomic() as con:
        deletion = storage.setting(con, PENDING + sid)
        if not deletion:
            return
        try:
            for file_id in deletion['files']:
                source_uploads.path_for(file_id).unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            raise HTTPException(503, '资料暂存文件暂时无法清理，可能仍被占用。请稍后重试彻底删除。') from exc
        try:
            diagnostics.remove_learning_scope(deletion['sessions'], deletion['operations'])
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise HTTPException(503, '诊断副本暂时无法清理，请稍后重试彻底删除。') from exc
        con.execute('PRAGMA secure_delete=ON')
        con.execute('DELETE FROM app_settings WHERE key=?', (PENDING + sid,))
        storage.set_setting(con, 'directory_revision', storage.setting(con, 'directory_revision', 1) + 1)
