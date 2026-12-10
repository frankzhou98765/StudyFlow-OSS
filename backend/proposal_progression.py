"""Local progression evidence and publication gates, without model requests.

Text similarity alone is advisory. Exact replay, replayed sequences and a
declared stage-path regression are actionable; mastery is never inferred.
"""
from collections import defaultdict
from hashlib import sha256
from datetime import date,timedelta
from difflib import SequenceMatcher
import re
from .content_quality import key
from . import proposal_continuity as continuity


def unit_id(phase_id, module_id, topic):
    return sha256(('\0'.join((phase_id, module_id, key(topic)))).encode()).hexdigest()[:24]


def merge_paths(previous, supplied):
    result=[dict(p,topics=list(p['topics'])) for p in previous]
    for path in supplied:
        old=next((p for p in result if (p['stage'],p['module'])==(path['stage'],path['module'])),None)
        if old:
            # Follow-up responses may mention only the current/new units.
            # Existing references never reorder or erase the confirmed path.
            present={key(t) for t in old['topics']}
            for topic in path['topics']:
                if key(topic) not in present:old['topics'].append(topic);present.add(key(topic))
        else:result.append(dict(path,topics=list(path['topics'])))
    return result


def topic_for(block):
    return key(block.get('topic',''))


def specific_reason(text):
    reason=key(text)
    return bool(reason and reason not in {'复习','巩固','为了巩固','继续学习','巩固基础','例行复习','有意重复','重复训练','按计划复习'})


def review_period(text):
    match=re.search(r'(?:复盘|回顾|复习|整理|核对|汇总)本(周|阶段|窗口|次)',text)
    if not match:match=re.search(r'本(周|阶段|窗口|次)[^。；，\n:：]*(?:复盘|回顾|复习|总结)',text)
    return match[1] if match else None


def scoped_review(stamp,block,blocks):
    """'Review this week' has a changing source range, even with equal wording."""
    if block.get('kind')!='review' or block.get('intent')!='review':return False
    period=review_period(block['content'])
    if not period:return False
    lower=str(date.fromisoformat(stamp)-timedelta(days=date.fromisoformat(stamp).isoweekday()-1)) if period=='周' else ''
    return any(lower<=day<stamp and b.get('module')==block.get('module') and b.get('kind')!='review' and (period!='阶段' or b.get('stage')==block.get('stage')) for day,b in blocks)


def review_sources(state,stamp,block,first=''):
    if block.get('kind')!='review' or block.get('intent')!='review':return []
    period=review_period(block['content'])
    if not period:return []
    lower=str(date.fromisoformat(stamp)-timedelta(days=date.fromisoformat(stamp).isoweekday()-1)) if period=='周' else first
    module=block.get('module');mid=state['modules'][module]['id'] if module is not None else None
    return [t['id'] for t,dates in prior_entries(state,stamp) if t.get('kind')!='review' and (module is None or t.get('module_id')==mid)
            and any(lower<=d<stamp for d in dates) and (period!='阶段' or t.get('phase')==block.get('stage',0)+1)]


def prior_entries(state,first):
    dates=continuity.task_dates(state)
    return [(t,sorted(d for d in dates[t['id']] if d<first)) for t in state.get('tasks',[])
            if any(d<first for d in dates[t['id']])]


def linked_source(state,stamp,block):
    """A relation is goal/module bound and must refer to earlier scheduled work."""
    module=block.get('module')
    if module is None:return None
    modules=state.get('modules',[])
    if not 0<=module<len(modules):return None
    entries=[(t,dates) for t,dates in prior_entries(state,stamp)
             if t.get('module_id')==modules[module]['id']]
    explicit=block.get('source_task_id','')
    if explicit:return next((t for t,_ in entries if t['id']==explicit),None)
    same=[(t,dates) for t,dates in entries if key(t.get('learning_topic') or t['title'])==topic_for(block)]
    if same:return max(same,key=lambda pair:pair[1][-1])[0]
    # A new aggregate review node need not have the same title as its sources.
    # It links to prior scheduled work, without claiming completion/mastery.
    if block.get('intent')=='review' and block.get('kind')=='review':
        work=[(t,ds) for t,ds in entries if t.get('kind')!='review']
        if work:return max(work,key=lambda pair:pair[1][-1])[0]
    return None


