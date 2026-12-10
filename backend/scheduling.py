"""Allocation scheduling preserves work and checks shared calendar capacity."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from fastapi import HTTPException
from . import db, storage,availability
from .plan_directory import FORMAL_ID
from .planner import uid, today

def conflict(message, **details):
    raise HTTPException(422, {'code':'BUDGET_CONFLICT','message':message,'details':details,'retryable':False})

def ordered(items):
    by_id = {t['id']:t for t in items}
    if len(by_id) != len(items):
        raise ValueError('阶段或任务 ID 重复')
    result, visited, active = [], set(), set()
    for key in by_id:
        stack=[(key,False)]
        while stack:
            current,done=stack.pop()
            if done:
                active.remove(current);visited.add(current);result.append(by_id[current]);continue
            if current in visited: continue
            if current not in by_id: raise ValueError('前置依赖引用不存在')
            if current in active: raise ValueError('前置依赖存在循环')
            active.add(current);stack.append((current,True))
            stack.extend((dep,False) for dep in reversed(by_id[current].get('dependencies',[])))
    return result

def goals(con):
    import json
    return [json.loads(row[0]) for row in con.execute(f'SELECT g.payload FROM goals g JOIN study_sets s ON s.id=g.study_set_id WHERE g.public_id={FORMAL_ID}')]

def calendar_states(con,*,set_id=None,include_paused=False,exclude_restored=False):
    """Read current task/date fields, never duplicate historical snapshots."""
    import json
    sql="""SELECT json_extract(g.payload,'$.goal'),json_extract(g.payload,'$.tasks'),
                  json_extract(g.payload,'$.allocations'),json_extract(g.payload,'$.revision')
           FROM goals g JOIN study_sets s ON s.id=g.study_set_id
           WHERE json_extract(s.payload,'$.archived')=0"""
    params=[]
    sql+=f' AND g.public_id={FORMAL_ID}'
    if set_id:sql+=' AND g.study_set_id=?';params.append(set_id)
    if exclude_restored:sql+=" AND json_extract(g.payload,'$.active_version_id') IS NULL"
    if not include_paused:sql+=" AND COALESCE(json_extract(g.payload,'$.goal.participates'),1)=1"
    for goal,tasks,allocations,revision in con.execute(sql,params):
        yield dict(goal=json.loads(goal),tasks=json.loads(tasks or '[]'),allocations=json.loads(allocations or '[]'),revision=revision)

def clock_minutes(value):
    h,m = map(int,value.split(':'))
    return h*60+m

def fixed_slot(a):
    return bool(a.get('locked') or a.get('manual_time') or (a.get('start_time') and a.get('time_origin')!='estimated'))

_UNCHANGED=object()


def assign_estimate(slots, minutes):
    # Allocation minutes are the estimated workload. Wall clock bounds are independent.
    total = sum(a['minutes'] for a in slots)
    if not total or minutes < len(slots):
        raise ValueError('新预计时长不足以分配到原有的日期安排，请先核对各时段。')
    rest = minutes - len(slots)
    weights = [divmod(a['minutes'] * rest, total) for a in slots]
    shares = [1 + q for q, _ in weights]
    for i in sorted(range(len(weights)), key=lambda i: -weights[i][1])[:minutes-sum(shares)]:
        shares[i] += 1
    for a, share in zip(slots, shares):
        a['minutes'] = share


def set_daily_budget(state,minutes,effective_from,*,weekday_minutes=_UNCHANGED):
    """A later window's budget must not rewrite earlier confirmed days."""
    from .availability import normalize
    prior=state['goal'].get('weekday_minutes')
    pattern=prior if weekday_minutes is _UNCHANGED else normalize(weekday_minutes)
    if weekday_minutes is _UNCHANGED and (prior is not None or state['goal'].get('availability_history')):
        if minutes!=state['goal']['daily_minutes']:raise ValueError('已有各星期条件，请先在对话中明确更正可用时间')
        return
    days=(state['goal'].get('summary') or {}).get('available_weekdays',state['goal'].get('weekdays',list(range(1,8))))
    def entry(start,value,pattern):
        item=dict(start=start,minutes=value)
        if pattern is not None:item.update(weekday_minutes=pattern,weekdays=days)
        return item
    history=state.get('daily_budget_history') or [entry(state['goal']['start_date'],state['goal']['daily_minutes'],prior)]
    state['daily_budget_history']=[x for x in history if x['start']<effective_from]+[entry(effective_from,minutes,pattern)]
    state['goal']['daily_minutes']=minutes
    if pattern is not None or 'weekday_minutes' in state['goal']:state['goal']['weekday_minutes']=pattern
    if state['goal'].get('availability_history'):
        original=state['goal']['availability_history']
        state['goal']['availability_history']=[x for x in original if x['start']<effective_from]+[dict(start=effective_from,minutes=minutes,weekday_minutes=pattern,weekdays=days)]

