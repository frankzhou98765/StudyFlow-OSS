"""Small account-local projections for navigation, derived from the canonical goals."""
import json

from fastapi import HTTPException

from . import storage


def initialize(con):
    exists = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='navigation_goals'"
    if con.execute(exists).fetchone():
        return
    con.execute('BEGIN IMMEDIATE')
    try:
        if not con.execute(exists).fetchone():
            _install(con)
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _install(con):
    con.execute('''CREATE TABLE navigation_goals(
        ordinal INTEGER PRIMARY KEY, goal_id TEXT UNIQUE, set_id TEXT, goal TEXT,
        revision INTEGER, task_count INTEGER, done INTEGER, last_studied_at TEXT)''')
    con.execute('CREATE INDEX navigation_set ON navigation_goals(set_id,ordinal)')
    fields = "id,public_id,study_set_id,json_extract(payload,'$.goal'),json_extract(payload,'$.revision'),json_array_length(payload,'$.tasks')"
    columns = 'ordinal,goal_id,set_id,goal,revision,task_count'
    con.execute(f'INSERT INTO navigation_goals({columns}) SELECT {fields} FROM goals')
    storage.set_setting(con, 'directory_revision', 1)
    bump = "UPDATE app_settings SET value=CAST(value AS INTEGER)+1 WHERE key='directory_revision';"
    for table, changed in [('study_sets', "json_remove(OLD.payload,'$.last_visited_at') IS NOT json_remove(NEW.payload,'$.last_visited_at')"),
                           ('navigation_goals', 'OLD.goal IS NOT NEW.goal OR OLD.set_id IS NOT NEW.set_id OR OLD.goal_id IS NOT NEW.goal_id')]:
        for event in ('INSERT', 'DELETE', 'UPDATE'):
            condition = f' WHEN {changed}' if event == 'UPDATE' else ''
            watched = ' OF goal,set_id,goal_id' if table=='navigation_goals' and event=='UPDATE' else ''
            con.execute(f'CREATE TRIGGER directory_{table}_{event} AFTER {event}{watched} ON {table}{condition} BEGIN {bump} END')
    for event in ('INSERT', 'UPDATE'):
        # A legacy writer can change task status without changing the public revision.
        # Invalidate statistics even then. Navigation metadata remains independent.
        con.execute(f'''CREATE TRIGGER navigation_goal_{event} AFTER {event} ON goals BEGIN
            INSERT INTO navigation_goals({columns}) SELECT {fields} FROM goals WHERE id=NEW.id
            ON CONFLICT(ordinal) DO UPDATE SET goal_id=excluded.goal_id,set_id=excluded.set_id,
                goal=excluded.goal,revision=excluded.revision,task_count=excluded.task_count,done=NULL,last_studied_at=NULL;
            END''')
    con.execute('''CREATE TRIGGER navigation_goal_delete AFTER DELETE ON goals BEGIN
        DELETE FROM navigation_goals WHERE ordinal=OLD.id; END''')


def revision(con):
    return str(storage.setting(con, 'directory_revision'))

# Historical sets used primary_goal_id. Resolve it only within its own set.
FORMAL_ID = """COALESCE(
    (SELECT n.goal_id FROM navigation_goals n WHERE n.set_id=s.id
     AND n.goal_id=COALESCE(json_extract(s.payload,'$.official_goal_id'),json_extract(s.payload,'$.primary_goal_id'))),
    (SELECT n.goal_id FROM navigation_goals n WHERE n.set_id=s.id ORDER BY n.ordinal DESC LIMIT 1))"""


def official(con, sid):
    row = con.execute(f'SELECT {FORMAL_ID} FROM study_sets s WHERE s.id=?', (sid,)).fetchone()
    if not row:
        raise HTTPException(404, '学习集不存在')
    return row[0]


def plan_link(con, sid, gid=None, tid=None):
    formal = official(con, sid)
    if not formal:
        raise HTTPException(404, '学习集还没有学习计划')
    if gid and gid != formal:
        tables = con.execute("SELECT 1 FROM sqlite_master WHERE name='plan_consolidation_sources'").fetchone()
        if not tables or not con.execute('SELECT 1 FROM plan_consolidation_sources WHERE study_set_id=? AND source_goal_id=? AND official_goal_id=?',
                                        (sid, gid, formal)).fetchone():
            raise HTTPException(404, '找不到这份计划与当前学习集的关联')
        if tid:
            row = con.execute('SELECT official_task_id FROM plan_consolidation_tasks WHERE source_goal_id=? AND source_task_id=?',
                              (gid, tid)).fetchone()
            if not row:raise HTTPException(404, '原计划没有这项任务')
            if not row[0]:raise HTTPException(409, '这项任务的归并有待核对，原记录已保留')
            tid = row[0]
    if tid and not con.execute("""SELECT 1 FROM goals g,json_each(g.payload,'$.tasks') t
                                  WHERE g.public_id=? AND json_extract(t.value,'$.id')=?""", (formal,tid)).fetchone():
        raise HTTPException(404, '正式计划没有这项任务')
    return dict(study_set_id=sid, goal_id=formal, task_id=tid, alias=bool(gid and gid!=formal))

def summaries(con, set_id=None):
    args = (set_id,) if set_id is not None else ()
    missing = con.execute('SELECT ordinal FROM navigation_goals WHERE done IS NULL'
                          + (' AND set_id=?' if args else ''), args).fetchall()
    for (ordinal,) in missing:
        con.execute('''UPDATE navigation_goals SET (done,last_studied_at)=(
            SELECT (SELECT COUNT(*) FROM json_each(g.payload,'$.tasks') WHERE json_extract(value,'$.status')='done'),
                   (SELECT MAX(json_extract(value,'$.date')) FROM json_each(g.payload,'$.checkins'))
            FROM goals g WHERE g.id=?) WHERE ordinal=?''', (ordinal, ordinal))
    rows = con.execute(f'''SELECT n.goal,n.revision,n.task_count,n.done,n.last_studied_at FROM navigation_goals n
                        JOIN study_sets s ON s.id=n.set_id WHERE n.goal_id={FORMAL_ID}'''
                       + (' AND n.set_id=?' if args else '') + ' ORDER BY n.ordinal', args)
    return [dict(json.loads(goal), revision=version, task_count=total, done=done, last_studied_at=last)
            for goal, version, total, done, last in rows]


def set_revision(con, sid):
    item = storage.get(con, 'study_sets', sid)
    primary = con.execute('''SELECT goal_id,revision,task_count FROM navigation_goals WHERE set_id=?
        ORDER BY goal_id=? DESC,ordinal DESC LIMIT 1''', (sid, item.get('official_goal_id') or item.get('primary_goal_id'))).fetchone()
    return dict(study_set_id=sid, archived=item['archived'], official_goal_id=primary[0] if primary else None, primary_goal_id=primary[0] if primary else None,
                primary_revision=primary[1] if primary else None, primary_task_count=primary[2] if primary else 0,
                directory_revision=revision(con))


def goal_revision(con, gid, sid, *, require_active=False):
    row = con.execute('SELECT set_id,revision,task_count FROM navigation_goals WHERE goal_id=?', (gid,)).fetchone()
    if not row or (sid is not None and row[0] != sid):
        raise HTTPException(404, '目标不属于当前学习集，或已移除。')
    group=set_revision(con,row[0])
    if require_active and group['archived']:
        raise HTTPException(403, '这个学习集已归档')
    return dict(goal_id=gid, revision=row[1], task_count=row[2], **group)
