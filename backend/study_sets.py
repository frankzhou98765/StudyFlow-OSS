"""Study set views and reversible archive operations over the existing JSON store."""
from . import db, storage, scheduling


def view(con, item, states=None):
    states = scheduling.goals(con) if states is None else states
    owned = [s for s in states if s['goal']['study_set_id'] == item['id']]
    tasks = [t for s in owned for t in s['tasks']]
    done = sum(t['status'] == 'done' for t in tasks)
    primary = next((s for s in owned if s['goal']['id'] == item.get('primary_goal_id')), None)
    primary = primary or (owned[-1] if owned else None)
    return dict(
        item, updated_at=item.get('updated_at'), last_visited_at=item.get('last_visited_at'),
        archived_at=item.get('archived_at'), official_goal_id=primary['goal']['id'] if primary else None, primary_goal_id=primary['goal']['id'] if primary else None,
        primary_goal_title=primary['goal']['title'] if primary else None,
        goal_count=len(owned), task_count=len(tasks), completed_count=done,
        progress_percent=round(done / len(tasks) * 100) if tasks else None,
        last_studied_at=max((c['date'] for s in owned for c in s['checkins']), default=None),
    )


def edit(con, sid, value):
    from .workflow import revision, message_delivery
    from fastapi import HTTPException
    item = storage.get(con, 'study_sets', sid)
    revision(item, value.expected_revision)
    changes = value.model_dump(exclude_unset=True, exclude={'expected_revision'})
    if changes.get('primary_goal_id'):
        from .plan_directory import official
        if changes['primary_goal_id'] != official(con,sid):
            raise HTTPException(422, '学习集已有固定的正式计划')
    changes.pop('primary_goal_id', None)
    if changes.get('archived') is None:
        changes.pop('archived', None)
    archive_changed = 'archived' in changes and changes['archived'] != item['archived']
    if archive_changed:
        states = [s for s in scheduling.goals(con) if s['goal']['study_set_id'] == sid]
        # Restoring a legacy archive also pauses any previously hidden schedule.
        for state in states:
            state['goal']['participates'] = False
            state['revision'] += 1
            db.goal_save(con, state)
        item['archived_at'] = storage.now() if changes['archived'] else None
        if changes['archived']:
            entities = {s['goal']['id'] for s in states}
            entities.add(sid)
            entities.update(s['id'] for s in storage.all_records(con, 'sessions') if s['set_id'] == sid)
            for op in storage.all_records(con, 'operations'):
                if op['entity'] in entities and op['status'] in ('queued', 'running'):
                    op.update(status='cancelled', revision=op['revision']+1, finished_at=storage.now())
                    storage.put(con, 'operations', op)
                    message_delivery(con, op, 'cancelled')
        storage.set_setting(con, 'calendar_revision', storage.setting(con, 'calendar_revision', 1)+1)
    item.update(changes, updated_at=storage.now(), revision=item['revision']+1)
    storage.put(con, 'study_sets', item)
    return view(con, item)
