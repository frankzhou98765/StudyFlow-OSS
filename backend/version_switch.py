"""Select a saved schedule while retaining accumulated learning facts."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException

from . import calendar_times, db, focus, plan_queries, storage, version_restore, workflow
from .contracts import Revision
from .daily_tasks import overdue_work
from .planner import today


class Switch(Revision):
    set_id: str


def original_allocations(version):
    if 'allocations' in version:
        return version['allocations']
    # Early plans stored one dated task per day entry, without allocation IDs.
    return [dict(id=uuid5(NAMESPACE_URL, f"studyflow:{version['id']}:{t['id']}").hex,
                 task_id=t['id'], date=t['date'], minutes=t['minutes'], order=i,
                 step=t.get('description', ''), acceptance=t.get('completion_standard') or t.get('description', ''),
                 locked=t['status']=='done')
            for i,t in enumerate(version['tasks']) if t.get('date') and not t.get('unscheduled')]


def learning_facts(state):
    facts = {c['task_id']: {'status': c['status'], 'actual_minutes': c['actual_minutes']}
             for c in state.get('checkins', [])}
    facts.update(state.get('inactive_version_progress', {}))
    facts.update({t['id']: {'status': t['status'], 'actual_minutes': t.get('actual_minutes', 0)}
                  for t in state['tasks']})
    return facts


def calendar_from_history(state, version):
    """Recover the week index for older snapshots that saved proposals and dates separately."""
    proposal = version.get('learning_proposal') or {}
    if proposal.get('granularity') != 'day':
        return None
    days = [a['date'] for a in version.get('allocations', [])]
    themes = {}
    for item in state['versions']:
        plan = item.get('learning_proposal') or {}
        if plan.get('window_start') and plan.get('window_days'):
            start = date.fromisoformat(plan['window_start'])
            days.extend((str(start), str(start + timedelta(days=plan['window_days']-1))))
            themes.update((r['start'],r['theme']) for r in plan.get('week_themes', []))
        if item['id']==version['id']:
            break
    if days:
        return dict(start=min(days), end=max(days), themes=[dict(start=d,theme=themes[d]) for d in sorted(themes)])


def schedule(state, vid):
    version = version_restore.version(state, vid)
    facts = learning_facts(state)
    modules = {m['id']: m for m in version.get('modules', [])}
    slots = defaultdict(list)
    for row in original_allocations(version):
        slots[row['task_id']].append(row)
    rows = []
    as_of = today().isoformat()
    for task in version['tasks']:
        task = {**task, **facts.get(task['id'], {})}
        saved = sorted(slots[task['id']], key=lambda a: (a['date'], a.get('start_time') or ''))
        parts = [dict(date=a['date'],start_time=a.get('start_time'),end_time=a.get('end_time'),
                      minutes=a['minutes'] if a.get('estimate_known',True) else None) for a in saved]
        task_day = None if task.get('unscheduled') or ('allocations' in version and state.get('planning_version')==2) else task.get('date')
        day = parts[0]['date'] if parts else task_day
        late = [a for a in saved if a['date']<as_of and a.get('reserved_minutes')!=0]
        partial = saved if task['status']=='partial' and task.get('plan_item_id') else []
        module = modules.get(task.get('module_id'), {})
        rows.append(dict(id=task['id'], title=task['title'], subject=task.get('exam_subject') or
                         module.get('exam_subject') or task.get('subject') or module.get('name') or '',
                         date=day, slots=parts, minutes=task['minutes'] if task.get('estimate_known',True) else None,
                         status=task['status'], overdue=bool(overdue_work(task,late,partial,as_of))))
    rows.sort(key=lambda r: (r['date'] is None, r['date'] or ''))
    current = next((v for v in state['versions'] if v['id']==state.get('active_version_id')), state['versions'][-1])
    return dict(revision=state['revision'], current={k:current[k] for k in ('id','number','end_date')},
                rows=rows, overdue=sum(r['overdue'] for r in rows),
                done=sum(r['status']=='done' for r in rows))


def activate(con, gid, vid, request):
    state = db.goal_read(con, gid)
    if state['goal']['study_set_id'] != request.set_id:
        raise HTTPException(404, '目标不属于当前学习集')
    storage.require_active_set(con, request.set_id)
    workflow.revision(state, request.expected_revision)
    version = version_restore.version(state, vid)
    if vid == (state.get('active_version_id') or state['versions'][-1]['id']):
        return plan_queries.public_overview(con, gid)

    facts = learning_facts(state)
    tasks = deepcopy(version['tasks'])
    ids = {t['id'] for t in tasks}
    session = focus.active(con)
    if session and session.get('goal_id') == gid and session.get('task_id') and session['task_id'] not in ids:
        raise HTTPException(409, '请先结束当前任务的专注计时，再切换到这个版本。')
    for task in tasks:
        task.update(facts.get(task['id'], {}))
    state['inactive_version_progress'] = {tid: f for tid, f in facts.items() if tid not in ids}
    state.update(tasks=tasks, allocations=deepcopy(original_allocations(version)), active_version_id=vid,
                 revision=state['revision'] + 1)
    goal = state['goal']
    goal.update(daily_minutes=version['daily_minutes'], end_date=version['end_date'])
    if 'goal_summary' in version:
        goal['summary'] = deepcopy(version['goal_summary'])
    if goal.get('summary'):
        goal['summary'].update(daily_budget=goal['daily_minutes'], deadline=goal['end_date'])
        goal['start_date'] = goal['summary'].get('start_date') or goal['start_date']
        for key in ('weekday_minutes','weekday_minutes_from','availability_history'):
            if key in goal['summary']:
                goal[key] = deepcopy(goal['summary'][key])
            else:
                goal.pop(key,None)
    for key in ('stages','modules','course_catalog','learning_proposal','proposal_origin',
                'daily_budget_history','planning_windows','learning_calendar','earlier_plan_items'):
        if key in version:
            state[key] = deepcopy(version[key])
        elif key not in ('stages','modules'):
            state.pop(key, None)
    if 'learning_calendar' not in version:
        calendar = calendar_from_history(state,version)
        if calendar:
            state['learning_calendar'] = calendar
    if 'planning_scope' in version:
        state.setdefault('outline_ref', {}).update(planning_scope=deepcopy(version['planning_scope']),
                                                  target_context=deepcopy(version.get('target_context', {})))
    pending = storage.setting(con, calendar_times.QUEUE, {})
    if gid in pending:
        del pending[gid]
        storage.set_setting(con, calendar_times.QUEUE, pending)
    db.store_goal(con, state)
    storage.set_setting(con, 'calendar_revision', storage.setting(con, 'calendar_revision', 1)+1)
    return plan_queries.public_overview(con, gid)