def justified_repeat(state,stamp,block):
    intent=block.get('intent','new');reason=specific_reason(block.get('repeat_reason',''))
    source=linked_source(state,stamp,block)
    # A generic reason on ordinary new work is never an escape hatch.
    return bool(source and reason and
                (intent=='review' and block.get('kind')=='review' or
                 intent=='routine' and genuine_routine(block)))


def genuine_routine(block):
    """Explicit drills can recur; relabelled acquisition still cannot."""
    return bool(block.get('kind') in ('practice','review') and specific_reason(block.get('repeat_reason','')) and
                not re.match(r'^(?:[^：:]{1,60}[：:])?\s*(?:继续)?(?:学习|理解|了解|掌握|认识|阅读(?:教材|课本|概念))',block['content']))


def substantive_continuation(block,source):
    """A broad route unit can gain new subskills after another unit was planned."""
    focus=block.get('repeat_reason','')
    if not source or len(key(focus))<8 or not specific_reason(focus):return False
    if re.search(r'按原内容|原样照做|仅换标题|更多例子|继续原练习',focus):return False
    return SequenceMatcher(None,key(block['content']),key(source['description']),autojunk=False).ratio()<.88


def topic_candidates(state,blocks,first):
    """Near names are review evidence, never automatic semantic equivalence."""
    modules=state.get('modules',[]); prior=prior_entries(state,first); result=[]
    for stamp,block in blocks:
        index=block.get('module'); topic=topic_for(block)
        if index is None or len(topic)<4 or block.get('source_task_id') or block.get('intent','new')!='new':continue
        matches=[]
        for task,dates in prior:
            old=key(task.get('learning_topic') or task['title'])
            if task.get('module_id')!=modules[index]['id'] or old==topic or len(old)<4:continue
            name_score=SequenceMatcher(None,topic,old).ratio()
            if name_score<.58:continue
            action_score=SequenceMatcher(None,key(block['content']),key(task['description'])).ratio()
            if action_score>=.35:matches.append((name_score+action_score,task,dates))
        if not matches:continue
        _,task,dates=max(matches,key=lambda item:item[0])
        result.append(dict(kind='topic_similarity',severity='warning',module=modules[index]['name'],dates=[stamp],
            content=block['content'],previous_task_id=task['id'],previous_content=task['description'],previous_dates=dates,
            previous_status=task['status'],message=f'「{block["topic"]}」与此前「{task.get("learning_topic") or task["title"]}」相近，请核对新增部分或关联原任务；尚未认定为同一内容'))
    return result


