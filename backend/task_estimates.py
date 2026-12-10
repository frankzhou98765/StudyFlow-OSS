"""Recover explicit task durations that older chat plans kept only in their text."""
from collections import defaultdict
import re

from . import scheduling
from .planning_markdown import BULLET, DAY_HEADING
from .task_format import PREREQUISITE


MINUTES = r'([1-9][0-9]{0,3})\s*(?:分钟|m(?:in(?:ute)?s?)?)'
LABEL = re.compile(r'[(（]\s*' + MINUTES + r'\s*[)）]\s*$', re.I)
PREFIX = re.compile(r'^' + MINUTES + r'\s*[:：]\s*(?=\S)', re.I)


def explicit_minutes(subject, topic, content, steps=None):
    """Read a task label or a fully timed list. Never count examples or daily headers."""
    totals = set()
    for label in (subject, topic):
        if isinstance(label, str) and not DAY_HEADING.fullmatch(label.strip()) and (match := LABEL.search(label)):
            totals.add(int(match[1]))
    if len(totals) > 1:
        return 0

    timed = []
    parts = steps or re.split(r'\n|(?<=[\s。；！？])(?=[①-⑳])', content)
    for part in parts:
        line = part.get('content', '') if isinstance(part, dict) else part
        if not isinstance(line, str):
            return 0
        line = BULLET.sub('', line.strip(), count=1).strip()
        if not line or DAY_HEADING.fullmatch(line) or PREREQUISITE.match(line):
            continue
        prefix = PREFIX.match(line)
        stated = int(prefix[1]) if prefix else None
        field = part.get('minutes') if isinstance(part, dict) else None
        if field is not None and (type(field) is not int or field <= 0 or stated and field != stated):
            return 0
        # In unstructured prose an embedded marker can introduce another action.
        timed.append(field or (stated if steps or not re.search('[①-⑳]', line) else None))

    subtotal = sum(m for m in timed if m)
    complete = bool(timed) and all(timed)
    if totals:
        total = totals.pop()
        return total if subtotal <= total and (not complete or subtotal == total) else 0
    return subtotal if complete else 0


def missing_task_minutes(task):
    if not task.get('proposal_block') or task.get('manual_task') or task.get('estimate_known') is not False:
        return 0
    if task.get('minutes'):
        return task['minutes'] if type(task['minutes']) is int and task['minutes'] > 0 else 0
    body = task.get('description') or ''
    topic = task.get('title') if task.get('title') != body[:120] else ''
    return explicit_minutes(task.get('subject'), topic, body, task.get('steps'))


def set_minutes(record, amount):
    record['minutes'] = amount
    if not amount:
        record['estimate_known'] = False
        return
    record.pop('estimate_known', None)
    for key in ('time_pending_reason', 'rollover_conflict'):
        if (record.get(key) or '').startswith('待估时'):
            record.pop(key)


def repair_goal(state):
    estimates = [(task, amount) for task in state.get('tasks', []) if (amount := missing_task_minutes(task))]
    if not estimates:
        return False
    rows = defaultdict(list)
    for row in state.get('allocations', []):
        rows[row['task_id']].append(row)
    repaired = {}
    changed = False
    for task, amount in estimates:
        slots = rows[task['id']]
        shares = [amount] * len(slots)
        if any(a['minutes'] for a in slots):
            shares = [a['minutes'] for a in slots]
            if min(shares) <= 0 or sum(shares) != amount:
                continue
        elif len(slots) > 1:
            # Measured reservations preserve the distribution of a split task.
            weights = [a.get('reserved_minutes') or (
                scheduling.clock_minutes(a['end_time']) - scheduling.clock_minutes(a['start_time'])
                if a.get('start_time') and a.get('end_time') else 0) for a in slots]
            if min(weights) <= 0 or amount < len(slots):
                continue
            shares = weights
            if sum(weights) != amount:
                weighted = [dict(minutes=w) for w in weights]
                scheduling.assign_estimate(weighted, amount)
                shares = [part['minutes'] for part in weighted]
        for row, share in zip(slots, shares):
            set_minutes(row, share)
        set_minutes(task, amount)
        if task.get('plan_item_id'):
            repaired[task['plan_item_id']] = amount
        changed = True

    if not changed:
        return False
    proposal = state.get('learning_proposal') or {}
    blocks = [b for d in proposal.get('days', []) for b in d.get('blocks', [])]
    blocks.extend(rule['block'] for rule in proposal.get('recurring', []))
    blocks.extend(b for day in state.get('earlier_plan_items', {}).values() for b in day.values())
    for b in blocks:
        if b.get('estimate_known') is not False:
            continue
        key = b.get('plan_item_id')
        amount = repaired.get(key) if key else explicit_minutes(b.get('subject'), b.get('topic'), b['content'], b.get('steps'))
        if amount:
            set_minutes(b, amount)
    return True


def upgrade_saved(con):
    from . import db, storage, calendar_times
    marker = 'explicit_task_minutes_v1'
    if storage.setting(con, marker):
        return
    with con:
        con.execute('BEGIN IMMEDIATE')
        if storage.setting(con, marker):
            return
        goals = con.execute("""SELECT public_id FROM goals WHERE EXISTS (
            SELECT 1 FROM json_each(goals.payload, '$.tasks') t
            WHERE json_extract(t.value,'$.proposal_block')=1 AND json_extract(t.value,'$.estimate_known')=0)""").fetchall()
        changed = False
        for (gid,) in goals:
            state = db.goal_read(con, gid)
            if repair_goal(state):
                state['revision'] += 1
                if ids := db.new_clock_ids(con, state):
                    calendar_times.queue(con, gid, ids)
                db.store_goal(con, state)
                changed = True
        if changed:
            storage.set_setting(con, 'calendar_revision', storage.setting(con, 'calendar_revision', 1) + 1)
        storage.set_setting(con, marker, True)
