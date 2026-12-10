"""Calendar arithmetic for chat, independent of model estimates."""
from datetime import date, timedelta
from . import availability


def remaining_capacity(profile, as_of):
    first=max(as_of,date.fromisoformat(profile['start_date']))
    last=date.fromisoformat(profile['deadline'])
    span=max(0,(last-first).days+1)
    weekdays=set(availability.weekdays(profile))
    references=availability.dated(profile,first,span)
    study_days=sum(availability.is_study(profile,stamp) for stamp in references)
    unknown=sum(value is None for value in references.values())
    minutes=sum(references.values()) if not unknown else None
    return dict(as_of=str(as_of),start_date=str(first),end_date=str(last),calendar_days=span,
                study_days=study_days,daily_minutes=profile['daily_budget'] if profile.get('weekday_minutes') is None else None,minutes_upper=minutes,
                hours_upper=round(minutes/60,2) if minutes is not None else None,weekdays=sorted(weekdays),
                weekday_minutes=profile.get('weekday_minutes'),unknown_reference_days=unknown,
                quantity_kind='calendar_capacity_upper_bound',capacity_sufficiency='not_assessed',
                completion_effort_minutes_estimate=None,effective_minutes_after_losses=None,
                advisory=True,notice='从今日与目标开始日较晚者起，含截止日，排除不可学习日；过去日期不计。按讨论条件计算的理论参考，未扣今日已用时间、已排任务或其他目标占用，不代表剩余空闲或已掌握；不是所需学习时长预测，不是生成或完成任务的门槛。')


def plan_facts(state, session, as_of):
    """A small current receipt, separate from narrative history and budget limits."""
    if not state:return None
    gid=state['goal']['id'];ids={t['id'] for t in state['tasks']};daily={};unknown=0;unknown_dates=set()
    for allocation in state.get('allocations',[]):
        stamp=allocation['date']
        if allocation['task_id'] in ids and str(as_of)<=stamp<=state['goal']['end_date']:
            daily.setdefault(stamp,0);minutes=allocation.get('minutes')
            if type(minutes) is int and minutes>=0:daily[stamp]+=minutes
            else:unknown+=1;unknown_dates.add(stamp)
    route=state.get('learning_proposal') or {};window=None
    if route.get('window_start'):
        window=dict(start_date=route['window_start'],end_date=str(date.fromisoformat(route['window_start'])+timedelta(days=route['window_days']-1)),status='saved')
    window_load=None;full_window_load=None
    if window:
        selected={stamp:value for stamp,value in daily.items() if window['start_date']<=stamp<=window['end_date']}
        uncertain=any(stamp in unknown_dates for stamp in selected)
        window_load=dict(start_date=window['start_date'],end_date=window['end_date'],as_of=str(as_of),dates_with_tasks=len(selected),total_minutes=None if uncertain else sum(selected.values()),minimum_daily_minutes=None if uncertain else min(selected.values(),default=0),maximum_daily_minutes=None if uncertain else max(selected.values(),default=0))
        from . import planning_capacity,scheduling
        weekdays=route.get('goal',{}).get('weekdays') or (state['goal'].get('summary') or {}).get('available_weekdays')
        work=[a for a in state.get('allocations',[]) if a['task_id'] in ids]
        references={str(date.fromisoformat(window['start_date'])+timedelta(days=i)):scheduling.daily_budget(state,str(date.fromisoformat(window['start_date'])+timedelta(days=i))) if state['goal'].get('daily_minutes') is not None else None for i in range(route['window_days'])}
        availability_by_date={day:availability.is_study({**state['goal'],'weekdays':weekdays},day) for day in references}
        full_window_load=planning_capacity.load_receipt(window['start_date'],route['window_days'],weekdays,references,work,task_scope='saved_window_allocations',availability_by_date=availability_by_date)
        remaining_start=max(window['start_date'],str(as_of));remaining_days=(date.fromisoformat(window['end_date'])-date.fromisoformat(remaining_start)).days+1
        window_load['load_receipt']=planning_capacity.load_receipt(remaining_start,remaining_days,weekdays,references,work,task_scope='saved_allocations_from_as_of',availability_by_date=availability_by_date) if remaining_days>0 else None
    latest=next((p for p in reversed(session.get('learning_proposals',[])) if gid in {p.get('target_goal_id'),p.get('goal_id')}),None)
    return dict(goal_id=gid,goal_revision=state['revision'],formal_plan_status='published',saved_window=window,
                latest_proposal=dict(id=latest['id'],status=latest['status']) if latest else None,saved_window_allocations=window_load,saved_window_load_receipt=full_window_load,
                calendar_allocations_from_today=dict(dates_with_tasks=len(daily),total_minutes=None if unknown else sum(daily.values()),
                    minimum_daily_minutes=None if unknown else min(daily.values(),default=0),maximum_daily_minutes=None if unknown else max(daily.values(),default=0),
                    unknown_minutes_allocations=unknown),
                notice='这是当前正式数据，优先于历史助手文字。saved_window已保存，不能说仍是未保存草案；另一份新草案仍单独待确认。日历分钟来自实际安排，包含今日记录，不等于讨论的每日时间上限，也不用于推断掌握程度或预算变化后必定只能完成原任务的几分之一。')
