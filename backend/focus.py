"""Subject-first timers with optional tasks and explicit learning confirmation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from math import floor
from fastapi import HTTPException
from . import db, storage, focus_associations
from .planner import uid
from .contracts import TimerConfig

BEIJING = timezone(timedelta(hours=8))

DEFAULT_PRESETS = [
    dict(id='quick', name='快速练习', **TimerConfig(mode='timer', color='peach', focus_minutes=10).model_dump()),
    dict(id='standard', name='标准番茄钟', **TimerConfig().model_dump()),
    dict(id='deep', name='深度专注', **TimerConfig(mode='timer', color='leaf', focus_minutes=50).model_dump()),
]


def preferences(con):
    selected = storage.setting(con, 'focus.preferences')
    return dict(config=selected or {**TimerConfig().model_dump(), 'preset_id':'standard'},
                configured=selected is not None,
                presets=DEFAULT_PRESETS + storage.setting(con, 'focus.presets', []))


def save_preferences(con, value):
    config = value.model_dump()
    if value.preset_id:
        preset = next((p for p in preferences(con)['presets'] if p['id'] == value.preset_id), None)
        if not preset or any(config[k] != preset[k] for k in TimerConfig.model_fields):
            raise HTTPException(422, '预设与当前计时配置不符，请重新选用')
    storage.set_setting(con, 'focus.preferences', config)
    return config


def create_preset(con, value):
    preset = dict(id=uid(), **value.model_dump())
    storage.set_setting(con, 'focus.presets', [*storage.setting(con, 'focus.presets', []), preset])
    return preset


def clock():
    return datetime.now(timezone.utc)


def parse(value):
    return datetime.fromisoformat(value)


def advance(raw, at):
    """Project/settle an interval, bounded by its deadline, including after a restart."""
    item = deepcopy(raw)
    if item['status'] != 'running':
        return item
    start = parse(item['running_since'])
    limit = item['planned_seconds'] if item['phase'] == 'focus' else item['break_seconds']
    end = max(start, min(at, start + timedelta(seconds=max(0, limit-item['elapsed_seconds']))))
    seconds = (end-start).total_seconds()
    if seconds and item['phase'] == 'focus':
        item['segments'].append(dict(start=start.isoformat(), end=end.isoformat()))
    item['elapsed_seconds'] = min(limit, item['elapsed_seconds']+seconds)
    item['running_since'] = end.isoformat()
    if item['elapsed_seconds'] >= limit:
        item['status'] = 'review' if item['phase'] == 'focus' else 'finished'
        item['running_since'] = None
        if item['phase'] == 'focus':
            item['focus_seconds'] = floor(item['elapsed_seconds'])
    return item


def active(con, at=None):
    sid = storage.setting(con, 'active_focus_id')
    item = advance(storage.get(con, 'focus_sessions', sid), at or clock()) if sid else None
    return item if item and item['status'] != 'closed' else None


def task_state(con, goal_id, task_id, writable=False):
    state = db.goal_read(con, goal_id)
    if writable:
        storage.require_active_set(con, state['goal']['study_set_id'])
    task = next((t for t in state['tasks'] if t['id'] == task_id), None)
    if not task:
        raise HTTPException(404, '任务不属于该学习目标')
    return state, task


def start(con, value):
    at = clock()
    current = active(con, at)
    if current and current['status'] != 'finished':
        raise HTTPException(409, '已有一轮专注或休息，请先处理当前计时')
    state,task,association=focus_associations.resolve(con,value.goal_id,set_id=value.set_id,
        task_id=value.task_id,module_id=value.module_id,course_node_id=value.course_node_id)
    if task and task['status'] == 'done':
        raise HTTPException(409, '任务已完成，请选择待学习的任务')
    group = storage.get(con, 'study_sets', state['goal']['study_set_id'])
    modules = [m['id'] for m in state.get('modules', [])]
    item = dict(id=uid(), revision=1, goal_id=value.goal_id, task_id=value.task_id,
        set_id=group['id'], set_name=group['name'], task_title=task['title'] if task else association['module_name'],**association,
        mode=value.mode, color=value.color, module_index=modules.index(association['module_id']) if association['module_id'] in modules else len(modules),
        planned_seconds=value.focus_minutes*60, break_seconds=value.break_minutes*60,
        phase='focus', status='running', elapsed_seconds=0, running_since=at.isoformat(),
        started_at=at.isoformat(), segments=[], focus_seconds=0, outcome=None, reviewed_at=None, checkin_id=None)
    storage.put(con, 'focus_sessions', item)
    storage.set_setting(con, 'active_focus_id', item['id'])
    return dict(session=item, server_time=at.isoformat())


def act(con, sid, value):
    raw = storage.get(con, 'focus_sessions', sid)
    if raw['revision'] != value.expected_revision or storage.setting(con, 'active_focus_id') != sid:
        raise HTTPException(409, '计时已在其他页面变化，请刷新后重试')
    at = clock()
    item = advance(raw, at)
    action = value.action
    if action == 'pause' and item['status'] == 'running':
        item.update(status='paused', running_since=None)
    elif action == 'resume' and item['status'] == 'paused':
        if item['phase'] == 'focus':
            focus_associations.resolve(con,item['goal_id'],set_id=item.get('set_id'),task_id=item.get('task_id'),
                module_id=item.get('module_id'),course_node_id=item.get('course_node_id'))
        item.update(status='running', running_since=at.isoformat())
    elif action == 'finish' and item['status'] in ('running', 'paused', 'review'):
        item.update(status='review' if item['phase'] == 'focus' else 'finished', running_since=None)
        if item['phase'] == 'focus':
            item['focus_seconds'] = floor(item['elapsed_seconds'])
    elif action == 'break' and item.get('mode','pomodoro') == 'pomodoro' and item['status'] == 'finished' and item['phase'] == 'focus' and item['outcome'] == 'accepted':
        item.update(phase='break', status='running', elapsed_seconds=0, running_since=at.isoformat())
    elif action == 'dismiss' and item['status'] == 'finished':
        item.update(status='closed', running_since=None)
    elif action == 'discard' and item['phase'] == 'focus' and item['status'] == 'review' and item['outcome'] is None:
        item.update(status='closed', outcome='discarded', reviewed_at=at.isoformat(), running_since=None)
    else:
        raise HTTPException(409, '当前计时状态不支持此操作，请刷新后重试')
    item['revision'] += 1
    storage.put(con, 'focus_sessions', item)
    return dict(session=item if item['status'] != 'closed' else None, server_time=at.isoformat())


def review(con, sid, value, *, compact=False):
    raw = storage.get(con, 'focus_sessions', sid)
    if raw['revision'] != value.expected_revision or storage.setting(con, 'active_focus_id') != sid:
        raise HTTPException(409, '计时已变化，请刷新后重试')
    at = clock()
    item = advance(raw, at)
    if item['status'] != 'review' or item['phase'] != 'focus' or item['outcome'] is not None:
        raise HTTPException(409, '本轮尚未结束或已经处理，不能重复记录')
    state,task,_=focus_associations.resolve(con,item['goal_id'],set_id=item.get('set_id'),task_id=item.get('task_id'),
        module_id=item.get('module_id'),course_node_id=item.get('course_node_id'),compact=compact)
    one_shot = item.get('mode') == 'timer'
    item.update(status='closed' if one_shot else 'finished', outcome='accepted', reviewed_at=at.isoformat(),
                revision=item['revision']+1, running_since=None)
    reply = dict(session=None if one_shot else item, server_time=at.isoformat())
    if not task:
        if any(getattr(value,k) is not None for k in ('goal_revision','status','actual_minutes','difficulty')) or value.note:
            raise HTTPException(422,'独立科目计时只记录本轮专注，不填写任务状态或累计用时')
        storage.put(con,'focus_sessions',item)
        return reply
    if any(getattr(value,k) is None for k in ('goal_revision','status','actual_minutes')):
        raise HTTPException(422,'请明确确认任务状态和累计用时')
    if state['revision'] != value.goal_revision:
        raise HTTPException(409, '任务记录已变化，请重新读取累计用时后确认')
    # This is an absolute value, exactly like manual check-in, never an increment.
    checkin = dict(id=uid(), task_id=task['id'], date=at.astimezone(BEIJING).date().isoformat(),
        status=value.status, actual_minutes=value.actual_minutes, difficulty=value.difficulty,
        note=value.note, before_minutes=task['actual_minutes'], source='focus', focus_id=sid)
    from .task_records import scheduled_dates
    checkin.update(recorded_on=checkin['date'],task_scheduled_dates=scheduled_dates(state,task))
    if compact:
        from . import plan_queries
        updated_task,_=plan_queries.append_checkin(con,item['goal_id'],task['id'],value.goal_revision,value.status,value.actual_minutes,checkin)
    else:
        task.update(status=value.status, actual_minutes=value.actual_minutes)
        if value.status=='done':task.pop('rollover_conflict',None)
        state['checkins'].append(checkin)
        state['revision'] += 1
        db.goal_save(con, state)
    item['checkin_id'] = checkin['id']
    storage.put(con, 'focus_sessions', item)
    if compact:
        import json
        overview=plan_queries.public_overview(con,item['goal_id'])
        overview['last_checkin']=checkin
        try:
            json.dumps(updated_task,allow_nan=False)
            overview['updated_task']=updated_task
        except (ValueError,TypeError):pass
        return {**reply, 'overview': overview}
    from .main import public_state
    return {**reply, 'state': public_state(state)}


def summary(con, goal_id):
    from .daily_tasks import display_hint
    state=db.goal_read(con, goal_id)
    rows = [r for r in storage.all_records(con, 'focus_sessions') if r['goal_id'] == goal_id and r['outcome'] == 'accepted']
    result=summarize(rows,clock());groups={}
    tasks={t['id']:t for t in state['tasks']}
    for row in result['recent']:
        task=tasks.get(row.get('task_id'))
        if task:row.update(title=task['title'],**display_hint(task))
    for row in rows:
        module_id,name=focus_associations.historical(row,state)
        group=groups.setdefault(module_id,dict(module_id=module_id,name=name,seconds=0,rounds=0,rows=[]))
        group['seconds']+=row['focus_seconds'];group['rounds']+=row['focus_seconds']>0;group['rows'].append(row)
    for group in groups.values():
        group['days']=summarize(group.pop('rows'),clock())['days']
    result['subjects']=sorted(groups.values(),key=lambda g:(g['module_id'] is None,-g['seconds'],g['name']))
    return result


def summarize(rows, at):
    """Reuse the same Beijing interval accounting for goal and overview statistics."""
    today = at.astimezone(BEIJING).date()
    days = {str(today-timedelta(days=i)):dict(date=str(today-timedelta(days=i)), seconds=0, rounds=0) for i in range(6,-1,-1)}
    total = 0
    for row in rows:
        total += row['focus_seconds']
        if row['segments'] and row['focus_seconds'] > 0:
            day = str(parse(row['segments'][-1]['end']).astimezone(BEIJING).date())
            if day in days: days[day]['rounds'] += 1
        for segment in row['segments']:
            cursor, end = parse(segment['start']).astimezone(BEIJING), parse(segment['end']).astimezone(BEIJING)
            while cursor < end:
                boundary = datetime.combine(cursor.date()+timedelta(days=1), datetime.min.time(), BEIJING)
                stop = min(end, boundary)
                if str(cursor.date()) in days:
                    days[str(cursor.date())]['seconds'] += (stop-cursor).total_seconds()
                cursor = stop
    recent = sorted(rows, key=lambda r:r['reviewed_at'], reverse=True)[:10]
    return dict(total_seconds=total, total_rounds=sum(r['focus_seconds'] > 0 for r in rows), days=list(days.values()),
        recent=[dict(id=r['id'], task_title=r['task_title'],module_name=r.get('module_name'),task_id=r.get('task_id'),
            focus_seconds=r['focus_seconds'], reviewed_at=r['reviewed_at']) for r in recent], server_time=at.isoformat())
