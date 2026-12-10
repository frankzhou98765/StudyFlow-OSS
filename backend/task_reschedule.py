"""Preview and explicitly confirm a scoped move in the existing task ledger."""
from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, StrictInt

from . import availability, calendar_times, reschedule_scope, rollover, scheduling, storage, workflow
from .planner import today


class Selection(reschedule_scope.Selection):
    mode: Literal['single', 'course']
    count: StrictInt | None = Field(default=None, ge=1)
    remaining_minutes: StrictInt | None = Field(default=None, ge=1, le=1440)


class Confirm(Selection):
    preview_hash: str = Field(min_length=64, max_length=64)


def course_key(task):
    if task.get('course_node_id'):
        return ('chapter', task['course_node_id'])
    stage = task.get('phase_id') or task.get('phase')
    subject = task.get('exam_subject') or task.get('subject')
    if not (stage or task.get('module_id') or subject):
        return ('task',task['id'])
    return ('stage',stage,task.get('module_id'),subject)


def bound_exam(con, state, origin):
    goal = state['goal']
    summary = goal.get('summary') or {}
    fixed = summary.get('fixed_deadline') or goal.get('fixed_deadline')
    deadline = fixed or date.max.isoformat()
    boundary = dict(date=deadline, label=(summary.get('fixed_deadline_label') or '固定考试') if fixed else '按学习日顺延', time=None)
    events = (e for e in storage.all_records(con, 'events') if not e.get('deleted') and e['type']=='exam'
              and (e.get('goal_id')==goal['id'] or e.get('set_id')==goal['study_set_id'])
              and e['date']>=origin)
    for event in sorted(events, key=lambda e:(e.get('review_deadline') or e['date'], e.get('start_time') or '')):
        day = event.get('review_deadline') or event['date']
        if day<=deadline:
            boundary = dict(date=day, label=event['title'] if day==event['date'] else event['title']+'复习截止',
                            time=(event.get('start_time') or '00:00') if day==event['date'] else None)
            break
    return boundary


def capacity(cal, day, rows, cutoff, *, reference_limit=True, extra_minutes=0, rest_budget=None, allow_rest=False, scope=None):
    stamp = str(day)
    budget = scheduling.daily_budget(cal.state, stamp)
    if rest_budget is not None:
        budget = rest_budget
    elif budget is not None:
        budget += extra_minutes
    if not reference_limit and cal.prefs.windows:
        budget = None
    booked = sum(cal.cost(r) or 0 for r in rows)
    room = (budget if budget is not None else 1440) - booked
    if scope is not None and len(scope.states) > 1:
        room = min(room, scope.limit(stamp) + extra_minutes - booked - cal.external_use[stamp])
    if cal.shared and stamp>=cal.shared['effective_from'] and (reference_limit or not cal.prefs.windows):
        room = min(room, cal.shared['daily_minutes']+extra_minutes-cal.shared_use[stamp]-booked)
    if room<=0 or (not allow_rest and (stamp in cal.blocked or availability.is_study(cal.conditions,day) is False)) or (budget is None and not cal.prefs.windows):
        return 0, []
    free = day_intervals(cal, day, rows, cutoff)
    return min(room, sum(b-a for a,b in free)), free


def day_intervals(cal, day, rows, cutoff):
    stamp = str(day)
    latest = 1440
    if stamp==cutoff['date'] and cutoff['time']:
        latest = calendar_times.minute(cutoff['time']) if cal.prefs.windows else 0
    earliest = cal.now if stamp==cal.as_of else 0
    occupied = list(cal.spans[stamp])+[cal.span(r) for r in rows if r.get('start_time')]
    windows = cal.windows_on(day)
    for amount in cal.untimed[stamp]+[cal.cost(r) for r in rows if not r.get('start_time')]:
        if not amount:
            continue
        parts = rollover.slots(windows, occupied, cal.prefs.break_minutes, earliest, 1440, amount,
                               cal.prefs.max_block_minutes if cal.prefs.auto_schedule else 1440)
        if not parts:
            return []
        occupied.extend(parts)
    return list(rollover.free_intervals(windows, occupied, cal.prefs.break_minutes, earliest, latest))


