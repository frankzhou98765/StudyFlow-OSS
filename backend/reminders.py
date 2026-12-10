"""Local webpage reminders. Claims are transactional leases, never background alarms."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from . import storage, scheduling, workflow
from .focus import BEIJING
from .planner import uid


def clock():
    return datetime.now(timezone.utc)


def settings(con):
    return storage.setting(con, 'reminder_settings', dict(enabled=True, sound=False, revision=1))


def save_settings(con, value):
    old = settings(con)
    workflow.revision(old, value.expected_revision)
    result = dict(enabled=value.enabled, sound=value.sound, revision=old['revision'] + 1)
    storage.set_setting(con, 'reminder_settings', result)
    return result


def sources(con):
    groups = {s['id']:s for s in storage.all_records(con, 'study_sets') if not s['archived']}
    # Header ownership includes paused goals, while only active task payloads
    # need decoding. Old large plans must not delay a weekly reminder editor.
    owners = dict(con.execute('SELECT public_id,study_set_id FROM goals'))
    states = scheduling.calendar_states(con)
    result = []
    for state in states:
        goal = state['goal']; sid = goal['study_set_id']
        if sid not in groups or not goal.get('participates'): continue
        tasks = {t['id']:t for t in state['tasks'] if t['status'] != 'done'}
        for a in state.get('allocations', []):
            t = tasks.get(a['task_id'])
            if not t or not a.get('start_time') or not a.get('end_time'): continue
            result.append(dict(kind='allocation', source_id=a['id'], goal_id=goal['id'], task_id=t['id'],
                set_id=sid, set_name=groups[sid]['name'], title=t['title'], date=a['date'],
                start_time=a['start_time'], end_time=a['end_time']))
    for e in storage.all_records(con, 'events'):
        sid = e.get('set_id') or owners.get(e.get('goal_id'))
        if e.get('deleted') or e['type'] not in ('exam', 'study_block') or sid and sid not in groups: continue
        if e.get('goal_id') and e['goal_id'] not in owners: continue
        if e['type'] != 'exam' and not e.get('start_time'): continue
        result.append(dict(kind='event', source_id=e['id'], goal_id=e.get('goal_id'), task_id=None,
            set_id=sid, set_name=groups.get(sid, {}).get('name', '个人安排'), title=e['title'],
            date=e['date'], start_time=e.get('start_time'), end_time=e.get('end_time'), event_type=e['type']))
    return result


def local_time(day, time):
    return datetime.fromisoformat(str(day) + 'T' + time).replace(tzinfo=BEIJING)


def occurrence(rule, source, day=None):
    start = local_time(day or source['date'], rule['at_time'] if rule['kind']=='weekly' else source.get('start_time') or rule['at_time'])
    due = start - timedelta(minutes=rule['advance_minutes'])
    # A changed date/time/end creates a new occurrence; titles are read fresh.
    signature = [rule['id'], rule['revision'], start.isoformat(), source.get('end_time')]
    expires=due+timedelta(minutes=60)
    if source.get('end_time'): expires=min(expires,local_time(source['date'],source['end_time']))
    return dict(id=workflow.digest(signature), reminder_id=rule['id'], rule_revision=rule['revision'],
        kind=rule['kind'], title=rule['title'] if rule['kind']=='weekly' else source['title'],
        source_id=rule['source_id'], goal_id=source.get('goal_id'), task_id=source.get('task_id'),
        set_id=source.get('set_id'), set_name=source.get('set_name', '个人安排'),
        date=start.date().isoformat(), start_at=start.isoformat(), due_at=due.isoformat(),
        expires_at=expires.isoformat())


def candidates(con, at, include_future=False, *, rules=None, source_items=None):
    rules=storage.all_records(con,'reminders') if rules is None else rules
    if source_items is None:source_items=sources(con) if any(r['kind']!='weekly' and r['enabled'] and not r.get('cancelled') for r in rules) else []
    indexed = {(s['kind'], s['source_id'], s.get('goal_id')):s for s in source_items}
    groups = {s['id']:s for s in storage.all_records(con, 'study_sets') if not s['archived']}
    rows = []
    for rule in rules:
        if not rule['enabled'] or rule.get('cancelled'): continue
        if rule['kind']=='weekly':
            sid=rule.get('set_id')
            if sid and sid not in groups: continue
            source=dict(set_id=sid, set_name=groups.get(sid, {}).get('name', '个人安排'))
            days=[at.astimezone(BEIJING).date()+timedelta(days=i) for i in range(-1,8 if include_future else 1)]
            items=[occurrence(rule, source, str(d)) for d in days if d.isoweekday() in rule['weekdays']]
        else:
            source=indexed.get((rule['kind'], rule['source_id'], rule.get('goal_id')))
            if not source: continue
            items=[occurrence(rule,source)]
        for item in items:
            due=datetime.fromisoformat(item['due_at'])
            # Enabling/editing a rule does not replay earlier alerts.
            if due < datetime.fromisoformat(rule['updated_at']): continue
            if include_future and datetime.fromisoformat(item['expires_at']) > at or due <= at < datetime.fromisoformat(item['expires_at']):
                rows.append(item)
    return sorted(rows,key=lambda r:(r['due_at'],r['id']))


def listing(con):
    rules=storage.all_records(con,'reminders')
    source_items=sources(con) if any(r['kind']!='weekly' and not r.get('cancelled') for r in rules) else []
    at=clock(); future=candidates(con,at,True,rules=rules,source_items=source_items); next_by={}
    delivered={r['id']:r for r in storage.all_records(con,'reminder_deliveries')}
    for item in future:
        row=delivered.get(item['id'])
        if row and row['status']!='pending': continue
        next_by.setdefault(item['reminder_id'],max(item['due_at'],row['show_after']) if row else item['due_at'])
    result=[]
    source_map={(s['kind'],s['source_id'],s.get('goal_id')):s for s in source_items}
    groups={s['id'] for s in storage.all_records(con,'study_sets') if not s['archived']}
    for rule in rules:
        if rule.get('cancelled'): continue
        source=source_map.get((rule['kind'],rule['source_id'],rule.get('goal_id')))
        available=(not rule.get('set_id') or rule['set_id'] in groups) if rule['kind']=='weekly' else source is not None
        result.append(dict(rule,title=source['title'] if source else rule['title'],available=available,next_at=next_by.get(rule['id'])))
    return dict(rules=result,settings=settings(con),server_time=at.isoformat())


def save(con, value, rid=None):
    at=clock(); fields=value.model_dump(exclude={'expected_revision'})
    if rid:
        old=storage.get(con,'reminders',rid); workflow.revision(old,value.expected_revision)
        if old.get('cancelled'): raise HTTPException(409,'提醒已取消，请重新创建')
    else:
        if len([r for r in storage.all_records(con,'reminders') if not r.get('cancelled')])>=200:
            raise ValueError('最多保存 200 条提醒，请先取消不需要的提醒')
        old=dict(id=uid(),revision=0,created_at=at.isoformat())
    if value.kind=='weekly':
        if value.set_id: storage.require_active_set(con,value.set_id)
        fields.update(title=value.title.strip(),weekdays=sorted(value.weekdays))
    else:
        source=next((s for s in sources(con) if (s['kind'],s['source_id'],s.get('goal_id'))==(value.kind,value.source_id,value.goal_id)),None)
        if not source: raise HTTPException(409,'安排已完成、暂停、取消或尚未指定时刻，请刷新日历')
        fields.update(title=source['title'],set_id=source.get('set_id'),weekdays=[])
        probe=occurrence(dict(**fields,id=old['id'],revision=old['revision']+1),source)
        # Pausing is always allowed, even after the date has passed.
        if value.enabled and datetime.fromisoformat(probe['due_at']) < at:
            raise ValueError('提醒时刻已过去，请调整提前量、日期或时间')
        duplicate=next((r for r in storage.all_records(con,'reminders') if r['id']!=old['id'] and not r.get('cancelled') and (r['kind'],r['source_id'],r.get('goal_id'))==(value.kind,value.source_id,value.goal_id)),None)
        if duplicate: raise HTTPException(409,'这条安排已有提醒，请编辑原提醒')
    item=dict(**fields,id=old['id'],revision=old['revision']+1,created_at=old['created_at'],updated_at=at.isoformat(),cancelled=False)
    storage.put(con,'reminders',item)
    return item


def cancel(con,rid,value):
    item=storage.get(con,'reminders',rid); workflow.revision(item,value.expected_revision)
    item.update(cancelled=True,enabled=False,revision=item['revision']+1,updated_at=clock().isoformat())
    storage.put(con,'reminders',item); return item


def claim(con,client_id):
    at=clock(); prefs=settings(con)
    if not prefs['enabled']: return dict(delivery=None,settings=prefs,server_time=at.isoformat())
    saved={r['id']:r for r in storage.all_records(con,'reminder_deliveries')}
    for item in candidates(con,at):
        record=saved.get(item['id'])
        if record:
            if record['status']!='pending' or datetime.fromisoformat(record['show_after'])>at: continue
            if record['owner']!=client_id and datetime.fromisoformat(record['lease_until'])>at: continue
            owner_changed=record['owner']!=client_id
            record.update(**item,owner=client_id,lease_until=(at+timedelta(seconds=25)).isoformat(),revision=record['revision']+int(owner_changed))
        else:
            record=dict(**item,status='pending',owner=client_id,lease_until=(at+timedelta(seconds=25)).isoformat(),
                show_after=at.isoformat(),revision=1,created_at=at.isoformat())
        storage.put(con,'reminder_deliveries',record)
        return dict(delivery=record,settings=prefs,server_time=at.isoformat())
    return dict(delivery=None,settings=prefs,server_time=at.isoformat())


def pending(con,client_id):
    """Read-only probe; idle pages create no delivery or receipt rows."""
    at=clock(); prefs=settings(con); ready=False
    saved={r['id']:r for r in storage.all_records(con,'reminder_deliveries')}
    if prefs['enabled']:
        for item in candidates(con,at):
            row=saved.get(item['id'])
            if not row or row['status']=='pending' and datetime.fromisoformat(row['show_after'])<=at and (row['owner']==client_id or datetime.fromisoformat(row['lease_until'])<=at):
                ready=True; break
    return dict(ready=ready,settings=prefs,server_time=at.isoformat())


def act(con,did,value):
    at=clock(); record=storage.get(con,'reminder_deliveries',did)
    workflow.revision(record,value.expected_revision)
    live=next((r for r in candidates(con,at) if r['id']==did),None)
    if not settings(con)['enabled'] or not live or record['status']!='pending':
        raise HTTPException(409,'提醒已过期或安排已变化，请刷新日历')
    if record['owner']!=value.client_id or datetime.fromisoformat(record['lease_until'])<=at:
        raise HTTPException(409,'提醒已转到另一个页面，请等待状态更新')
    if value.action=='snooze':
        after=at+timedelta(minutes=value.minutes)
        # Snoozes extend this valid occurrence only, never beyond its source date/day.
        # Keep a bounded total life rather than replaying reminders on later days.
        if after>=datetime.fromisoformat(record['expires_at']):
            raise ValueError('稍后时间超过本次提醒有效期，请选择更短时间或忽略本次')
        record.update(show_after=after.isoformat(),owner='',lease_until=at.isoformat())
    else: record['status']='started' if value.action=='start' else 'dismissed'
    record['revision']+=1; record['acted_at']=at.isoformat()
    storage.put(con,'reminder_deliveries',record)
    return dict(delivery=record,target=live if value.action=='start' else None)
