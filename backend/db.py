"""One JSON document per goal in SQLite; atomic updates and retained goal history."""
from contextlib import contextmanager, closing
import json
import os
from pathlib import Path
import sqlite3
from pydantic_core import from_json
from .planner import sample_state
from . import storage
from .data_paths import database

def connect():
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.execute('CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)')
    storage.initialize(con, path)
    from . import plan_directory, task_estimates
    plan_directory.initialize(con)
    task_estimates.upgrade_saved(con)
    return con

@contextmanager
def atomic(*, read_only=False):
    con = connect()
    try:
        con.execute('BEGIN' if read_only else 'BEGIN IMMEDIATE')
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def goal_read(con, goal_id):
    row = con.execute('SELECT payload FROM goals WHERE public_id=?', (goal_id,)).fetchone()
    if row is None:
        from fastapi import HTTPException
        raise HTTPException(404, '学习目标不存在')
    try:return from_json(row[0],cache_strings='keys')
    except ValueError:return json.loads(row[0]) # Preserve legacy permissive JSON edge cases.

def store_goal(con,state):
    if 'expected_completion_date' in state['goal']:
        from .study_subjects import update_schedule_forecast
        update_schedule_forecast(state)
    con.execute('UPDATE goals SET payload=? WHERE public_id=?', (storage.dumps(state), state['goal']['id']))

def new_clock_ids(con,state,*,insert=False):
    from . import calendar_times
    if not (storage.setting(con,calendar_times.KEY) or {}).get('preferences',{}).get('auto_schedule'):return set()
    pending={a['id']:(a['task_id'],a['date'],a['minutes']) for a in state.get('allocations',[])
             if a.get('date') and not a.get('start_time') and not a.get('manual_time')}
    if pending and not insert:
        existing=con.execute("""SELECT a.value FROM goals g,json_each(g.payload,'$.allocations') a
            WHERE g.public_id=? AND COALESCE(json_extract(g.payload,'$.goal.participates'),1)=1""",(state['goal']['id'],))
        for (record,) in existing:
            a=from_json(record)
            if pending.get(a['id'])==(a['task_id'],a['date'],a['minutes']):pending.pop(a['id'])
    return set(pending)

def goal_save(con,state):
    from . import calendar_times
    ids=new_clock_ids(con,state)
    store_goal(con,state)
    calendar_times.on_saved(con,state,ids)

def goal_insert(con, state, set_id=None):
    storage.upgrade(state)
    from . import task_estimates
    task_estimates.repair_goal(state)
    if set_id is None:
        from .planner import uid
        set_id = uid()
        storage.put(con, 'study_sets', dict(id=set_id, name=state['goal']['title'], subject=state['goal']['subject'], description='', color='#4161eb', archived=False, revision=1, created_at=storage.now()))
    else:
        if storage.get(con, 'study_sets', set_id)['archived']:
            raise ValueError('请先恢复归档的学习集')
        if con.execute('SELECT 1 FROM goals WHERE study_set_id=? LIMIT 1',(set_id,)).fetchone():
            from fastapi import HTTPException
            raise HTTPException(409,'这个学习集已有正式计划，请在原计划中预览并确认更新。')
    state['goal'].update(study_set_id=set_id, participates=True)
    # Creating a legacy demo replaces the scheduling selection, not stored data.
    if state.get('planning_version') == 1:
        for (payload,) in con.execute('SELECT payload FROM goals').fetchall():
            old = json.loads(payload)
            old['goal']['participates'] = False
            goal_save(con, old)
        storage.set_setting(con, 'daily_budget', state['goal']['daily_minutes'])
    con.execute('INSERT INTO goals(payload,public_id,study_set_id) VALUES (?,?,?)', (storage.dumps(state), state['goal']['id'], set_id))
    group=storage.get(con,'study_sets',set_id)
    group.update(official_goal_id=state['goal']['id'],primary_goal_id=state['goal']['id'],updated_at=storage.now(),revision=group['revision']+1)
    storage.put(con,'study_sets',group)
    storage.set_setting(con, 'active_goal_id', state['goal']['id'])
    storage.set_setting(con, 'calendar_revision', storage.setting(con,'calendar_revision',1)+1)
    from . import calendar_times
    calendar_times.on_saved(con,state,new_clock_ids(con,state,insert=True))

@contextmanager
def transaction(goal_id=None, writable=False):
    con = connect()
    try:
        con.execute('BEGIN IMMEDIATE')
        active = goal_id or storage.setting(con, 'active_goal_id')
        row = con.execute('SELECT id, payload FROM goals WHERE public_id=?', (active,)).fetchone()
        if row is None:
            if goal_id:
                from fastapi import HTTPException
                raise HTTPException(404, '学习目标不存在')
            state = sample_state()
            goal_insert(con, state)
            row = con.execute('SELECT id,payload FROM goals WHERE public_id=?', (state['goal']['id'],)).fetchone()
        state = json.loads(row[1])
        if writable: storage.require_active_set(con,state['goal']['study_set_id'])
        before_allocations=storage.dumps(state.get('allocations',[]))
        yield state
        if writable and before_allocations!=storage.dumps(state.get('allocations',[])):
            goal_save(con,state)
            storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
        elif writable:store_goal(con,state)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def read():
    with transaction() as state:
        return state

def create(state):
    with atomic() as con:
        goal_insert(con, state)
