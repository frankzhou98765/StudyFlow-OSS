"""Learner-visible differences between two immutable plan snapshots."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
import json
from .plan_queries import VERSION_FIELDS


FIELDS = {
    'title': '任务名称', 'description': '学习内容', 'daily_task': '学习要求',
    'completion_standard': '完成标准', 'steps': '学习步骤', 'learning_topic': '学习主题',
    'kind': '活动类型', 'repeat_reason': '复习原因', 'exercise_example': '练习示例',
    'subject': '科目', 'module': '学习模块', 'stage': '学习阶段',
    'dependencies': '前置任务', 'not_before': '最早开始日期', 'due_date': '最晚完成日期',
}
SLOT_FIELDS = ('date', 'start_time', 'end_time', 'minutes', 'locked')


def _index(version):
    tasks = {t['id']: t for t in version.get('tasks', [])}
    modules = {m['id']: m for m in version.get('modules', [])}
    phases = {p['id']: p['name'] for p in version.get('stages', [])}
    slots = defaultdict(list)
    for a in version.get('allocations', []):
        slot = {k: a.get(k) for k in SLOT_FIELDS}
        slot['locked'] = bool(slot['locked'])
        if a.get('estimate_known') is False:
            slot['minutes'] = None
        slots[a['task_id']].append(slot)
    for values in slots.values():
        values.sort(key=lambda s: (s['date'] or '', s['start_time'] or '', s['end_time'] or '', s['minutes'] or 0))
    return tasks, modules, phases, slots


def _schedule(task, slots):
    if task is None:
        return None
    minutes = task.get('minutes') if task.get('estimate_known', True) else None
    day = (slots[0]['date'] if slots else None) or (None if task.get('unscheduled') else task.get('date'))
    return {'date': day, 'minutes': minutes, 'slots': slots}


def _values(task, modules, phases, titles):
    if not task:
        return {}
    values = {key: task.get(key) for key in FIELDS}
    module = modules.get(task.get('module_id'), {})
    values.update(subject=task.get('exam_subject') or module.get('exam_subject') or task.get('subject'),
                  module=module.get('name') or task.get('subject'), stage=phases.get(task.get('phase_id')),
                  dependencies='、'.join(titles.get(key, key) for key in task.get('dependencies') or []))
    values['kind'] = {'learn': '知识学习', 'practice': '练习', 'review': '复习'}.get(task.get('kind'), task.get('kind'))
    values['steps'] = '\n'.join(step.get('content', '') +
                               (f"（{step['minutes']} 分钟）" if step.get('minutes') is not None else '')
                               for step in task.get('steps') or [])
    if values['exercise_example']:
        values['exercise_example'] = json.dumps(values['exercise_example'], ensure_ascii=False, sort_keys=True, indent=2)
    return values


def _field(key, old, new):
    before, after = [], []
    # Compare long structured examples by line, normal sentences by character.
    a, b = (old.splitlines(True), new.splitlines(True)) if max(len(old), len(new)) > 2000 else (old, new)
    for tag, i, j, k, l in SequenceMatcher(None, a, b).get_opcodes():
        if i < j:
            before.append({'text': ''.join(a[i:j]), 'changed': tag != 'equal'})
        if k < l:
            after.append({'text': ''.join(b[k:l]), 'changed': tag != 'equal'})
    return {'label': FIELDS[key], 'group': 'schedule' if key in ('not_before', 'due_date') else 'content',
            'before': before, 'after': after}


def _slot_changes(before, after):
    # Allocation IDs can be regenerated. A moved or resized segment counts once.
    old, new = (Counter(tuple(s[k] for k in SLOT_FIELDS) for s in values) for values in (before, after))
    return max(len(before), len(after)) - sum((old & new).values())


def comparison(previous, version):
    def header(v):
        return {k: v[k] for k in VERSION_FIELDS if k in v}
    result = {'version': header(version), 'previous': header(previous) if previous else None,
              'rows': [], 'slot_changes': 0}
    if not previous:
        return result
    old, old_modules, old_phases, old_slots = _index(previous)
    new, new_modules, new_phases, new_slots = _index(version)
    old_titles, new_titles = ({k: t['title'] for k, t in tasks.items()} for tasks in (old, new))
    for key in dict.fromkeys([*old, *new]):
        prior, task = old.get(key), new.get(key)
        left, right = old_slots[key], new_slots[key]
        before, after = _schedule(prior, left), _schedule(task, right)
        was = _values(prior, old_modules, old_phases, old_titles)
        now = _values(task, new_modules, new_phases, new_titles)
        fields, shared = [], []
        for field, label in FIELDS.items():
            a, b = str(was.get(field) or ''), str(now.get(field) or '')
            if a != b:
                fields.append(_field(field, a, b))
            elif a and field in ('description', 'completion_standard', 'daily_task', 'steps'):
                shared.append({'label': label, 'text': a})
        slot_count = _slot_changes(left, right)
        result['slot_changes'] += slot_count
        existing = prior is not None and task is not None
        rescheduled = existing and (before['date'] != after['date'] or slot_count > 0 or
                                   any(f['group'] == 'schedule' for f in fields))
        estimate = existing and before['minutes'] != after['minutes']
        if existing and not (rescheduled or estimate or fields):
            continue
        info = now or was
        result['rows'].append({'id': key, 'title': (task or prior)['title'],
            'subject': info.get('subject') or '其他任务', 'module': info.get('module') or '',
            'kind': 'changed' if existing else ('added' if task else 'removed'),
            'schedule': rescheduled, 'estimate': estimate, 'before': before, 'after': after,
            'fields': fields, 'shared': shared})
    result['rows'].sort(key=lambda row: ((row['after'] or row['before'])['date'] or '9999',
                                         (row['before'] or row['after'])['date'] or '9999'))
    return result
