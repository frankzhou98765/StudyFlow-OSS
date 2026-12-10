"""Provider-only date/module keyed tasks; saved proposals keep their existing format.

The model chooses content, workload and route units. The adapter computes dates,
phase links and exact topic names. It never merges micro-activities or marks a
similar name as learned. Legacy in-flight responses remain validated normally.
"""
import json
import re
from collections import Counter
from copy import deepcopy
from datetime import date,timedelta


def loads(text):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('模型JSON含重复字段：'+key+'；不能静默覆盖任务')
            result[key]=value
        return result
    return json.loads(text,object_pairs_hook=unique)


def schema(base,*,window=None,weekdays=None,module_count=None,module_names=None,stages=None):
    result=deepcopy(base);properties=result['properties'];defs=result.setdefault('$defs',{})
    for definition in defs.values():
        for field in ('exercise_example','plan_item_id'):definition.get('properties',{}).pop(field,None)
    properties.pop('days',None);properties.pop('generation_contract',None);properties.pop('continuity_policy',None)
    properties.pop('source_context',None) # Derived evidence, never model-certified.
    for name in ('SourceContext','SourceBasis','SourceScope'):defs.pop(name,None)
    # Recurring rules stay available for compact intentional routines.
    defs['UnitAction']=dict(type='object',additionalProperties=False,required=['topic_index','content','minutes','kind','requires_units'],properties=dict(
        topic_index=dict(anyOf=[dict(type='integer',minimum=0),dict(type='null')],description='本日期所属阶段/模块paths.topics的全局0起序号，沿用stage_progress.index。综合复盘all为null。不得另起近义主题名称。'),
        topic_ref=dict(type='string',description='优先使用 stage:module:原主题完整名称，如1:0:参数估计；此时topic_index=null。主题名须精确来自对应paths，可先追加paths新主题。不需要猜全局序号。'),
        content=dict(type='string',minLength=4,description='写清这项独立任务的具体动作。'),
        minutes=dict(type='integer',minimum=1,maximum=1440),kind=dict(type='string',enum=['learn','practice','review']),
        topic=dict(type='string',maxLength=120,description='只供综合复盘/无对应目录的复习使用；有topic_index时省略。'),
        intent=dict(type='string',enum=['new','continue','review','routine'],description='new首次学习；continue尚未学过的新子内容；review回顾；routine换材料持续练同项技能。阅读、写作、翻译、题型等换一篇/一题仍为routine，不能误标continue。'),repeat_reason=dict(type='string',maxLength=200),
        source_task_id=dict(type='string',maxLength=100,description='只用于同主题继续或复习，不是前置依赖。'),
        source_cell=dict(type='string',maxLength=220,description='本窗口较早的同主题任务格：实际日期|模块原名。程序关联真实任务编号，不虚构已保存编号。'),
        prerequisite_task_id=dict(type='string',maxLength=100,description='新主题依赖的已保存旧任务；引用不表示该任务已完成。'),
        requires_units=dict(type='array',uniqueItems=True,items=dict(type='string',pattern=r'^(0|[1-9][0-9]*):(0|[1-9][0-9]*):(0|[1-9][0-9]*)$'),description='自然主题的必要先修引用stage:module:topic_index；沿用unit_key，无必要先修填[]。先修应在此前安排，同日须明确先后，不假定掌握。')))
    action={'$ref':'#/$defs/UnitAction'}
    calendar=dict(type='object',additionalProperties=dict(anyOf=[action,dict(type='array',minItems=1,items=action)]),
        description='键为ISO日期|模块原名；综合复盘用日期|@复盘。每格可以填写一项或多项独立行动。')
    if window:
        first=date.fromisoformat(window['start']);allowed=weekdays or list(range(1,8))
        modules=[*(module_names or list(map(str,range(module_count or 1)))),'@复盘']
        calendar['propertyNames']=dict(enum=[str(first+timedelta(days=i))+'|'+m for i in range(window['days']) if (first+timedelta(days=i)).isoweekday() in allowed for m in modules])
    else:calendar['propertyNames']=dict(pattern=r'^\d{4}-\d{2}-\d{2}\|.+$')
    properties['daily_tasks']=calendar
    if stages:
        pairs=[(s['index'],m) for s in stages for m in s['modules']]
        defs['StagePath']['properties']['stage']['enum']=sorted({s for s,m in pairs})
        defs['StagePath']['properties']['module']['enum']=sorted({m for s,m in pairs})
        properties['paths']['description']='只追加本窗口适用阶段的新主题，旧路径不重发。合法(stage,module)为'+str(pairs)
    properties['day_notes']=dict(type='object',additionalProperties=dict(type='string',maxLength=200),description='可省略，按实际ISO日期写休息或余量说明。')
    result['required']=[key for key in result.get('required',[]) if key!='days']
    for key in ('paths','daily_tasks'):
        if key not in result['required']:result['required'].append(key)
    # Keep only referenced definitions so obsolete day/block schemas are not sent.
    wanted=set()
    def refs(value):
        if isinstance(value,dict):
            if '$ref' in value:
                name=value['$ref'].rsplit('/',1)[1]
                if name not in wanted:wanted.add(name);refs(defs[name])
            for key,child in value.items():
                if key!='$defs':refs(child)
        elif isinstance(value,list):
            for child in value:refs(child)
    refs(result);result['$defs']={k:v for k,v in defs.items() if k in wanted}
    return result


