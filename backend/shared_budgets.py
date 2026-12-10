"""Explicit shared study budgets; individual goal budgets never imply these."""
from datetime import date
from collections import defaultdict
from fastapi import HTTPException
from pydantic import Field,StrictInt
from .contracts import StrictModel
from . import db,storage,scheduling


class Request(StrictModel):
    goal_ids:list[str]=Field(min_length=2,max_length=20)
    daily_minutes:StrictInt=Field(ge=1,le=1440)
    effective_from:date
    calendar_revision:int
    confirmed:bool=False


def groups(con):
    return storage.setting(con,'chat.shared_budgets',[])


def preview(con,set_id,value):
    storage.require_active_set(con,set_id)
    if len(set(value.goal_ids))!=len(value.goal_ids):raise ValueError('请选择不同目标')
    states=[db.goal_read(con,gid) for gid in value.goal_ids]
    if any(s['goal']['study_set_id']!=set_id for s in states):raise HTTPException(404,'目标不属于当前学习集')
    if value.calendar_revision!=storage.setting(con,'calendar_revision',1):raise HTTPException(409,'日历已变化，请刷新共同时间预览')
    totals=defaultdict(int);contributors=defaultdict(list)
    for state in states:
        if not state['goal'].get('participates',True):continue
        own=defaultdict(int)
        for a in state.get('allocations',[]):
            if a['date']>=str(value.effective_from):own[a['date']]+=a['minutes']
        for day,n in own.items():totals[day]+=n;contributors[day].append(dict(goal_id=state['goal']['id'],title=state['goal']['title'],minutes=n))
    return dict(set_id=set_id,goal_ids=value.goal_ids,daily_minutes=value.daily_minutes,effective_from=str(value.effective_from),calendar_revision=value.calendar_revision,
                priorities=[dict(goal_id=s['goal']['id'],title=s['goal']['title']) for s in states],
                conflicts=[dict(date=d,required=n,available=value.daily_minutes,contributors=contributors[d]) for d,n in sorted(totals.items()) if n>value.daily_minutes],
                notice='仅在确认后记录这些目标的共同时间参考和优先顺序；已有任务保持，超出参考只提示，不拦截任务保存。单个目标的可用时间不会自动成为共同预算。')


def save(con,set_id,value):
    result=preview(con,set_id,value)
    if not value.confirmed:raise ValueError('请先确认共同时间预览')
    old=groups(con)
    # One active scope per goal, so changing a group never leaves hidden caps.
    overlapping=[g for g in old if set(g['goal_ids']) & set(value.goal_ids)]
    if any(set(g['goal_ids'])!=set(value.goal_ids) for g in overlapping):raise ValueError('部分目标已有不同共同预算，请先选择该预算的全部目标后调整')
    group={k:result[k] for k in ('set_id','goal_ids','daily_minutes','effective_from','priorities')}
    storage.set_setting(con,'chat.shared_budgets',[g for g in old if g not in overlapping]+[group])
    storage.set_setting(con,'calendar_revision',value.calendar_revision+1)
    return {**result,'calendar_revision':value.calendar_revision+1,'saved':True}


def remaining(con,gid,day):
    group=next((g for g in groups(con) if gid in g['goal_ids'] and day>=g['effective_from']),None)
    if not group:return None
    used=0;contributors=[]
    for state in scheduling.calendar_states(con,set_id=group['set_id']):
        if state['goal']['id']==gid or state['goal']['id'] not in group['goal_ids']:continue
        minutes=sum(a['minutes'] for a in state['allocations'] if a['date']==day)
        used+=minutes
        if minutes:contributors.append(dict(goal_id=state['goal']['id'],title=state['goal']['title'],minutes=minutes))
    return dict(minutes=max(0,group['daily_minutes']-used),daily_minutes=group['daily_minutes'],other_minutes=used,contributors=contributors,goal_ids=group['goal_ids'])
