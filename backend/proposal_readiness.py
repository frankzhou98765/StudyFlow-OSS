"""Check declared learning prerequisites without inventing a universal syllabus.

Unit references name existing route topics. Scheduling a prerequisite is not
evidence of mastery; same-day work requires an explicit execution order.
"""
from datetime import date,timedelta
import re
from .content_quality import key
from . import proposal_continuity

UNIT_PATTERN=r'(0|[1-9][0-9]*):(0|[1-9][0-9]*):(0|[1-9][0-9]*)'


def units(data):
    return {f'{p["stage"]}:{p["module"]}:{i}':dict(stage=p['stage'],module=p['module'],topic=topic)
            for p in data.get('paths',[]) for i,topic in enumerate(p['topics'])}


def prior_matches(state,unit,before,*,include_same_day=False):
    if not state or unit['stage']>=len(state.get('stages',[])) or unit['module']>=len(state.get('modules',[])):return []
    dates=proposal_continuity.task_dates(state);phase=state['stages'][unit['stage']]['id'];module=state['modules'][unit['module']]['id']
    return [t for t in state.get('tasks',[]) if t.get('phase_id')==phase and t.get('module_id')==module
            and key(t.get('learning_topic') or t['title'])==key(unit['topic'])
            and any(d<before or include_same_day and d==before for d in dates[t['id']])]


def issues(data,state=None):
    from .learning_proposals import window_value,expanded
    value=window_value(data);catalog=units(data)
    blocks=[(str(value.window_start+timedelta(days=d.day)),b.model_dump()) for d,bs in expanded(value) for b in bs]
    result=[]
    for stamp,block in blocks:
        module=data['modules'][block['module']]['name'] if block.get('module') is not None else '综合复盘'
        def add(kind,severity,message,**evidence):
            result.append(dict(kind=kind,severity=severity,module=module,dates=[stamp],content=block['content'],message=message,**evidence))
        if block.get('source_cell'):
            ref=block['source_cell'];when,separator,name=ref.partition('|')
            matches=[b for d,b in blocks if d==when and b.get('module')==block.get('module') and key(b.get('topic'))==key(block.get('topic'))]
            if not separator or name!=module or not when<stamp or not matches or block.get('intent','new')=='new':
                structure=dict(kind='invalid_window_source',day=stamp,module_index=block.get('module'),reference_type='source_cell',
                    reference_day=when if re.fullmatch(r'20\d{2}-\d{2}-\d{2}',when) else None,
                    earlier=bool(when<stamp),same_module=name==module,same_topic=bool(matches),intent=block.get('intent','new'))
                add('invalid_window_source','error','本窗口承接必须引用较早日期、同模块、同主题的真实任务格，并说明继续或复习；不能引用未来、其他模块或虚构任务。',structure=structure)
        if data.get('generation_contract')=='indexed-dates-1' and block.get('module') is not None:
            action=key(re.sub(r'^(?:继续|接续|学习|复习|回顾|核对|短核对)[：:、，\s]*','',block['content']))
            selected=key(block.get('topic'))
            explicit=[u['topic'] for u in catalog.values() if u['module']==block['module'] and len(key(u['topic']))>=4 and action.startswith(key(u['topic'])) and selected not in key(u['topic']) and key(u['topic']) not in selected]
            if explicit:add('topic_action_mismatch','error',f'行动明确从「{explicit[0]}」开始，但关联主题是「{block["topic"]}」。请保持当天真实行动与原主题一致；承接旧阶段内容时明确关联继续或复习，不用新主题编号包装旧内容。')
        for ref in block.get('requires_units',[]):
            unit=catalog.get(ref)
            if not re.fullmatch(UNIT_PATTERN,ref) or unit is None:
                add('unknown_prerequisite_unit','error','先修主题引用不在当前完整路线中，请关联原主题，不编造主题编号。',unit_ref=ref);continue
            scheduled=[d for d,b in blocks if (b.get('stage'),b.get('module'),key(b.get('topic')))==(unit['stage'],unit['module'],key(unit['topic']))]
            if any(d<stamp for d in scheduled) or prior_matches(state,unit,stamp):continue
            if (block.get('stage'),block.get('module'),key(block.get('topic')))==(unit['stage'],unit['module'],key(unit['topic'])):
                add('self_prerequisite_unit','error',f'本任务把自身主题「{unit["topic"]}」作为尚未安排的先修，形成自依赖。请去掉无效自依赖；主题内部的基础与后续部分用当天行动说明，真正不同的先修仍须保留。',unit_ref=ref);continue
            if (stamp in scheduled and not (block.get('stage')==unit['stage'] and block.get('module')==unit['module'] and key(block.get('topic'))==key(unit['topic']))) or prior_matches(state,unit,stamp,include_same_day=True):
                add('same_day_prerequisite','warning',f'先修主题「{unit["topic"]}」与本任务同日，请先完成前置时段再学习本内容；日期安排不表示已经掌握。',unit_ref=ref);continue
            add('unmet_prerequisite_unit','error',f'「{unit["topic"]}」是本任务声明的先修主题，却尚未在此前安排；请先安排必要学习/诊断，或收窄当天行动。不能因已排后续章节就假定前置已会。',unit_ref=ref)
        if state and block.get('module') is not None:
            source=next((t for t in state.get('tasks',[]) if t['id']==block.get('source_task_id')),None)
            if source and block['minutes']<source['minutes'] and key(block['content'])==key(source['description']):
                add('unchanged_scope_less_time','warning','本次减少建议用时，但行动内容与此前完全相同。请核对是否已经熟练，或缩小练习范围；仅改分钟数不能证明工作量已减少。',previous_content=source['description'],previous_minutes=source['minutes'])
    return result


