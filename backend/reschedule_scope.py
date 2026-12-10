"""One explicit set selection for daily catch-up and course rescheduling."""
from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from pydantic import Field, model_validator

from . import calendar_times, db, plan_directory, rollover, scheduling, storage, workflow
from .contracts import StrictModel
from .planner import snapshot, today
from .study_subjects import update_schedule_forecast


class Selection(StrictModel):
    set_id: str = Field(min_length=1)
    start: date
    additional_set_ids: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def distinct_sets(self):
        ids = self.additional_set_ids
        if self.set_id in ids or len(ids) != len(set(ids)) or any(not sid.strip() for sid in ids):
            raise ValueError('请分别选择当前学习集以外的学习集。')
        return self

    def receipt_payload(self):
        # Existing confirmations predate the scope field.
        return self.model_dump(mode='json', exclude=set() if self.additional_set_ids else {'additional_set_ids'})


class Scope:
    def __init__(self, con, states):
        self.states = states
        self.reserved = {}
        self.priority_rows = defaultdict(list)
        self.fixed_dates = set()
        sids = {s['goal']['study_set_id'] for s in states}
        self.goal_ids = {s['goal']['id'] for s in states}
        self.events = [e for e in storage.all_records(con, 'events') if not e.get('deleted')
                       and (not e.get('set_id') and not e.get('goal_id') or e.get('set_id') in sids or e.get('goal_id') in self.goal_ids)]
        self.limits = {}

    def limit(self, day):
        if len(self.states) == 1:
            return 1440
        if day not in self.limits:
            limits = [scheduling.daily_budget(s, day) for s in self.states]
            self.limits[day] = max((n for n in limits if n is not None), default=1440)
        return self.limits[day]

    def bookings(self, plans, index):
        self.reserved = {}
        self.priority_rows = defaultdict(list)
        self.fixed_dates = set()
        for rank, (state, priorities) in enumerate(plans):
            if rank == index:
                continue
            rows = state['allocations']
            fixed = []
            for r in rows:
                day = r['date']
                self.fixed_dates.add(day)
                if r['id'] in priorities:
                    self.priority_rows[day].append(((priorities[r['id']], rank), r))
                else:
                    fixed.append(r)
            self.reserved[state['goal']['id']] = fixed
        for rows in self.priority_rows.values():
            rows.sort(key=lambda pair: pair[0])

    def release_displaced(self, cal, day, free, room):
        """A provisional booking displaced by earlier work cannot block the next peer task."""
        retained = []
        gap = cal.prefs.break_minutes
        for rank, row in self.priority_rows[day]:
            minutes = cal.cost(row) or 0
            if minutes > room:
                continue
            if row.get('start_time'):
                start, end = cal.span(row)
                parts = [(start, end)] if any(a <= start and end <= b for a, b in free) else []
            else:
                parts = rollover.slots(free, [], gap, 0, 1440, minutes, cal.prefs.max_block_minutes if cal.prefs.auto_schedule else 1440)
            if parts:
                retained.append((rank, row))
                room -= minutes
                free = list(rollover.free_intervals(free, parts, gap, 0, 1440))
        self.priority_rows[day] = retained


def fixed(task, rows, active):
    return task['status'] == 'done' or task.get('started_at') or task['id'] in active or any(rollover.fixed(r) for r in rows)


def future_priorities(con, state, start):
    cal = rollover.Calendar(con, state, str(today()))
    active = {f.get('task_id') for f in storage.all_records(con, 'focus_sessions') if f.get('goal_id') == state['goal']['id']
              and f['status'] in ('running', 'paused', 'review') and f.get('phase') == 'focus'}
    return {r['id']: r['date'] for key, group in cal.rows.items() if not fixed(cal.tasks[key], group, active) for r in group
            if r['date'] >= start and r.get('reserved_minutes', cal.remaining.get(r['id'], cal.cost(r)))}


def completion(state):
    pending = {t['id'] for t in state['tasks'] if t['status'] != 'done'}
    return max((r['date'] for r in state['allocations'] if r['task_id'] in pending and r.get('reserved_minutes') != 0),
               default=state['goal']['end_date'])