def canonical(raw,base=None):
    if not isinstance(raw,dict):raise ValueError('学习方案须为对象')
    def supplied_material(value):
        if isinstance(value,dict):return value.get('exercise_example') is not None or any(supplied_material(child) for child in value.values())
        if isinstance(value,list):return any(supplied_material(child) for child in value)
        return False
    result=_canonical(raw,base)
    def blocks(value):
        for day in value.get('days') or []:
            if isinstance(day,dict):yield from day.get('blocks') or []
        for rule in value.get('recurring') or []:
            if isinstance(rule,dict):yield rule.get('block')
    if any(isinstance(b,dict) and 'plan_item_id' in b for b in blocks(result)):
        result=deepcopy(result)
        for b in blocks(result):
            if isinstance(b,dict):b.pop('plan_item_id',None)
    if supplied_material(raw):
        from .learning_proposals import expanded,window_value
        if not base:raise ValueError('练习材料由程序在exercise_checks通过后附加，不能由模型自行声明已核对材料')
        def material_cells(value):
            parsed=window_value(value)
            return Counter((str(parsed.window_start+timedelta(days=day.day)),block.module,block.stage,block.topic,json.dumps(block.exercise_example,sort_keys=True,separators=(',',':'),ensure_ascii=False)) for day,blocks in expanded(parsed) for block in blocks if block.exercise_example is not None)
        trusted=material_cells(base);incoming=material_cells({**base,**result})
        if not incoming or incoming-trusted:
            raise ValueError('附加练习材料须逐格保留同目标已核对原件，不能调换任务或自行声明新材料')
    return result


