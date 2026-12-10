"""Separate scheduled work, feedback registration and explicitly reported action dates.

This is a bounded contradiction check, not a general interpretation of a diary.
Short dates bind only to an unambiguous date already present in this task's ledger.
"""
from datetime import date
from collections import defaultdict
import re

DATE=re.compile(r'(?<![A-Za-z0-9])(?:(20\d{2})[-/年])?(\d{1,2})[-/月](\d{1,2})(?:日|号)?(?!\d)')
ACTION=r'(?:试做|试学|练习|学习|操作|尝试|做过|做了|完成)'
PLANNED=re.compile(r'(?:原(?:定|排|计划|安排)(?:于|在)?|计划(?:于|在)?|安排(?:于|在)?|预定)\s*$')
RULE='task_scheduled_dates/dates是原排日期，不是实际学习日；recorded_on/date是反馈登记日，不能单凭登记日认定实际试做日。只有reported_execution_dates及对应原话明确支持发生日期。任务状态和累计用时分别保留，试做或有用时不等于完成。引用旧任务可说“原排某日的任务”；只有留有结果才比较，没有结果先做本次动作，不编造发生日或结果。'


def mentions(text,known):
    # Code/data literals are not claims about the learner's chronology.
    text=re.sub(r'```[\s\S]*?```|`[^`]*`',lambda m:' '*len(m[0]),str(text))
    for match in DATE.finditer(text):
        year,month,day=match.groups();month=int(month);day=int(day)
        candidates={stamp for stamp in known if (not year or stamp[:4]==year) and stamp[5:]==f'{month:02}-{day:02}'}
        if len(candidates)!=1:continue
        value=next(iter(candidates))
        try:date.fromisoformat(value)
        except ValueError:continue
        prefix=re.split(r'[，,。；;！？\n]',text[:match.start()])[-1]
        suffix=text[match.end():]
        if PLANNED.search(prefix) or re.match(r'\s*(?:原排|原定|计划|安排)',suffix):role='scheduled'
        elif re.match(r'\s*(?:是|为)?\s*(?:登记|打卡|记录|反馈)',suffix):role='registered'
        else:role='unspecified'
        yield dict(date=value,start=match.start(),end=match.end(),prefix=prefix,suffix=suffix,role=role)


def explicit_action(item):
    if item['role']!='unspecified':return False
    tail=item['suffix'];prefix=item['prefix']
    if re.search(r'(?:并非|不是|不在|未在|没有在|如果|假如|打算|准备|将于)\s*$',prefix):return False
    if re.search(r'[？?]|是否|了吗',re.split(r'[。；;\n]',tail)[0]):return False
    return bool(re.match(r'\s*(?:(?:那次|当天|当时)\s*)?(?:提前|实际|已经|已|曾经|曾|刚刚|刚)?\s*'+ACTION,tail))


def checkin_fact(row,scheduled):
    recorded=row.get('recorded_on') or row.get('date')
    known={d for d in [*scheduled,recorded,row.get('date')] if isinstance(d,str) and re.fullmatch(r'20\d{2}-\d{2}-\d{2}',d)}
    for match in DATE.finditer(str(row.get('note',''))):
        if match[1]:
            try:known.add(str(date(int(match[1]),int(match[2]),int(match[3]))))
            except ValueError:pass
    reported=sorted({m['date'] for m in mentions(str(row.get('note','')),known) if explicit_action(m) and recorded and m['date']<=recorded})
    return dict(recorded_on=recorded,task_scheduled_dates=list(scheduled),reported_execution_dates=reported,
                execution_date_source='explicit_user_note' if reported else 'not_established',date_role='feedback_registration')


def task_facts(state,task,scheduled,*,limit=3):
    rows=[c for c in state.get('checkins',[]) if c['task_id']==task['id']]
    return dict(task_id=task['id'],task_scheduled_dates=sorted(scheduled),task_status=task['status'],
                recorded_actual_minutes=task.get('actual_minutes',0),
                feedback_dates=[checkin_fact(c,c.get('task_scheduled_dates') or sorted(scheduled)) for c in (rows[-limit:] if limit else rows)])


def issues(state,blocks):
    if not any(DATE.search(block['content']) for _,block in blocks):return []
    from .proposal_continuity import task_dates
    dates=task_dates(state);by_module={m['id']:i for i,m in enumerate(state.get('modules',[]))};result=[]
    rows=defaultdict(list);entries=defaultdict(list);known_by_module=defaultdict(set)
    for row in state.get('checkins',[]):rows[row['task_id']].append(row)
    for task in state.get('tasks',[]):
        if task['id'] not in rows:continue
        module=by_module.get(task.get('module_id'))
        facts=task_facts(dict(checkins=rows[task['id']]),task,dates[task['id']],limit=None)
        entries[module].append((task,facts));known_by_module[module].update(dates[task['id']])
        known_by_module[module].update(d for c in facts['feedback_dates'] for d in [c['recorded_on'],*c['reported_execution_dates']] if d)
    for stamp,block in blocks:
        if not DATE.search(block['content']):continue
        module=block.get('module');relevant=entries[module]
        source=block.get('source_task_id')
        if source:relevant=[pair for pair in relevant if pair[0]['id']==source]
        for item in mentions(block['content'],known_by_module[module]):
            if not explicit_action(item):continue
            candidates=[pair for pair in relevant if item['date'] in dates[pair[0]['id']] or any(item['date']==c['recorded_on'] or item['date'] in c['reported_execution_dates'] for c in pair[1]['feedback_dates'])]
            if len(candidates)!=1:continue # No guessed task attribution when a date is shared.
            task,facts=candidates[0]
            actual={d for c in facts['feedback_dates'] for d in c['reported_execution_dates']}
            if item['date'] in actual:continue
            result.append(dict(kind='feedback_date_role',severity='error',module=state['modules'][module]['name'] if module is not None else '综合复盘',dates=[stamp],content=block['content'],
                message='把旧任务原排或反馈登记日期写成实际学习或试做日期，但该日期无对应的实际发生证据。原排='+','.join(facts['task_scheduled_dates'])+'；反馈登记='+','.join(sorted({c['recorded_on'] for c in facts['feedback_dates'] if c['recorded_on']}))+'；用户明确发生日期='+(','.join(sorted(actual)) or '未确定')+'。仅修本格的引用归属：可称原排该日的任务；留有结果才比较，没有则先做本格动作，不改代码、任务日期、用时或状态。',
                structure=dict(kind='feedback_date_role',day=stamp,module=block.get('module'))))
    return result