def evaluate(con, gid, value, tid=None):
    from . import batch_reschedule, task_reschedule

    sids = [value.set_id, *sorted(value.additional_set_ids)]
    states, names = [], []
    for sid in sids:
        item = storage.require_active_set(con, sid)
        official = plan_directory.official(con, sid)
        if sid == value.set_id and gid != official:
            if db.goal_read(con, gid)['goal']['study_set_id'] != sid:
                raise HTTPException(404, '目标不属于当前学习集')
            raise HTTPException(409, '请在当前正式计划中顺延。')
        if not official:
            raise HTTPException(409, '所选学习集没有正式计划，请重新选择。')
        state = db.goal_read(con, official)
        if not state['goal'].get('participates', True):
            raise HTTPException(409, f'「{item["name"]}」已暂停排期，请重新选择。')
        states.append(state)
        names.append(item['name'])
    scope = Scope(con, states)
    before = [completion(s) for s in states]
    plans = [(states[0], {})] + [(s, future_priorities(con, s, str(value.start))) for s in states[1:]]
    scope.bookings(plans, 0)

    def primary(ledger, priorities):
        if tid is None:
            return batch_reschedule.place(con, gid, value, scope=scope, state=ledger, priorities=priorities)
        return task_reschedule.place(con, gid, tid, value, scope=scope, state=ledger, priorities=priorities)

    source_ranks = {}
    view, primary_state = primary(states[0], source_ranks)
    proposals = [(view, primary_state)]
    plans[0] = primary_state, source_ranks
    if view['can_apply'] and len(plans) > 1:
        for index, state in enumerate(states[1:], 1):
            scope.bookings(plans, index)
            options = batch_reschedule.Options(set_id=sids[index], start=value.start)
            peer, updated = batch_reschedule.place(con, state['goal']['id'], options, scope=scope, state=state, peer_rank=index)
            if peer['reason'] and scope.priority_rows:
                # An upcoming hard deadline may need a flexible booking held provisionally for the main plan.
                scope.priority_rows.clear()
                peer, updated = batch_reschedule.place(con, state['goal']['id'], options, scope=scope, state=state, peer_rank=index)
            if peer['reason']:
                view.update(can_apply=False, preview_hash=None, changes=[], sets=[], reason=f'「{names[index]}」{peer["reason"]}')
                view['scope_error'] = view['reason']
                return view, []
            plans[index] = updated, {}
            proposals.append((peer, updated))
        # Recheck the initiating plan against the exact reservations the other plans will save.
        scope.bookings(plans, 0)
        view, primary_state = primary(db.goal_read(con, gid), {})
        proposals[0] = view, primary_state
    view['sets'] = []
    for index, (proposal, state) in enumerate(proposals):
        goal = state['goal']
        changes = [c for c in proposal['changes'] if c.get('changed', True)] if view['can_apply'] else []
        view['sets'].append(dict(set_id=sids[index], goal_id=goal['id'], name=names[index], plan_title=goal['title'],
                                 before=before[index], after=completion(state) if view['can_apply'] else before[index],
                                 task_count=len({c['task_id'] for c in changes}), changes=changes if index else []))
    if view['can_apply'] and not any(s['task_count'] for s in view['sets']):
        view.update(can_apply=False, preview_hash=None, reason='所选学习集的原排期已符合本次安排。')
    if view['can_apply']:
        view['preview_hash'] = workflow.digest([view['preview_hash'], view['sets'],
            [(s['goal']['id'], s['revision']) for s in states], calendar_times.preferences(con)['revision']])
    return view, proposals


def preview(con, gid, value, tid=None):
    view, proposals = evaluate(con, gid, value, tid)
    return view, proposals[0][1] if proposals else db.goal_read(con, gid)


def apply(con, gid, value, tid=None):
    preview, proposals = evaluate(con, gid, value, tid)
    if not preview['can_apply'] or preview['preview_hash'] != value.preview_hash:
        raise HTTPException(409, '参与的计划、学习进度或时段已变化，请重新预览。')
    changes = []
    label = '多学习集联合顺延' if value.additional_set_ids else '补学与七天临时安排'
    if tid is not None and not value.additional_set_ids:
        label = '单项补学' if value.mode == 'single' else '课程顺延'
    for group, (_, state) in zip(preview['sets'], proposals):
        if not group['task_count']:
            continue
        scheduling.validate(con, state, allow_overdue=True, validate_dates=set())
        update_schedule_forecast(state)
        state['revision'] += 1
        state['versions'].append({**snapshot(state, label), 'allocations': state['allocations'].copy()})
        # Clock times are already part of the approved preview.
        db.store_goal(con, state)
        changes.append(dict(set_id=state['goal']['study_set_id'], goal_id=state['goal']['id'], revision=state['revision']))
    storage.set_setting(con, 'calendar_revision', storage.setting(con, 'calendar_revision', 1) + 1)
    first = min(c['to_date'] for c in preview['changes'] if tid is not None or c['kind'] == 'catchup')
    return dict(goal_id=gid, set_id=value.set_id, revision=proposals[0][1]['revision'], first_date=first, updated_sets=changes)
