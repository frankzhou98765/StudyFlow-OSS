"""Course ownership and daily allocation for compact study plans."""
import re
from collections import defaultdict


EXAM = {
    '数学一': ('高等数学', '线性代数', '概率论与数理统计'),
    '408': ('数据结构', '计算机组成原理', '操作系统', '计算机网络'),
    '英语一': ('英语一',),
    '政治': ('马原', '毛中特', '习思想', '史纲', '思想道德与法治', '时政'),
}
ALIASES = {'高数':'高等数学', '线代':'线性代数', '概率统计':'概率论与数理统计',
           '计组':'计算机组成原理', '组成原理':'计算机组成原理', '计网':'计算机网络',
           '马克思主义基本原理':'马原', '毛泽东思想和中国特色社会主义理论体系概论':'毛中特',
           '习近平新时代中国特色社会主义思想概论':'习思想', '中国近现代史纲要':'史纲',
           '思法':'思想道德与法治', '形势与政策':'时政', '英语':'英语一'}


def exam_courses(packet):
    conditions=packet['conditions']
    names=conditions.get('exam_subjects') or []
    if isinstance(names,str):names=[n.strip() for n in re.split('[、，,；;]',names) if n.strip()]
    goal=' '.join(str(s) for s in (packet.get('subject'),packet.get('goal'),packet['request']) if s)
    if re.search(r'(?<!\d)11408(?!\d)',goal):
        return EXAM
    declared='、'.join([*names,*(conditions.get('subject_materials') or {})])
    if not re.search(r'考研|研究生|数学一|英语一|408',goal+' '+declared):return {}
    evidence=declared or goal
    groups={p:leaves for p,leaves in EXAM.items() if p in evidence or p=='英语一' and '英语' in evidence and '英语二' not in evidence}
    if groups:
        for name in [*names,*(conditions.get('subject_materials') or {})]:
            if name and not any(p in name or name in p or ALIASES.get(name,name) in leaves for p,leaves in groups.items()):
                groups[name]=(name,)
    return groups


def modules(groups, names):
    if not groups:return [dict(name=n,method='按各阶段的学习内容推进',weekly_minutes=0) for n in names]
    if groups!=EXAM:
        groups=dict(groups)
        for name in names:
            if not any(parent in name or name in parent or any(leaf in name or ALIASES.get(name)==leaf for leaf in leaves)
                       for parent,leaves in groups.items()):
                groups[name]=(name,)
    return [dict(name=name,exam_subject=parent,method='按阶段学习',weekly_minutes=0)
            for parent,leaves in groups.items() for name in leaves]


def owners(modules):
    return {m['name']:m.get('exam_subject') or m['name'] for m in modules}


def daily_courses(courses,pattern,offset,minutes,turns):
    parents=list(dict.fromkeys(courses.values()))
    choices={}
    for raw in pattern[offset % len(pattern)] if pattern else []:
        name=raw.rsplit('·',1)[-1].strip()
        name=ALIASES.get(name,name) if name not in courses else name
        if name in parents:
            choices.setdefault(name,[])
        elif name in courses:
            selected=choices.setdefault(courses[name],[])
            if name not in selected:selected.append(name)
    if not choices:
        count=min(len(parents),max(1,(minutes or 0)//60))
        choices={parents[(offset*count+i)%len(parents)]:[] for i in range(count)}
    result=[]
    for parent,selected in choices.items():
        options=selected or [n for n,p in courses.items() if p==parent]
        key=(parent,tuple(options))
        result.append(options[turns[key]%len(options)])
        turns[key]+=1
    return result


def allocate(subjects,courses,budget,weights):
    """Divide a day's budget across parents first, then across each parent's cards."""
    if not budget:return [0]*len(subjects)
    groups=defaultdict(list)
    for i,s in enumerate(subjects):groups[courses.get(s,s)].append(i)
    if not groups:return []
    shares={p:weights.get(p,1) for p in groups}
    if not any(shares.values()):shares=dict.fromkeys(groups,1)
    total=sum(shares.values())
    quotas={p:divmod(budget*w,total) for p,w in shares.items()}
    minutes={p:q for p,(q,_) in quotas.items()}
    for p in sorted(groups,key=lambda p:-quotas[p][1])[:budget-sum(minutes.values())]:minutes[p]+=1
    result=[0]*len(subjects)
    for p,indices in groups.items():
        n,extra=divmod(minutes[p],len(indices))
        for j,i in enumerate(indices):result[i]=n+int(j<extra)
    return result


def task_subjects(state):
    modules = {m['id']: m for m in state.get('modules', [])}
    named = {m['name']: m for m in modules.values()}
    nodes = {n['id']: n for n in (state.get('course_catalog') or {}).get('nodes', [])}
    single_legacy_course = not (modules or nodes or any(
        t.get('module_id') or t.get('subject') or t.get('exam_subject') for t in state['tasks']))
    keys, names = {}, {}
    for task in state['tasks']:
        subject = task.get('subject') or task.get('exam_subject')
        node = nodes.get(task.get('course_node_id'))
        module = modules.get(task.get('module_id')) or named.get(task.get('subject'))
        directory_subject = None
        for _ in range(4):  # subject / branch / book / chapter
            if not node:
                break
            module = module or modules.get(node.get('module_id')) or named.get(node['name'])
            if node['kind'] in ('branch','subject') and directory_subject is None:
                directory_subject = node
            node = nodes.get(node.get('parent_id'))
        if module:
            key, name = module['id'], module['name']
        elif task.get('module_id'):
            key, name = task['module_id'], subject or '未命名科目'
        elif directory_subject:
            key, name = 'course:' + directory_subject['id'], directory_subject['name']
        elif subject:
            key, name = 'subject:' + subject, subject
        elif single_legacy_course and state['goal'].get('subject'):
            name = state['goal']['subject']
            key = 'subject:' + name
        else:
            key, name = 'task:' + task['id'], '未分科 · ' + task['title']
        keys[task['id']] = key
        names[key] = name
    return keys, names


def completion_dates(tasks, rows, subjects):
    finishes = {}
    for row in rows:
        key = row['task_id']
        if tasks[key]['status'] != 'done' and row.get('reserved_minutes') != 0:
            subject = subjects[key]
            finishes[subject] = max(row['date'], finishes.get(subject, ''))
    return finishes


def update_schedule_forecast(state):
    tasks = {t['id']: t for t in state['tasks']}
    rows = state.get('allocations', [])
    subjects, _ = task_subjects(state)
    finishes = completion_dates(tasks, rows, subjects)
    goal = state['goal']
    goal['subject_completion_dates'] = finishes
    goal['expected_completion_date'] = max(finishes.values(), default=max((r['date'] for r in rows), default=goal['end_date']))
    phases = defaultdict(list)
    for row in rows:
        phase = tasks[row['task_id']].get('phase_id')
        if phase and row.get('reserved_minutes') != 0:
            phases[phase].append(row['date'])
    for stage in state.get('stages', []):
        days = phases.get(stage['id'])
        if days:
            stage.update(scheduled_start_date=min(days), scheduled_end_date=max(days))
        else:
            stage.pop('scheduled_start_date', None)
            stage.pop('scheduled_end_date', None)