def _canonical(raw,base=None):
    if 'daily_tasks' not in raw:return raw
    if raw.get('days'):raise ValueError('daily_tasks与旧days不能同时输出')
    from .proposal_progression import merge_paths
    result=deepcopy(raw);grid=result.pop('daily_tasks');notes=result.pop('day_notes',{});result.pop('days',None);result['generation_contract']='indexed-dates-1'
    if not isinstance(grid,dict):raise ValueError('daily_tasks须按实际日期提供对象')
    if not isinstance(notes,dict):raise ValueError('day_notes须为日期到文字的对象')
    names={m['name']:str(i) for i,m in enumerate((base or raw).get('modules',[]))}
    if any(len(k)>10 and k[10] in '/|' for k in grid):
        dated={}
        for slot,action in grid.items():
            if len(slot)>10 and slot[10]=='|':
                stamp,label=slot.split('|',1)
                if label!='@复盘' and label not in names:raise ValueError('任务格模块名不在本方案modules中：'+label)
                module='all' if label=='@复盘' else names[label]
            elif re.fullmatch(r'\d{4}-\d{2}-\d{2}/(0|[1-9][0-9]*|all)',slot):stamp,module=slot.rsplit('/',1)
            else:raise ValueError('任务格须为实际日期|模块原名')
            target=dated.setdefault(stamp,dict(modules={}))['modules']
            if module in target:raise ValueError('同日同模块重复，不能用不同任务格名称绕过')
            target[module]=action
        grid=dated
    for stamp,note in notes.items():
        if not isinstance(note,str):raise ValueError('日期说明须为文字')
        grid.setdefault(stamp,dict(modules={}))['note']=note
    scope={**(base or {}),**result};goal=scope['goal'];stages=scope['stages']
    paths=merge_paths((base or {}).get('paths',[]),result.get('paths',[])) if base else result.get('paths',[])
    paths={(p['stage'],p['module']):p['topics'] for p in paths}
    first=date.fromisoformat(result['window_start']);length=result['window_days']
    if type(length) is not int or length<1:raise ValueError('任务窗口须为正整数天')
    goal_start=date.fromisoformat(goal['start_date']);days={}
    for stamp,value in grid.items():
        when=date.fromisoformat(stamp);offset=(when-first).days
        if str(when)!=stamp or not 0<=offset<length:raise ValueError('任务日期超出本次请求窗口：'+stamp)
        if not isinstance(value,dict) or set(value)-{'modules','note'} or not isinstance(value.get('modules'),dict):raise ValueError('日期任务须包含modules对象，可附note')
        blocks=[]
        actions=[]
        for name,entry in value['modules'].items():
            selections=entry if isinstance(entry,list) else [entry]
            if not selections:raise ValueError('任务列表不能为空')
            actions.extend((name,selection) for selection in selections)
        for name,selection in actions:
            if not re.fullmatch(r'0|[1-9][0-9]*|all',name):raise ValueError('日期模块键须为规范序号或all')
            module=None if name=='all' else int(name)
            if module is not None and not 0<=module<len(scope['modules']):raise ValueError('任务模块无效')
            if not isinstance(selection,dict):raise ValueError('学习任务须为可读取的行动对象')
            block=deepcopy(selection);index=block.pop('topic_index',None)
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}\|.+',block.get('source_task_id','')):
                if block.get('source_cell') and block['source_cell']!=block['source_task_id']:raise ValueError('同窗口来源存在冲突')
                block['source_cell']=block.pop('source_task_id')
            dependency=block.pop('prerequisite_task_id',None)
            if dependency:block['prerequisite_task_ids']=[dependency]
            if block.get('intent')=='review':block['kind']='review'
            if block.get('intent')=='routine' and block.get('kind')=='learn':block['kind']='practice'
            matches=[i for i,s in enumerate(stages) if s['start_day']<=(when-goal_start).days<=s['end_day'] and (module is None or module in s['modules'])]
            if not matches:raise ValueError('任务没有适用的阶段或模块：'+stamp)
            stage=max(matches,key=lambda i:(stages[i]['start_day'],-i))
            # Some providers repeat legacy location fields despite the compact
            # schema. Accept only exact redundant links; dates/module keys remain
            # authoritative and conflicting links must enter the repair flow.
            for key,expected in (('stage',stage),('module',module)):
                if key in block:
                    provided=block.pop(key)
                    valid=provided is None if expected is None else type(provided) is int and provided==expected
                    if not valid:raise ValueError(f'任务格{key}与实际日期/模块不一致：{stamp}；应为{expected}')
            named_ref=block.pop('topic_ref',None)
            if named_ref:
                prefix=f'{stage}:{module}:';topics=paths.get((stage,module),[])
                if not named_ref.startswith(prefix) or named_ref[len(prefix):] not in topics:raise ValueError('topic_ref须精确引用本日期阶段/模块路径中的原主题名称：'+named_ref)
                selected=topics.index(named_ref[len(prefix):])
                if index is not None and index!=selected:raise ValueError('topic_ref与topic_index指向不同主题；请保留准确名称并令topic_index=null')
                index=selected
            if index is not None:
                topics=paths.get((stage,module),[])
                if type(index) is not int or not 0<=index<len(topics):raise ValueError('topic_index须引用本阶段路径的有效序号')
                if block.get('topic') and block['topic']!=topics[index]:raise ValueError('topic与路径序号不一致；直接使用topic_index，不另起近义名')
                block['topic']=topics[index]
            elif module is not None and block.get('intent') not in ('review','routine'):
                raise ValueError('新学习或继续学习必须用topic_index关联原主题')
            if module is None:
                if block.get('kind')!='review':raise ValueError('all只用于综合复盘')
                block.setdefault('topic','本窗口综合复盘');block['intent']='review'
            blocks.append(dict(**block,module=module,stage=stage))
        if blocks and when.isoweekday() not in goal['weekdays']:raise ValueError('任务安排在不可学习日：'+stamp)
        days[offset]=dict(day=offset,kind='rest' if not blocks else 'review' if all(b.get('kind')=='review' for b in blocks) else 'study',
            note=value.get('note','休息' if not blocks else ''),blocks=blocks)
    result['days']=[days.get(i,dict(day=i,kind='rest',note='休息',blocks=[])) for i in range(length)]
    return result
