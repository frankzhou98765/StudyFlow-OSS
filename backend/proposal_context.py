"""Bound request excerpts, never the saved goal, route or local replay checks."""
import json
from .content_quality import key
from copy import deepcopy
from datetime import date,timedelta

RECENT_TOPICS=32
UPCOMING_TOPICS=24
TRAILING_UNITS=8


def calendar_stages(first,length,weekdays,stages):
    """Parallel modules can belong to different phases on the same date."""
    result=[]
    for i in range(length):
        stamp=first+timedelta(days=i)
        if stamp.isoweekday() not in weekdays:continue
        active=[s for s in stages if s['start_date']<=str(stamp)<=s['end_date']]
        mapping={str(m):max((s for s in active if m in s['modules']),key=lambda s:s['start_date'])['index'] for m in {m for s in active for m in s['modules']}}
        result.append(dict(date=str(stamp),stage_by_module=mapping))
    return result


def calendar_patch(candidate,args):
    """Apply model-selected swaps with empty dates; never rewrite task content."""
    if set(args)!={'moves'} or not isinstance(args['moves'],list) or not args['moves']:raise ValueError('日期修正须提供非空moves')
    result=deepcopy(candidate);days={d['day']:d for d in result['days']};used=set();pairs=set();directions=set()
    if result.get('recurring'):raise ValueError('周期安排须使用完整方案修复')
    for move in args['moves']:
        if set(move)!={'from_day','to_day'}:raise ValueError('日期修正只能指定原日期与目标日期')
        a,b=move['from_day'],move['to_day']
        if type(a) is not int or type(b) is not int or a==b or a not in days or b not in days or (a,b) in directions:
            raise ValueError('日期修正引用无效或重复')
        directions.add((a,b));pair=tuple(sorted((a,b)))
        if pair in pairs:continue # The explicit reciprocal describes the same swap, not a second swap.
        if a in used or b in used:raise ValueError('日期修正引用无效或重复')
        if not days[a].get('blocks') or days[b].get('blocks'):raise ValueError('只能将任务移到本窗口空白休息日期，不覆盖其他任务')
        original=deepcopy(days[a]);target=deepcopy(days[b]);days[a].clear();days[a].update(target,day=a);days[b].clear();days[b].update(original,day=b)
        used.update((a,b));pairs.add(pair)
    return result


def chat_repair(profile,facts,answers,content,candidate,error,state=None):
    """Retry only a rejected proposal, not unrelated chat/tool history."""
    from . import learning_proposals,planning_prompts,proposal_quality,proposal_narrative
    context=dict(request=content,learning_goal=profile,
        validation_error=str(error),rejected_proposal=candidate,
        notice='只修正校验指出的问题并核对关联；保持用户完整范围、时间、模块和未受影响内容，不移动到不可用日期或缩短周期。')
    window=dict(start=candidate.get('window_start') or profile['start_date'],days=candidate.get('window_days') or 7)
    context.update(proposal_quality.request_context(profile,state=state,window=window,facts=facts,answers=answers))
    if state:
        context['progress_reference']=chat_reference(state,context['calendar']['start_date'])
        context['published_route']={k:state['learning_proposal'][k] for k in ('goal','modules','stages','paths') if k in state.get('learning_proposal',{})}
    calendar_only='任务安排在不可学习日' in str(error) and 'days' in candidate and not candidate.get('recurring')
    tool=learning_proposals.tool_definition()
    followup=bool(state and state.get('learning_proposal') and candidate.get('save_mode')=='update_current')
    if followup:
        tool=learning_proposals.followup_tool_definition()
        context['anchor_rule']='原目标goal、modules和stages是权威基准，日期不可重置；只提交window_start/window_days与任务，不重新输出原目标。目录的topic_index是原路径全局序号，不从截取片段或新追加部分的0重新计数。'
    if calendar_only:
        tool=dict(type='function',function=dict(name='repair_learning_proposal_dates',description='只修正不可学习日：把该日完整任务与窗口内一个空白休息日交换，一对交换只列一次，不改变任务内容、目标范围、模块或期限。输出moves，不重发完整方案。',
            parameters=dict(type='object',additionalProperties=False,required=['moves'],properties=dict(moves=dict(type='array',minItems=1,items=dict(type='object',additionalProperties=False,required=['from_day','to_day'],properties=dict(from_day=dict(type='integer',minimum=0),to_day=dict(type='integer',minimum=0))))))))
    else:
        tool['function']['parameters']=proposal_narrative.structural_schema(tool['function']['parameters'])
        context['narrative_ownership']='仅修正结构与学习行动；用户条件与最终安排说明由程序据来源和接受后的任务生成，不返回explanation、known、assumptions或review_rule。修复轨迹仅供内部诊断。'
    verb='repair_learning_proposal_dates，仅返回所需日期交换，程序保留完整原方案' if calendar_only else 'present_followup_window返回修正后的同一日期范围任务' if followup else 'present_learning_proposal返回修正后的同一份结构化方案'
    return [dict(role='system',content='修正待确认学习方案，使用'+verb+'。\n'+planning_prompts.TEACHING_RULES),
            dict(role='user',content=json.dumps(context,ensure_ascii=False,separators=(',',':')))], [tool]