def issues(state,blocks,first,paths,*,strict_pending_series=False,advance_forecast=False):
    result=topic_candidates(state,blocks,first);copies=continuity.repeat_candidates(state,blocks,first,include_reason=True)
    # Replaying several *different* unrecorded units is still a rollback when
    # labelled continue with lightly reworded actions. A single long unit may
    # continue across days. Actual gaps and explicit review/routine stay valid.
    checked={c['task_id'] for c in state.get('checkins',[])};unsupported=defaultdict(list)
    old_dates=continuity.task_dates(state);old_by_id={t['id']:t for t in state.get('tasks',[])};old_by_topic={}
    for task in state.get('tasks',[]):
        if any(d<first for d in old_dates[task['id']]):old_by_topic[task.get('module_id'),key(task.get('learning_topic') or task['title'])]=task
    for stamp,block in blocks:
        if not strict_pending_series or not old_by_topic or block.get('module') is None or block.get('intent','new')!='new':continue
        source=old_by_topic.get((state['modules'][block['module']]['id'],topic_for(block)))
        if source and source.get('phase_id')!=state['stages'][block['stage']]['id']:
            result.append(dict(kind='cross_phase_unit_replay',severity='error',module=state['modules'][block['module']]['name'],dates=[stamp],content=block['content'],previous_task_id=source['id'],previous_content=source['description'],message='该主题在此前阶段已经安排，不能换阶段后重新标为首次学习；请关联真正新增部分或有目的复习，保留原记录。'))
    for stamp,block in blocks:
        if block.get('intent')!='continue' or block.get('kind')=='review' or block.get('module') is None:continue
        source=old_by_id.get(block.get('source_task_id')) or old_by_topic.get((state['modules'][block['module']]['id'],topic_for(block)))
        if source and not any(d<first for d in old_dates[source['id']]):source=None
        if source and source['status']=='pending' and not source.get('actual_minutes') and source['id'] not in checked:
            unsupported[block['module']].append((stamp,block,source))
            if strict_pending_series and advance_forecast and not specific_reason(block.get('repeat_reason','')):
                result.append(dict(kind='unspecified_forecast_continuation',severity='error',module=state['modules'][block['module']]['name'],dates=[stamp],
                    content=block['content'],previous_task_id=source['id'],previous_content=source['description'],
                    message='该主题已有原日期安排，未来预排若继续须在repeat_reason说明超出原行动的具体新部分，并在content体现；否则接续未排主题，不能再次照做原行动。'))
    for module,items in unsupported.items():
        if not strict_pending_series or len({topic_for(b) for _,b,_ in items})<3:continue
        for stamp,block,source in items:
            # Further parts across several broad units can be legitimate. The
            # model must state their specific advance rather than only relabel
            # the whole old sequence. Independent copy checks still apply.
            focus=block.get('repeat_reason','')
            if len(key(focus))>=8 and specific_reason(focus) and not re.search(r'按原内容|原样照做',focus) and key(block['content'])!=key(source['description']):continue
            result.append(dict(kind='unrecorded_sequence_replay',severity='error',module=state['modules'][module]['name'],dates=[stamp],
                content=block['content'],previous_task_id=source['id'],previous_content=source['description'],previous_status=source['status'],
                message='把多项无实际困难记录的旧预排主题整段重排，不能仅改成continue；只有明确缺口继续，其余接下一主题或当前主题的具体新增实践。不要重写整周入门顺序；有目的复习须明确用途。'))
    by_cell={(stamp,b.get('module')):b for stamp,b in blocks};unexplained=[]
    for warning in copies:
        module=next(i for i,m in enumerate(state['modules']) if m['name']==warning['module'])
        stamps=[d for d in warning['dates'] if not justified_repeat(state,d,by_cell[d,module]) and not scoped_review(d,by_cell[d,module],blocks) and not review_sources(state,d,by_cell[d,module],first)]
        if stamps:unexplained.append({**warning,'dates':stamps})
    # A matching sentence is certain text replay. A fuzzy sentence becomes a
    # blocker only when a sequence of at least three copied blocks is replayed.
    counts=defaultdict(int)
    for w in unexplained:counts[w['module']]+=len(w['dates'])
    for w in unexplained:
        blocked=w['match']=='exact' or counts[w['module']]>=3
        result.append({**w,'severity':'error' if blocked else 'warning',
            'message':('重复使用此前任务，缺少可核对的复习或持续训练关联；请写明当天推进内容，不能只改日期或序数' if blocked else
                       '与此前内容相近，请核对是否推进了新的部分或安排了必要复习')})
    dates=continuity.task_dates(state);modules=state.get('modules',[]);stages=state.get('stages',[])
    for path in paths:
        if path['stage']>=len(stages) or path['module']>=len(modules):continue
        topics={key(t):i for i,t in enumerate(path['topics'])};seen={};frontier=-1
        for t in state.get('tasks',[]):
            if t.get('module_id')!=modules[path['module']]['id'] or t.get('phase_id')!=stages[path['stage']]['id']:continue
            topic=key(t.get('learning_topic') or t['title'])
            if topic in topics and any(d<first for d in dates[t['id']]):
                seen[topic]=t['id'];frontier=max(frontier,topics[topic])
        saved_frontier=frontier
        for stamp,b in blocks:
            if (b.get('stage'),b.get('module'))!=(path['stage'],path['module']):continue
            topic=topic_for(b)
            if topic not in topics:continue  # Structural validation owns missing topics.
            index=topics[topic];intent=b.get('intent','new')
            source=linked_source(state,stamp,b)
            gap=bool(source and (source.get('status')=='partial' or source.get('status')!='done' and (source.get('actual_minutes') or source['id'] in checked)))
            if advance_forecast and intent=='continue' and index<saved_frontier and not gap and not substantive_continuation(b,source):
                result.append(dict(kind='forecast_sequence_replay',severity='error',module=modules[path['module']]['name'],dates=[stamp],content=b['content'],
                    previous_content=source['description'] if source else '',previous_task_id=source['id'] if source else None,
                    message='下一周预排不能将已排前沿之前的入门主题标成继续学习后整段重排。只有该主题实际未完成记录才继续；有目的回顾/固定训练明确用review或routine，其余从已排最后主题的新部分或后续主题推进。'))
            if intent=='new' and topic in seen:
                result.append(dict(kind='stage_regression',severity='error',module=modules[path['module']]['name'],dates=[stamp],
                    content=b['content'],message='该主题已有安排，不能再次作为新学习；请继续后续内容，或明确关联复习与当天推进部分'))
            elif intent=='new' and index<frontier:
                # A window may interleave independent subskills, e.g.
                # writing diagnosis, translation diagnosis, then writing.
                # An unseen unit is not repeated learning, even if a parallel
                # reading branch was scheduled past a grammar unit. Explicit
                # prerequisite references are validated separately.
                result.append(dict(kind='path_order',severity='warning',module=modules[path['module']]['name'],dates=[stamp],
                    content=b['content'],message='首次安排的主题与目录顺序交错，请核对先修关系；尚未认定为重复学习。'))
            if intent in ('continue','review','routine') and topic not in seen and not linked_source(state,stamp,b) and not scoped_review(stamp,b,blocks) and not review_sources(state,stamp,b,first) and not (intent=='routine' and specific_reason(b.get('repeat_reason',''))):
                result.append(dict(kind='missing_progress_source',severity='error',module=modules[path['module']]['name'],dates=[stamp],
                    content=b['content'],message='继续学习或复习缺少前序安排，请关联已有主题或改为新学习'))
            if intent=='new':frontier=max(frontier,index)
            seen[topic]=True
    # Explicit references are validated even on legacy routes without paths.
    for stamp,b in blocks:
        if b.get('source_task_id') and not linked_source(state,stamp,b):
            result.append(dict(kind='missing_progress_source',severity='error',module=modules[b['module']]['name'] if b.get('module') is not None else '综合复盘',
                dates=[stamp],content=b['content'],message='承接任务不属于该模块的前序安排，请按当前计划重新关联'))
        elif b.get('source_task_id') and b.get('intent','new')=='new':
            result.append(dict(kind='stage_regression',severity='error',module=modules[b['module']]['name'] if b.get('module') is not None else '综合复盘',
                dates=[stamp],content=b['content'],message='已关联前序任务，不能更换主题名称后声明首次学习；请说明承接的新部分或复习目的'))
    return result


