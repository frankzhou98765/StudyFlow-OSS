"""Bounded history summaries and local repetition candidates, never model calls.

Similarity is a prompt to inspect two texts, not a semantic judgement or a
reason to delete work. The original task ledger remains authoritative.
"""
from collections import defaultdict
from difflib import SequenceMatcher
import re
from .content_quality import key
from .task_records import reported_checkin, latest_user_notes
from . import feedback_chronology


def task_dates(state):
    dates=defaultdict(set)
    for allocation in state.get('allocations',[]):
        dates[allocation['task_id']].add(allocation['date'])
    if not state.get('allocations'):
        for task in state['tasks']:
            if task.get('date'):dates[task['id']].add(task['date'])
    return dates


def history(state,first,as_of):
    """One last planned/recorded point and two unfinished records per module.

    These are context excerpts, not limits on learning scope. Old task and
    feedback records stay in the ledger and are never rewritten here.
    """
    dates=task_dates(state);by_id={t['id']:t for t in state['tasks']};feedback=defaultdict(list)
    notes=latest_user_notes(state.get('checkins',[]))
    for checkin in state.get('checkins',[]):
        if checkin['task_id'] in by_id:feedback[checkin['task_id']].append(checkin)

    def recorded(t):
        return t['status'] in ('done','partial') or t.get('actual_minutes',0)>0 or bool(feedback[t['id']])

    def excerpt(t):
        previous=sorted(d for d in dates[t['id']] if d<first)
        item=dict(topic=t.get('learning_topic') or t['title'],content=t['description'][:300],
                  dates=previous[-3:],earlier_date_count=max(0,len(previous)-3),status=t['status'],
                  planned_minutes=t['minutes'],actual_minutes=t.get('actual_minutes',0))
        item.update(date_role='scheduled',task_scheduled_dates=previous[-3:])
        # These are saved ledger identities, including future/pending work.
        # Linking an earlier plan is not evidence of actual completion.
        item['task_id']=t['id']
        if t.get('learning_unit_id'):item['unit_id']=t['learning_unit_id']
        if c:=notes.get(t['id']):
            item['feedback']={k:c.get(k) for k in ('date','note','difficulty','source')}
            item['feedback'].update(recorded_on=c.get('recorded_on') or c['date'],task_scheduled_dates=c.get('task_scheduled_dates',sorted(dates[t['id']])))
            item['feedback'].update(feedback_chronology.checkin_fact(c,item['feedback']['task_scheduled_dates']))
            item['feedback']['note']=str(c.get('note',''))[:300]
        return item

    continuity=[];by_module=defaultdict(list)
    for task in state['tasks']:by_module[task.get('module_id')].append(task)
    for index,module in enumerate(state.get('modules',[])):
        tasks=by_module[module['id']]
        planned=[t for t in tasks if any(d<first for d in dates[t['id']])]
        planned.sort(key=lambda t:(max(d for d in dates[t['id']] if d<first),t.get('date') or ''))
        # A generic weekend review must not hide the most recent concrete
        # learning/practice frontier and send the following week back to zero.
        frontier=[t for t in planned if t.get('kind')!='review'] or planned
        evidence=[t for t in tasks if recorded(t)]
        evidence.sort(key=lambda t:(feedback[t['id']][-1]['date'] if feedback[t['id']] else '',max(dates[t['id']],default=t.get('date') or '')))
        unfinished=[t for t in evidence if t['status']!='done']
        unrecorded=[t for t in tasks if not recorded(t) and any(d<as_of for d in dates[t['id']])]
        continuity.append(dict(module=index,last_planned=excerpt(frontier[-1]) if frontier else None,
            recent_planned=[excerpt(t) for t in frontier[-6:]],
            last_recorded=excerpt(evidence[-1]) if evidence else None,
            recorded_unfinished=[excerpt(t) for t in unfinished[-2:]],recorded_unfinished_count=len(unfinished),
            unrecorded_past_count=len(unrecorded)))
    modules={m['id']:i for i,m in enumerate(state.get('modules',[]))}
    recent=[]
    for c in state.get('checkins',[])[-10:]:
        c=reported_checkin(c)
        t=by_id.get(c['task_id'])
        if t is None:continue
        recent.append(dict(task_id=t['id'],module=modules.get(t.get('module_id')),topic=t.get('learning_topic') or t['title'],
                           content=t['description'][:300],**{k:c.get(k) for k in ('date','difficulty','actual_minutes','status','source')},
                           recorded_on=c.get('recorded_on') or c['date'],task_scheduled_dates=c.get('task_scheduled_dates',sorted(dates[t['id']])),note=str(c.get('note',''))[:300] if notes.get(t['id'],{}).get('id')==c.get('id') else ''))
        recent[-1].update(feedback_chronology.checkin_fact(c,recent[-1]['task_scheduled_dates']))
    return continuity,recent


def repeat_candidates(state,blocks,window_start,*,include_reason=False):
    """Compare against earlier allocations of this goal and matching module.

    Exact text is indexed across history. Similar text is compared only with
    the three latest examples of the same topic; a changed numeric reference
    (e.g. passage 1 versus passage 2) is not treated as a fuzzy duplicate.
    """
    dates=task_dates(state);modules=state.get('modules',[])
    indices={m['id']:i for i,m in enumerate(modules)};exact={};topics=defaultdict(list)
    earlier=[]
    for task in state['tasks']:
        previous=sorted(d for d in dates[task['id']] if d<window_start)
        module=indices.get(task.get('module_id'))
        if previous and module is not None:earlier.append((previous[-1],module,task,previous))
    earlier.sort(key=lambda x:x[0])
    for _,module,task,previous in earlier:
        entry=(task,previous);exact[(module,key(task['description']))]=entry
        topic=key(task.get('learning_topic') or task['title'])
        topics[(module,topic)].append(entry)
        topics[(module,topic)]=topics[(module,topic)][-3:]
    warnings={}
    for stamp,block in blocks:
        module=block.get('module')
        if module is None or not include_reason and block.get('repeat_reason','').strip():continue
        normalized=key(block['content']);entry=exact.get((module,normalized));match='exact'
        if not entry and len(normalized)>=18:
            numbers=re.findall(r'\d+(?:\.\d+)?',block['content'])
            for previous in reversed(topics.get((module,key(block.get('topic',''))),[])):
                text=previous[0]['description']
                if re.findall(r'\d+(?:\.\d+)?',text)!=numbers:continue
                if SequenceMatcher(None,normalized,key(text),autojunk=False).ratio()>=.88:
                    entry=previous;match='similar';break
        if not entry:continue
        task,previous=entry;identity=(module,normalized)
        warning=warnings.setdefault(identity,dict(kind='cross_window_repeat',module=modules[module]['name'],dates=[],
            message='与此前安排的文字相同或相近，请核对是否为必要的复习、继续练习或重复生成；不会自动删除任务',
            content=block['content'],previous_content=task['description'],previous_dates=previous,
            previous_status=task['status'],previous_task_id=task['id'],match=match))
        warning['dates'].append(stamp)
    return list(warnings.values())
