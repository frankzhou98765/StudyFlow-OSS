"""Explicit, one-week catch-up using the saved task ledger and calendar only."""
from collections import defaultdict
from datetime import date, timedelta
from functools import cache
from itertools import groupby
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import Field, StrictBool, StrictInt, model_validator

from . import availability, calendar_times, reschedule_scope, rollover, scheduling, storage, task_reschedule, workflow
from .contracts import StrictModel
from .planner import today
from .study_subjects import task_subjects, completion_dates


class TaskChoice(StrictModel):
    task_id: str = Field(min_length=1)
    remaining_minutes: StrictInt | None = Field(default=None, ge=1, le=1440)


class Options(reschedule_scope.Selection):
    strategy: Literal['reflow', 'gaps'] = 'reflow'
    use_rest_days: StrictBool = False
    extra_minutes: StrictInt = Field(default=0, ge=0, le=1440)


class Selection(Options):
    tasks: list[TaskChoice] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique(self):
        if len({t.task_id for t in self.tasks}) != len(self.tasks):
            raise ValueError('同一任务只能选择一次')
        return self


class Confirm(Selection):
    preview_hash: str = Field(min_length=64, max_length=64)


def boundary_for(con, state, start):
    goal = state['goal']
    summary = goal.get('summary') or {}
    fixed = summary.get('fixed_deadline') or goal.get('fixed_deadline')
    boundary = dict(date=fixed or date.max.isoformat(), label=(summary.get('fixed_deadline_label') or '固定考试') if fixed else '按学习日顺延', time=None, fixed=bool(fixed))
    for event in storage.all_records(con, 'events'):
        if event.get('deleted') or event['type'] != 'exam' or not (event.get('goal_id') == goal['id'] or event.get('set_id') == goal['study_set_id']):
            continue
        day = event.get('review_deadline') or event['date']
        if event['date'] >= str(today()) and day <= boundary['date']:
            clock = (event.get('start_time') or '00:00') if day == event['date'] else None
            if day < boundary['date'] or not boundary['time'] or clock and clock < boundary['time']:
                boundary = dict(date=day, label=event['title'] if day == event['date'] else event['title']+'复习截止', time=clock, fixed=True)
    return boundary


def calculate(con, gid, value):
    return reschedule_scope.preview(con, gid, value)


def apply(con, gid, value):
    return reschedule_scope.apply(con, gid, value)


