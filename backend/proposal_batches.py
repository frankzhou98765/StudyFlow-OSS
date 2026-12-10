"""Checkpoint date windows, independently of the task/knowledge hierarchy.

Only a finished proposal can reach publication. Successful batches are durable
operation checkpoints and can be resumed without another model request.
"""
from copy import deepcopy
from datetime import date, timedelta
from uuid import uuid5,NAMESPACE_URL
from . import learning_proposals as plans, db, planning_capacity,llm,operation_progress,availability
from .long_plans import Progress

VERSION = 6


def window_notes(merged,pieces):
    """Describe the complete preview from its calendar, retaining scoped rationale."""
    first=date.fromisoformat(merged['window_start']);last=first+timedelta(days=merged['window_days']-1)
    active=[d for d in merged['days'] if d['blocks']]
    totals=[sum(b['minutes'] for b in d['blocks']) for d in active]
    preserved=sum(d['kind']=='preserved' for d in merged['days'])
    rest=sum(d['kind']=='rest' for d in merged['days'])
    reviews=[str(first+timedelta(days=d['day'])) for d in active if any(b['kind']=='review' for b in d['blocks'])]
    for field in ('known','assumptions'):
        merged[field]=list(dict.fromkeys(
            ('【'+p['window_start']+' 至 '+str(date.fromisoformat(p['window_start'])+timedelta(days=p['window_days']-1))+'】' if len(pieces)>1 else '')+text
            for p in pieces for text in p.get(field,[])))
    # Piece explanation is task-derived presentation, not a source condition.
    # Recompute the aggregate instead of promoting it into assumptions.
    merged['explanation']=(f'本次预览覆盖 {first} 至 {last}，共 {merged["window_days"]} 个日历日；'
        f'新增或修订 {len(active)} 个学习日，合计 {sum(totals)} 分钟，每个学习日 {min(totals,default=0)}—{max(totals,default=0)} 分钟；'
        f'另有 {rest} 个休息日、{preserved} 个原样保留日。保留日的原任务量不计入上述新增或修订合计。确认保存后才生效。')
    receipt=plans.proposal_load_receipt(merged)['window']
    merged['explanation']+=f' 同一日期窗口内的可学习日参考合计 {receipt["reference_minutes"]} 分钟。'
    if receipt['difference_minutes'] is not None:
        delta=receipt['difference_minutes']
        merged['explanation']+=('本窗口任务预计投入与参考相同。' if delta==0 else f'本窗口任务预计投入比同窗口参考多 {delta} 分钟，仅作负荷提醒。' if delta>0 else f'本窗口任务预计投入比同窗口参考少 {-delta} 分钟。')
    merged['review_rule']=(f'任务表共 {len(reviews)} 个日期包含复习活动，首次 {reviews[0]}，末次 {reviews[-1]}；具体内容和时长按各日任务。' if reviews else '本窗口未另列复习活动；练习中的回顾按各日任务内容执行。')
    return merged


