"""Project generated continuation claims onto task-owned execution evidence.

Only new generated blocks are changed. An old schedule is not an execution
receipt; missing receipts are not proof that the learner did no work.
"""
from copy import deepcopy
from datetime import date,timedelta
import re
from .content_quality import key
from . import study_time, task_format

PAST=re.compile(r'之前|此前|上次|前次|以前|曾经|已经|已(?=做|完成|跑通|学会)|做过')
PIVOT=re.compile(r'这次|本次|今天|现在')
MATERIAL=re.compile(r'(?:已有|原有|之前|上次|此前|前几天)[^，,。；;]{0,18}(?:结果|成果|成品|问题|图|表|笔记|报告|作品|代码|列|记录|流程|步骤|答案)')
ORDINAL=re.compile(r'^(?:再)?(?:补|补充|新增|追加)第\s*('+study_time.NUMBER+r')\s*(个|道|篇|张|项|次|份|段|问|题)([^：:。；;]{0,50})[：:]')
BRANCH='若已有所需旧成果：'
MISSING='；若没有，本次先写1个待核对问题及所需输入，核对1项或标明缺项，取得输入后再继续。'


def needs_material(text):
    return any(not re.search(r'(?:不依赖|不需要|无需|不靠|不用|不使用)\s*$',text[max(0,m.start()-8):m.start()]) for m in MATERIAL.finditer(text))


def past_assertion(text):
    return any(not re.search(r'(?:不依赖|不需要|无需|不靠|不用|不使用)\s*$',text[max(0,m.start()-8):m.start()]) and re.search(r'做|学|练|写|跑|完成|掌握|成品',text[m.start():]) for m in PAST.finditer(text))


def source_tasks(state,stamp,block,dates=None):
    from .proposal_continuity import task_dates
    module=block.get('module');modules=state.get('modules',[])
    if module is None or not 0<=module<len(modules):return []
    dates=task_dates(state) if dates is None else dates
    matches=[t for t in state.get('tasks',[]) if t.get('module_id')==modules[module]['id'] and any(d<stamp for d in dates[t['id']])]
    if block.get('source_task_id'):return [t for t in matches if t['id']==block['source_task_id']]
    return [t for t in matches if key(t.get('learning_topic') or t['title'])==key(block.get('topic',''))]


def quoted_support(text,task,state):
    # Exact positive user phrases are deliberately narrower than paraphrase
    # inference. The task ID, not a shared title, owns each check-in.
    core=PAST.search(text);phrase=text[core.start():] if core else text
    variants=[key(phrase)]
    variants.append(key(re.sub(r'^(?:之前|此前|上次|前次|以前)(?:只)?','',phrase)))
    for row in state.get('checkins',[]):
        if row['task_id']!=task['id']:continue
        note=key(str(row.get('note','')))
        for value in variants:
            if len(value)<4 and value!='未完成':continue
            start=note.find(value)
            if start>=0 and not re.search(r'没(?:有)?|未|不曾|并非|不是',note[max(0,start-4):start]):return True
    return False


def supported(text,tasks,state):
    if len(tasks)!=1:return False # Never borrow a neighbour's same-name record.
    task=tasks[0]
    if quoted_support(text,task,state):return True
    # A recorded duration supports that duration, not a count of attempts,
    # successful syntax, mastery, or the existence of a finished artifact.
    clean=re.sub(r'(?:20\d{2}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*日|20\d{2}-\d{2}-\d{2}','',text)
    durations=list(study_time.DURATION.finditer(clean))
    if durations and not re.search(r'跑通|学会|掌握|成品|已有|[一二三四五六七八九十两\d]\s*次|(?<!未)(?<!没)完成',clean):
        values=[study_time.number(m[1]) for m in durations if m[3] in ('分钟','分')]
        if len(values)==len(durations) and all(value==task.get('actual_minutes',0)>0 for value in values):return True
    if task.get('status')=='done' and re.fullmatch(r'(?:之前|此前|上次|已经|已)?(?:已经|已)?(?:完成|做完)(?:了)?(?:该|这|原排)?(?:项)?任务',clean.strip()):return True
    return False


def reason(text,tasks,state,topic):
    pieces=re.split(r'([，,。；;])',text);changed=False;kept=[]
    for index in range(0,len(pieces),2):
        piece=pieces[index];separator=pieces[index+1] if index+1<len(pieces) else ''
        if not piece:continue
        pivot=PIVOT.search(piece)
        previous=piece[:pivot.start()] if pivot else piece
        assertion=past_assertion(previous)
        if assertion and not re.search(r'无完成记录|没有.{0,4}记录|未.{0,4}确认',previous) and not supported(previous,tasks,state):
            changed=True
            if pivot:kept.append(piece[pivot.start():]+separator)
        else:kept.append(piece+separator)
    result=('原计划安排过「'+topic+'」，具体执行情况尚未确认；'+''.join(kept)) if changed else text
    if needs_material(result) and not result.startswith('仅在旧成果存在时，') and not supported(result,tasks,state):result='仅在旧成果存在时，'+result
    return result


def content(text,tasks,state):
    if text.startswith(BRANCH) or text.startswith('先核对旧成果：'):return text
    match=ORDINAL.match(text)
    if match and not supported(text,tasks,state):
        count=study_time.number(match[1]);unit=match[2];what=match[3]
        if count==int(count) and 1<count<=100:
            return f'先核对旧成果：若已有前{int(count)-1}{unit}同类成果，则补第{int(count)}{unit}{what}；否则先完成1{unit}{what}并核对。'+text[match.end():]
    # Preserve the complete current exercise, including code and its outputs.
    # Only its reliance on an unverified old artifact becomes conditional.
    if needs_material(text) and not supported(text,tasks,state):return BRANCH+text.rstrip('。；;')+MISSING
    pivot=PIVOT.search(text)
    if pivot and past_assertion(text[:pivot.start()]) and not supported(text[:pivot.start()],tasks,state):
        return '原计划安排过相关练习，执行情况尚未确认；'+text[pivot.start():]
    return text


def project(data,state):
    if not state:return data,[]
    result=deepcopy(data);errors=[]
    from .learning_proposals import expanded,window_value
    from .proposal_continuity import task_dates
    dates=task_dates(state)
    value=window_value(data)
    # Expanding recurrence is only necessary when one of its instances changes.
    days=[];changed=False
    for day,blocks in expanded(value):
        revised=[];stamp=str(value.window_start+timedelta(days=day.day))
        for original in blocks:
            block=original.model_dump(mode='json');tasks=source_tasks(state,stamp,block,dates)
            if tasks:
                update=dict(repeat_reason=reason(block.get('repeat_reason',''),tasks,state,block.get('topic') or '相关主题'))
                if block.get('steps'):
                    update['steps']=[{**s,'content':content(s['content'],tasks,state)} for s in block['steps']]
                    update['content']=task_format.render([s['content'] for s in update['steps']])
                else:update['content']=content(block['content'],tasks,state)
                if len(update['repeat_reason'])>200:
                    errors.append(dict(kind='progress_source_projection',severity='error',module=state['modules'][block['module']]['name'],dates=[stamp],content=block['content'],
                        message='旧进度无充分来源；请仅在本格把旧经历改为原排事实，并为旧成果缺失提供可执行分支。完整保留本次动作、代码和产出，勿截断或改其他格。'))
                else:
                    changed=changed or any(block[k]!=v for k,v in update.items());block.update(update)
            revised.append(block)
        days.append(dict(day=day.day,kind=day.kind,note=day.note,blocks=revised))
    if changed:result.update(days=days,recurring=[])
    return result,errors