def stage_context(state,first,last):
    """Ordered units, planned frontier and actual evidence, never a mastery claim."""
    result=[];dates=continuity.task_dates(state);checked={c['task_id'] for c in state.get('checkins',[])};index=defaultdict(list)
    for task in state.get('tasks',[]):
        identity=task.get('learning_unit_id') or unit_id(task.get('phase_id') or '',task.get('module_id') or '',task.get('learning_topic') or task['title'])
        index[(task.get('phase_id'),task.get('module_id'),identity)].append(task)
    for path in state.get('learning_proposal',{}).get('paths',[]):
        phase=state['stages'][path['stage']]
        if phase['end_date']<first or phase['start_date']>last:continue
        module=state['modules'][path['module']];units=[]
        for topic in path['topics']:
            tasks=index[(phase['id'],module['id'],unit_id(phase['id'],module['id'],topic))]
            prior=[t for t in tasks if any(d<first for d in dates[t['id']])]
            recorded=[t for t in tasks if t['status'] in ('done','partial') or t.get('actual_minutes',0) or t['id'] in checked]
            units.append(dict(topic=topic,unit_id=unit_id(phase['id'],module['id'],topic),
                source_task_id=prior[-1]['id'] if prior else None,planned_before=bool(prior),recorded_tasks=len(recorded),completed_tasks=sum(t['status']=='done' for t in recorded)))
        result.append(dict(stage=path['stage'],module=path['module'],topics=units))
    return result