def daily_budget(state,day):
    if state['goal'].get('availability_history'):
        from .availability import daily
        return daily({**state['goal'],'weekdays':(state['goal'].get('summary') or {}).get('available_weekdays',state['goal'].get('weekdays',list(range(1,8))))},day)
    applicable=[x for x in state.get('daily_budget_history',[]) if x['start']<=day]
    entry=max(applicable,key=lambda x:x['start']) if applicable else None
    pattern=entry.get('weekday_minutes') if entry else state['goal'].get('weekday_minutes')
    minutes=entry['minutes'] if entry else state['goal']['daily_minutes']
    if pattern is None:return minutes
    from .availability import daily
    days=entry.get('weekdays') if entry else None
    days=days or (state['goal'].get('summary') or {}).get('available_weekdays',state['goal'].get('weekdays',list(range(1,8))))
    return daily(dict(weekday_minutes=pattern,weekdays=days,daily_minutes=minutes),day)

def occupied(con, exclude_goal=None):
    totals, spans, blocked = defaultdict(int), defaultdict(list), set()
    archived={s['id'] for s in storage.all_records(con,'study_sets') if s['archived']}
    for state in goals(con):
        if state['goal']['study_set_id'] in archived or state['goal']['id'] == exclude_goal or not state['goal'].get('participates',True):
            continue
        for a in state['allocations']:
            totals[a['date']] += a['minutes']
            if a.get('start_time') and a.get('time_origin')!='estimated':
                spans[a['date']].append((a['start_time'],a['end_time']))
    for event in storage.all_records(con,'events'):
        if event.get('deleted'):
            continue
        day = event['date']
        if event['type']=='unavailable' and not event.get('start_time'):
            blocked.add(day)
        minutes = event['minutes']
        if event.get('start_time'):
            minutes = clock_minutes(event['end_time'])-clock_minutes(event['start_time'])
            spans[day].append((event['start_time'],event['end_time']))
        totals[day] += minutes
    return totals,spans,blocked

def capacity_contributors(con,state,day,own_minutes,*,only_current=False,exclude_goal_id=None):
    items=[dict(kind='goal',title='本次安排 · '+state['goal']['title'],minutes=own_minutes)]
    if only_current:return items
    archived={s['id'] for s in storage.all_records(con,'study_sets') if s['archived']}
    for other in goals(con):
        g=other['goal']
        if g['id'] in (state['goal']['id'],exclude_goal_id) or g['study_set_id'] in archived or not g.get('participates',True):continue
        minutes=sum(a['minutes'] for a in other['allocations'] if a['date']==day)
        if minutes:items.append(dict(kind='goal',title=g['title'],minutes=minutes))
    for event in storage.all_records(con,'events'):
        if event.get('deleted') or event['date']!=day:continue
        minutes=clock_minutes(event['end_time'])-clock_minutes(event['start_time']) if event.get('start_time') else event['minutes']
        if minutes:items.append(dict(kind='event',title=event['title'],minutes=minutes))
    return items