def place(con, gid, value, *, scope, state, priorities=None, peer_rank=None):
    goal = state['goal']
    current, start = str(today()), str(value.start)
    if start < current:
        raise ValueError('开始日期不能早于今天')
    week_end = str(value.start + timedelta(days=6))
    cal = rollover.Calendar(con, state, current)
    choices = {} if peer_rank is not None else {t.task_id: t for t in value.tasks}
    if any(k not in cal.tasks for k in choices):
        raise HTTPException(404, '所选任务不属于当前计划')
    cal.read_occupancy(con, scope=scope)
    active = {f.get('task_id') for f in storage.all_records(con, 'focus_sessions')
              if f.get('goal_id') == gid and f['status'] in ('running', 'paused', 'review') and f.get('phase') == 'focus'}
    # Explicit unavailability is never relaxed by permission to use a rest day.
    hard_blocked = set((state.get('learning_proposal') or {}).get('excluded_dates', []))
    hard_blocked.update(cal.event_blocks)

    def amount(row):
        if 'reserved_minutes' in row:
            return row['reserved_minutes']
        if row['id'] in cal.remaining:
            return cal.remaining[row['id']]
        return cal.cost(row)

    def pending(rows):
        return [r for r in rows if amount(r) != 0] or [r for r in rows if r.get('reserved_minutes') != 0]

    @cache
    def budget_on(day):
        return scheduling.daily_budget(state, day)

    @cache
    def is_rest(day):
        return day in cal.blocked and day not in hard_blocked or availability.is_study(cal.conditions, day) is False or budget_on(day) == 0

    ordered = sorted(state['tasks'], key=lambda t: min(((r['date'], r['order']) for r in cal.rows[t['id']]), default=('9999', 0)))
    # Explicit prerequisites take precedence when older plans have conflicting date order.
    ordered = scheduling.ordered(ordered)
    subjects, subject_names = task_subjects(state)
    dependencies = {t['id']: list(t.get('dependencies', [])) for t in ordered}
    previous = {}
    for task in ordered:
        if task['status'] == 'done' or not cal.rows[task['id']]:
            continue
        course = subjects[task['id']]
        if course in previous and previous[course] not in dependencies[task['id']]:
            dependencies[task['id']].append(previous[course])
        previous[course] = task['id']
    successors = defaultdict(list)
    for key, deps in dependencies.items():
        for dep in deps:
            successors[dep].append(key)
    late = {k: sorted((r for r in cal.rows[k] if r['date'] < current and r.get('reserved_minutes') != 0), key=lambda r: (r['date'], r['order'])) for k in choices}
    boundary = boundary_for(con, state, value.start)
    view = dict(mode='batch', today=current, start=start, boundary=boundary, scope_count=len(choices), selected_count=len(choices),
                needed_minutes=0, available_minutes=None, changes=[], loads=[], reason='', can_apply=False, preview_hash=None,
                scheduled_count=0, shifted_count=0, unscheduled=[], overload_dates=[], completion=None, subjects=[], week=[], recovery=None,
                availability_note='请先在日历设置实际可学习时段，才能使用休息日或临时加时。' if (value.use_rest_days or value.extra_minutes) and not cal.prefs.windows else '')
    rejected, reject_actions, blocks = {}, {}, {}
    for key, rows in late.items():
        task = cal.tasks[key]
        if not rows or reschedule_scope.fixed(task, cal.rows[key], active):
            reject_actions[key] = 'selection'
            rejected[key] = '已完成、正在学习、保留了固定安排，或已没有逾期安排。'
            continue
        rows = [r for r in rows if amount(r) != 0] or rows
        amounts = [amount(r) for r in rows]
        override = choices[key].remaining_minutes
        if override is not None:
            weights = [n or 1 for n in amounts]
            total, cumulative, prior = sum(weights), 0, 0
            amounts = []
            for weight in weights:
                cumulative += weight
                share = override * cumulative // total
                amounts.append(share - prior)
                prior = share
        if any(n is None for n in amounts) or not sum(amounts):
            reject_actions[key] = 'duration'
            rejected[key] = '请填写这项任务预计还需的分钟数。'
            continue
        blocks[key] = [(rows, amounts, 'catchup')]
        view['needed_minutes'] += sum(amounts)

    week_dates = [str(value.start + timedelta(days=i)) for i in range(-1, 7)]
    calendar_days = {}

    def week_balance(sources, placed):
        balance = dict.fromkeys(week_dates, 0)
        for key, (row, minutes, _) in sources.items():
            for day in week_dates:
                if row['date'] <= day:
                    balance[day] += minutes - sum(p['duration'] for p in placed.get(key, ()) if p['date'] <= day)
        return balance

    def attempt(selected, committed):
        selected = set(selected)
        moving = {k: list(blocks[k]) for k in selected}
        baseline = committed['updated']

        def rows_for(key):
            return [part for row in cal.rows[key] for part in updated.get(row['id'], baseline.get(row['id'], [row]))]

        placed, updated = defaultdict(list), {}
        waiting = {}
        started = set()
        scoped = []
        for task in ordered:
            key = task['id']
            if task['status'] == 'done':
                continue
            original = rows_for(key)
            if key not in selected and (not original or peer_rank is None and any(r['date'] < current for r in pending(original))):
                waiting[key] = key
            else:
                root = next((waiting[d] for d in dependencies[key] if d in waiting), None)
                if root:
                    waiting[key] = root
            if key in selected:
                started.add(subjects[key])
                if key in waiting:
                    name = cal.tasks[waiting[key]]['title']
                    return None, ('selection', f'前面的未完成任务「{name}」需要一起选择补学。')
            if subjects[key] in started or peer_rank is not None:
                scoped.append(task)
        if value.strategy == 'reflow':
            for task in scoped:
                key = task['id']
                if key in waiting:
                    continue
                since = start if peer_rank is not None else current
                rows = sorted((r for r in cal.rows[key] if since <= r['date'] <= boundary['date'] and amount(r) != 0), key=lambda r: (r['date'], r['order']))
                if not rows or reschedule_scope.fixed(task, cal.rows[key], active):
                    continue
                for _, group in groupby(rows, key=lambda r: r['date']):
                    items = list(group)
                    amounts = [amount(r) for r in items]
                    if all(n is not None and n > 0 for n in amounts):
                        moving.setdefault(key, []).append((items, amounts, 'shift'))
        sources = {r['id']: (r, n, kind) for groups in moving.values() for rows, amounts, kind in groups for r, n in zip(rows, amounts)}
        by_day = defaultdict(list)
        for row in state['allocations']:
            if row['id'] not in sources:
                for part in baseline.get(row['id'], [row]):
                    by_day[part['date']].append(part)
        balance = week_balance({**committed['sources'], **sources}, committed['placed'])
        # Beyond the last exception the account repeats its weekly timetable.
        last_exception = max(week_end, *by_day, *cal.spans, *cal.untimed, *cal.blocked, *cal.shared_use, *scope.fixed_dates,
                             cal.shared['effective_from'] if cal.shared else start,
                             *(p['start'] for p in state.get('daily_budget_history', [])),
                             *(p['start'] for p in cal.conditions.get('availability_history', [])),
                             cal.conditions.get('weekday_minutes_from') or start)
        # Each day owns its remaining intervals. Only a successful placement consumes them.
        @cache
        def day_capacity(candidate):
            day = str(candidate)
            retained = by_day[day]
            reservations = tuple((cal.cost(r), r.get('start_time'), r.get('end_time')) for r in retained)
            stamp = day, reservations
            if stamp not in calendar_days:
                costs = [minutes for minutes, _, _ in reservations]
                booked = sum(c for c in costs if c is not None)
                free = [] if day in hard_blocked or None in costs else task_reschedule.day_intervals(cal, candidate, retained, boundary)
                calendar_days[stamp] = booked, free
            booked, free = calendar_days[stamp]
            return dict(booked=booked, free=free)

        for task in scoped:
            key = task['id']
            continuous = task.get('kind') in ('exam', 'mock_exam') or any(word in task['title'] for word in ('模考', '模拟考试', '整套试卷'))
            for rows, amounts, kind in moving.get(key, []):
                preds = [r for dep in dependencies[key] if cal.tasks[dep]['status'] != 'done' for r in pending(rows_for(dep))]
                if peer_rank is None and any(r['date'] < current for r in preds):
                    return None, ('selection', '前面的未完成任务需要一起选择补学。')
                followers = [r for dep in successors[key] if cal.tasks[dep]['status'] != 'done' for r in pending(rows_for(dep)) if r['id'] not in sources and r['date'] >= current]
                followers += [r for r in cal.rows[key] if r['id'] not in sources and r['date'] >= current and amount(r) != 0]
                prior = [r for old in cal.rows[key] for r in updated.get(old['id'], []) if amount(r) != 0]
                preds += prior
                first = max(start, goal['start_date'], task.get('not_before') or start, max((r['date'] for r in preds), default=start))
                gap = task.get('dependency_gap_days') or 0
                if gap and preds:
                    first = max(first, str(date.fromisoformat(max(r['date'] for r in preds)) + timedelta(days=gap)))
                if kind == 'shift':
                    first = max(first, rows[0]['date'])
                # Generated stage dates are a schedule; manual task dates remain constraints.
                last = min(boundary['date'], task.get('due_date') if task.get('manual_task') and task.get('due_date') else boundary['date'], min((r['date'] for r in followers), default=boundary['date']))
                candidate = date.fromisoformat(first)
                continuous_next = None
                for row, needed in zip(rows, amounts):
                    remaining = needed
                    stalled = 0
                    while remaining and str(candidate) <= last:
                        day = str(candidate)
                        recovering = day <= week_end and all(balance[d] > 0 for d in week_dates if d < day)
                        rest = is_rest(day)
                        allow_rest = bool(value.use_rest_days and recovering and rest and cal.prefs.windows)
                        extra = value.extra_minutes if recovering and not rest and cal.prefs.windows else 0
                        capacity = day_capacity(candidate)
                        budget = goal['daily_minutes'] if allow_rest else budget_on(day)
                        room = (budget if budget is not None else 1440) + extra - capacity['booked']
                        if len(scope.states) > 1:
                            joint_limit = max(scope.limit(day), budget or 0) if allow_rest else scope.limit(day)
                            room = min(room, joint_limit + extra - cal.external_use[day] - capacity['booked'])
                        if cal.shared and day >= cal.shared['effective_from']:
                            room = min(room, cal.shared['daily_minutes'] + extra - cal.shared_use[day] - capacity['booked'])
                        if rest and not allow_rest or budget is None and not cal.prefs.windows:
                            room = 0
                        free = capacity['free']
                        if peer_rank is not None and scope.priority_rows.get(day):
                            earlier = [r for rank, r in scope.priority_rows[day] if rank <= (rows[0]['date'], peer_rank)]
                            free = task_reschedule.reserve_intervals(cal, free, earlier)
                            reserved = sum(cal.cost(r) or 0 for r in earlier)
                            room = min(room, scope.limit(day) - cal.external_use[day] - capacity['booked'] - reserved)
                        lower = max((cal.span(r)[1]+cal.prefs.break_minutes for r in preds if r['date'] == day and r.get('start_time')), default=0)
                        if kind == 'shift' and day == rows[0]['date']:
                            lower = max(lower, min((cal.span(r)[0] for r in rows if r.get('start_time')), default=0))
                        upper = min((cal.span(r)[0]-cal.prefs.break_minutes for r in followers if r['date'] == day and r.get('start_time')), default=1440)
                        required = sum(amounts) if continuous else remaining
                        slot = next(((max(a, lower), min(b, upper)) for a, b in free if min(b, upper) > max(a, lower) and (not continuous or min(b, upper)-max(a, lower) >= required)), None)
                        maximum = cal.prefs.max_block_minutes if cal.prefs.auto_schedule else 1440
                        if continuous_next is not None:
                            required = remaining
                            room, slot = remaining, (continuous_next, continuous_next+remaining)
                        duration = min(remaining, room, maximum, slot[1]-slot[0] if slot else 0)
                        if duration <= 0 or continuous and (room < required or maximum < required):
                            if day > last_exception:
                                stalled += 1
                                if stalled == 7:
                                    return None, ('calendar', f'「{task["title"]}」还需{"连续 " if continuous else ""}{required if continuous else remaining} 分钟，之后的每周学习时段都无法容纳。')
                            if candidate == date.max:
                                break
                            candidate += timedelta(days=1)
                            continue
                        stalled = 0
                        begin = slot[0]
                        part = dict(date=day, duration=duration, start_time=calendar_times.clock(begin) if cal.prefs.windows else None,
                                    end_time=calendar_times.clock(begin+duration) if cal.prefs.windows else None)
                        placed[row['id']].append(part)
                        capacity['booked'] += duration
                        last_exception = max(last_exception, day)
                        capacity['free'] = list(rollover.free_intervals(capacity['free'], [(begin, begin+duration)], cal.prefs.break_minutes, 0, 1440))
                        if peer_rank is not None and scope.priority_rows.get(day):
                            scope.release_displaced(cal, day, capacity['free'], scope.limit(day) - cal.external_use[day] - capacity['booked'])
                        if day <= week_end:
                            for stamp in week_dates:
                                if stamp >= day:
                                    balance[stamp] -= duration
                        if continuous:
                            continuous_next = begin + duration
                        remaining -= duration
                    if remaining:
                        requirement = f'连续 {needed} 分钟' if continuous else f'剩余 {remaining} 分钟'
                        limit = boundary['label'] if boundary['fixed'] and last == boundary['date'] else '可排时段'
                        return None, ('calendar', f'「{task["title"]}」截至 {last}（{limit}）还有{requirement}未排入。')
                    parts = placed[row['id']]
                    if not parts:
                        updated[row['id']] = [{**row, 'reserved_minutes': 0}]
                        continue
                    # Split reservations, keeping the original task estimate and learning records.
                    if row['minutes'] and len(parts) > row['minutes']:
                        return None, ('duration', '任务预计时长过短，请先核对预计时长。')
                    cumulative, assigned = 0, 0
                    new_rows = []
                    for index, part in enumerate(parts):
                        cumulative += part['duration']
                        explicit_estimate = 'reserved_minutes' in row or key in choices and choices[key].remaining_minutes is not None
                        if not explicit_estimate and row['minutes'] >= needed:
                            share = cumulative + row['minutes'] - needed
                        else:
                            share = max(assigned+1, min(row['minutes']-(len(parts)-index-1), row['minutes']*cumulative//needed)) if row['minutes'] else 0
                        new = {**row, 'minutes': share-assigned, 'date': part['date'],
                               'date_origin': 'reschedule', 'original_study_date': row.get('original_study_date', row['date'])}
                        if explicit_estimate:
                            new['reserved_minutes'] = part['duration']
                        assigned = share
                        if len(parts) > 1:
                            new['source_allocation_id'] = row.get('source_allocation_id', row['id'])
                        if index:
                            new['id'] = uuid5(NAMESPACE_URL, f'catchup:{row["id"]}:{part["date"]}:{index}').hex
                        for field in ('start_time', 'end_time', 'time_origin', 'time_pending_reason'):
                            new.pop(field, None)
                        if part['start_time']:
                            new.update(start_time=part['start_time'], end_time=part['end_time'], time_origin='automatic')
                        if len(parts) == 1 and kind == 'shift' and part['date'] == row['date'] and (not row.get('start_time') or (part['start_time'], part['end_time']) == (row.get('start_time'), row.get('end_time'))):
                            new = row
                        new_rows.append(new)
                    updated[row['id']] = new_rows
        return dict(updated=updated, sources=sources, placed=placed), ''

    groups = defaultdict(list)
    for task in ordered:
        if task['id'] in choices:
            groups[subjects[task['id']]].append(task['id'])
    eligible = []
    for keys in groups.values():
        invalid = next((k for k in keys if k in rejected), None)
        if invalid:
            issue = f'「{cal.tasks[invalid]["title"]}」{rejected[invalid]}'
            for key in keys:
                rejected[key] = issue
                reject_actions[key] = reject_actions[invalid]
        else:
            eligible.append(keys)
    empty = dict(updated={}, sources={}, placed={})
    selected = [key for keys in eligible for key in keys]
    result, failure = attempt(selected, empty) if selected or peer_rank is not None else (None, '')
    if peer_rank is not None and result is None:
        view['reason'] = failure[1]
        return view, state
    accepted = set(selected)
    if result is None:
        result, accepted = empty, set()
        # When subjects compete at a hard limit, keep every other subject's bookings
        # reserved. Each independent queue either commits in full or releases its trial.
        for keys in eligible:
            if len(eligible) > 1:
                proposal, failure = attempt(keys, result)
            else:
                proposal = None
            if proposal is None:
                action, message = failure
                rejected.update(dict.fromkeys(keys, message))
                reject_actions.update(dict.fromkeys(keys, action))
            else:
                accepted.update(keys)
                for field in result:
                    result[field].update(proposal[field])
    for subject, keys in groups.items():
        failed = [k for k in keys if k in rejected]
        view['subjects'].append(dict(key=subject, name=subject_names[subject], scheduled=len(set(keys) & accepted),
            shifted=0, pending=len(failed), action=reject_actions.get(failed[0]) if failed else None, reason=rejected[failed[0]] if failed else '', before=None, after=None))
    view['subjects'].sort(key=lambda group: not group['pending'])
    for choice in choices.values():
        if choice.task_id in rejected:
            view['unscheduled'].append(dict(task_id=choice.task_id, subject_key=subjects[choice.task_id], title=cal.tasks[choice.task_id]['title'],
                minutes=sum(blocks[choice.task_id][0][1]) if choice.task_id in blocks else None, reason=rejected[choice.task_id]))
    if not accepted and peer_rank is None:
        view['reason'] = '所选任务仍待安排'
        return view, state
    updated = result['updated']
    if priorities is not None:
        for old_id, parts in updated.items():
            original, _, kind = result['sources'][old_id]
            for part in parts:
                priorities[part['id']] = '' if kind == 'catchup' else original['date']
    allocations = [part for row in state['allocations'] for part in updated.get(row['id'], [row])]
    changes = []
    for old_id, new_rows in updated.items():
        old, _, kind = result['sources'][old_id]
        if new_rows == [old]:
            continue
        for row in new_rows:
            if row.get('reserved_minutes') == 0:
                continue
            changes.append(dict(task_id=row['task_id'], title=cal.tasks[row['task_id']]['title'], subject_key=subjects[row['task_id']], kind=kind, from_dates=[old['date']],
                from_slots=[dict(date=old['date'], start_time=old.get('start_time'), end_time=old.get('end_time'))], to_date=row['date'],
                minutes=cal.cost(row), start_time=row.get('start_time'), end_time=row.get('end_time')))
    view.update(changes=sorted(changes, key=lambda c: c['kind'] != 'catchup'), scheduled_count=len(accepted),
                shifted_count=len({c['task_id'] for c in changes if c['kind'] == 'shift'}), can_apply=bool(changes))
    if rejected:
        view['reason'] = f'可排入 {len(accepted)} 项，另有 {len(rejected)} 项待处理。确认只应用下方列出的变化。'
    before, after, rows_by_day = defaultdict(int), defaultdict(int), defaultdict(list)
    old_finishes = completion_dates(cal.tasks, state['allocations'], subjects)
    new_finishes = completion_dates(cal.tasks, allocations, subjects)
    rows_by_task = defaultdict(list)
    for row in state['allocations']:
        before[row['date']] += cal.cost(row) or 0
    for row in allocations:
        after[row['date']] += cal.cost(row) or 0
        rows_by_day[row['date']].append(row)
        rows_by_task[row['task_id']].append(row)
    shifted = {c['task_id'] for c in changes if c['kind'] == 'shift'}
    for group in view['subjects']:
        subject = group['key']
        group.update(before=old_finishes.get(subject), after=new_finishes.get(subject) if not group['pending'] else None,
                     shifted=sum(subjects[k] == subject for k in shifted))
    dates = {d for c in changes for d in [*c['from_dates'], c['to_date']]}
    view['loads'] = [dict(date=d, before=before[d], after=after[d], budget=scheduling.daily_budget(state, d)) for d in sorted(dates)]
    view['overload_dates'] = [d['date'] for d in view['loads'] if d['date'] >= current and d['budget'] is not None and d['after'] > d['budget']]
    old_end = max(old_finishes.values(), default=current)
    new_end = max(new_finishes.values(), default=current)
    view['completion'] = dict(before=old_end, after=new_end, delta_days=(date.fromisoformat(new_end)-date.fromisoformat(old_end)).days)
    balance = week_balance(result['sources'], result['placed'])
    caught = None
    for i in range(7):
        day = str(value.start+timedelta(days=i))
        rest = is_rest(day)
        budget = 0 if rest else scheduling.daily_budget(state, day)
        if balance[day] == 0 and not rejected and caught is None:
            caught = day
        items = sorted(rows_by_day[day], key=lambda r: (r.get('start_time') or '99:99', r['order']))
        view['week'].append(dict(date=day, before=before[day], after=after[day], budget=budget, rest=rest,
            added_minutes=max(0, after[day]-(budget if budget is not None else after[day])),
            tasks=[dict(task_id=r['task_id'], title=cal.tasks[r['task_id']]['title'], minutes=cal.cost(r), start_time=r.get('start_time'), end_time=r.get('end_time'),
                        kind='catchup' if r['task_id'] in accepted else 'shift' if r['task_id'] in shifted else 'original') for r in items]))
    remaining = balance[week_end] + sum(u['minutes'] or 0 for u in view['unscheduled'])
    view['recovery'] = dict(until=week_end, caught_up_on=caught, remaining_minutes=remaining,
        extra_days=sum(not d['rest'] and d['added_minutes'] > 0 for d in view['week']), rest_days=sum(d['rest'] and d['after'] > 0 for d in view['week']),
        added_minutes=sum(d['added_minutes'] for d in view['week']), unselected_overdue_count=sum(t['id'] not in choices and t['status'] != 'done' and any(r['date'] < current and amount(r) != 0 for r in cal.rows[t['id']]) for t in ordered))
    if value.use_rest_days and remaining and any(d['rest'] and not cal.windows_on(date.fromisoformat(d['date'])) for d in view['week']):
        view['availability_note'] = '休息日还没有可学习时段。可在日历补充后重新预览。'
    first_catchup = min((c['to_date'] for c in changes if c['kind'] == 'catchup'), default=None)
    if first_catchup and first_catchup > week_end:
        view['availability_note'] = f'所选一周的可用时段和现有安排无法容纳本次补学。首次补学排在 {first_catchup}。'
    view['preview_hash'] = workflow.digest([gid, value.model_dump(mode='json', exclude={'preview_hash'}), state['revision'],
        storage.setting(con, 'calendar_revision', 1), calendar_times.preferences(con)['revision'], view, allocations])
    state['allocations'] = allocations
    changed_tasks = {c['task_id'] for c in changes}
    for task in state['tasks']:
        if task['id'] in changed_tasks:
            task.setdefault('original_study_date', task.get('date'))
            task_rows = [r for r in rows_by_task[task['id']] if r.get('reserved_minutes', cal.remaining.get(r['id'])) != 0]
            task['date'] = min(r['date'] for r in task_rows)
            if task.get('due_date') and not task.get('manual_task'):
                task['due_date'] = max(task['due_date'], max(r['date'] for r in task_rows))
            task.pop('rollover_conflict', None)
    if new_end > goal['end_date']:
        goal['end_date'] = new_end
        if goal.get('summary'):
            goal['summary']['deadline'] = new_end
    goal['expected_completion_date'] = new_end
    goal['subject_completion_dates'] = new_finishes
    return view, state