def chat_reference(state,as_of):
    """Small frontier/evidence summary, never a request to use a particular date window."""
    from .proposal_continuity import history
    stamps=[a['date'] for a in state.get('allocations',[])] or [t['date'] for t in state['tasks']]
    last=max(stamps,default=state['goal']['start_date'])
    cutoff=str(date.fromisoformat(last)+timedelta(days=1)) if last<'9999-12-31' else last
    rows,_=history(state,cutoff,as_of)
    def point(value):
        if value is None:return None
        return {k:v for k,v in value.items() if k in ('task_id','unit_id','topic','dates','task_scheduled_dates','date_role','status','actual_minutes','feedback')}
    from .feedback_chronology import RULE
    return dict(as_of=as_of,last_scheduled_date=last,feedback_date_rule=RULE,modules=[dict(module=r['module'],
        scheduled_through=point(r['last_planned']),last_recorded=point(r['last_recorded']),
        recorded_unfinished=[point(t) for t in r['recorded_unfinished']],recorded_unfinished_count=r['recorded_unfinished_count'],
        unrecorded_past_count=r['unrecorded_past_count']) for r in rows],
        note='这里只是已有安排与实际记录摘要，不指定本次生成日期；按用户本轮请求确定范围。已排前沿不代表完成；实际缺口优先，其他部分不能无故从头重排，更多细节可按需读取。')


def repair(context,targets,data):
    """Retain goal/route scope, send affected history and accepted neighbouring cells once."""
    result=deepcopy(context);cells={(t['day'],t['block']['module']) for t in targets};modules={m for _,m in cells}
    for field in ('continuity','feedback','stage_progress','planned_topic_inventory','module_handoffs','paths','scheduled_work','unrecorded_work','recorded_progress'):
        if field in result:result[field]=[item for item in result[field] if item.get('module') in modules]
    from .learning_proposals import window_value,expanded
    result['accepted_neighbours']=[dict(day=day.day,module=b.module,topic=b.topic,content=b.content)
        for day,blocks in expanded(window_value(data)) for b in blocks if b.module in modules and (day.day,b.module) not in cells]
    result['repair_scope_note']='只发送受影响模块的历史与本窗口已接受的相邻任务；其他任务原样保留，完整目标/模块/期限不变。不得与accepted_neighbours重复。'
    packet=model_packet(result)
    if 'modules' in result:packet['modules']=result['modules']
    from .proposal_readiness import units
    declared={ref for t in targets for ref in t['block'].get('requires_units',[])}
    stages={t['block'].get('stage',t.get('stage')) for t in targets}
    packet['repair_unit_catalog']=[dict(unit_key=ref,**unit) for ref,unit in units(data).items()
        if ref in declared or unit['module'] in modules and unit['stage'] in stages]
    packet['repair_reference_rule']='编号来自合并后的真实paths，包含本轮新增主题；历史任务清单序号不是路线编号。只关联确实需要且此前安排的主题；目录存在不代表完成。旧任务没有主题编号时引用真实prerequisite_task_ids。'
    return packet


def bounded_paths(paths,progress):
    selected={(p['stage'],p['module']):{key(t['topic']) for t in p['topics']} for p in progress}
    result=[];coverage=[]
    for path in paths:
        wanted=selected.get((path['stage'],path['module']))
        topics=[t for t in path['topics'] if key(t) in wanted] if wanted else path['topics'][:UPCOMING_TOPICS]
        result.append({**path,'topics':topics})
        coverage.append(dict(stage=path['stage'],module=path['module'],total_topics=len(path['topics']),sent_topics=len(topics),full_route_retained=True))
    return result,coverage


