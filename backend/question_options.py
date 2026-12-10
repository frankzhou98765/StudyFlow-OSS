"""Atomic choices shared by new cards, existing card views and answer validation."""
import hashlib
import re

INSTRUCTION = ('每个选项只表达一个可独立选择的答案，不用斜杠把不同老师、资料或方案并成一个选项。'
               '例如“张宇/李永乐数学”应拆为“张宇数学”“李永乐数学”。'
               '不同科目的老师可分别提问，已知的不用再问；能同时采用时允许多选。'
               '只有明确的组合方案才合成一项，并写明“组合”；简称、版本号中的斜杠不要拆。')
MAX_OPTION_IDS = 64 * 6 + 2  # Expanded candidates plus the two optional special choices.

SUBJECT = r'概率论与数理统计|计算机组成原理|计算机网络|高等数学|线性代数|数据结构|操作系统|数学[一二三]?|英语[一二]?|政治|408'


def split_label(label, question):
    # Only repair short teacher/material alternatives; '/' alone is not evidence.
    context = question.get('field', '') + ' ' + question.get('text', '')
    if not re.search(r'老师|教师|教材|资料|teacher|material|textbook', context, re.I):
        return [label]
    if re.search(r'组合|搭配|配套|同时|一起|分别|讲义|习题|真题|题库|阶段|基础|强化|冲刺|入门|版本|[+＋与和]', label):
        return [label]
    parts = re.split(r'\s*(?:[/／]|或者|或)\s*', label)
    if not 2 <= len(parts) <= 6:
        return [label]
    names, subjects = [], []
    for part in parts:
        subject = re.match(r'^(' + SUBJECT + r')[：:·\s-]*', part) or re.search(r'(' + SUBJECT + r')$', part)
        if subject:
            subjects.append(subject[1])
            part = (part[:subject.start()] + part[subject.end():]).strip(' ：:·-')
        if not re.fullmatch(r'[\u4e00-\u9fff]{2,4}(?:老师)?', part):
            return [label]
        names.append(part)
    if len(set(subjects)) > 1:
        return [label]
    if not subjects:
        subjects = re.findall(SUBJECT, question.get('text', ''))
        if len(set(subjects)) != 1:
            if not all(name.endswith('老师') for name in names):
                return [label]
            subjects = []
    subject = subjects[0] if subjects else ''
    return list(dict.fromkeys(name + subject for name in names))


def normalize(question):
    options = []
    # Prefer IDs of already separate choices when an expanded label duplicates one.
    atomic = {o['label']: o for o in question['options']
              if o.get('kind', 'choice') != 'choice' or split_label(o['label'], question) == [o['label']]}
    seen = set()
    for option in question['options']:
        labels = split_label(option['label'], question) if option.get('kind', 'choice') == 'choice' else [option['label']]
        for label in labels:
            if label in seen:
                continue
            seen.add(label)
            if label in atomic:
                options.append(atomic[label])
            else:
                identifier = hashlib.sha256((option['id'] + '\0' + label).encode()).hexdigest()[:32]
                options.append(dict(option, id=identifier, label=label))
    return dict(question, options=options)


def for_session(session, questions):
    # Existing submitted answers (including queued retries) retain their original meaning.
    selected = {oid for m in session.get('messages', []) if m['role'] == 'user'
                for a in ([m['answer']] if m.get('answer') else m.get('answers', []))
                for oid in a.get('option_ids', [])}
    result = []
    for question in questions:
        updated = normalize(question)
        removed = {o['id'] for o in question['options']} - {o['id'] for o in updated['options']}
        result.append(question if removed & selected else updated)
    return result


def session_view(session):
    return dict(session, messages=[dict(m, questions=for_session(session, m['questions']))
                                  if m.get('questions') else m for m in session.get('messages', [])])
