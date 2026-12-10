"""Local, previewed clock placement; plan dates and learning facts never move."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import logging
import re
import time
from uuid import uuid5, NAMESPACE_URL
from pydantic import Field, StrictInt, model_validator
from fastapi import HTTPException
from .contracts import StrictModel
from . import availability, db, storage, scheduling
from .planner import today, snapshot

KEY = 'study_time_preferences'


def minute(value):
    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',value):
        raise ValueError('请填写 00:00 至 23:59 的时间')
    return scheduling.clock_minutes(value)


def clock(value):
    return f'{value//60:02d}:{value%60:02d}'


class Available(StrictModel):
    weekday: StrictInt = Field(ge=1,le=7)
    start: str
    end: str

    @model_validator(mode='after')
    def valid(self):
        if minute(self.start)>=minute(self.end):raise ValueError('可用时段结束须晚于开始，请将跨夜时段分为两天')
        return self


class Preferences(StrictModel):
    windows: list[Available] = Field(default_factory=list,max_length=70)
    max_block_minutes: StrictInt = Field(default=90,ge=5,le=1440)
    break_minutes: StrictInt = Field(default=10,ge=0,le=180)
    auto_schedule: bool = False
    unknown_minutes: StrictInt | None = Field(default=None,ge=1,le=1440)

    @model_validator(mode='after')
    def valid(self):
        spans=defaultdict(list)
        for w in self.windows:
            start,end=minute(w.start),minute(w.end)
            if any(start<b and a<end for a,b in spans[w.weekday]):raise ValueError('同一天的可用时段不能重叠')
            spans[w.weekday].append((start,end))
        return self


class Request(StrictModel):
    start: date
    end: date
    set_id: str | None = None
    preferences: Preferences

    @model_validator(mode='after')
    def valid(self):
        if self.end<self.start or self.start<today():raise ValueError('请选择今天起的有效日期范围')
        if not self.preferences.windows:raise ValueError('请先填写实际可学习的时段')
        return self


class Apply(Request):
    content_hash: str
    calendar_revision: StrictInt
    preference_revision: StrictInt
    confirmed: bool


class PreferenceEdit(StrictModel):
    expected_revision: StrictInt
    preferences: Preferences


def preferences(con):
    return storage.setting(con,KEY,dict(revision=1,preferences=Preferences().model_dump()))


def preference_form(con):
    saved=preferences(con)
    if saved['revision']!=1 or saved['preferences']['windows']:return saved
    rows=con.execute("""SELECT json_extract(m.value,'$.content') FROM sessions s,json_each(s.payload,'$.messages') m
        LEFT JOIN app_settings v ON v.key='chat_visibility:'||s.id
        WHERE json_extract(m.value,'$.role')='user' AND json_extract(s.payload,'$.parent_session_id') IS NULL
        AND COALESCE(json_extract(v.value,'$.deleted'),0)=0
        ORDER BY json_extract(m.value,'$.created_at') DESC,s.rowid DESC,CAST(m.key AS INTEGER) DESC LIMIT 60""")
    for (statement,) in rows:
        if not statement or not re.search('有空|空闲|有时间|能学|可以学',statement):continue
        patterns={'工作日':range(1,6),'周末':(6,7),'每天':range(1,8)}
        groups=[days for label,days in patterns.items() if label in statement]
        spans=re.findall(r'(?<![\d:])([01]?\d|2[0-3])[:：]([0-5]\d)\s*[–—至到~-]\s*([01]?\d|2[0-3])[:：]([0-5]\d)',statement)
        if len(groups)==1 and spans and not re.search(r'没空|不(?:再)?能|除外|周[一二三四五六日天]|[?？]',statement):
            windows=[dict(weekday=d,start=f'{int(h):02}:{m}',end=f'{int(e):02}:{n}') for d in groups[0] for h,m,e,n in spans]
            try:suggestion=Preferences(windows=windows)
            except ValueError:break
            return {**saved,'suggested_windows':suggestion.model_dump()['windows']}
        break
    return saved


def compatible(actual,expected,span):
    return actual==expected or (expected is not None and bool(span) and span[1]==actual and span[0]<=expected<=actual)


def goal_matches(state,expected):
    return compatible(state['revision'],expected,state.get('clock_revision_span'))


def calendar_matches(con,expected):
    return compatible(storage.setting(con,'calendar_revision',1),expected,storage.setting(con,'clock_calendar_span'))


def advance(actual,span):
    return [span[0] if span and span[1]==actual else actual,actual+1]


def advance_calendar(con):
    span=advance(storage.setting(con,'calendar_revision',1),storage.setting(con,'clock_calendar_span'))
    storage.set_setting(con,'clock_calendar_span',span)
    storage.set_setting(con,'calendar_revision',span[1])


def advance_goal(state):
    span=advance(state['revision'],state.get('clock_revision_span'))
    state.update(revision=span[1],clock_revision_span=span)


def beijing_minute():
    now=datetime.now(timezone(timedelta(hours=8)))
    return now.hour*60+now.minute+int(bool(now.second or now.microsecond))


def build(con,value,targets=None,*,retained=None):
    from .planning_ranges import rest_dates
    if value.set_id:storage.require_active_set(con,value.set_id)
    live=list(scheduling.calendar_states(con))
    chosen=[s for s in live if (not value.set_id or s['goal']['study_set_id']==value.set_id)
            and (targets is None or s['goal']['id'] in targets)]
    spans=defaultdict(list);blocked=set();changes=[];unplaced=[];skipped=[];copies={}
    first,last=str(value.start),str(value.end)
    for s in live:
        show=retained is not None and (not value.set_id or value.set_id==s['goal']['study_set_id'])
        titles={t['id']:t['title'] for t in s['tasks']} if show else {}
        for a in s['allocations']:
            if not a.get('start_time'):continue
            spans[a['date']].append((minute(a['start_time']),minute(a['end_time'])))
            if show and first<=a['date']<=last:
                fixed=a.get('manual_time') or a.get('locked') or a.get('time_origin')=='explicit'
                retained.append(dict(id='allocation:'+s['goal']['id']+'/'+a['id'],date=a['date'],title=titles[a['task_id']],
                                     start_time=a['start_time'],end_time=a['end_time'],kind='fixed' if fixed else 'scheduled'))
    for e in storage.all_records(con,'events'):
        if e.get('deleted'):continue
        if e.get('start_time'):
            spans[e['date']].append((minute(e['start_time']),minute(e['end_time'])))
            if retained is not None and first<=e['date']<=last and (not value.set_id or e.get('set_id') in (None,value.set_id)):
                retained.append(dict(id='event:'+e['id'],date=e['date'],title=e['title'],
                                     start_time=e['start_time'],end_time=e['end_time'],kind='fixed'))
        elif e['type'] in ('unavailable','exam'):blocked.add(e['date'])
    started={f.get('task_id') for f in storage.all_records(con,'focus_sessions')}
    current_day=str(today());now=beijing_minute()
    # Gaps around retained clock appointments count as breaks too.
    gap=value.preferences.break_minutes
    weekdays={window.weekday for window in value.preferences.windows}
    def free(stamp,earliest):
        slots=[]
        if stamp in blocked:return slots
        for w in value.preferences.windows:
            if date.fromisoformat(stamp).isoweekday()!=w.weekday:continue
            pieces=[(max(minute(w.start),earliest),minute(w.end))]
            for a,b in sorted(spans[stamp]):
                pieces=[piece for x,y in pieces for piece in ((x,min(y,a-gap)),(max(x,b+gap),y)) if piece[0]<piece[1]]
            slots+=pieces
        return sorted(slots)
    for s in chosen:
        gid=s['goal']['id'];state=db.goal_read(con,gid);copies[gid]=state
        tasks={t['id']:t for t in state['tasks']}
        first_order={}
        for row in state['allocations']:
            tid=row['task_id'];first_order[tid]=min(first_order.get(tid,row['order']),row['order'])
        ordered=sorted(tasks.values(),key=lambda t:first_order.get(t['id'],0))
        rank={t['id']:i for i,t in enumerate(ordered)}
        checked={c['task_id'] for c in state['checkins']}
        rests=rest_dates(state.get('learning_proposal') or {})
        for window in state.get('planning_windows',[]):rests.update(window.get('rest_dates',[]))
        replacements={}
        pending=sorted(list(state['allocations']),key=lambda a:(a['date'],rank[a['task_id']],a['order']))
        for a in pending:
            if (not str(value.start)<=a['date']<=str(value.end) or a.get('start_time')
                    or targets is not None and a['id'] not in targets[gid]):continue
            t=tasks[a['task_id']];label=dict(goal_id=gid,task_id=t['id'],allocation_id=a['id'],title=t['title'],date=a['date'],minutes=a['minutes'])
            if a.get('manual_time'):
                skipped.append({**label,'reason':'已选择只保留日期'});continue
            if a.get('locked') or t.get('started_at') or t['status']!='pending' or t.get('actual_minutes') or t['id'] in checked or t['id'] in started:
                skipped.append({**label,'reason':'已有学习记录或已固定，保留原安排'});continue
            summary=state['goal'].get('summary') or {}
            if (summary.get('available_weekdays') and not availability.is_study({**state['goal'],**summary},a['date'])
                    or a['date'] in blocked or a['date'] in rests):
                unplaced.append({**label,'reason_code':'unavailable','reason':'当天休息、考试或不可用'});continue
            unknown=t.get('estimate_known') is False and not a['minutes']
            remaining=value.preferences.unknown_minutes if unknown else a['minutes']
            if not remaining:
                unplaced.append({**label,'reason_code':'unknown_duration','reason':'待估时，可指定时段或设置默认预留时长'});continue
            if date.fromisoformat(a['date']).isoweekday() not in weekdays:
                unplaced.append({**label,'reason_code':'no_window','reason':'这一天没有设置空闲时段'});continue
            earliest=now if a['date']==current_day else 0
            parts=[]
            for start,end in free(a['date'],earliest):
                if parts:start=max(start,parts[-1][1]+gap)
                while start<end and remaining:
                    length=min(end-start,remaining,value.preferences.max_block_minutes)
                    parts.append((start,start+length));remaining-=length;start+=length+gap
                if not remaining:break
            if remaining:
                unplaced.append({**label,'reason_code':'insufficient_time','missing_minutes':remaining,
                                 'reason':f'预计投入尚有 {remaining} 分钟未放入时段；任务与原日期保留，时刻可稍后安排'});continue
            allocations=[]
            for i,(start,end) in enumerate(parts):
                item={**a,'id':a['id'] if i==0 else uuid5(NAMESPACE_URL,f'studyflow:{a["id"]}:{i}').hex,
                      'source_allocation_id':a.get('source_allocation_id',a['id']),
                      'minutes':0 if unknown else end-start,'start_time':clock(start),'end_time':clock(end),'time_origin':'automatic'}
                if unknown:item['reserved_minutes']=end-start
                item.pop('time_pending_reason',None)
                allocations.append(item);spans[a['date']].append((start,end))
            replacements[a['id']]=allocations
            changes.append({**label,'allocation_id':a['id'],'before':deepcopy(a),'after':allocations})
        if replacements:state['allocations']=[part for a in state['allocations'] for part in replacements.get(a['id'],[a])]
    return copies,changes,unplaced,skipped


def preview(con,value,placement=None):
    from .workflow import digest
    retained=[]
    states,changes,unplaced,skipped=placement if placement is not None else build(con,value,retained=retained)
    body=value.model_dump(mode='json',include=set(Request.model_fields))
    return dict(calendar_revision=storage.setting(con,'calendar_revision',1),preference_revision=preferences(con)['revision'],
                content_hash=digest(dict(request=body,changes=changes,revisions={k:s['revision'] for k,s in states.items()})),
                changes=changes,unplaced=unplaced,skipped=skipped,retained=retained,can_apply=bool(changes))


def apply(con,value):
    placement=build(con,value)
    current=preview(con,value,placement)
    if not value.confirmed or value.content_hash!=current['content_hash'] or value.calendar_revision!=current['calendar_revision'] or value.preference_revision!=current['preference_revision']:
        raise HTTPException(409,'计划、可用时段或日历已变化，请重新预览后确认')
    if not current['can_apply']:raise ValueError('没有可以应用的时刻安排')
    states,changes,_,_=placement;changed={c['goal_id'] for c in changes}
    for gid in changed:
        state=states[gid];advance_goal(state);state['versions'].append({**snapshot(state,'确认日历学习时刻'),'allocations':deepcopy(state['allocations'])})
        db.store_goal(con,state)
    advance_calendar(con)
    save_preferences(con,PreferenceEdit(expected_revision=current['preference_revision'],preferences=value.preferences))
    return dict(changed_goals=len(changed),scheduled_tasks=len({(c['goal_id'],c['task_id']) for c in changes}),unplaced=current['unplaced'])


QUEUE='pending_clock_allocations'


def queue(con,gid,ids):
    pending=storage.setting(con,QUEUE,{})
    pending[gid]=sorted(set(pending.get(gid,[])).union(ids))
    storage.set_setting(con,QUEUE,pending)


def on_saved(con,state,ids):
    if not ids or state.get('active_version_id'):return
    gid=state['goal']['id']
    queue(con,gid,ids)
    drain(con,gid=gid,just_saved=state)


def drain(con,*,gid=None,just_saved=None):
    pending=storage.setting(con,QUEUE,{})
    if not pending:return False
    prefs=Preferences.model_validate(preferences(con)['preferences'])
    if not prefs.auto_schedule:return False
    if gid is None:
        gid=next((goal for goal in pending if storage.setting(con,'clock_retry_after:'+goal,0)<=time.time()),None)
        if gid is None:return False
    con.execute('SAVEPOINT clock_placement')
    try:
        ids=set(pending[gid])
        current=just_saved if just_saved is not None else db.goal_read(con,gid)
        future=[a['date'] for a in current['allocations'] if a['id'] in ids and a.get('date') and a['date']>=str(today())]
        if future:
            request=Request(start=today(),end=date.fromisoformat(max(future)),preferences=prefs)
            states,_,unplaced,_=build(con,request,{gid:ids})
            if gid in states:
                updated=states[gid]
                reasons={item['allocation_id']:item['reason'] for item in unplaced}
                for a in updated['allocations']:
                    if a['id'] in reasons:a['time_pending_reason']=reasons[a['id']]
                if updated['allocations']!=current['allocations']:
                    if just_saved is None:advance_goal(updated);advance_calendar(con)
                    elif updated['versions'] and 'allocations' in updated['versions'][-1]:
                        updated['versions'][-1]['allocations']=deepcopy(updated['allocations'])
                    db.store_goal(con,updated)
                    if just_saved is not None:just_saved.update(allocations=updated['allocations'],versions=updated['versions'])
        del pending[gid];storage.set_setting(con,QUEUE,pending)
    except Exception:
        con.execute('ROLLBACK TO clock_placement')
        storage.set_setting(con,'clock_retry_after:'+gid,time.time()+30)
        logging.exception('Deferred clock placement for saved allocations')
        return False
    finally:con.execute('RELEASE clock_placement')
    return True


def save_preferences(con,value):
    previous=preferences(con)
    if previous['revision']!=value.expected_revision:raise HTTPException(409,'空闲时段已更新，请重新打开设置')
    prefs=value.preferences
    if prefs.auto_schedule and not prefs.windows:raise ValueError('开启自动安排前请至少填写一个可用时段')
    if previous['revision']>1 and Preferences.model_validate(previous['preferences'])==prefs:return previous
    result=dict(revision=previous['revision']+1,preferences=prefs.model_dump(mode='json',exclude_none=True))
    storage.set_setting(con,KEY,result)
    if prefs.auto_schedule:
        for state in scheduling.calendar_states(con,exclude_restored=True):
            ids=[a['id'] for a in state['allocations'] if a['date']>=str(today()) and not a.get('start_time') and not a.get('manual_time')]
            if ids:
                gid=state['goal']['id']
                queue(con,gid,ids)
                drain(con,gid=gid)
    else:storage.set_setting(con,QUEUE,{})
    return result


def retry_allocation(con,gid,aid,revision):
    state=db.goal_read(con,gid);storage.require_active_set(con,state['goal']['study_set_id'])
    if state['revision']!=revision:raise HTTPException(409,'任务已更新，请刷新后重新安排')
    a=next((a for a in state['allocations'] if a['id']==aid),None)
    if not a:raise HTTPException(404,'日期安排不存在')
    if a.get('start_time') or a['date']<str(today()):raise ValueError('只能安排今天起还没有钟点的任务')
    prefs=Preferences.model_validate(preferences(con)['preferences'])
    if not prefs.windows:raise ValueError('请先设置可用时段')
    a.pop('manual_time',None);db.store_goal(con,state)
    request=Request(start=a['date'],end=a['date'],set_id=state['goal']['study_set_id'],preferences=prefs)
    states,changes,unplaced,skipped=build(con,request,{gid:{aid}})
    if not changes:raise ValueError(next((x['reason'] for x in unplaced+skipped),'计划暂停排期'))
    updated=states[gid];advance_goal(updated);advance_calendar(con);db.store_goal(con,updated)
    return dict(allocation_id=aid,slots=changes[0]['after'])
