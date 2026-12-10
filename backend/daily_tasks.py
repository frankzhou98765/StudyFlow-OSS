"""Daily execution reads the existing task ledger; progress counts task identities."""
from collections import defaultdict
from datetime import timedelta
from . import scheduling,storage
from .planner import today
from .rollover import remaining_allocations


def display_hint(task):
    """Small display-only hints; full content is still read on demand."""
    description=task.get('description') or ''
    return dict(description_preview=description[:180],has_details=bool(task.get('steps') or description.strip() and
                (description.strip()!=task['title'].strip() or not task.get('manual_task') and ('\n' in description or '①' in description))),
                **{k:task[k] for k in ('proposal_block','learning_topic','manual_task','estimate_known','exam_subject') if k in task},
                **({'daily_task':description,'completion_standard':task['completion_standard']} if task.get('completion_standard') else {}))


def quantity_label(task):
    quantity=task.get('quantity') or {}
    value=quantity.get('value');unit=quantity.get('unit')
    return f'{value}{unit}' if type(value) is int and value>0 and isinstance(unit,str) and 0<len(unit)<=8 else None


def overdue_work(task, late, partial_rows, current):
    if not late or task['status']=='done':
        return None
    credits=remaining_allocations(task,partial_rows)
    minutes=sum(a.get('reserved_minutes',credits.get(a['id'],a['minutes'])) for a in late)
    future=sum(a.get('reserved_minutes',credits.get(a['id'],a['minutes'])) for a in partial_rows if a['date']>=current)
    # Earlier split sessions may already be credited while a later session is still due.
    if minutes or not future:
        return dict(date=min(a['date'] for a in late), minutes=minutes, estimate_known=minutes>0)


def listing(con,set_id,day,*,unscheduled=False,include_paused=False,offset=0,limit=60,overdue_offset=0):
    group=storage.require_active_set(con,set_id)
    start=day-timedelta(days=day.weekday());end=start+timedelta(days=6)
    days={str(start+timedelta(days=i)):{} for i in range(7)}
    weekly={};todo=[];goals=[];overdue=[]
    current=str(today())
    for state in scheduling.calendar_states(con,set_id=set_id,include_paused=include_paused):
        goal=state['goal'];goals.append(dict(id=goal['id'],title=goal['title'],revision=state['revision'],participates=goal.get('participates',True),
                                         expected_completion_date=goal.get('expected_completion_date')))
        dates=defaultdict(set);slots=defaultdict(list);missed=defaultdict(list);partial_rows=defaultdict(list)
        partial={t['id'] for t in state['tasks'] if t['status']=='partial' and t.get('plan_item_id')}
        for allocation in state.get('allocations',[]):
            dates[allocation['task_id']].add(allocation['date'])
            if allocation['task_id'] in partial:
                partial_rows[allocation['task_id']].append(allocation)
            if allocation['date']<current and allocation.get('reserved_minutes')!=0:
                missed[allocation['task_id']].append(allocation)
            if allocation.get('start_time'):slots[(allocation['task_id'],allocation['date'])].append(dict(start=allocation['start_time'],end=allocation['end_time']))
        for index,task in enumerate(state['tasks']):
            scheduled=dates[task['id']] or ({task['date']} if task.get('date') else set())
            item=dict(task_id=task['id'],goal_id=goal['id'],set_id=set_id,goal_title=goal['title'],set_name=group['name'],
                title=task['title'],status=task['status'],goal_revision=state['revision'],module_id=task.get('module_id'),
                quantity_label=quantity_label(task),order=index,scheduled_dates=sorted(scheduled),minutes=task['minutes'],**display_hint(task))
            if task.get('subject'):item['subject']=task['subject']
            if task.get('rollover_conflict'):item['rollover_conflict']=task['rollover_conflict']
            if goal.get('participates',True) and (late:=overdue_work(task,missed[task['id']],partial_rows.get(task['id'],[]),current)):
                overdue.append(dict(task_id=task['id'],goal_id=goal['id'],title=task['title'],
                                    subject=task.get('subject') or task.get('exam_subject'),**late))
            if not scheduled:todo.append({**item,'date':None,'slots':[]})
            for scheduled_day in sorted(scheduled):
                if scheduled_day in days:
                    key=(goal['id'],task['id']);weekly[key]=item
                    days[scheduled_day][key]={**item,'date':scheduled_day,'slots':sorted(slots[(task['id'],scheduled_day)],key=lambda s:s['start'])}
    items=todo if unscheduled else list(days[str(day)].values())
    items.sort(key=lambda t:(t['status']=='done',t['slots'][0]['start'] if t['slots'] else '99:99',t['goal_id'],t['order']))
    overdue.sort(key=lambda r:(r['date'],r['goal_id'],r['task_id']),reverse=True)
    return dict(set_id=set_id,set_name=group['name'],selected_date=str(day),week_start=str(start),week_end=str(end),
        week=dict(total=len(weekly),completed=sum(t['status']=='done' for t in weekly.values())),
        days=[dict(date=d,total=len(rows),completed=sum(t['status']=='done' for t in rows.values())) for d,rows in days.items()],
        today=current,overdue=overdue[overdue_offset:overdue_offset+10],overdue_total=len(overdue),overdue_offset=overdue_offset,
        unscheduled_count=len(todo),goals=goals,items=items[offset:offset+limit],total=len(items),offset=offset,limit=limit,
        next_offset=offset+limit if offset+limit<len(items) else None)
