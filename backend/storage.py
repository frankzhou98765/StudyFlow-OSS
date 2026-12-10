"""Versioned SQLite expansion. Goal JSON remains the sole task ledger."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from .planner import uid

V2_TABLES = ('study_sets', 'sessions', 'events', 'operations', 'receipts')
TABLES = (*V2_TABLES, 'learning_notes', 'focus_sessions', 'reminders', 'reminder_deliveries', 'requirement_profiles', 'route_drafts', 'research_sources', 'web_cache')
SCHEMA_VERSION = 8

def now():
    return datetime.now(timezone.utc).isoformat()


def require_active_set(con, set_id):
    from fastapi import HTTPException
    item = get(con, 'study_sets', set_id)
    if item['archived']:
        raise HTTPException(409, '学习集已归档，请先恢复后再操作')
    return item

def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)

def get(con, table, key, *, missing_ok=False):
    assert table in TABLES
    row = con.execute(f'SELECT payload FROM {table} WHERE id=?', (key,)).fetchone()
    if row is None:
        if missing_ok:return None
        from fastapi import HTTPException
        raise HTTPException(404, '记录不存在')
    return json.loads(row[0])

def put(con, table, value):
    assert table in TABLES
    con.execute(f'INSERT INTO {table}(id,payload) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload', (value['id'], dumps(value)))
    if table=='operations' and value.get('status')=='queued' and value.get('kind'):
        from .account_queue import mark
        mark(value['kind'])

def all_records(con, table):
    assert table in TABLES
    return [json.loads(row[0]) for row in con.execute(f'SELECT payload FROM {table} ORDER BY rowid')]

def setting(con, key, default=None):
    row = con.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else default

def set_setting(con, key, value):
    con.execute('INSERT INTO app_settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, dumps(value)))

def upgrade(state):
    state.setdefault('schema_version', 2)
    state.setdefault('planning_version', 1)
    state.setdefault('stages', [dict(id=f'legacy-{i}', name=name) for i, name in enumerate(('基础语法', '数据结构', '函数与模块', '综合实践'), 1)])
    if 'allocations' not in state:
        state['allocations'] = [dict(id=uid(), task_id=t['id'], date=t['date'], minutes=t['minutes'], step=t['description'], acceptance=t['description'], order=i, locked=t['status']=='done') for i,t in enumerate(state['tasks']) if t.get('date')]
    return state

def initialize(con, path):
    con.execute('PRAGMA foreign_keys=ON')
    if con.execute('PRAGMA user_version').fetchone()[0] >= 2:
        initialize_focus(con, path)
        initialize_reminders(con, path)
        initialize_requirements(con, path)
        initialize_routes(con, path)
        initialize_research(con, path)
        initialize_notes(con, path)
        return
    # SQLite's backup API includes committed data even when WAL is in use.
    if con.execute('SELECT COUNT(*) FROM goals').fetchone()[0]:
        backup_path = Path(str(path) + '.before-v2.bak')
        if not backup_path.exists():
            with sqlite3.connect(backup_path) as backup:
                con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0] >= 2:
            con.commit()
            initialize_focus(con, path)
            initialize_reminders(con, path)
            initialize_requirements(con, path)
            initialize_routes(con, path)
            initialize_research(con, path)
            initialize_notes(con, path)
            return
        for table in V2_TABLES:
            con.execute(f'CREATE TABLE IF NOT EXISTS {table}(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        con.execute('CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        columns = {r[1] for r in con.execute('PRAGMA table_info(goals)')}
        for name in ('public_id', 'study_set_id'):
            if name not in columns:
                con.execute(f'ALTER TABLE goals ADD COLUMN {name} TEXT')
        con.execute('CREATE UNIQUE INDEX IF NOT EXISTS goal_public_id ON goals(public_id)')
        rows = con.execute('SELECT id,payload FROM goals ORDER BY id').fetchall()
        for row_id, payload in rows:
            state = upgrade(json.loads(payload))
            if len({t['id'] for t in state['tasks']}) != len(state['tasks']):
                raise ValueError('旧目标存在重复任务 ID，迁移已回滚')
            set_id = uid()
            put(con, 'study_sets', dict(id=set_id, name=state['goal']['title'], subject=state['goal']['subject'], description='', color='#4161eb', archived=False, revision=1, created_at=now()))
            state['goal']['study_set_id'] = set_id
            state['goal']['participates'] = row_id == rows[-1][0]
            con.execute('UPDATE goals SET payload=?,public_id=?,study_set_id=? WHERE id=?', (dumps(state), state['goal']['id'], set_id, row_id))
        set_setting(con, 'active_goal_id', json.loads(rows[-1][1])['goal']['id'] if rows else None)
        set_setting(con, 'calendar_revision', 1)
        set_setting(con, 'daily_budget', 60)
        set_setting(con, 'migration', dict(version=2, goals=len(rows), applied_at=now()))
        con.execute('PRAGMA user_version=2')
        con.commit()
    except Exception:
        con.rollback()
        raise
    initialize_focus(con, path)
    initialize_reminders(con, path)
    initialize_requirements(con, path)
    initialize_routes(con, path)
    initialize_research(con, path)
    initialize_notes(con, path)


def initialize_notes(con, path):
    """Append a notes ledger without rewriting goals, sources or learning facts."""
    if con.execute('PRAGMA user_version').fetchone()[0]>=8:return
    backup_path=Path(str(path)+'.before-notes-v8.bak')
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup:con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0]<8:
            con.execute('CREATE TABLE IF NOT EXISTS learning_notes(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            con.execute("CREATE INDEX IF NOT EXISTS notes_set ON learning_notes(json_extract(payload,'$.set_id'))")
            con.execute('PRAGMA user_version=8')
        con.commit()
    except Exception:
        con.rollback();raise


def initialize_research(con, path):
    """Immutable source snapshots and scoped web cache; no prior ledgers change."""
    if con.execute('PRAGMA user_version').fetchone()[0] >= 7: return
    backup_path=Path(str(path)+'.before-research-v7.bak')
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup: con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0]<7:
            for table in ('research_sources','web_cache'):
                con.execute(f'CREATE TABLE IF NOT EXISTS {table}(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            con.execute('PRAGMA user_version=7')
        con.commit()
    except Exception:
        con.rollback();raise


def initialize_routes(con, path):
    """Independent drafts; preserve every prior ledger and back up v5 first."""
    if con.execute('PRAGMA user_version').fetchone()[0] >= 6:
        return
    backup_path = Path(str(path) + '.before-routes-v6.bak')
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup:
            con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0] < 6:
            con.execute('CREATE TABLE IF NOT EXISTS route_drafts(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            con.execute('PRAGMA user_version=6')
        con.commit()
    except Exception:
        con.rollback()
        raise


def initialize_requirements(con, path):
    """Add reviewed requirements in their own ledger, with a committed-data backup."""
    if con.execute('PRAGMA user_version').fetchone()[0] >= 5:
        return
    backup_path = Path(str(path) + '.before-requirements-v5.bak')
    if not backup_path.exists():
        with closing(sqlite3.connect(backup_path)) as backup:
            con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0] < 5:
            con.execute('CREATE TABLE IF NOT EXISTS requirement_profiles(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            con.execute('PRAGMA user_version=5')
        con.commit()
    except Exception:
        con.rollback()
        raise


def initialize_focus(con, path):
    """Add a separate timer ledger; never rewrite existing goal facts."""
    if con.execute('PRAGMA user_version').fetchone()[0] >= 3:
        return
    if con.execute('SELECT COUNT(*) FROM goals').fetchone()[0]:
        backup_path = Path(str(path) + '.before-focus-v3.bak')
        if not backup_path.exists():
            with sqlite3.connect(backup_path) as backup:
                con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0] < 3:
            con.execute('CREATE TABLE IF NOT EXISTS focus_sessions(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            con.execute('PRAGMA user_version=3')
        con.commit()
    except Exception:
        con.rollback()
        raise


def initialize_reminders(con, path):
    """Independent reminder ledgers; preserve all prior facts and settings."""
    if con.execute('PRAGMA user_version').fetchone()[0] >= 4:
        return
    if con.execute('SELECT COUNT(*) FROM goals').fetchone()[0]:
        backup_path = Path(str(path) + '.before-reminders-v4.bak')
        if not backup_path.exists():
            with sqlite3.connect(backup_path) as backup:
                con.backup(backup)
    con.execute('BEGIN IMMEDIATE')
    try:
        if con.execute('PRAGMA user_version').fetchone()[0] < 4:
            for table in ('reminders', 'reminder_deliveries'):
                con.execute(f'CREATE TABLE IF NOT EXISTS {table}(id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            con.execute('PRAGMA user_version=4')
        con.commit()
    except Exception:
        con.rollback()
        raise