def dependencies(data,state,block,stamp):
    """Resolve route references to earlier real tasks; never mint fake IDs."""
    catalog=units(data);result=[]
    for ref in block.get('requires_units',[]):
        if ref not in catalog:continue
        matches=prior_matches(state,catalog[ref],stamp)
        if matches:result.append(matches[-1]['id'])
    return list(dict.fromkeys(result))


def previous_frontiers(state,first):
    """One prior-phase frontier per module plus recorded gaps, without old bodies."""
    dates=proposal_continuity.task_dates(state);result=[];latest={}
    for ref,unit in units(state.get('learning_proposal',{})).items():
        phase=state['stages'][unit['stage']]
        if phase['end_date']>=first:continue
        matches=prior_matches(state,unit,first)
        if not matches:continue
        stamp=max(d for t in matches for d in dates[t['id']] if d<first)
        row=dict(unit_key=ref,stage=unit['stage'],module=unit['module'],topic=unit['topic'],last_planned=stamp,
                 completed=any(t['status']=='done' for t in matches),mastery_confirmed=False)
        if any(t['status']=='partial' or t['status']!='done' and t.get('actual_minutes') for t in matches):result.append(row)
        if unit['module'] not in latest or latest[unit['module']]['last_planned']<stamp:latest[unit['module']]=row
    return list({r['unit_key']:r for r in [*result,*latest.values()]}.values())


def stage_gates(state,first,last):
    """Expose unexpanded prior scope at transitions; route presence is not study."""
    rows=[];paths=state.get('learning_proposal',{}).get('paths',[])
    for phase,stage in enumerate(state.get('stages',[])):
        if phase==0 or stage['end_date']<first or stage['start_date']>last:continue
        active=next(s for i,s in enumerate(state['learning_proposal']['stages']) if i==phase)
        for module in active['modules']:
            prior=[p for p in paths if p['module']==module and p['stage']<phase]
            if not prior:continue
            path=max(prior,key=lambda p:p['stage']);unexpanded=[];unrecorded=[]
            for i,topic in enumerate(path['topics']):
                matches=prior_matches(state,dict(stage=path['stage'],module=module,topic=topic),first)
                row=dict(unit_key=f'{path["stage"]}:{module}:{i}',topic=topic)
                if not matches:unexpanded.append(row)
                elif not any(t['status'] in ('done','partial') or t.get('actual_minutes') for t in matches):unrecorded.append(row)
            if unexpanded or unrecorded:rows.append(dict(stage=phase,module=module,unexpanded=unexpanded,unrecorded=unrecorded,
                rule='前阶段未细化/未记录内容不代表已经学会。依据用户已确认基础或简短诊断判断必要先修；未知方法先核对或入门，不直接默认进入综合应用，也不把整阶段重排。'))
    return rows
