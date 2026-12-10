"""Validate and repair the model's ordered actions before rendering a task body."""
import re


TOPIC_LIMIT = 60
MARKERS = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
PLACEHOLDERS = ('待定','暂无','待安排','待生成','待补','休息','—','-')
PREREQUISITE = re.compile(r'^(?:(?:[-*+]\s+)|[①-⑳]|\d+[、.)）]\s*)?(?:\*\*)?(?:前置(?:任务)?|先修任务)\s*[:：]?\s*(?:\*\*)?[【\[]?\s*(?:[TＴ]\s*[-－]?\s*\d+|W\d+D\d+(?:\.\d+)?)(?=$|[^\da-z])',re.I)
LIST_MARKER = re.compile(rf'^(?:[{MARKERS}]|\d+[、.)）](?!\d)|[-*]\s+)')
ANCHOR = re.compile(
    r'20\d{2}\s*(?:[-/年])\s*\d{1,2}\s*(?:[-/月])\s*\d{1,2}(?:日)?'
    r'|(?:\d+(?:\.\d+)?(?:\s*[至~～—-]\s*\d+(?:\.\d+)?)?|[零一二三四五六七八九十百千两]+)'
    r'\s*(?:道(?:题)?|题|套|组|篇|遍|次|页|章|节|个|项|分钟|小时|秒|行|天|周|%)')


def text(value):
    return value.strip() if isinstance(value,str) else ''


def title(value):
    value = text(value)
    return value if 0<len(value)<=TOPIC_LIMIT and value not in PLACEHOLDERS and len(value.splitlines())==1 and not value.endswith('。') else ''


def step(value):
    value = text(value)
    return value if value and value not in PLACEHOLDERS and not LIST_MARKER.match(value) else ''


def step_list(value):
    return isinstance(value,list) and bool(value)


def normalize(action):
    raw=action.get('steps')
    original=action.get('original',{}).get('steps')
    for key,why in action.get('format_errors',{}).items():
        if re.fullmatch(r'step_\d+',key) and '300' in why and isinstance(raw,list) and isinstance(original,list):
            i=int(key[5:])-1
            if 0<=i<min(len(raw),len(original)) and step(original[i]) and len(original[i])>len(text(raw[i])):
                raw[i]=original[i]
    if isinstance(raw,str):
        lines=[line.strip() for line in raw.splitlines() if line.strip()]
        if lines and all(LIST_MARKER.match(line) for line in lines):raw=lines
    if isinstance(raw,list):
        action['steps']=[LIST_MARKER.sub('',s.strip(),count=1).strip() if isinstance(s,str) else s for s in raw]


def render(steps):
    # The same body is used in the draft and the saved task.
    return steps[0] if len(steps)==1 else '\n'.join((MARKERS[i] if i<len(MARKERS) else f'{i+1}. ')+part for i,part in enumerate(steps))


def validate(action, previous=()):
    problems = {}
    if not title(action.get('topic')):
        problems['topic'] = f'标题须为 1–{TOPIC_LIMIT} 字的单行章节或主题名。'
    if 'completion_standard' in action:
        for key,label in (('daily_task','当日任务'),('completion_standard','完成标准')):
            if not step(action.get(key)):
                problems[key]='请补写一句'+label+'。'
        return ('' if problems else action['daily_task']),problems
    raw = action.get('steps')
    if action.get('steps_open'):
        next_step=len(raw)+1 if isinstance(raw,list) else 1
        problems['steps_tail'] = f'上次生成中断，需从第 {next_step} 步接续或确认步骤已齐。'
        if raw == []:
            return '',problems
    if not step_list(raw):
        problems['steps'] = '缺少有序步骤，请写出至少一个可执行的动作。'
        return '',problems
    parts = [step(part) for part in raw]
    for i, part in enumerate(parts,1):
        if not part:
            problems[f'step_{i}'] = f'第 {i} 步须为写清具体动作的文字，数组项内省去序号。'
    return (render(parts) if not problems else ''),problems


def fragments(value):
    if isinstance(value,list):return '\n'.join(fragments(item) for item in value)
    if isinstance(value,dict):return '\n'.join(fragments(item) for item in value.values())
    return text(value)


def anchors(value):
    source=fragments(value)
    labels=set(re.findall(r'《[^》\n]+》|【资料[^】\n]*】|https?://[^\s，。；）]+|(?:验收(?:要求|标准)?|交付物)[：:][^。；\n]+',source))
    return labels | {re.sub(r'\s+','',match[0]).replace('道题','道') for match in ANCHOR.finditer(source)}


def merge(action, patch, problems):
    """Accept only requested fields, and retain measurable facts in the repaired text."""
    if not isinstance(patch,dict):return False
    changed_facts = False
    if 'topic' in problems and title(patch.get('topic')):
        action['topic'] = title(patch['topic'])
    if 'steps' in problems:
        replacement = patch.get('steps')
        if step_list(replacement):
            original = anchors(action.get('steps')) | anchors(action.get('original',{}).get('content'))
            if original and original!=anchors(replacement):changed_facts = True
            else:action['steps'] = replacement
    else:
        for i, part in enumerate(action['steps'] if step_list(action.get('steps')) else [],1):
            field = f'step_{i}'
            if field not in problems or not (replacement:=step(patch.get(field))):continue
            original = anchors(part)
            if original and original!=anchors(replacement):changed_facts = True
            else:action['steps'][i-1] = replacement
    return changed_facts