def capacity_for(con, summary, exclude_goal=None, fixed=None, daily_override=None):
    from . import availability
    totals,_,blocked = occupied(con,exclude_goal)
    # The old shared 60-minute preference is advisory, not a hidden ceiling.
    global_budget = 1440
    start, end = date.fromisoformat(summary['start_date']),date.fromisoformat(summary['deadline'])
    fixed_deadline=summary.get('fixed_deadline')
    if fixed_deadline:
        end=min(end,date.fromisoformat(fixed_deadline))
    capacity = {}
    for offset in range((end-start).days+1):
        day = start+timedelta(days=offset); key=day.isoformat()
        reference=availability.daily(summary,day)
        if reference is None:raise ValueError('该学习日可用时间尚未确定，不能用默认分钟代替')
        own_budget=max(1,reference*(100-summary.get('buffer_percent',10))//100) if reference else 0
        if daily_override is not None and availability.is_study(summary,day):own_budget=daily_override
        capacity[key] = max(0,min(own_budget,global_budget-totals[key])) if availability.is_study(summary,day) and key not in blocked else 0
    for a in fixed or []:
        if a['date'] in capacity:
            capacity[a['date']] = max(0,capacity[a['date']]-a['minutes'])
    return capacity


def schedule(con, tasks, summary, exclude_goal=None, fixed=None, allow_overload=False):
    # Keep the old parameter for saved confirmations. Estimates now guide a
    # first layout, never admission. Retry with all work intact on eligible dates.
    trial=deepcopy(tasks)
    try:
        result=allocate(trial,summary,capacity_for(con,summary,exclude_goal,fixed),fixed)
    except HTTPException:
        _,_,blocked=occupied(con,exclude_goal)
        start=date.fromisoformat(summary['start_date'])
        end=date.fromisoformat(min(summary['deadline'],summary.get('fixed_deadline') or summary['deadline']))
        days=[str(start+timedelta(days=i)) for i in range(max(0,(end-start).days+1))
              if availability.is_study(summary,start+timedelta(days=i)) and str(start+timedelta(days=i)) not in blocked]
        high=max(1,sum(t['minutes'] for t in tasks if t['status']!='done'))
        capacity=capacity_for(con,summary,exclude_goal,fixed)
        fixed_work=defaultdict(int)
        for a in fixed or []:fixed_work[a['task_id']]+=a['minutes']
        groups=defaultdict(int)
        for task in tasks:
            if task['status']!='done' and task.get('date') and not task.get('unscheduled'):
                groups[(max(summary['start_date'],task.get('not_before') or summary['start_date']),min(str(end),task.get('due_date') or str(end)))]+=task['minutes']-fixed_work[task['id']]
        for (floor,ceiling),work in groups.items():
            eligible=[d for d in days if floor<=d<=ceiling]
            if eligible and work>sum(capacity[d] for d in eligible):
                reference=(work+len(eligible)-1)//len(eligible)
                for d in eligible:capacity[d]=max(capacity[d],reference)
        trial=deepcopy(tasks)
        try:
            result=allocate(trial,summary,capacity,fixed)
            for task,proposed in zip(tasks,trial):
                if 'date' in proposed:task['date']=proposed['date']
            return result
        except HTTPException:pass
        def attempt(minutes):
            proposed=deepcopy(tasks)
            rows=allocate(proposed,summary,{d:minutes for d in days},fixed)
            return rows,proposed
        result,trial=attempt(high)  # Only date/dependency impossibility can fail.
        low=1
        while low<high:
            middle=(low+high)//2
            try:
                result,trial=attempt(middle);high=middle
            except HTTPException: low=middle+1
        result,trial=attempt(high)
    for task,proposed in zip(tasks,trial):
        if 'date' in proposed:task['date']=proposed['date']
    return result


def allocate(tasks, summary, capacity, fixed=None):
    fixed_deadline=summary.get('fixed_deadline')
    pending = [t for t in tasks if t['status']!='done' and t.get('date') and not t.get('unscheduled')]
    fixed_minutes=defaultdict(int)
    for allocation in fixed or []:fixed_minutes[allocation['task_id']]+=allocation['minutes']
    if any(fixed_minutes[t['id']]>t['minutes'] for t in pending):raise ValueError('固定安排不能超过任务预计投入')
    required = sum(t['minutes']-fixed_minutes[t['id']] for t in pending)
    available = sum(capacity.values())
    if required > available:
        suggestion='固定考试／面试日期不能顺延，请修改本期学习范围或时间预算后重新确认。' if fixed_deadline else '请修改大纲范围、延长期限或调整时间预算后重新确认。'
        conflict(f'预计需要 {required} 分钟，可安排 {available} 分钟，缺口 {required-available} 分钟。'+suggestion, required_minutes=required,available_minutes=available,shortage_minutes=required-available)
    allocations = list(fixed or [])
    from bisect import bisect_left
    days=list(capacity);fixed_first={};next_order=max((a['order'] for a in allocations),default=-1)+1
    for a in allocations:
        fixed_first[a['task_id']]=min(fixed_first.get(a['task_id'],a['date']),a['date'])
    for t in pending:
        floor=max(summary['start_date'],t.get('not_before') or summary['start_date'])
        ceiling=min(summary['deadline'],t.get('due_date') or summary['deadline'])
        index=bisect_left(days,floor);first=fixed_first.get(t['id'])
        remaining=t['minutes']-fixed_minutes[t['id']]
        while remaining:
            while index<len(days) and not capacity[days[index]]: index+=1
            if index>=len(days) or days[index]>ceiling:
                conflict('已确认的日期内没有足够的可用时间，草案已保留。请核对日期条件。',task_id=t['id'],remaining_minutes=remaining)
            current=days[index];first=min(first,current) if first else current
            n=min(remaining,capacity[current]); remaining-=n; capacity[current]-=n
            allocations.append(dict(id=uid(),task_id=t['id'],date=current,date_origin='planned',minutes=n,step=t['description'],acceptance=t.get('completion_standard') or t['description'],order=next_order,locked=False));next_order+=1
        t['date']=first
    return allocations

def validate(con,state,allow_overdue=False,*,validate_dates=None,exclude_goal_id=None):
    from .curriculum import validate_state
    validate_state(state)
    goal=state['goal']
    # Paused work remains editable; only enabling participation reserves shared time.
    totals,spans,blocked=occupied(con,exclude_goal_id or goal['id']) if goal.get('participates',True) and validate_dates!=set() else (defaultdict(int),defaultdict(list),set())
    limit=goal.get('summary',{}).get('fixed_deadline')
    if limit and (goal['end_date']>limit or any(a['date']>limit and next(t for t in state['tasks'] if t['id']==a['task_id'])['status']!='done' for a in state['allocations'])):
        raise ValueError('学习安排不能晚于固定考试／面试日期')
    own=defaultdict(int); per_task=defaultdict(int); by_task=defaultdict(list); seen=set()
    tasks={t['id']:t for t in state['tasks']}
    if len(tasks)!=len(state['tasks']):raise ValueError('任务 ID 重复')
    for a in state['allocations']:
        if a['id'] in seen or a['task_id'] not in tasks or type(a['minutes']) is not int or a['minutes']<0 or (a['minutes']==0 and tasks[a['task_id']].get('estimate_known') is not False):
            raise ValueError('日期安排无效')
        seen.add(a['id']); t=tasks[a['task_id']]; day=a['date']; per_task[t['id']]+=a['minutes']; by_task[t['id']].append((day,a['order']))
        # Clock-only previews preserve unrelated, pre-existing date conflicts.
        # Identity and total workload checks still cover all tasks.
        if validate_dates is not None and day not in validate_dates:continue
        if (t['status']=='done' or allow_overdue) and day<today().isoformat():
            continue
        if t['status']!='done' and day<today().isoformat():
            raise ValueError('未完成任务不能安排到过去')
        summary=goal.get('summary')
        if summary and not t.get('manual_task') and (not summary['start_date']<=day<=goal['end_date'] or date.fromisoformat(day).isoweekday() not in summary['available_weekdays']):
            raise ValueError('安排超出可学习日期或期限')
        if day<(t.get('not_before') or day) or day>(t.get('due_date') or day):
            raise ValueError('安排超出该任务的阶段日期')
        if day in blocked:
            conflict('该日期已标记为不可用',date=day)
        totals[day]+=a['minutes']; own[day]+=a['minutes']
        if bool(a.get('start_time')) != bool(a.get('end_time')):
            raise ValueError('请同时填写开始与结束时间')
        if a.get('start_time'):
            begin,finish=a['start_time'],a['end_time']
            if clock_minutes(finish)<=clock_minutes(begin):
                raise ValueError('结束时刻须晚于开始时刻')
            if a.get('time_origin')!='estimated' and any(begin<b and x<finish for x,b in spans[day]):
                conflict('该时段与考试或其他学习安排重叠',date=day)
            if a.get('time_origin')!='estimated':spans[day].append((begin,finish))
    for t in tasks.values():
        if not by_task[t['id']] and not t.get('date'):
            continue  # Explicit todos and legacy undated records stay undated.
        if per_task[t['id']] != t['minutes']:
            raise ValueError('安排总量必须等于任务预计投入，不能静默压缩')
    # Estimated load is returned separately; only real date/clock conflicts block.


def load_warnings(con,state,exclude_goal_id=None):
    from .shared_budgets import groups
    own=defaultdict(int);other_load=defaultdict(int);shared_use=defaultdict(int);contributors=defaultdict(list);spans=defaultdict(list)
    goal=state['goal'];gid=goal['id'];warnings=[];lookup=exclude_goal_id or gid
    shared=next((g for g in groups(con) if lookup in g['goal_ids']),None)
    def clock_span(owner,a):
        if a.get('start_time'):spans[a['date']].append((owner,a['id'],a['start_time'],a['end_time'],a.get('time_origin')=='estimated'))
    for a in state.get('allocations',[]):own[a['date']]+=a['minutes'];clock_span(gid,a)
    # Read other current ledgers once for the whole window, never once per date.
    for other in calendar_states(con):
        og=other['goal'];oid=og['id']
        if oid in (gid,exclude_goal_id):continue
        daily=defaultdict(int)
        for a in other['allocations']:
            if a['date'] in own:daily[a['date']]+=a['minutes'];clock_span(oid,a)
        for day,n in daily.items():
            other_load[day]+=n;contributors[day].append(dict(kind='goal',title=og['title'],minutes=n))
            if shared and oid in shared['goal_ids']:shared_use[day]+=n
    for event in storage.all_records(con,'events'):
        day=event['date']
        if event.get('deleted') or day not in own:continue
        n=clock_minutes(event['end_time'])-clock_minutes(event['start_time']) if event.get('start_time') else event.get('minutes',0)
        if n:other_load[day]+=n;contributors[day].append(dict(kind='event',title=event['title'],minutes=n))
        clock_span('event',event)
    for day,minutes in own.items():
        budget=daily_budget(state,day)
        reference=shared['daily_minutes'] if shared and day>=shared['effective_from'] else None
        if budget is not None and minutes>budget or reference is not None and minutes+shared_use[day]>reference or minutes+other_load[day]>1440:
            warnings.append(dict(kind='estimated_load',severity='warning',date=day,dates=[day],module=goal['title'],
                estimated_minutes=minutes,reference_minutes=budget,shared_reference_minutes=reference,
                total_estimated_minutes=minutes+other_load[day],contributors=[dict(kind='goal',title='本次安排 · '+goal['title'],minutes=minutes),*contributors[day]],
                message=f'{day} 预计任务投入 {minutes} 分钟，每日参考 {budget} 分钟。负荷可能较重，可按任务情况调整；仍可保存，完成由你确认。'))
    for a in state.get('allocations',[]):
        if a.get('start_time') and any((owner,aid)!=(gid,a['id']) and (estimated or a.get('time_origin')=='estimated') and a['start_time']<end and start<a['end_time'] for owner,aid,start,end,estimated in spans[a['date']]):
            warnings.append(dict(kind='estimated_clock_overlap',severity='warning',date=a['date'],dates=[a['date']],module=goal['title'],
                message=f'{a["date"]} 的推算时段与其他安排重叠；已保留任务日期，请按实际情况调整，预计时段不限制保存。'))
    return warnings
