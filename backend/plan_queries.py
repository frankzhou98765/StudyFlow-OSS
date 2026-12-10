"""Rebuildable task queries; goal JSON remains the only learning ledger.

The cache is local to the current SQLite connection/account. Source writes
invalidate it in the same transaction, including writes through legacy tools.
This module never generates content or changes tasks, notes or learning facts.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, timedelta
import json
import sqlite3
import unicodedata
from pydantic_core import to_json
from fastapi import HTTPException
from . import db, plan_directory, storage

FORMAT = 6
VERSION_FIELDS = ('id', 'number', 'created_at', 'reason', 'daily_minutes', 'end_date', 'parent_version_id')


def initialize(con):
    con.execute('CREATE TABLE IF NOT EXISTS plan_query_headers(goal_id TEXT PRIMARY KEY,format INTEGER NOT NULL,payload TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS plan_query_tasks(goal_id TEXT NOT NULL,task_id TEXT NOT NULL,ordinal INTEGER NOT NULL,date TEXT NOT NULL,module_id TEXT NOT NULL,stage_id TEXT NOT NULL,status TEXT NOT NULL,search_text TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(goal_id,task_id))')
    con.execute('CREATE TABLE IF NOT EXISTS plan_query_allocations(goal_id TEXT NOT NULL,allocation_id TEXT NOT NULL,task_id TEXT NOT NULL,date TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(goal_id,allocation_id))')
    con.execute('CREATE TABLE IF NOT EXISTS plan_query_last_checkins(goal_id TEXT NOT NULL,task_id TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(goal_id,task_id))')
    for name, fields in (('module', 'module_id,ordinal'), ('stage', 'stage_id,ordinal'), ('status', 'status,ordinal'), ('order', 'ordinal')):
        con.execute(f'CREATE INDEX IF NOT EXISTS plan_query_tasks_{name} ON plan_query_tasks(goal_id,{fields})')
    con.execute('CREATE INDEX IF NOT EXISTS plan_query_allocation_dates ON plan_query_allocations(goal_id,date,task_id)')
    con.execute('CREATE INDEX IF NOT EXISTS plan_query_allocation_tasks ON plan_query_allocations(goal_id,task_id,ordinal)')
    for event in ('UPDATE OF payload,public_id', 'DELETE'):
        name = 'update' if event.startswith('UPDATE') else 'delete'
        trigger=f'plan_query_invalidate_{name}_v4'
        if con.execute('SELECT 1 FROM sqlite_master WHERE type=\'trigger\' AND name=?',(trigger,)).fetchone():continue
        con.execute(f'DROP TRIGGER IF EXISTS plan_query_invalidate_{name}')
        con.execute(f'''CREATE TRIGGER IF NOT EXISTS {trigger} AFTER {event} ON goals
            WHEN NOT EXISTS(SELECT 1 FROM app_settings WHERE key='plan_query_incremental' AND value=json_quote(OLD.public_id)) BEGIN
            DELETE FROM plan_query_tasks WHERE goal_id=OLD.public_id;
            DELETE FROM plan_query_allocations WHERE goal_id=OLD.public_id;
            DELETE FROM plan_query_last_checkins WHERE goal_id=OLD.public_id;
            DELETE FROM plan_query_headers WHERE goal_id=OLD.public_id;
        END''')


def folded(value):
    return unicodedata.normalize('NFKC', str(value or '')).casefold()


def stage_id(task, stages, stage_ids):
    if task.get('phase_id'):
        return task['phase_id'] if task['phase_id'] in stage_ids else 'unclassified'
    phase = task.get('phase', 0)
    return stages[phase - 1]['id'] if isinstance(phase, int) and 0 < phase <= len(stages) else 'unclassified'


def counts(tasks):
    statuses = Counter(t['status'] for t in tasks)
    return dict(**({'unestimated':sum(t.get('estimate_known') is False for t in tasks)} if any(t.get('estimate_known') is False for t in tasks) else {}),total=len(tasks), done=statuses['done'], partial=statuses['partial'], pending=statuses['pending'],
                minutes=sum(t['minutes'] for t in tasks), actual_minutes=sum(t['actual_minutes'] for t in tasks))


def plan_coverage(state):
    """Compare actual allocations and preserved learning dates with the goal calendar."""
    from . import availability, planning_ranges
    goal = state['goal']
    route = state.get('learning_proposal') or {}
    if route.get('undated_route') or not (goal.get('start_date') and goal.get('end_date')):
        return None
    start, end = map(date.fromisoformat, (goal['start_date'], goal['end_date']))
    # V2 schedules are stored in allocations. An unallocated task may still
    # retain its historical task.date, but is absent from the daily calendar.
    dated = state
    if state.get('planning_version') == 2:
        assigned = {row['task_id'] for row in state.get('allocations', [])}
        dated = {**state, 'tasks': [task for task in state.get('tasks', []) if task['id'] in assigned]}
    dates = planning_ranges.scheduled_dates(dated)
    covered = planning_ranges.covered_dates(dated) | dates | set(route.get('excluded_dates', []))
    pattern = {**route.get('goal', {}), **goal}
    if 'weekdays' not in pattern and (goal.get('summary') or {}).get('available_weekdays') is not None:
        pattern['weekdays'] = goal['summary']['available_weekdays']
    months = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        stamp = str(day)
        month = stamp[:7]
        row = months.setdefault(month, dict(month=month, scheduled_days=0, missing_days=0, unknown_days=0,
                                            first_missing=None, last_missing=None))
        if stamp in dates:
            row['scheduled_days'] += 1
        elif stamp not in covered:
            study = availability.is_study(pattern, day)
            if study is None:
                row['unknown_days'] += 1
            elif study and availability.daily(pattern, day) != 0:
                row['missing_days'] += 1
                row['first_missing'] = row['first_missing'] or stamp
                row['last_missing'] = stamp
    return dict(start=str(start), end=str(end), first_scheduled=min(dates, default=None),
                last_scheduled=max(dates, default=None), months=list(months.values()))


def rebuild(con, gid):
    initialize(con)
    state = db.goal_read(con, gid)
    tasks, stages, modules = state['tasks'], state.get('stages', []), state.get('modules', [])
    catalog = state.get('course_catalog') or {}
    nodes = {n['id']: n for n in catalog.get('nodes', [])}
    requirements = {r['id']: r for r in catalog.get('requirements', [])}
    by_node, module_tasks, stage_tasks = defaultdict(list), defaultdict(list), defaultdict(list)
    for requirement in requirements.values():
        by_node[requirement.get('node_id')].append(requirement)
    node_paths = {}
    def node_path(nid):
        if nid not in node_paths:
            seen, names, current = set(), [], nid
            while current in nodes and current not in seen:
                seen.add(current); names.append(nodes[current].get('name', '')); current = nodes[current].get('parent_id')
            node_paths[nid] = ' '.join(reversed(names))
        return node_paths[nid]
    module_names = {m['id']: m['name'] for m in modules}
    stage_names = {s['id']: s['name'] for s in stages}
    rows = []
    for ordinal, task in enumerate(tasks):
        mid, sid = task.get('module_id') or '', stage_id(task, stages, stage_names)
        module_tasks[mid].append(task); stage_tasks[sid].append(task)
        related = by_node.get(task.get('course_node_id'), []) + [requirements[rid] for rid in task.get('requirement_ids', []) if rid in requirements]
        context = [task.get('title'), task.get('description'), task.get('learning_topic'), module_names.get(mid), stage_names.get(sid), node_path(task.get('course_node_id'))]
        context += [str(r.get(k, '')) for r in related for k in ('title', 'content', 'quote')]
        rows.append((gid, task['id'], ordinal, task.get('date') or '', mid, sid, task['status'], folded(' '.join(str(x or '') for x in context)), to_json(task).decode('utf-8')))
    ids = {t['id'] for t in tasks}
    allocations = state.get('allocations', [])
    if any(a['task_id'] not in ids for a in allocations):
        raise ValueError('计划存在无法关联的日期安排，请先检查原计划')
    dates = sorted({a['date'] for a in allocations} | ({t['date'] for t in tasks if t.get('date')} if state.get('planning_version') != 2 else set()))
    header = {k: deepcopy(state[k]) for k in ('goal', 'revision', 'active_version_id', 'planning_version', 'stages', 'modules', 'learning_proposal', 'proposal_origin','planning_windows','learning_calendar') if k in state}
    if state.get('outline_ref'):
        header['outline_ref']={k:deepcopy(state['outline_ref'][k]) for k in ('planning_scope','target_context') if k in state['outline_ref']}
    if state.get('learning_proposal'):
        header['learning_proposal']={k:deepcopy(v) for k,v in state['learning_proposal'].items() if k not in ('days','recurring')}
    header['stages']=[{k:deepcopy(s[k]) for k in ('id','name','module_id','scheduled_start_date','scheduled_end_date') if k in s} for s in stages]
    header.update(versions=[{k: deepcopy(v[k]) for k in VERSION_FIELDS if k in v} for v in state.get('versions', [])],
                  stats=counts(tasks), module_stats={k: counts(v) for k, v in module_tasks.items()},
                  stage_stats={k:{name:value for name,value in counts(v).items() if name in ('total','done','minutes')} for k,v in stage_tasks.items()}, available_dates=dates,plan_coverage=plan_coverage(state),
                  has_course_catalog=bool(catalog), course_nodes=[{k: deepcopy(n[k]) for k in ('id', 'parent_id', 'kind', 'name', 'module_id', 'order') if k in n} for n in nodes.values()],
                  last_studied_at=max((c['date'] for c in state.get('checkins', [])), default=None))
    header['_permissive_json']=bool(con.execute("SELECT instr(payload,'NaN') OR instr(payload,'Infinity') OR instr(payload,?) FROM goals WHERE public_id=?",('\\ud',gid)).fetchone()[0])
    for table in ('plan_query_tasks', 'plan_query_allocations', 'plan_query_headers','plan_query_last_checkins'):
        con.execute(f'DELETE FROM {table} WHERE goal_id=?', (gid,))
    con.execute('INSERT INTO plan_query_headers VALUES (?,?,?)', (gid, FORMAT, to_json(header).decode('utf-8')))
    con.executemany('INSERT INTO plan_query_tasks VALUES (?,?,?,?,?,?,?,?,?)', rows)
    con.executemany('INSERT INTO plan_query_allocations VALUES (?,?,?,?,?,?)', [(gid, a['id'], a['task_id'], a['date'], i, to_json(a).decode('utf-8')) for i, a in enumerate(allocations)])
    last={c['task_id']:c for c in state.get('checkins',[]) if c.get('task_id') in ids}
    con.executemany('INSERT INTO plan_query_last_checkins VALUES (?,?,?)',[(gid,tid,to_json(c).decode('utf-8')) for tid,c in last.items()])
    return header


goal_summaries = plan_directory.summaries


def set_view(item, summaries):
    owned = [g for g in summaries if g['study_set_id']==item['id']]
    total, done = sum(g['task_count'] for g in owned), sum(g['done'] for g in owned)
    primary = next((g for g in owned if g['id']==item.get('primary_goal_id')), None) or (owned[-1] if owned else None)
    return dict(item,updated_at=item.get('updated_at'),last_visited_at=item.get('last_visited_at'),archived_at=item.get('archived_at'),
                official_goal_id=primary['id'] if primary else None,primary_goal_id=primary['id'] if primary else None,primary_goal_title=primary['title'] if primary else None,
                goal_count=len(owned),task_count=total,completed_count=done,progress_percent=round(done/total*100) if total else None,
                last_studied_at=max((g['last_studied_at'] for g in owned if g['last_studied_at']),default=None))


def overview(con, gid):
    initialize(con)
    if not con.execute('SELECT 1 FROM goals WHERE public_id=?', (gid,)).fetchone():
        raise HTTPException(404, '学习目标不存在')
    row = con.execute('SELECT format,payload FROM plan_query_headers WHERE goal_id=?', (gid,)).fetchone()
    return json.loads(row[1]) if row and row[0] == FORMAT else rebuild(con, gid)


def public_overview(con, gid):
    from .planner import today
    from .llm import mode
    header = overview(con,gid)
    day = today().isoformat()
    phase = None
    if day in header['available_dates']:
        if header.get('planning_version') == 2:
            query = """SELECT json_extract(t.payload,'$.phase') FROM plan_query_allocations a
                       JOIN plan_query_tasks t ON t.goal_id=a.goal_id AND t.task_id=a.task_id
                       WHERE a.goal_id=? AND a.date=? ORDER BY a.ordinal LIMIT 1"""
        else:
            query = """SELECT json_extract(payload,'$.phase') FROM plan_query_tasks
                       WHERE goal_id=? AND date=? ORDER BY ordinal LIMIT 1"""
        row = con.execute(query,(gid,day)).fetchone()
        phase = row[0] if row else None
    return dict({k:v for k,v in header.items() if not k.startswith('_')},today=day,mode=mode(),today_task_phase=phase)


def task_detail(con,gid,tid,*,history=False):
    result=tasks(con,gid,task_id=tid,limit=1)
    if not result['items']:raise HTTPException(404,'任务不属于该目标')
    row=con.execute('SELECT payload FROM plan_query_last_checkins WHERE goal_id=? AND task_id=?',(gid,tid)).fetchone()
    detail=dict(task=result['items'][0],allocations=result['allocations'],goal_revision=result['goal_revision'],last_checkin=json.loads(row[0]) if row else None)
    if history:
        from .task_records import reported_checkin
        rows=con.execute("SELECT c.value FROM goals g,json_each(g.payload,'$.checkins') c WHERE g.public_id=? AND json_extract(c.value,'$.task_id')=? ORDER BY CAST(c.key AS INTEGER) DESC",(gid,tid))
        detail['checkins']=[reported_checkin(json.loads(r[0])) for r in rows]
    return detail


def append_checkin(con,gid,tid,expected_revision,status,actual_minutes,checkin,*,public_fields=None):
    """One canonical JSON document and its disposable cache change atomically."""
    if not con.in_transaction:raise ValueError('学习记录必须在写事务内更新')
    con.execute('SAVEPOINT append_learning_record')
    try:
        result=_append_checkin(con,gid,tid,expected_revision,status,actual_minutes,checkin,public_fields=public_fields)
        con.execute('RELEASE append_learning_record')
        return result
    except BaseException:
        con.execute('ROLLBACK TO append_learning_record')
        con.execute('RELEASE append_learning_record')
        raise


def _append_checkin(con,gid,tid,expected_revision,status,actual_minutes,checkin,*,public_fields=None):
    from . import workflow
    header=overview(con,gid);workflow.revision(header,expected_revision)
    if public_fields is not None and (len(header['versions'])+2>con.getlimit(sqlite3.SQLITE_LIMIT_FUNCTION_ARG) or len(header['versions'])+10>con.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)):
        public_fields=None # Long legacy histories retain the ordinary reader.
    row=con.execute('SELECT ordinal,payload FROM plan_query_tasks WHERE goal_id=? AND task_id=?',(gid,tid)).fetchone()
    if not row:raise HTTPException(404,'任务不属于当前目标')
    ordinal,encoded=row;old=json.loads(encoded);task={**old,'status':status,'actual_minutes':actual_minutes}
    from .planner import today
    if old.get('rollover_conflict') or old.get('date') and old['date']<str(today()):
        storage.set_setting(con,'rollover_sweep',None)
    if status=='done':task.pop('rollover_conflict',None)
    if checkin['task_id']!=tid:raise ValueError('学习记录须对应本任务')
    # SQLite JSON1 normalizes non-finite values and cannot round-trip lone
    # surrogates. Rare permissive legacy documents retain the original writer.
    if header.get('_permissive_json'):
        state=db.goal_read(con,gid);state['tasks'][ordinal]=task
        state['checkins'].append(checkin);state['revision']=expected_revision+1
        db.goal_save(con,state)
        return task,rebuild(con,gid)
    guard='plan_query_incremental'
    if con.execute('SELECT 1 FROM app_settings WHERE key=?',(guard,)).fetchone():raise ValueError('学习缓存更新事务已占用')
    storage.set_setting(con,guard,gid)
    try:
        sql="UPDATE goals SET payload=json_set(payload,?,json(?),'$.checkins[#]',json(?),'$.revision',?) WHERE public_id=?"
        params=[f'$.tasks[{ordinal}]',to_json(task).decode('utf-8'),to_json(checkin).decode('utf-8'),expected_revision+1,gid]
        if public_fields is not None:
            paths=['$.drafts',*[f'$.versions[{i}].tasks' for i in range(len(header['versions']))]]
            sql+=" RETURNING json_set(json_remove(payload,"+','.join('?' for _ in paths)+"),'$.mode',?,'$.today',?)"
            cursor=con.execute(sql,[*params,*paths,public_fields['mode'],public_fields['today']]);row=cursor.fetchone()
            public_json=row[0] if row else None;cursor.close();changed=int(row is not None)
        else:changed=con.execute(sql,params).rowcount
        if changed!=1:raise HTTPException(404,'学习目标不存在')
        con.execute('UPDATE plan_query_tasks SET status=?,payload=? WHERE goal_id=? AND task_id=?',(status,to_json(task).decode('utf-8'),gid,tid))
        con.execute('INSERT INTO plan_query_last_checkins VALUES (?,?,?) ON CONFLICT(goal_id,task_id) DO UPDATE SET payload=excluded.payload',(gid,tid,to_json(checkin).decode('utf-8')))
        def update_counts(counts):
            counts[old['status']]-=1;counts[status]+=1
            if 'actual_minutes' in counts:counts['actual_minutes']+=actual_minutes-old['actual_minutes']
        update_counts(header['stats'])
        mid=old.get('module_id') or ''
        if mid in header['module_stats']:update_counts(header['module_stats'][mid])
        sid=stage_id(old,header['stages'],{s['id']:s['name'] for s in header['stages']})
        if sid in header['stage_stats']:
            header['stage_stats'][sid]['done']+=int(status=='done')-int(old['status']=='done')
        header['revision']=expected_revision+1
        header['last_studied_at']=max(header.get('last_studied_at') or '',checkin['date'])
        con.execute('UPDATE navigation_goals SET done=?,last_studied_at=? WHERE goal_id=?',
                    (header['stats']['done'],header['last_studied_at'],gid))
        con.execute('UPDATE plan_query_headers SET payload=? WHERE goal_id=?',(to_json(header).decode('utf-8'),gid))
        if public_fields is not None:header['_public_json']=public_json
    finally:con.execute('DELETE FROM app_settings WHERE key=?',(guard,))
    return task,header


def stage_detail(con,gid,sid):
    header=overview(con,gid)
    row=con.execute("SELECT s.value FROM goals g,json_each(g.payload,'$.stages') s WHERE g.public_id=? AND json_extract(s.value,'$.id')=?",(gid,sid)).fetchone()
    if not row:raise HTTPException(404,'阶段不属于该目标')
    return dict(stage=json.loads(row[0]),goal_revision=header['revision'])


def tasks(con, gid, *, start=None, end=None, module_id=None, stage=None, status='all', q='', offset=0, limit=100, task_id=None, expected_revision=None):
    if not 1 <= limit <= 200 or offset < 0:
        raise ValueError('任务读取范围无效')
    if status not in ('all', 'pending', 'partial', 'done', 'unfinished'):
        raise ValueError('任务状态无效')
    for stamp in (start, end):
        if stamp is not None and date.fromisoformat(str(stamp)).isoformat() != str(stamp):raise ValueError('日期无效')
    if start is not None and end is not None and str(end) < str(start):raise ValueError('结束日期不能早于开始日期')
    header = overview(con, gid)
    if expected_revision is not None and expected_revision != header['revision']:
        raise HTTPException(409, '计划或学习进度已变化，请重新读取任务列表')
    where, params = ['t.goal_id=?'], [gid]
    for key, value in (('module_id', module_id), ('stage_id', stage), ('task_id', task_id)):
        if value is not None:where.append('t.'+key+'=?');params.append(value)
    if status == 'unfinished':where.append("t.status!='done'")
    elif status != 'all':where.append('t.status=?');params.append(status)
    if q.strip():
        text = folded(q.strip()).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        where.append("t.search_text LIKE ? ESCAPE '\\'");params.append('%'+text+'%')
    date_where, date_params = [], []
    for op, value in (('>=', start), ('<=', end)):
        if value is not None:date_where.append('a.date'+op+'?');date_params.append(str(value))
    if date_where:
        clause='EXISTS(SELECT 1 FROM plan_query_allocations a WHERE a.goal_id=t.goal_id AND a.task_id=t.task_id AND '+' AND '.join(date_where)+')'
        params += date_params
        if header.get('planning_version') != 2:
            clause+=' OR ('+' AND '.join(x.replace('a.date', 't.date') for x in date_where)+')'
            params += date_params
        where.append('('+clause+')')
    clause = ' AND '.join(where)
    total = con.execute('SELECT COUNT(*) FROM plan_query_tasks t WHERE '+clause, params).fetchone()[0]
    items = [json.loads(r[0]) for r in con.execute('SELECT t.payload FROM plan_query_tasks t WHERE '+clause+' ORDER BY t.ordinal,t.task_id LIMIT ? OFFSET ?', params+[limit, offset])]
    allocations = []
    if items:
        query = 'SELECT a.payload FROM plan_query_allocations a WHERE a.goal_id=? AND a.task_id IN ('+','.join('?' for _ in items)+')'
        args = [gid, *[t['id'] for t in items]]
        if date_where:query += ' AND '+' AND '.join(date_where);args += date_params
        allocations = [json.loads(r[0]) for r in con.execute(query+' ORDER BY a.ordinal,a.allocation_id', args)]
    return dict(items=items, allocations=allocations, total=total, offset=offset, limit=limit,
                next_offset=offset+len(items) if offset+len(items)<total else None, goal_revision=header['revision'])