def reserve_intervals(cal, free, rows):
    gap = cal.prefs.break_minutes
    free = list(rollover.free_intervals(free, [cal.span(r) for r in rows if r.get('start_time')], gap, 0, 1440))
    for row in rows:
        if row.get('start_time') or not cal.cost(row):
            continue
        parts = rollover.slots(free, [], gap, 0, 1440, cal.cost(row), cal.prefs.max_block_minutes if cal.prefs.auto_schedule else 1440)
        if not parts:
            return []
        free = list(rollover.free_intervals(free, parts, gap, 0, 1440))
    return free


def calculate(con, gid, tid, value):
    return reschedule_scope.preview(con, gid, value, tid)


def apply(con, gid, tid, value):
    return reschedule_scope.apply(con, gid, value, tid)


def place(con, gid, tid, value, *, scope, state, priorities=None):
    goal = state['goal']
    current = today()
    if value.start<current:
        raise ValueError('开始日期不能早于今天')
    cal = rollover.Calendar(con,state,str(current))
    anchor = cal.tasks.get(tid)
    if not anchor:
        raise HTTPException(404,'任务不存在')
    single = value.mode=='single'
    if (not single and value.remaining_minutes is not None) or (single and value.count is not None):
        raise ValueError('所选范围与顺延方式不匹配')
    active = {f.get('task_id') for f in storage.all_records(con,'focus_sessions') if f.get('goal_id')==gid
              and f['status'] in ('running','paused','review') and f.get('phase')=='focus'}

    def movable_rows(key):
        rows=sorted((r for r in cal.rows[key] if (not single or r['date']<str(current))
                     and r.get('reserved_minutes')!=0),key=lambda r:(r['date'],r['order']))
        outstanding=[r for r in rows if r.get('reserved_minutes',cal.remaining.get(r['id']))!=0]
        # A used-up estimate is not a completion record. Let the learner specify what is left.
        return outstanding or (rows if single else [])

    def fixed(task, rows):
        return (task['id'] in active or task.get('started_at') or any(
            r.get('locked') or r.get('manual_time') or r.get('manual_date')
            or r.get('start_time') and r.get('time_origin') not in ('automatic','estimated')
            or task['id']!=tid and not task.get('manual_task') and r.get('date_origin') in ('user','manual','explicit','selected')
            for r in rows))

    first = movable_rows(tid)
    origin = first[0]['date'] if first else anchor.get('date') or str(current)
    boundary = bound_exam(con,state,origin)
    chain = [anchor]
    fixed_next = None
    if not single:
        ranked = sorted((t for t in state['tasks'] if course_key(t)==course_key(anchor) and cal.rows[t['id']]),
                        key=lambda t:min((r['date'],r['order']) for r in cal.rows[t['id']]))
        if anchor in ranked:
            for task in ranked[ranked.index(anchor)+1:]:
                rows = movable_rows(task['id'])
                if task['status']=='done' or not rows:
                    continue
                if fixed(task,rows):
                    fixed_next = rows[0]
                    break
                chain.append(task)
    size = len(chain)
    chain = chain[:value.count] if value.count else chain
    view = dict(mode=value.mode, today=str(current), start=str(value.start), boundary=boundary, scope_count=size,
                selected_count=len(chain), needed_minutes=0, available_minutes=None, changes=[], loads=[],
                reason='', can_apply=False, preview_hash=None)
    if value.count and value.count>size:
        view['reason']='可顺延的课程数量已经变化，请重新选择范围。'
        return view,state
    if anchor['status']=='done' or not first or fixed(anchor,first):
        view['reason'] = '这项任务已完成、正在专注、保留了固定时段，或没有需要顺延的安排。'
        return view,state
    cal.read_occupancy(con, scope=scope)
    selected = {t['id']:movable_rows(t['id']) for t in chain}
    excluded = {r['id'] for rows in selected.values() for r in rows}
    by_day = defaultdict(list)
    old_load = defaultdict(int)
    for r in state['allocations']:
        old_load[r['date']] += cal.cost(r) or 0
        if r['id'] not in excluded:
            by_day[r['date']].append(r)
    blocks = []
    for task in chain:
        rows = selected[task['id']]
        groups = [(rows[0]['date'],rows)] if single else groupby(rows,key=lambda r:r['date'])
        for day, group in groups:
            items = list(group)
            amounts = [r['reserved_minutes'] if r.get('reserved_minutes') is not None else cal.remaining.get(r['id'],cal.cost(r)) for r in items]
            if single and value.remaining_minutes is not None:
                weights = [n or 1 for n in amounts]
                total, prior, cumulative = sum(weights),0,0
                amounts=[]
                for weight in weights:
                    cumulative+=weight
                    share=value.remaining_minutes*cumulative//total
                    amounts.append(share-prior)
                    prior=share
            if any(n is None for n in amounts) or not sum(amounts):
                view['reason']='这项任务还没有可用的预留时长。请先填写预计需要的分钟数。'
                return view,state
            blocks.append((task,day,items,amounts))
            view['needed_minutes']+=sum(amounts)

    successors=defaultdict(list)
    for task in state['tasks']:
        for dependency in task.get('dependencies',[]):
            successors[dependency].append(task['id'])
    new_rows={}
    examined=set()
    previous=None
    last_exception=max(str(value.start), *by_day, *cal.blocked, *cal.spans, *cal.untimed, *scope.fixed_dates,
                       *(x['start'] for x in state.get('daily_budget_history', [])),
                       *(x['start'] for x in cal.conditions.get('availability_history', [])),
                       cal.conditions.get('weekday_minutes_from') or str(value.start))
    for task, original, items, amounts in blocks:
        key=task['id']
        amount=sum(amounts)
        start=max(value.start,date.fromisoformat(max(original,goal['start_date'],task.get('not_before') or original)))
        if previous:
            gap=max(timedelta(0),date.fromisoformat(original)-previous[0])
            start=max(start,previous[1]+gap)
        last=min(boundary['date'], (task.get('due_date') if task.get('manual_task') else None) or boundary['date'])
        dependencies=[new_rows.get(r['id'],r) for dep in task.get('dependencies',[]) if cal.tasks.get(dep,{}).get('status')!='done' for r in cal.rows.get(dep,[])]
        followers=[r for dep in successors[key] if dep not in selected and cal.tasks[dep]['status']!='done' for r in cal.rows.get(dep,[])]
        if fixed_next:
            if fixed_next.get('start_time') and cal.prefs.windows:
                followers.append(fixed_next)
            else:
                last=min(last,str(date.fromisoformat(fixed_next['date'])-timedelta(days=1)))
        if single:
            followers.extend(r for r in cal.rows[key] if r['id'] not in excluded and r['date']>=str(current) and r.get('reserved_minutes')!=0)
        if dependencies:
            start=max(start,date.fromisoformat(max(r['date'] for r in dependencies)))
        if followers:
            last=min(last,min(r['date'] for r in followers))
        repeat_from = max(str(start), last_exception, max((r['date'] for r in dependencies), default=''))
        end=date.fromisoformat(last)
        if end == date.max:
            end = min(end, date.fromordinal(min(date.max.toordinal(), date.fromisoformat(repeat_from).toordinal()+7)))
        candidate=start
        while candidate<=end:
            day=str(candidate)
            examined.add(day)
            room,free=capacity(cal,candidate,by_day[day],boundary,scope=scope)
            lower=max((cal.span(r)[1] for r in dependencies if r['date']==day and r.get('start_time')),default=0)
            upper=min((cal.span(r)[0] for r in followers if r['date']==day and r.get('start_time')),default=1440)
            starts=(max(a,lower) for a,b in free if min(b,upper)-max(a,lower)>=amount)
            at=next(starts,None)
            if room>=amount and at is not None and (not cal.prefs.auto_schedule or amount<=cal.prefs.max_block_minutes):
                break
            candidate+=timedelta(days=1)
        else:
            limit='之后的每周学习时段' if last==date.max.isoformat() else last+' 前'
            view['reason']=f'从所选日期起，「{task["title"]}」在{limit}排不下连续 {amount} 分钟。可以调整时段或本次范围。'
            break
        use_clock=bool(cal.prefs.windows)
        first_time=at
        for row,n in zip(items,amounts):
            updated={**row,'original_study_date':row.get('original_study_date',row['date'])}
            if n:
                updated.update(date=day,date_origin='reschedule')
                for field in ('time_pending_reason','start_time','end_time','time_origin'):
                    updated.pop(field,None)
                if use_clock:
                    updated.update(start_time=calendar_times.clock(at),end_time=calendar_times.clock(at+n),time_origin='automatic')
                at+=n
            if n!=row['minutes'] or 'reserved_minutes' in row or value.remaining_minutes is not None:
                updated['reserved_minutes']=n
            new_rows[row['id']]=updated
            by_day[updated['date']].append(updated)
        previous=(date.fromisoformat(original),candidate)
        last_exception=max(last_exception,day)
        if priorities is not None:
            for row in items:
                priorities[row['id']]='' if key==tid else original
        for row in items:
            if all(row.get(field)==new_rows[row['id']].get(field) for field in ('date','start_time','end_time','reserved_minutes')):
                new_rows[row['id']]=row
        moved=any(new_rows[r['id']] is not r for r in items)
        view['changes'].append(dict(task_id=key,title=task['title'],changed=moved,from_dates=sorted({r['date'] for r in items}),
                                    from_slots=[dict(date=r['date'],start_time=r.get('start_time'),end_time=r.get('end_time')) for r in items],to_date=day,
                                    minutes=amount,start_time=calendar_times.clock(first_time) if use_clock else None,
                                    end_time=calendar_times.clock(at) if use_clock else None))
    changed_dates={r['date'] for r in new_rows.values()}|{r['date'] for rows in selected.values() for r in rows}
    for day in sorted(changed_dates|set(sorted(examined)[:7])):
        new=sum(cal.cost(r) or 0 for r in by_day[day])
        if not view['reason']:
            view['loads'].append(dict(date=day,before=old_load[day],after=new,budget=scheduling.daily_budget(state,day)))
    if view['reason']:
        view['changes']=[]
        # Count capacity before any provisional course move, releasing only the chosen work.
        stop=min(boundary['date'],last,str(end))
        total=0
        for n in range(max(0,(date.fromisoformat(stop)-value.start).days+1)):
            d=value.start+timedelta(days=n)
            retained=[r for r in by_day[str(d)] if r['id'] not in excluded]
            total+=capacity(cal,d,retained,boundary,scope=scope)[0]
        view['available_minutes']=total
        return view,state
    for prerequisite,dependents in successors.items():
        if cal.tasks.get(prerequisite,{}).get('status')=='done':
            continue
        for dependent in dependents:
            if (prerequisite not in selected and dependent not in selected) or cal.tasks[dependent]['status']=='done':
                continue
            before=[new_rows.get(r['id'],r) for r in cal.rows.get(prerequisite,[])]
            after=[new_rows.get(r['id'],r) for r in cal.rows.get(dependent,[])]
            if before and after and max((r['date'],r.get('end_time') or '') for r in before)>min((r['date'],r.get('start_time') or '24:00') for r in after):
                view.update(changes=[],loads=[],reason='这次移动会越过已有的前置任务，请调整开始日期或一起顺延相关课程。')
                return view,state
    if not any(c['changed'] for c in view['changes']) and not value.additional_set_ids:
        view['reason']='现有安排已经符合这个开始日期。'
        return view,state
    view['can_apply']=True
    view['preview_hash']=workflow.digest([gid,tid,value.model_dump(mode='json',exclude={'preview_hash'}),state['revision'],
        storage.setting(con,'calendar_revision',1),calendar_times.preferences(con)['revision'],view,new_rows])
    state['allocations']=[new_rows.get(r['id'],r) for r in state['allocations']]
    for task in chain:
        if not any(new_rows[r['id']] != r for r in selected[task['id']]):
            continue
        rows=[new_rows.get(r['id'],r) for r in cal.rows[task['id']]]
        task.setdefault('original_study_date',task.get('date'))
        task['date']=min(r['date'] for r in rows if r.get('reserved_minutes',cal.remaining.get(r['id']))!=0)
        if task.get('due_date') and not task.get('manual_task'):
            task['due_date']=max(task['due_date'], max(r['date'] for r in rows))
        task.pop('rollover_conflict',None)
    finish=reschedule_scope.completion(state)
    if finish>goal['end_date']:
        goal['end_date']=finish
        if goal.get('summary'):
            goal['summary']['deadline']=finish
    return view,state
