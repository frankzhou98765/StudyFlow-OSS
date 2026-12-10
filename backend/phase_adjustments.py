"""Explicit, confirmable changes to estimated phase dates; never a deadline extension."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from .scheduling import fixed_slot


class PhaseBoundaryConflict(ValueError):
    pass


def estimates(state, changed, offset, first_phase):
    deadline = changed['goal']['end_date']
    fixed = changed['goal'].get('summary', {}).get('fixed_deadline')
    if fixed and deadline > fixed:
        raise ValueError('目标期限不能晚于固定考试或面试日期')
    differences = []
    for index, stage in enumerate(changed['stages']):
        if index < first_phase:
            continue
        before = dict(start_date=stage['start_date'], end_date=stage['end_date'])
        start = before['start_date'] if index == first_phase else str(date.fromisoformat(before['start_date']) + offset)
        proposed_end = str(date.fromisoformat(before['end_date']) + offset)
        end = min(proposed_end, deadline)
        if start > end:
            raise ValueError(f'「{stage["name"]}」顺延后已无可用日期；请调整学习范围或明确新的期限，不能自动删除阶段')
        stage.update(start_date=start, end_date=end)
        if before != dict(start_date=start, end_date=end):
            differences.append(dict(id=stage['id'], name=stage['name'], before=before,
                after=dict(start_date=start, end_date=end),
                available_days_before=(date.fromisoformat(before['end_date'])-date.fromisoformat(before['start_date'])).days+1,
                available_days_after=(date.fromisoformat(end)-date.fromisoformat(start)).days+1,
                deadline_limited=proposed_end > deadline))
    # A fixed/completed allocation remains an anchor, even in a later phase.
    tasks={t['id']:t for t in state['tasks']}; phases={s['id']:s for s in changed['stages']}
    for allocation in state['allocations']:
        task=tasks[allocation['task_id']]
        if task['status']!='done' and not fixed_slot(allocation):
            continue
        phase=phases.get(task.get('phase_id'))
        if phase and not phase['start_date']<=allocation['date']<=phase['end_date']:
            raise ValueError(f'「{phase["name"]}」的新日期与已完成或固定安排冲突；请先核对该安排，固定记录没有移动')
    return differences


def authored_cells(state):
    """Match saved cells to the original dated task ledger before any edits."""
    from .learning_proposals import expanded,window_value
    route=state['learning_proposal'];first=date.fromisoformat(route['window_start']);by_day=defaultdict(list)
    for day,blocks in expanded(window_value(route)):
        by_day[str(first+timedelta(days=day.day))].extend(b.model_dump(mode='json') for b in blocks)
    tasks={t['id']:t for t in state['tasks']};modules={m['id']:i for i,m in enumerate(state['modules'])};phases={p['id']:i for i,p in enumerate(state['stages'])}
    indexed={};by_task={}
    for allocation in sorted(state['allocations'],key=lambda row:(row['date'],row['order'])):
        task=tasks[allocation['task_id']]
        if task.get('manual_task'):continue
        matches=[block for block in by_day[allocation['date']] if block['module']==modules.get(task.get('module_id')) and block['stage']==phases.get(task.get('phase_id'))
                 and (not task.get('learning_topic') or block['topic'] in ('',task['learning_topic']))]
        if task.get('plan_item_id'):
            exact=[block for block in matches if block.get('plan_item_id')==task['plan_item_id']]
            if exact:matches=exact
        if len(matches)>1:
            exact=[block for block in matches if block['content']==task['description'] and block['kind']==task['kind']]
            if exact:matches=exact
        if len(matches)>1:
            exact=[block for block in matches if block['minutes']==allocation['minutes']]
            if exact:matches=exact
        if matches:
            if any(block!=matches[0] for block in matches[1:]):raise ValueError('已保存任务存在多个不同来源格，请先核对任务与日期关系')
            block=matches[0];by_day[allocation['date']].remove(block);indexed[allocation['id']]=block;by_task.setdefault(task['id'],block)
    return indexed,by_task


def synchronized_proposal(state, changed, offset, earliest):
    """Current route/table follow the real ledger; saved chat and old versions stay immutable."""
    from .learning_proposals import normalize
    result=deepcopy(state['learning_proposal']); start=date.fromisoformat(result['goal']['start_date'])
    templates,task_templates=authored_cells(state)
    for route, phase in zip(result['stages'], changed['stages'], strict=True):
        route.update(start_day=(date.fromisoformat(phase['start_date'])-start).days,
                     end_day=(date.fromisoformat(phase['end_date'])-start).days)
    result['goal'].update(end_date=changed['goal']['end_date'], daily_minutes=changed['goal']['daily_minutes'])
    if 'fixed_deadline' in changed['goal'].get('summary',{}):result['goal']['fixed_deadline']=changed['goal']['summary']['fixed_deadline']
    old_first=date.fromisoformat(result['window_start'])
    stamps=[str(old_first+timedelta(days=i)+(offset if str(old_first+timedelta(days=i))>=earliest else timedelta()))
            for i in range(result['window_days'])]
    first=date.fromisoformat(min(stamps)); last=date.fromisoformat(max(stamps))
    tasks={t['id']:t for t in changed['tasks']}; modules={m['id']:i for i,m in enumerate(changed['modules'])}
    phases={s['id']:i for i,s in enumerate(changed['stages'])}; by_day=defaultdict(list); seen=set()
    for allocation in sorted(changed['allocations'],key=lambda a:(a['date'],a['order'])):
        if not str(first)<=allocation['date']<=str(last):
            continue
        task=tasks[allocation['task_id']]
        if task.get('manual_task'):continue  # Separate manual work is not an authored proposal cell.
        template=templates.get(allocation['id']) or task_templates.get(task['id']);block=deepcopy(template) if template else {}
        block.update(stage=phases[task['phase_id']],module=modules.get(task.get('module_id')),content=task['description'],minutes=allocation['minutes'],kind=task['kind'])
        if task.get('exercise_example') is not None:block['exercise_example']=deepcopy(task['exercise_example'])
        if not template:
            block.update(topic=task.get('learning_topic') or task['title'],intent=task.get('learning_intent','new'),repeat_reason=task.get('repeat_reason',''),source_task_id=task.get('source_task_id',''))
        for key in ('plan_item_id','subject','exam_subject','completion_standard'):
            if task.get(key):block[key]=task[key]
        if task['id'] in seen and allocation['id'] not in templates:
            block.update(intent='continue' if task['kind']!='review' else task.get('learning_intent','new'),source_task_id=task['id'])
        if block.get('source_cell') and offset:
            stamp,separator,name=block['source_cell'].partition('|')
            if separator and stamp>=earliest:block['source_cell']=str(date.fromisoformat(stamp)+offset)+'|'+name
        by_day[allocation['date']].append(block)
        seen.add(task['id'])
    notes={str(old_first+timedelta(days=day['day'])+(offset if str(old_first+timedelta(days=day['day']))>=earliest else timedelta())):day.get('note','') for day in result['days']}
    result.update(window_start=str(first), window_days=(last-first).days+1, recurring=[], days=[])
    for i in range(result['window_days']):
        blocks=by_day[str(first+timedelta(days=i))]
        result['days'].append(dict(day=i, kind='rest' if not blocks else 'review' if all(b['kind']=='review' for b in blocks) else 'study',
                                  note=notes.get(str(first+timedelta(days=i)),'' if blocks else '没有具体任务，保留休息间隔。'), blocks=blocks))
    return normalize(result,keep_historical_relations=True)


def impact(state, changed, differences, offset, allocations):
    def totals(rows):
        result=defaultdict(int)
        for row in rows:result[row['date']]+=row['minutes']
        return result
    before=totals(state['allocations']); after=totals(allocations); old={t['id']:t for t in state['tasks']}
    return dict(shift_days=offset.days, phases=differences, deadline_before=state['goal']['end_date'],
        deadline_after=changed['goal']['end_date'], fixed_deadline=changed['goal'].get('summary',{}).get('fixed_deadline'),
        shifted_tasks=sum(t['date']!=old[t['id']]['date'] for t in changed['tasks']),
        daily_totals=[dict(date=d,before=before.get(d,0),after=after.get(d,0)) for d in sorted(before.keys()|after.keys()) if before.get(d,0)!=after.get(d,0)],
        warning='阶段是预计日期，目标期限保持原样；后续阶段可用天数变化须核对学习范围。本次保留内容与休息间隔，没有验证远期内容能否按期完成。')