def batch_days(state):
    # Estimate response volume, not a maximum requested learning horizon.
    modules = max(1, len(state['learning_proposal']['modules']))
    samples=[len(t.get('description','')) for t in state.get('tasks',[])[-40:]]
    per_cell=max(96,45+(sum(samples)/len(samples)*.8 if samples else 70))
    days=max(1,min(28,int(12000*.6/per_cell/modules)))
    if llm.mode()=='llm':
        # Bound the generator's own response size for a module-heavy day.
        days=min(days,max(1,512//(1+2*modules)))
    return days//7*7 if days>=7 else days


def phase_days(state,start,maximum):
    """One response uses one date-defined phase membership, including overlaps."""
    first=date.fromisoformat(start);anchor=date.fromisoformat(state['learning_proposal']['goal']['start_date'])
    boundaries=[anchor+timedelta(days=p[k]+offset) for p in state['learning_proposal']['stages']
                for k,offset in (('start_day',0),('end_day',1))]
    return min([maximum,*[(b-first).days for b in boundaries if first<b<first+timedelta(days=maximum)]])


def shadow_piece(op,working,data):
    if all(d['kind']=='preserved' for d in data['days']):return
    tasks,allocations,_,_=plans.materialize(data,working)
    mapping={}
    for task in tasks:
        module=next((i for i,m in enumerate(working['modules']) if m['id']==task.get('module_id')),None)
        mapping[task['id']]=uuid5(NAMESPACE_URL,f"{op['id']}:{task['date']}:{module}").hex
    for task in tasks:
        task['id']=mapping[task['id']]
        for field in ('source_task_id','prerequisite_task_id'):
            if task.get(field) in mapping:task[field]=mapping[task[field]]
        task['dependencies']=[mapping.get(i,i) for i in task.get('dependencies',[])]
    for a in allocations:a['task_id']=mapping[a['task_id']]
    first=data['window_start'];last=str(date.fromisoformat(first)+timedelta(days=data['window_days']-1))
    replaced={a['task_id'] for a in working['allocations'] if first<=a['date']<=last}
    working['allocations']=[a for a in working['allocations'] if a['task_id'] not in replaced]+allocations
    working['tasks']=[t for t in working['tasks'] if t['id'] not in replaced]+tasks
    working['learning_proposal']=data


def portable_relations(data,working,original):
    """Ephemeral planning references become logical cells, never saved facts."""
    originals={t['id'] for t in original['tasks']};tasks={t['id']:t for t in working['tasks']}
    for day in data.get('days',[]):
        for block in day['blocks']:
            tid=block.get('source_task_id')
            if tid in tasks and tid not in originals:
                source=tasks[tid];module=next(m['name'] for m in working['modules'] if m['id']==source.get('module_id'))
                block['source_cell']=source['date']+'|'+module;block.pop('source_task_id',None)
            keep=[]
            for tid in block.get('prerequisite_task_ids',[]):
                if tid in originals:keep.append(tid);continue
                source=tasks.get(tid)
                if not source:keep.append(tid);continue
                module=next(i for i,m in enumerate(working['modules']) if m['id']==source.get('module_id'))
                stage=next(i for i,s in enumerate(working['stages']) if s['id']==source.get('phase_id'))
                path=next(p for p in working['learning_proposal']['paths'] if p['stage']==stage and p['module']==module)
                unit=f"{stage}:{module}:{path['topics'].index(source['learning_topic'])}"
                block['requires_units']=list(dict.fromkeys([*block.get('requires_units',[]),unit]))
            if 'prerequisite_task_ids' in block:block['prerequisite_task_ids']=keep
    return data


async def initial_step(op,session):
    """A new target gets one route and a small seed; extend the same draft."""
    from . import storage,planning_ranges,llm
    request=deepcopy(op['inputs']['planning_scope']);cp=deepcopy(op.get('checkpoint') or {})
    if not cp:
        limit=min(7,request.get('days',7)) if request.get('scope')=='custom' else 7
        seed=await plans.generate_legacy(session['summary'],dict(details=session.get('details',{}),facts=session.get('assistant_facts',{}),sources=session.get('sources',{}),answers=session.get('question_answers',{})),
                                  op['inputs'].get('instruction','')+f'\n本次先返回覆盖整个目标的完整阶段路线，以及从目标开始起最多{limit}天的任务。程序会沿用此路线补齐用户选择的范围，不在首个回复展开整月或全年。',materials=op['inputs'].get('materials',[]))
        plans.check_conditions(seed,session['summary'],session.get('assistant_facts',{}))
        tasks,allocations,stages,modules=plans.materialize(seed)
        goal=seed['goal'];summary=dict(subject=goal['title'],outcome=goal['outcome'],baseline='见已知条件和假设',start_date=goal['start_date'],deadline=goal['end_date'],available_weekdays=goal['weekdays'],daily_budget=goal['daily_minutes'],buffer_percent=0,preferred_method='按方案执行')
        base=plans.new_state(dict(title=goal['title'],subject=goal['title'],level=summary['baseline'],start_date=goal['start_date'],end_date=goal['end_date'],daily_minutes=goal['daily_minutes'],summary=summary,is_sample=False,mode=llm.mode(),study_set_id=session['set_id']),[])
        for field in ('weekday_minutes','weekday_minutes_from','availability_history'):
            if field in goal:base['goal'][field]=deepcopy(goal[field]);base['goal']['summary'][field]=deepcopy(goal[field])
        base.update(planning_version=2,stages=stages,modules=modules,allocations=[],learning_proposal=deepcopy(seed))
        stage_index=request.pop('stage_index',0)
        if request.get('scope')=='stage':
            if not 0<=stage_index<len(stages):raise ValueError('所选阶段不在新路线中')
            request['stage_id']=stages[stage_index]['id'];request.setdefault('start_date',stages[stage_index]['start_date'])
        else:request.setdefault('start_date',max(goal['start_date'],str(plans.today())))
        value,scope=planning_ranges.resolve(base,planning_ranges.Request(**request,expected_revision=base['revision']))
        key,_=plans.window_key(base,value)
        pieces=[]
        if key['start']==seed['window_start']:
            count=min(seed['window_days'],key['days']);piece=deepcopy(seed)
            piece.update(window_days=count,days=[d for d in seed['days'] if d['day']<count],recurring=[{**r,'to_day':min(r['to_day'],count-1)} for r in seed.get('recurring',[]) if r['from_day']<count])
            pieces=[piece]
        temp={**op,'inputs':{**op['inputs'],'next_window':key,'goal_revision':base['revision']}}
        cp=dict(initial_state=base,window=key,scope=scope,inner=dict(signature=signature(temp),pieces=pieces))
        with db.atomic() as con:
            current=storage.get(con,'operations',op['id'])
            if current['status']!='running' or current.get('owner')!=op.get('owner'):raise ValueError('生成已停止')
            current['checkpoint']=deepcopy(cp);storage.put(con,'operations',current)
            current_session=storage.get(con,'sessions',session['id']);current_session['planning_scope_request']=scope;storage.put(con,'sessions',current_session)
        done=sum(p['window_days'] for p in pieces)
        if done<key['days']:return Progress(cp,dict(done=done,total=key['days'],label=f'路线已准备，已完成 {done} / {key["days"]} 天；继续补齐同一范围'))
    temp={**op,'inputs':{**op['inputs'],'next_window':cp['window'],'goal_revision':cp['initial_state']['revision']},'checkpoint':cp['inner']}
    result=await step(temp,session,cp['initial_state'])
    if isinstance(result,Progress):
        cp['inner']=result.checkpoint
        return Progress(cp,result.progress)
    plans.check_conditions(result['learning_proposal'],session['summary'],session.get('assistant_facts',{}))
    return dict(learning_proposal=result['learning_proposal'],**({'_proposal_teaching_receipt':result['_proposal_teaching_receipt']} if result.get('_proposal_teaching_receipt') else {}))


def signature(op):
    return dict(version=VERSION, window=op['inputs']['next_window'],
                goal_revision=op['inputs']['goal_revision'])


def resumable(old, new):
    return bool(old.get('checkpoint') and signature(old) == signature(new)
                and old['checkpoint'].get('signature') == signature(new))


def resumed_checkpoint(old,new):
    """Only the owned retry API may transfer verified immutable piece receipts."""
    cp=deepcopy(old['checkpoint'])
    if (not resumable(old,new) or old['entity']!=new['entity'] or old.get('scope_set_id')!=new.get('scope_set_id')
            or any(old['inputs'].get(k)!=new['inputs'].get(k) for k in ('content','client_message_id'))):return cp
    from . import proposal_teaching_review as teaching
    receipts=cp.get('teaching_reviews',[])
    for index,(piece,receipt) in enumerate(zip(cp.get('pieces',[]),receipts)):
        if teaching.verified(old,piece,receipt):
            receipts[index]={**receipt,'origin_operation_id':receipt.get('origin_operation_id',old['id']),'operation_id':new['id']}
    return cp


async def step(op, session, state):
    window = op['inputs']['next_window']
    if state['revision'] != op['inputs']['goal_revision']:
        raise ValueError('学习进度已变化，请按最新进度重新制定安排；原计划保留')
    cp = deepcopy(op.get('checkpoint') or dict(signature=signature(op), pieces=[]))
    if cp['signature'] != signature(op):
        raise ValueError('生成范围已变化，请重新制定安排')
    done = sum(p['window_days'] for p in cp['pieces'])
    shadow_op={**op,'id':cp.setdefault('lineage_id',op['id'])}
    working = deepcopy(state)
    working['learning_proposal']['goal']['daily_minutes'] = window['budget']
    plans.bind_availability(working['learning_proposal'],session['summary'])
    for piece in cp['pieces']:
        data = plans.normalize({**working['learning_proposal'], **piece})
        shadow_piece(shadow_op,working,data)
    if done < window['days']:
        part = {**window, 'start': str(date.fromisoformat(window['start'])+timedelta(days=done)),
                'days': min(batch_days(working),cp.get('batch_day_limit',28),window['days']-done)}
        part['days']=phase_days(working,part['start'],part['days'])
        preserved=set(window.get('preserved_dates',[]));retaining=part['start'] in preserved
        for i in range(1,part['days']):
            if (str(date.fromisoformat(part['start'])+timedelta(days=i)) in preserved)!=retaining:
                part['days']=i;break
        if retaining:
            piece=deepcopy(working['learning_proposal']);piece.update(window_start=part['start'],window_days=part['days'],days=[],recurring=[])
            for i in range(part['days']):
                stamp=str(date.fromisoformat(part['start'])+timedelta(days=i))
                tasks=[t for t in state['tasks'] if any(a['task_id']==t['id'] and a['date']==stamp for a in state['allocations'])]
                note='原安排保持：'+('；'.join(t['title'] for t in tasks) if tasks else '已安排的休息日')
                piece['days'].append(dict(day=i,kind='preserved',note=note[:200],blocks=[]))
            cp['pieces'].append(piece)
            return Progress(cp,dict(done=done+part['days'],total=window['days'],label='已保留原安排，继续补齐空缺'))
        with db.atomic() as con:
            constraints=planning_capacity.context(con,working,part)
        requested=dict(scope=session.get('planning_scope_request',{}).get('scope','custom'),start=window['start'],
                       end=str(date.fromisoformat(window['start'])+timedelta(days=window['days']-1)),
                       final_batch=done+part['days']==window['days'])
        if session.get('planning_scope_request',{}).get('day_unit')=='study':
            requested['required_study_dates']=[str(date.fromisoformat(part['start'])+timedelta(days=i)) for i in range(part['days'])
                if availability.is_study(working['learning_proposal']['goal'],date.fromisoformat(part['start'])+timedelta(days=i))]
        inputs=op['inputs']
        origin=inputs.get('window_origin')
        # Earlier plan-control jobs stored the requested window on their session.
        # Their generated button label must not override the default forecast.
        plan_control=origin=='plan_control' or (origin is None and session.get('next_window')==inputs['next_window'])
        instruction='' if plan_control else inputs.get('content') or inputs.get('instruction','')
        try:data = await plans.generate_legacy(session['summary'], {'calendar_constraints':constraints,'planning_request':requested,'user_request':instruction,'facts':session.get('assistant_facts',{}),'sources':session.get('sources',{}),'answers':session.get('question_answers',{})}, instruction, state=working, window=part)
        except llm.OutputCapacityError:
            if part['days']<=1 or cp.get('capacity_reductions',0)>=3:raise
            cp['capacity_reductions']=cp.get('capacity_reductions',0)+1
            cp['batch_day_limit']=max(1,part['days']//2)
            operation_progress.report('capacity_split','本段超出单次容量，保留成功部分并拆分继续')
            return Progress(cp,dict(done=done,total=window['days'],label=f'已保留 {done} / {window["days"]} 天，本段改为较小批次继续'))
        stored=portable_relations(deepcopy(data),working,state)
        piece={k:deepcopy(stored[k]) for k in ('window_start','window_days','days','recurring','review_rule','known','assumptions','explanation','modules','paths') if k in stored}
        cp['pieces'].append(piece)
        done += part['days']
    if done < window['days']:
        end = date.fromisoformat(window['start'])+timedelta(days=done-1)
        return Progress(cp, dict(done=done, total=window['days'],
                                 label=f'已准备至 {end}，共 {done} / {window["days"]} 天，可停止并预览已完成日期'))
    checked=merge_pieces(state,window,cp['pieces'])
    return dict(reply='学习安排已准备好，请预览后确认保存。', questions=[],
                profile=session['summary'], facts=session.get('assistant_facts',{}),
                profile_changed=False, proposal=None, planning=None, feedback=None,
                learning_proposal=checked)


def merge_pieces(state,window,pieces):
    merged = deepcopy(state['learning_proposal'])
    merged.update({k:deepcopy(pieces[-1][k]) for k in ('review_rule','known','assumptions','explanation','modules')})
    for piece in pieces:
        if 'paths' in piece:merged['paths']=plans.proposal_progression.merge_paths(merged.get('paths',[]),piece['paths'])
    merged.update(window_start=window['start'], window_days=sum(piece['window_days'] for piece in pieces), days=[], recurring=[])
    merged['goal']['daily_minutes'] = window['budget']
    offset = 0
    for piece in pieces:
        if piece['window_start']!=str(date.fromisoformat(window['start'])+timedelta(days=offset)):
            raise ValueError('已完成的日期不连续，请重新制定安排')
        for day, blocks in plans.expanded(plans.Proposal.model_validate({**merged, **piece})):
            merged['days'].append(dict(day=offset+day.day, kind=day.kind, note=day.note,
                                       blocks=[b.model_dump(mode='json') for b in blocks]))
        offset += piece['window_days']
    # Each batch already passed the strict generated-content check. The merged
    # preview retains cross-window warnings; no automatic full-range redo.
    merged=window_notes(merged,pieces)
    return plans.validate_generated(merged,state=state)