def compact(context):
    """Keep actual gaps and near-term route, with explicit omitted counts."""
    required={}
    for item in context['continuity']:
        actual=[*item['recorded_unfinished'],*([item['last_recorded']] if item['last_recorded'] else [])]
        required[item['module']]={key(t['topic']) for t in actual}
    progress=[]
    for item in context['stage_progress']:
        units=item['topics'];planned=[i for i,u in enumerate(units) if u['planned_before']];upcoming=[i for i,u in enumerate(units) if not u['planned_before']]
        keep=set(planned[-TRAILING_UNITS:]+upcoming[:UPCOMING_TOPICS])
        keep.update(i for i,u in enumerate(units) if key(u['topic']) in required.get(item['module'],set()))
        progress.append({**item,'topics':[u for i,u in enumerate(units) if i in keep],
                         'total_topic_count':len(units),'planned_topic_count':len(planned),'unplanned_topic_count':len(upcoming),'full_route_retained':True})
    context['stage_progress']=progress
    for inventory in context['planned_topic_inventory']:
        topics=sorted(inventory['topics'],key=lambda t:t['last_scheduled'])
        inventory.update(topics=topics[-RECENT_TOPICS:],earlier_topic_count=max(0,len(topics)-RECENT_TOPICS),total_topic_count=len(topics))
    for handoff in context['module_handoffs']:
        remaining=handoff['next_unplanned_topics'];handoff.update(next_unplanned_topics=remaining[:UPCOMING_TOPICS],next_unplanned_topic_count=len(remaining))
    context['paths'],context['path_context_coverage']=bounded_paths(context['paths'],progress)
    context['history_context_note']='旧目录仅发送当前阶段附近的主题、已排前沿和实际缺口，省略数量已列出。完整目标路线与旧任务仍在本地，重复与阶段校验使用完整账本；不能把未发送的旧主题当作从未安排，也不能缩短目标范围。'
    return context


def model_packet(context):
    """Send facts once: frontiers/gaps remain full, duplicate indexes are small."""
    result=deepcopy(context)
    if 'continuity' not in result:return result
    for item in result['continuity']:
        item['recent_planned']=[dict(task_id=t['task_id']) for t in item['recent_planned']]
    for item in result.get('stage_progress',[]):
        item['topics']=[{k:v for k,v in t.items() if k!='unit_id' and (k in ('topic','planned_before','index') or v)} for t in item['topics']]
    source_ids={t['source_task_id'] for item in result.get('stage_progress',[]) for t in item['topics'] if t.get('source_task_id')}
    for item in result['continuity']:
        refs=item['recent_planned'];item['recent_planned']=[t for t in refs if t['task_id'] not in source_ids]
        item['duplicate_refs_in_stage_progress']=len(refs)-len(item['recent_planned'])
    exposed={}
    for item in result.get('stage_progress',[]):exposed.setdefault(item['module'],set()).update(key(t['topic']) for t in item['topics'])
    for item in result.get('planned_topic_inventory',[]):
        item['topics']=[t for t in item['topics'] if key(t['topic']) not in exposed.get(item['module'],set())]
        item['other_topics_in']='stage_progress'
    for item in result.get('paths',[]):
        item.pop('topics',None);item['topics_ref']='stage_progress'
    for item in result.get('modules',[]):item.pop('method',None)
    for item in result['continuity']:
        for name in ('last_planned','last_recorded'):
            if item.get(name):
                for field in ('unit_id','earlier_date_count'):item[name].pop(field,None)
        last=item.get('last_recorded')
        if last:
            item['recorded_unfinished']=[dict(task_id=t['task_id'],reference='本模块last_recorded') if t['task_id']==last['task_id'] else t for t in item['recorded_unfinished']]
    for item in result.get('module_handoffs',[]):
        item.pop('already_scheduled_through',None);item.pop('instruction',None);item.pop('next_unplanned_topics',None)
        item['references']='continuity/stage_progress'
    active_modules={i for stage in result.get('stages',[]) for i in stage['modules']}
    result['module_handoffs']=[item for item in result.get('module_handoffs',[]) if item['module'] in active_modules]
    result['execution_bucket_counts']={k:len(result.get(k,[])) for k in ('scheduled_work','unrecorded_work','recorded_progress')}
    for name in result['execution_bucket_counts']:result.pop(name,None)
    result.pop('baseline',None)
    result['reference_rules']='实际前沿与缺口在continuity，feedback给实际反馈；recent_planned仅列稳定任务标识，其主题来源见stage_progress/source_task_id与planned_topic_inventory。计数缺省为0；未打卡仍未知。已排主题的近义名称不算新进度，不重排同一基础。完整旧账本在本地检验，不因省略重复字段改变目标或记录。'
    return result


def wire_schema(value):
    """Remove only display labels/default examples; retain all validation rules."""
    if isinstance(value,dict):
        return {k:({name:wire_schema(child) for name,child in v.items()} if k in ('properties','$defs','definitions') else wire_schema(v))
                for k,v in value.items() if k not in ('title','default')}
    if isinstance(value,list):return [wire_schema(v) for v in value]
    return value
