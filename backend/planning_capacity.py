"""Small, goal-private constraints for a single requested date window."""
from datetime import date, timedelta
from collections import defaultdict
from . import scheduling,storage,calendar_times,availability


def load_receipt(start,days,weekdays,daily_reference,work=None,*,task_scope='not_generated',availability_by_date=None):
    """Compare one task set with reference minutes for exactly the same dates."""
    first=date.fromisoformat(start);allowed=None if weekdays is None else set(weekdays);daily=[];weeks={}
    for offset in range(days):
        stamp=first+timedelta(days=offset);day=str(stamp)
        available=None if allowed is None else stamp.isoweekday() in allowed
        if availability_by_date is not None:available=availability_by_date.get(day)
        reference=daily_reference.get(day) if isinstance(daily_reference,dict) else daily_reference
        item=dict(date=day,reference_minutes=0 if available is False else reference if available else None,
                  study_day=available,task_minutes=None if work is None else 0,unknown_entries=0)
        daily.append(item);weeks.setdefault(str(stamp-timedelta(days=stamp.isoweekday()-1)),[]).append(item)
    by_date={d['date']:d for d in daily}
    for entry in work or []:
        item=by_date.get(entry['date'])
        if item is None:continue
        minutes=entry.get('minutes')
        if type(minutes) is not int or minutes<0:item['unknown_entries']+=1;item['task_minutes']=None
        elif item['task_minutes'] is not None:item['task_minutes']+=minutes
    def summarize(rows):
        reference=None if any(d['reference_minutes'] is None for d in rows) else sum(d['reference_minutes'] for d in rows)
        actual=None if any(d['task_minutes'] is None for d in rows) else sum(d['task_minutes'] for d in rows)
        difference=None if reference is None or actual is None else actual-reference
        return dict(start_date=rows[0]['date'],end_date=rows[-1]['date'],calendar_days=len(rows),study_days=None if any(d['study_day'] is None for d in rows) else sum(d['study_day'] for d in rows),
                    reference_minutes=reference,task_minutes=actual,difference_minutes=difference,
                    comparison='unknown' if difference is None else 'above_reference' if difference>0 else 'below_reference' if difference<0 else 'equal_reference')
    return dict(unit='minutes',task_scope=task_scope,window=summarize(daily),daily=daily,
                calendar_weeks=[dict(week_start=week,**summarize(rows)) for week,rows in weeks.items()],advisory=True,
                rule='每一行只比较该起止日期内同一任务集合与可学习日参考；自然周首末段只统计窗口内日期。未生成、缺失分钟和保留但未读取的用量保持未知。参考不是硬上限，也不代表实际空闲或掌握。')


def context(con,state,window):
    budget=window['budget'];totals,spans,blocked=scheduling.occupied(con,state['goal']['id'])
    values={**state['goal'],**state.get('learning_proposal',{}).get('goal',{}),'daily_minutes':budget}
    values.update({key:window[key] for key in availability.OPTIONAL_FIELDS if key in window})
    patterned=values.get('weekday_minutes') is not None or bool(values.get('availability_history'))
    prefs=calendar_times.preferences(con)['preferences'];limits=[]
    # Timed commitments are subtracted by interval intersection. Untimed work
    # still consumes capacity, without pretending it already has a clock slot.
    timed=defaultdict(int)
    for stamp,items in spans.items():
        timed[stamp]=sum(scheduling.clock_minutes(b)-scheduling.clock_minutes(a) for a,b in items)
    start=date.fromisoformat(window['start'])
    for i in range(window['days']):
        stamp=start+timedelta(days=i);day=str(stamp)
        reference=availability.daily(values,day) if patterned else budget
        if reference is None:
            limits.append(dict(date=day,minutes=None));continue
        capacity=max(0,min(reference,1440-totals[day]))
        from .shared_budgets import remaining
        shared=remaining(con,state['goal']['id'],day)
        if shared:capacity=min(capacity,shared['minutes'])
        if day in blocked:capacity=0
        elif prefs['windows']:
            free=0
            for w in prefs['windows']:
                if w['weekday']!=stamp.isoweekday():continue
                pieces=[(calendar_times.minute(w['start']),calendar_times.minute(w['end']))]
                gap=prefs['break_minutes']
                for a,b in spans[day]:
                    low,high=calendar_times.minute(a)-gap,calendar_times.minute(b)+gap
                    pieces=[p for x,y in pieces for p in ((x,min(y,low)),(max(x,high),y)) if p[0]<p[1]]
                free+=sum(y-x for x,y in pieces)
            capacity=min(capacity,max(0,free-max(0,totals[day]-timed[day])))
        if patterned or capacity<budget:limits.append(dict(date=day,minutes=capacity))
    return dict(default_daily_minutes=None if patterned else budget,daily_limits=limits,advisory=True,unavailable_dates=sorted(blocked),paused=not state['goal'].get('participates',True),
                note='daily_limits只作预计负荷参考，不拒绝或削减任务；unavailable_dates是用户明确不可学习的日期。保留目标期限和全部模块。暂停计划的生成不启用排期。缺少完成记录不等于失败，不为填满参考时间添加任务。')
