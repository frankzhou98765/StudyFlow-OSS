"""Read-only overview of today's allocations, accepted focus intervals and deadlines."""
from datetime import date
from fastapi import HTTPException
from . import focus, scheduling, storage
from .daily_tasks import display_hint


def overview(con, set_id=None):
    at = focus.clock()
    today = at.astimezone(focus.BEIJING).date()
    all_sets = {s['id']:s for s in storage.all_records(con, 'study_sets')}
    if set_id:
        if set_id not in all_sets: raise HTTPException(404, '学习集不存在')
        if all_sets[set_id]['archived']: raise HTTPException(409, '学习集已归档，请重新选择')
    groups = {sid:s for sid,s in all_sets.items() if not s['archived'] and (not set_id or sid == set_id)}
    states = list(scheduling.calendar_states(con,set_id=set_id,include_paused=True))
    goal_ids = {s['goal']['id'] for s in states}
    goal_sets = {s['goal']['id']:s['goal']['study_set_id'] for s in states}
    scheduled = [s for s in states if s['goal'].get('participates')]
    tasks = []
    for state in scheduled:
        goal = state['goal']
        by_id = {t['id']:t for t in state['tasks']}
        grouped = {}
        for allocation in state.get('allocations', []):
            if allocation['date'] != str(today) or allocation['task_id'] not in by_id: continue
            task = by_id[allocation['task_id']]
            item = grouped.setdefault(task['id'], dict(task_id=task['id'], goal_id=goal['id'], set_id=goal['study_set_id'],
                title=task['title'], set_name=groups[goal['study_set_id']]['name'], status=task['status'],
                date=str(today), minutes=0, slots=[],goal_revision=state['revision'],**display_hint(task)))
            item['minutes'] += allocation['minutes']
            if allocation.get('start_time'):
                item['slots'].append(dict(start=allocation['start_time'], end=allocation['end_time']))
        for item in grouped.values(): item['slots'].sort(key=lambda slot:slot['start'])
        tasks.extend(grouped.values())
    tasks.sort(key=lambda item:(item['status']=='done',item['slots'][0]['start'] if item['slots'] else '99:99',item['set_name'],item['goal_id'],item['task_id']))
    task_groups=[]
    for sid,group in groups.items():
        items=[t for t in tasks if t['set_id']==sid]
        if items:task_groups.append(dict(set_id=sid,set_name=group['name'],total=len(items),completed=sum(t['status']=='done' for t in items),items=items[:5],has_more=len(items)>5))
    rows = [row for row in storage.all_records(con,'focus_sessions') if row['goal_id'] in goal_ids and row['outcome']=='accepted']
    recorded = focus.summarize(rows, at)
    days = recorded['days']
    milestones = []
    for state in scheduled:
        goal = state['goal']
        if goal.get('end_date') and goal['end_date'] >= str(today) and any(task['status']!='done' for task in state['tasks']):
            milestones.append(dict(id=goal['id'], type='goal', title=goal['title'], date=goal['end_date'],
                goal_id=goal['id'], set_id=goal['study_set_id'], set_name=groups[goal['study_set_id']]['name']))
    for event in storage.all_records(con,'events'):
        if event.get('deleted') or event['type']!='exam' or event['date'] < str(today): continue
        owner = event.get('set_id') or goal_sets.get(event.get('goal_id'))
        # Archived exams remain in the calendar, but do not represent current learning work.
        if event.get('goal_id') and event['goal_id'] not in goal_ids: continue
        if set_id and owner != set_id: continue
        if not event.get('goal_id') and owner and owner not in groups: continue
        milestones.append(dict(id=event['id'],type='exam',title=event['title'],date=event['date'],
            goal_id=event.get('goal_id'),set_id=owner,set_name=groups.get(owner,{}).get('name','个人安排')))
    milestones.sort(key=lambda item:(item['date'],item['type']!='exam',item['title'],item['id']))
    for item in milestones: item['days']=(date.fromisoformat(item['date'])-today).days
    return dict(today=str(today),timezone='Asia/Shanghai',set_id=set_id,scheduled_goal_count=len(scheduled),
        tasks=dict(total=len(tasks),completed=sum(t['status']=='done' for t in tasks),planned_minutes=sum(t['minutes'] for t in tasks),items=tasks[:5],has_more=len(tasks)>5,groups=task_groups),
        focus=dict(today_seconds=days[-1]['seconds'],today_rounds=days[-1]['rounds'],week_seconds=sum(d['seconds'] for d in days),
            week_rounds=sum(d['rounds'] for d in days),active_days=sum(d['seconds']>0 for d in days),days=days),
        milestones=milestones[:3],server_time=at.isoformat())
