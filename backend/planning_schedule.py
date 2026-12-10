"""Model-authored dates and minutes, with durable task fields and bounded repairs."""
from copy import deepcopy
from datetime import date, timedelta
import re

import httpx
from pydantic import Field, ValidationError

from . import availability, db, llm, model_usage, operation_progress, planning_markdown, storage, study_subjects, task_format
from .contracts import StrictModel
from .long_plans import Progress
from .planner import today, uid


class RouteStage(StrictModel):
    name: str = Field(min_length=1,max_length=100)
    focus: str = Field(min_length=1,max_length=500)
    start_date: date
    end_date: date
    courses: list[str] = Field(min_length=1)


class Route(StrictModel):
    title: str = Field(min_length=1,max_length=100)
    start_date: date
    end_date: date
    subjects: list[str] = Field(min_length=1)
    stages: list[RouteStage] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)


ROUTE_PROMPT = ('根据用户条件制定完整学习路线，自行决定起止日期、各阶段日期、课程顺序和阶段成果。'
    '每阶段 courses 列出重点课程，focus 简述章节范围与先后顺序，完整路线覆盖全部课程。'
    '遵守 confirmed_dates；没有精确考试日时说明日期暂估，不把考试月份自动当作月初，不混淆初试年和入学年。'
    '按基础与可用时间评估工作量，不能保证分数；不输出每日任务、科目比例或前置任务。')
DAILY_PROMPT = ('根据路线、基础、资料与可用时间，一起决定每日日期、科目、任务内容和预计分钟数。'
    '覆盖 requested_dates 中每一天，遵守不可学习日期与明确上限；参考时间不是必须填满的配额。'
    '按内容和题量估时，只安排当天需要推进的科目，同章连续内容合并，不要求所有科目每天出现。不按比例分时，不添加未要求的笔记、复盘流程或前置任务。'
    '阶段课程是重点，允许目标内其他课程的巩固；遵守用户明确的阶段限制。'
    '每项只写简短章名、当日任务、完成标准，无字数上限，不要求步骤。使用 courses 的具体课程名。'
    '输出格式：\n## YYYY-MM-DD\n### T编号 | 科目 | 简短章名 | 分钟\n当日任务：一句具体内容\n完成标准：一句可核对结果\n日结束\n'
    '当天可以有多项，每天最后单独写“日结束”；休息日写日期头、休息：原因、日结束。'
    '新任务编号从 next_ref 继续。只输出本批，不重复已有任务；输出将满时在完整日结束处停止。')
REPAIR_PROMPT = ('只修复 repairs 指定的任务字段；saved 为只读参考，其他正确内容保持原样。'
    '保留用户指定的题量、资料和学习范围，不添加新要求，不输出分析。'
    '格式为“### T编号”及需要补的字段行：日期、科目、章名、时长、当日任务、完成标准。'
    'incomplete_days 中只继续未写完的任务，保留已有任务，完成当天后写“日结束”。')
REFLOW_PROMPT = ('仅调整 adjust_days 内的排期冲突。按实际内容减少单次任务量、拆分或移动任务，'
    '必学内容和指定题量必须有去处；内容变化时同步完成标准。不能按比例压缩分钟来凑上限。'
    '若纠正原估时，在该项末尾用“调整依据：”简短说明。保留原任务编号，新增任务从 next_ref 开始。'
    '只输出发生变化的任务，使用原格式；调整涉及的日期最后写日结束，无法解决时说明冲突，不改其他日期。')
FIELDS = ('date','subject','topic','minutes','daily_task','completion_standard')
LABELS = {'日期':'date','科目':'subject','章名':'topic','时长':'minutes','分钟':'minutes',
          '当日任务':'daily_task','任务':'daily_task','完成标准':'completion_standard','调整依据':'adjustment_basis'}
DATE_HEAD = re.compile(r'^##\s+(\S+?)(?:\s+(休息))?\s*$')
TASK_HEAD = re.compile(r'^###\s+(T\d+)(?:\s*\|\s*(.*))?$',re.I)


def stamp(value):
    if not isinstance(value,str):return ''
    match=re.fullmatch(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?',value.strip())
    if not match:return ''
    try:return date(*map(int,match.groups())).isoformat()
    except ValueError:return ''


def minutes(value):
    text=str(value).strip()
    if re.fullmatch(r'\d+\s*(?:分钟|m|min)?',text,re.I):return int(re.match(r'\d+',text)[0])
    match=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:小时|h)',text,re.I)
    if match:
        from decimal import Decimal
        amount=Decimal(match[1])*60
        if amount==int(amount):return int(amount)
    return None


def cells(cp):
    from .learning_content import slot
    for i,days in enumerate(cp['calendar']):
        row=cp['rows'][str(i)]
        for j,day in enumerate(days):yield day,i,row,slot(j)


def locate(cp,day):
    from .learning_content import slot
    parsed=stamp(day)
    if not parsed:return None
    i=(date.fromisoformat(parsed)-date.fromisoformat(cp['window']['start'])).days//7
    if 0<=i<len(cp['calendar']) and parsed in cp['calendar'][i]:
        return i,cp['rows'][str(i)],slot(cp['calendar'][i].index(parsed))


def task_index(cp):
    return {a['ref']:(day,i,row,key,a) for day,i,row,key in cells(cp) for a in row['tasks'].get(key,[])}


def upper_limit(cp,day):
    return cp.get('limits',{}).get(day,cp.get('daily_max'))


def validation(cp,a):
    if a.get('preserved') and a.get('legacy_block'):
        a.update(content=a['legacy_block']['content'],format_errors={})
        return {}
    errors={}
    for field,label in (('topic','章名'),('daily_task','当日任务'),('completion_standard','完成标准')):
        text=task_format.text(a.get(field))
        if not text or text in task_format.PLACEHOLDERS:errors[field]='请补写'+label+'。'
        elif field=='topic' and (len(text)>120 or '\n' in text or planning_markdown.DAY_HEADING.fullmatch(text)):
            errors[field]='请填写章节或主题名，日期单独填写。'
    subject=study_subjects.ALIASES.get(a.get('subject'),a.get('subject'))
    owners=study_subjects.owners(cp['base']['modules'])
    if subject not in owners:errors['subject']='请选择已确认课程中的具体学习科目。'
    else:a['subject']=subject
    day=stamp(a.get('date'))
    if not day or not locate(cp,day):errors['date']='日期无效或不属于本次可修改范围。'
    elif day in cp.get('excluded',[]) or not availability.is_study(cp['base']['goal'],day):
        errors['date']='该日明确不可学习，请调整日期。'
    else:
        a['date']=day
    value=a.get('minutes')
    if type(value) is not int or not 0<value<=1440:errors['minutes']='请填写有效预计分钟数（1–1440）。'
    a['format_errors']=errors
    a['content']=a.get('daily_task','') if not errors else ''
    return errors


def inspect_days(cp,days=None):
    selected=cells(cp) if days is None else ((d,*locate(cp,d)) for d in days)
    for day,_,row,key in selected:
        entries=row['tasks'].get(key,[])
        for a in entries:validation(cp,a)
        issues=[]
        if entries and key in row['rest']:issues.append('休息日同时包含任务，请明确当天安排。')
        if entries and all(type(a.get('minutes')) is int and 0<a['minutes']<=1440 for a in entries):
            total=sum(a['minutes'] for a in entries);limit=upper_limit(cp,day)
            if total>1440:issues.append(f'当日合计 {total} 分钟，超过一天的长度。')
            elif limit is not None and total>limit:issues.append(f'当日合计 {total} 分钟，超过明确上限 {limit} 分钟。')
        row['day_errors'][key]=issues


def ready(cp,day):
    from .learning_content import ready_day
    _,row,key=locate(cp,day)
    return ready_day(row,key)


def repair_items(cp):
    result=[]
    for day,_,row,key in cells(cp):
        for a in row['tasks'].get(key,[]):
            if a.get('format_errors'):
                result.append(dict(id=a['plan_item_id'],ref=a['ref'],date=day,topic=a.get('topic',''),errors=list(a['format_errors'].values())))
        if issues:=row['day_errors'].get(key):result.append(dict(id='day:'+day,ref=day,date=day,topic='当天安排',errors=issues))
    return result


def range_progress(cp):
    if 'content_version' not in cp:return dict(done=0,total=1,label='正在确定完整路线与阶段日期')
    entries=list(cells(cp));complete=[ready(cp,d) for d,_,_,_ in entries]
    first=next((d for (d,_,_,_),ok in zip(entries,complete) if not ok),None)
    done=cp['window']['days'] if first is None else (date.fromisoformat(first)-date.fromisoformat(cp['window']['start'])).days
    tasks=len(task_index(cp))
    label=f'已完整安排 {sum(complete)}/{len(entries)} 个日期，已保留 {tasks} 项任务'
    if first:label+=f'；{len(entries)-sum(complete)} 个日期待补齐或核对，最早 '+first
    return dict(done=done,total=cp['window']['days'],label=label)


def retry(cp,item_id=None):
    for key in ('route_attempts','route_errors','feedback','transport_stalls'):cp.pop(key,None)
    if 'calendar' not in cp:return
    for day,_,row,key in cells(cp):
        if item_id is None or item_id=='day:'+day or any(a['plan_item_id']==item_id for a in row['tasks'].get(key,[])):
            row['attempts'].pop(key,None)


def pending_error(cp):
    repairs=repair_items(cp)
    if repairs:
        examples=[f"{a['date']} {a['topic'] or a['ref']}：{'；'.join(a['errors'])}" for a in repairs[:3]]
        return f'已保存其余安排，{len(repairs)} 项待核对。'+'；'.join(examples)
    return '尚有日期未写完整，已保存其他安排，可从缺项继续。'


def stage_note(cp,day,entries):
    from .learning_content import stage_at
    phase=cp['base']['stages'][stage_at(cp,day)]
    courses={cp['base']['modules'][m]['name'] for m in phase['modules']}
    extra=list(dict.fromkeys(a['subject'] for a in entries if a.get('content') and a.get('subject') not in courses))
    return '本日另含阶段重点之外的'+'、'.join(extra)+'，请核对与当前进度的衔接。' if extra else ''


def generated_days(cp,offset,limit):
    """Read-only preview includes saved content after gaps, without inventing rest days."""
    inspect_days(cp)
    dates=list(cells(cp));result=[]
    for day,_,row,key in dates[offset:offset+limit]:
        entries=row['tasks'].get(key,[])
        result.append(dict(date=day,ready=ready(cp,day),note=stage_note(cp,day,entries) or row['rest'].get(key,''),
            errors=row['day_errors'].get(key,[]),tasks=[dict(ref=a['ref'],topic=a.get('topic',''),subject=a.get('subject',''),
                minutes=a.get('minutes'),daily_task=a.get('daily_task',''),completion_standard=a.get('completion_standard',''),
                errors=list(a.get('format_errors',{}).values())) for a in entries]))
    return dict(total=len(dates),complete=sum(ready(cp,d) for d,_,_,_ in dates),offset=offset,days=result)


def route_errors(raw,packet,profile,groups):
    try:route=Route.model_validate(raw).model_dump(mode='json')
    except ValidationError as exc:
        return None,{'.'.join(map(str,e['loc'])):e['msg'] for e in exc.errors()}
    errors={};first=route['start_date'];last=route['end_date']
    conditions=packet['conditions']
    if first<str(today()):errors['start_date']='新路线开始日期不能早于今天。'
    if last<first:errors['end_date']='结束日期不能早于开始日期。'
    for key,target in (('start_date','start_date'),('deadline','end_date'),('fixed_deadline','end_date')):
        if key in conditions and stamp(str(conditions[key])) and route[target]!=stamp(str(conditions[key])):
            if key!='fixed_deadline' or route[target]>stamp(str(conditions[key])):errors[target]='保留用户明确指定的日期：'+str(conditions[key])
    route['subjects']=list(dict.fromkeys(study_subjects.ALIASES.get(n,n) for n in route['subjects']))
    modules=study_subjects.modules(groups,route['subjects']);owners=study_subjects.owners(modules);covered=set();end=None
    for i,s in enumerate(route['stages']):
        prefix=f'stages.{i}.'
        if s['start_date']!=(first if end is None else str(date.fromisoformat(end)+timedelta(days=1))):errors[prefix+'start_date']='阶段日期须顺序衔接，覆盖完整路线。'
        if s['end_date']<s['start_date'] or s['end_date']>last:errors[prefix+'end_date']='阶段结束日期须在该阶段开始至路线结束之间。'
        selected=set()
        for name in s['courses']:
            name=study_subjects.ALIASES.get(name,name)
            if name in owners:selected.add(name)
            else:selected.update(n for n,parent in owners.items() if parent==name)
        if not selected or any(study_subjects.ALIASES.get(n,n) not in owners and n not in owners.values() for n in s['courses']):
            errors[prefix+'courses']='请选择本路线中的具体课程。'
        covered.update(selected);s['courses']=[n for n in owners if n in selected];end=s['end_date']
    if end!=last:errors[f'stages.{len(route["stages"])-1}.end_date']='最后阶段须覆盖路线结束日期。'
    if covered!=set(owners):errors['stages']='完整路线尚未覆盖课程：'+'、'.join(set(owners)-covered)
    return route,errors


def patch_schema(paths):
    from .learning_content import obj
    root=Route.model_json_schema();props={}
    for path in paths:
        field=root
        for part in path.split('.'):
            if '$ref' in field:field=root['$defs'][field['$ref'].rsplit('/',1)[-1]]
            field=field.get('items',{}) if part.isdigit() else field.get('properties',{}).get(part,{})
        props[path]=deepcopy(field)
    return {**obj(props),'$defs':root.get('$defs',{})}


def route_patch(raw,path,value):
    keys=path.split('.');parent=raw
    for key in keys[:-1]:parent=parent[int(key)] if isinstance(parent,list) else parent[key]
    parent[int(keys[-1]) if isinstance(parent,list) else keys[-1]]=value


async def route_call(op,cp,data,schema,prompt,paths=None):
    from .learning_content import author
    from .planning_stream import JsonStream,checkpoint
    raw=cp.setdefault('pending_route',{})
    if paths is None:cp['route_tail']=True
    changed=False
    def receive(path,value,closed):
        nonlocal changed
        if not closed:return
        key='remaining_stages' if paths is not None else 'stages'
        if len(path)==2 and path[0]==key:
            raw.setdefault('stages',[]).append(deepcopy(value));changed=True
        elif len(path)==1:
            if path[0]==key:cp['route_tail']=False;changed=True
            elif paths is None or path[0] in paths:
                route_patch(raw,path[0],deepcopy(value));changed=True
    stream=JsonStream(receive)
    async def delta(text):
        nonlocal changed
        stream.feed(text)
        if changed and op.get('owner'):checkpoint(op,cp,[])
        changed=False
    result=await author(data,schema,prompt,on_delta=delta,max_tokens=None)
    # Non-native providers can return tool arguments without content deltas.
    if paths is None:cp['pending_route']=result;cp['route_tail']=False
    else:
        for path,value in result.items():
            if path not in paths:continue
            if path=='remaining_stages':
                if cp.get('route_tail'):raw.setdefault('stages',[]).extend(value)
                cp['route_tail']=False
            else:route_patch(raw,path,value)
    return cp['pending_route']


async def create_route(op,session,packet,cp):
    from . import learning_content as content
    p=session['summary'];groups=study_subjects.exam_courses(packet)
    data=dict(goal=packet['goal'],request=packet['request'],conditions=packet['conditions'],today=str(today()))
    data['availability']={k:p[k] for k in ('available_weekdays','daily_budget','weekday_minutes','availability_history') if p.get(k) and k not in packet['conditions']}
    if packet['user_statements']:data['previous_user_statements']=packet['user_statements'][-3:]
    if packet['answers']:data['answers']=packet['answers']
    if packet['details']:data['details']=packet['details']
    if groups:data['courses']=groups
    data['confirmed_dates']={k:v for k,v in packet['conditions'].items() if k in ('start_date','deadline','fixed_deadline','exam_year','exam_month')}
    if packet['materials']:data['materials']=planning_markdown.material_excerpts(packet['materials'],set(),set(),4000)
    raw=cp.get('pending_route') or {}
    if raw:
        _,errors=route_errors(raw,packet,p,groups)
        if cp.get('route_tail'):
            errors={k:'补齐尚未接收的字段' for k in Route.model_json_schema()['required'] if k not in raw and k!='stages'}
            errors['remaining_stages']='只续写尚未接收的完整阶段，保留 saved_route 中的阶段；已经写齐则返回空数组。'
    else:errors={}
    operation_progress.report('route','正在修正阶段路线' if errors else '正在生成完整阶段路线')
    try:
        if raw and errors:
            schema=patch_schema(errors)
            if 'remaining_stages' in errors:schema['properties']['remaining_stages']=dict(type='array',items=Route.model_json_schema()['properties']['stages']['items'])
            raw=await route_call(op,cp,dict(**data,saved_route=deepcopy(raw),repair=errors),schema,
                '只修复 repair 中的路径，其他字段保持原样。返回以路径为键、修改后值为值的对象；remaining_stages 只含续写的阶段。',errors)
        elif not raw:raw=await route_call(op,cp,data,Route.model_json_schema(),ROUTE_PROMPT)
    except (httpx.TransportError,TimeoutError,ValueError) as exc:
        cp.update(route_errors={'transport':'路线中断，完整字段和阶段已保留：'+str(exc)[:120]},route_attempts=cp.get('route_attempts',0)+1)
        return None
    route,errors=route_errors(raw,packet,p,groups)
    if errors:
        cp.update(pending_route=raw,route_errors=errors,route_attempts=cp.get('route_attempts',0)+1)
        return None
    for key in ('route_errors','route_attempts','feedback'):cp.pop(key,None)
    p={**p,'start_date':route['start_date'],'deadline':route['end_date']}
    base=dict(goal=dict(title=route['title'],outcome=p.get('outcome') or p.get('subject') or route['title'],
        start_date=p['start_date'],end_date=p['deadline'],fixed_deadline=p.get('fixed_deadline'),
        weekdays=p['available_weekdays'],daily_minutes=p['daily_budget']),modules=study_subjects.modules(groups,route['subjects']),
        known=[packet['conditions']['baseline']] if packet['conditions'].get('baseline') else [],
        recurring=[],review_rule='可按学习反馈调整。',explanation='按学习内容安排日期和预计时长。')
    for k in availability.OPTIONAL_FIELDS:
        if p.get(k):base['goal'][k]=deepcopy(p[k])
    origin=date.fromisoformat(p['start_date']);names=[m['name'] for m in base['modules']]
    base['stages']=[dict(name=s['name'],focus=s['focus'],start_day=(date.fromisoformat(s['start_date'])-origin).days,
        end_day=(date.fromisoformat(s['end_date'])-origin).days,modules=[names.index(n) for n in s['courses']]) for s in route['stages']]
    base.update(schedule_authorship='model',assumptions=route['assumptions'],estimated_end=not any(k in packet['conditions'] for k in ('deadline','fixed_deadline')))
    if base['estimated_end'] and any(k in packet['conditions'] for k in ('exam_year','exam_month')):
        base['assumptions'].append('考试日期尚未精确到日，路线起止日期为本次估计，不代表官方考试日期。')
    if packet['materials']:
        from . import proposal_sources
        base=proposal_sources.attach(base,proposal_sources.assess(p,packet['materials'],facts=session.get('assistant_facts',{}),answers=session.get('question_answers',{})))
    return base,route,{**session,'summary':p}


def initialize(cp,base,route,window,packet,inputs,state=None):
    from . import learning_content as content, scheduling
    with db.atomic() as con:excluded=scheduling.occupied(con)[2]
    stamps=content.dates(window['start'],window['days']);preserved=set(window.get('preserved_dates',[]))
    cp.update(ai_schedule=True,content_version=content.VERSION,task_format='ai_schedule',short_cards=True,
        base=base,route=route,window=window,level='day',calendar=[[d for d in stamps[i:i+7] if d not in preserved] for i in range(0,len(stamps),7)],
        excluded=sorted(set(stamps)&excluded),rows={},prior=cp.get('prior',[]),day_batch=7)
    # Only explicit upper-bound wording makes a reference budget a hard limit.
    if base.get('daily_max_minutes'):cp['daily_max']=base['daily_max_minutes']
    clauses=re.split('[。；;\n]',packet['request'])
    for field,answer in packet.get('answers',{}).items():
        clauses.extend(re.split('[。；;\n]',('每天' if field=='daily_budget' else '')+str(answer)))
    if evidence:=packet['conditions'].get('daily_budget_basis'):
        clauses.append('每天'+evidence)
        if not re.search(r'最多|不超过|上限|至多',evidence):
            cp.pop('daily_max',None);base.pop('daily_max_minutes',None)
    for clause in clauses:
        if re.search(r'每天|每日|每个学习日',clause) and re.search(r'最多|不超过|上限|至多',clause):
            from .study_time import extract
            observed=extract(clause)
            if observed and observed.get('kind')=='value':cp['daily_max']=observed['value'];base['daily_max_minutes']=observed['value']
    for i,days in enumerate(cp['calendar']):
        first=days[0] if days else stamps[i*7];stage=content.stage_at(cp,first)
        cp['rows'][str(i)]=dict(ai_schedule=True,theme=base['stages'][stage]['name'],tasks={},closed=[],rest={},day_errors={},attempts={})
    seeds=deepcopy(inputs.get('draft_days',{}))
    for day,blocks in window.get('missing_items',{}).items():
        known={b.get('plan_item_id') for b in seeds.get(day,[])}
        seeds.setdefault(day,[]).extend(deepcopy(b) for b in blocks if b.get('plan_item_id') not in known)
    n=0
    for day,_,row,key in cells(cp):
        for b in seeds.get(day,[]):
            n+=1
            row['tasks'].setdefault(key,[]).append(dict(plan_item_id=b.get('plan_item_id') or uid(),ref=f'T{n}',date=day,
                subject=b.get('subject') or base['modules'][b['module']]['name'],topic=b.get('topic',''),minutes=b.get('minutes'),
                daily_task=b.get('content',''),completion_standard=b.get('completion_standard',''),content=b.get('content',''),format_errors={},preserved=True,legacy_block=deepcopy(b)))
        if seeds.get(day) and day not in inputs.get('unclosed_dates',[]):row['closed'].append(key)
        for a in inputs.get('partial_days',{}).get(day,[]):
            if any(b['plan_item_id']==a['plan_item_id'] for b in row['tasks'].get(key,[])):continue
            n+=1;row['tasks'].setdefault(key,[]).append({**deepcopy(a),'ref':f'T{n}','date':day})
    if state and 'preserved_dates' in window and state.get('learning_proposal',{}).get('granularity') not in ('route','week'):
        prior=state.get('learning_proposal',{})
        for d in prior.get('days',[]):
            day=str(date.fromisoformat(prior['window_start'])+timedelta(days=d['day']))
            target=locate(cp,day)
            if target and d['kind']=='rest' and not d.get('blocks'):
                _,row,key=target
                if not row['tasks'].get(key):
                    row['rest'][key]=d.get('note') or '沿用已保存的休息安排'
                    if key not in row['closed']:row['closed'].append(key)
    inspect_days(cp)


class Batch:
    def __init__(self,cp,days,allowed,save=None,*,reflow=False):
        self.cp=cp;self.days=set(days);self.allowed=allowed;self.save=save;self.reflow=reflow
        self.pos=0;self.fragment='';self.active=None;self.day='';self.dirty=set();self.seen=set();self.ended=set()
        self.index=task_index(cp);self.touched=set()

    def field(self,a,key,value):
        permitted=self.allowed.get(a['ref'],set())
        if key not in permitted or (a['ref'],key) in self.seen:return
        if key=='minutes':value=minutes(value)
        if key=='date':value=stamp(value) or value
        if key=='date' and value not in self.days:return
        a[key]=value
        self.touched.add(a['ref'])
        if key not in validation(self.cp,a):self.seen.add((a['ref'],key))

    def line(self,raw):
        text=raw.strip().replace('｜','|')
        if text.startswith('```'):return
        if match:=DATE_HEAD.fullmatch(text):
            self.day=stamp(match[1]) or match[1];self.active=None
            if match[2]:self.line('休息：休息')
            return
        if match:=TASK_HEAD.fullmatch(text):
            self.active=None
            ref=match[1].upper();index=self.index
            if ref in index:
                day,i,row,key,a=index[ref]
                self.active=a if ref in self.allowed else None
            else:
                if not self.day or not self.days:return
                owner=self.day if self.day in self.days else min(self.days)
                i,row,key=locate(self.cp,owner)
                if ready(self.cp,owner) and not self.reflow:return
                if row['tasks'].get(key) and key in row['closed'] and not self.reflow:return
                a=dict(plan_item_id=uid(),ref=ref,date=self.day,subject='',topic='',minutes=None,daily_task='',completion_standard='',content='',format_errors={})
                row['tasks'].setdefault(key,[]).append(a);self.allowed[ref]=set(FIELDS);self.active=a
                self.index[ref]=(owner,i,row,key,a)
            if self.active:
                if self.reflow and self.day in self.days:
                    _,active_row,active_key=locate(self.cp,self.day)
                    active_row['rest'].pop(active_key,None)
                if match[2] is not None:
                    parts=[x.strip() for x in match[2].split('|')]
                    if 1<=len(parts)<=3:
                        for field,value in zip(('subject','topic','minutes'),parts):self.field(a,field,value)
                    if self.day:self.field(a,'date',self.day)
                validation(self.cp,a);self.dirty.add(i)
            return
        if self.day in self.days and (text=='日结束' or text.startswith('休息：') or text.startswith('休息:')):
            i,row,key=locate(self.cp,self.day)
            if text=='日结束':
                if key not in row['closed']:row['closed'].append(key)
                self.ended.add(self.day)
            else:row['rest'][key]=text.split(text[2],1)[1].strip() or '休息'
            self.dirty.add(i);self.active=None;return
        if self.active and (match:=re.fullmatch(r'(日期|科目|章名|时长|分钟|当日任务|任务|完成标准|调整依据)\s*[:：]\s*(.+)',text)):
            self.field(self.active,LABELS[match[1]],match[2].strip())
            self.dirty.add(self.index[self.active['ref']][1])

    def flush(self):
        if not self.dirty:return
        # A moved task keeps its identity. Never infer a rest day from the empty source.
        for ref in self.touched:
            day,i,row,key,a=self.index[ref]
            target=a.get('date')
            if target in self.days and target!=day:
                ni,nr,nk=locate(self.cp,target);row['tasks'][key].remove(a);nr['tasks'].setdefault(nk,[]).append(a)
                self.dirty.update((i,ni))
                self.index[ref]=(target,ni,nr,nk,a)
        self.touched.clear()
        inspect_days(self.cp,[d for i in self.dirty for d in self.cp['calendar'][i]])
        if self.save and self.dirty:self.save(self.cp,self.dirty)
        self.dirty.clear()

    async def delta(self,text):
        while (end:=text.find('\n',self.pos))>=0:
            self.line(text[self.pos:end].rstrip('\r'));self.pos=end+1
        self.fragment=text[self.pos:];self.flush()

    async def finish(self,text):
        await self.delta(text)
        if self.fragment:self.line(self.fragment)
        self.flush()


async def fill(cp,packet,item_id,save):
    from . import learning_content as content
    pending=[day for day,_,_,_ in cells(cp) if not ready(cp,day)]
    if item_id:
        pending=[d for d,_,r,k in cells(cp) if item_id=='day:'+d or any(a['plan_item_id']==item_id for a in r['tasks'].get(k,[]))]
    selected=[d for d in pending if locate(cp,d)[1]['attempts'].get(locate(cp,d)[2],0)<2][:cp['day_batch']]
    if not selected:return False
    # Stage boundaries can change task density sharply; learn the new batch's cost separately.
    phase=content.stage_at(cp,selected[0])
    selected=[d for d in selected if content.stage_at(cp,d)==phase]
    conflict=next((d for d in selected if locate(cp,d)[1]['day_errors'].get(locate(cp,d)[2])),None)
    if conflict:
        all_days=[d for d,_,_,_ in cells(cp)];position=all_days.index(conflict)
        following=next((d for d in all_days[position+1:] if d not in cp['excluded'] and availability.is_study(cp['base']['goal'],d)),None)
        selected=[conflict]+([following] if following else [])
    elif any('date' in a.get('format_errors',{}) for d in selected for a in locate(cp,d)[1]['tasks'].get(locate(cp,d)[2],[])):
        destination=next((d for d,_,_,_ in cells(cp) if d>=min(selected) and d not in selected and d not in cp['excluded'] and availability.is_study(cp['base']['goal'],d)),None)
        if destination:selected.append(destination)
    allowed={};repairs={};saved={};stages=set();owners=study_subjects.owners(cp['base']['modules'])
    for d in selected:
        _,r,k=locate(cp,d);stages.add(content.stage_at(cp,d))
        saved[d]=[]
        for a in r['tasks'].get(k,[]):
            view={'ref':a['ref'],**{f:a.get(f) for f in FIELDS}}
            saved[d].append(view)
            fields=list(a.get('format_errors',{}))
            if 'subject' in fields:
                fields=list(dict.fromkeys([*fields,'topic','daily_task','completion_standard','minutes']))
            if conflict and not a.get('preserved'):fields=[*FIELDS,'adjustment_basis']
            if fields and (not item_id or conflict or a['plan_item_id']==item_id):
                allowed[a['ref']]=set(fields);repairs[a['ref']]=dict(fields=fields,errors=a.get('format_errors',{}),saved=view)
    data=planning_markdown.context(cp,packet,set(owners),stages,min(selected))
    data.update(window=dict(start=min(selected),end=max(selected)),requested_dates=selected,
        courses=list(owners),conditions=packet['conditions'],
        next_ref='T'+str(max((int(ref[1:]) for ref in task_index(cp)),default=0)+1))
    data['route']=[{**s,'stage':i} for i,s in enumerate(cp['route']['stages']) if i in stages]
    data.pop('stages',None)
    data['reference_minutes']={d:availability.daily(cp['base']['goal'],d) for d in selected}
    data['hard_limits']={d:upper_limit(cp,d) for d in selected if upper_limit(cp,d) is not None}
    data['unavailable_dates']=[d for d in selected if d in cp['excluded'] or not availability.is_study(cp['base']['goal'],d)]
    if repairs:data['repairs']=repairs
    incomplete={d:items for d,items in saved.items() if items and locate(cp,d)[2] not in locate(cp,d)[1]['closed']}
    if incomplete:data['incomplete_days']=incomplete
    instruction=DAILY_PROMPT+(REPAIR_PROMPT if repairs or incomplete else '')
    if conflict:
        data['adjust_days']={d:dict(tasks=saved[d],errors=locate(cp,d)[1]['day_errors'].get(locate(cp,d)[2],[])) for d in selected}
        instruction=DAILY_PROMPT+REFLOW_PROMPT
    def progress(d):
        _,row,key=locate(cp,d)
        return int(key in row['closed'])+sum(len(FIELDS)-len(a.get('format_errors',{})) for a in row['tasks'].get(key,[]))
    before={d:progress(d) for d in selected}
    semantic=conflict or any('subject' in r['errors'] for r in repairs.values())
    working=deepcopy(cp) if semantic else cp
    batch=Batch(working,selected,allowed,None if semantic else save,reflow=bool(conflict))
    def commit_subject_repairs():
        # One failed semantic correction must not discard another completed task's repair.
        original=task_index(cp)
        for ref,entry in task_index(working).items():
            if ref in repairs and 'subject' in repairs[ref]['errors'] and entry[4].get('format_errors'):
                day,i,row,key,a=entry;row['tasks'][key].remove(a)
                _,old_i,old_row,old_key,old=original[ref]
                position=old_row['tasks'][old_key].index(old)
                working['rows'][str(old_i)]['tasks'].setdefault(old_key,[]).insert(position,deepcopy(old))
        cp['rows']=working['rows']
    cp['open_batch']=sorted({locate(cp,d)[0] for d in selected})
    cp.pop('feedback',None)
    operation_progress.report('repair' if repairs or conflict else 'arrange',
        f'正在修正 {len(repairs) or len(selected)} 项安排' if repairs or conflict else f'正在生成 {len(selected)} 个日期的任务')
    finished=False
    try:
        with model_usage.context(reasoning_task='daily_arrangement'):
            reply,metrics=await llm.stream_chat([dict(role='system',content=instruction),dict(role='user',content=storage.dumps(data))],[],batch.delta)
        await batch.finish(reply.get('content') or '')
        finished=True
        operation_progress.report('validate','正在核对日期、科目和任务内容')
        if conflict:
            originals={ref:entry[4] for ref,entry in task_index(cp).items()}
            unchanged_load=any(a.get('daily_task')==originals[a['ref']].get('daily_task') and
                a.get('minutes')!=originals[a['ref']].get('minutes') and a.get('date')==originals[a['ref']].get('date') and not a.get('adjustment_basis')
                for *_,a in task_index(working).values() if a['ref'] in originals)
            if not unchanged_load and set(selected)<=batch.ended and all(ready(working,d) for d in selected):cp['rows']=working['rows']
            else:cp['feedback']='当天冲突尚未解决，原安排已保留；需调整任务内容、日期或说明估时依据。'
        elif semantic:
            commit_subject_repairs()
        elif (used:=(metrics.get('usage') or {}).get('completion_tokens')) and not repairs:
            cp['day_batch']=max(1,min(28,int(len(batch.ended)*3600/max(1,used))))
        cp.pop('transport_stalls',None)
    except (httpx.TransportError,TimeoutError,ValueError) as exc:
        batch.flush()
        if semantic and not conflict:commit_subject_repairs()
        cp['feedback']='本段中断，已接收的完整字段已保留：'+str(exc)[:120]
        cp['transport_stalls']=0 if any(progress(d)>before[d] for d in selected) else cp.get('transport_stalls',0)+1
        if isinstance(exc,llm.OutputCapacityError):cp['day_batch']=max(1,min(cp['day_batch'],len(batch.ended)))
        operation_progress.report('resume','已保存接收内容，准备从缺项继续')
    finally:
        for d in selected:
            _,row,key=locate(cp,d)
            if ready(cp,d) or progress(d)>before[d]:row['attempts'][key]=0
            elif finished and (conflict or any(r['saved']['date']==d for r in repairs.values())):row['attempts'][key]=2
            else:row['attempts'][key]=row['attempts'].get(key,0)+1
        if save:save(cp,cp['open_batch'])
    return True


def day_blocks(cp,day):
    from .learning_content import stage_at
    if not locate(cp,day) or not ready(cp,day):return []
    _,row,key=locate(cp,day);base=cp['base'];names=[m['name'] for m in base['modules']];owners=study_subjects.owners(base['modules'])
    return [deepcopy(a['legacy_block']) if a.get('legacy_block') else dict(plan_item_id=a['plan_item_id'],stage=stage_at(cp,day),module=names.index(a['subject']),subject=a['subject'],
        exam_subject=owners[a['subject']],topic=a['topic'],content=a['daily_task'],completion_standard=a['completion_standard'],
        minutes=a['minutes'],estimate_known=True) for a in row['tasks'].get(key,[])]


def build(cp,count=None):
    from . import learning_content as content, learning_proposals as plans
    w=cp['window'];count=count or w['days'];data=deepcopy(cp['base']);preserved=set(w.get('preserved_dates',[]))
    data.pop('undated_route',None)
    data.update(schedule_authorship='model',granularity='day',window_start=w['start'],window_days=count,days=[],recurring=[],week_themes=[],excluded_dates=cp['excluded'])
    for n,day in enumerate(content.dates(w['start'],count)):
        if n%7==0:data['week_themes'].append(dict(start=day,theme=cp['rows'][str(n//7)]['theme']))
        if day in preserved:data['days'].append(dict(day=n,kind='preserved',blocks=[]));continue
        if not ready(cp,day):raise ValueError(day+' 尚未完整生成，已保存的任务可以继续补齐。')
        _,row,key=locate(cp,day);blocks=day_blocks(cp,day)
        note=row['rest'].get(key,'')
        total=sum(b['minutes'] for b in blocks);reference=availability.daily(data['goal'],day)
        if reference and total>reference and upper_limit(cp,day) is None:note=f'预计 {total} 分钟，比参考 {reference} 分钟多 {total-reference} 分钟。'
        if extra:=stage_note(cp,day,row['tasks'].get(key,[])):note=(note+' '+extra).strip()[:200]
        data['days'].append(dict(day=n,kind='study' if blocks else 'rest',note=note,blocks=blocks))
    return plans.validate_generated(data,state=cp.get('_state'))


async def step(op,session,state=None):
    from . import learning_content as content, learning_proposals as plans, calendar_times
    from .planning_stream import checkpoint as persist
    cp=deepcopy(op.get('checkpoint') or {});cp['ai_schedule']=True
    inputs=op['inputs'];packet=content.preferences(session,op)
    budget_fact=session.get('assistant_facts',{}).get('daily_budget',{})
    if budget_fact.get('source')=='user' and budget_fact.get('evidence'):
        packet['conditions']['daily_budget_basis']=budget_fact['evidence']
    for key in ('start_date','deadline','fixed_deadline'):
        if (session.get('sources',{}).get(key)=='user' or session.get('summary_confirmed')) and session['summary'].get(key):
            packet['conditions'].setdefault(key,session['summary'][key])
    if state and not calendar_times.goal_matches(state,inputs['goal_revision']):raise ValueError('计划或学习进度已变化，请载入最新安排')
    if 'content_version' not in cp:
        if state:
            base=deepcopy(state['learning_proposal'])
            if base['goal']['daily_minutes']!=inputs['next_window']['budget']:base.pop('daily_max_minutes',None)
            base['goal']['daily_minutes']=inputs['next_window']['budget'];plans.bind_availability(base,session['summary'])
            origin=date.fromisoformat(base['goal']['start_date'])
            route=dict(title=base['goal']['title'],stages=[dict(name=s['name'],focus=s['focus'],
                start_date=str(origin+timedelta(days=s['start_day'])),end_date=str(origin+timedelta(days=s['end_day'])),
                courses=[base['modules'][i]['name'] for i in s['modules']]) for s in base['stages']])
        else:
            result=await create_route(op,session,packet,cp)
            if not result:return Progress(cp,range_progress(cp),'路线局部字段待修正：'+'；'.join(cp['route_errors'].values()) if cp['route_attempts']>=2 else None)
            base,route,session=result
        window=content.study_window(op,session,base,state)
        cp['prior']=content.prior_work(state,window['start'])
        initialize(cp,base,route,window,packet,inputs,state)
        return Progress(cp,range_progress(cp))
    operation_progress.report('validate','正在核对日期、科目和任务内容')
    inspect_days(cp)
    if all(ready(cp,day) for day,_,_,_ in cells(cp)):
        for key in ('feedback','transport_stalls','route_errors'):cp.pop(key,None)
        if op.get('owner'):persist(op,cp,range(len(cp['calendar'])))
        data=build({**cp,'_state':state})
        if state:return dict(reply='后续安排已准备好，请核对后保存。',questions=[],profile=session['summary'],facts=session.get('assistant_facts',{}),
            question_answers=session.get('question_answers',{}),profile_changed=False,proposal=None,planning=None,feedback=None,learning_proposal=data)
        return dict(learning_proposal=data,content_scope=cp['window'].get('scope'))
    def save(value,weeks):
        if op.get('owner'):persist(op,value,weeks)
    worked=await fill(cp,packet,inputs.get('repair_task_id'),save)
    available=any(not ready(cp,d) and row['attempts'].get(key,0)<2 for d,_,row,key in cells(cp))
    done=all(ready(cp,d) for d,_,_,_ in cells(cp))
    error=None if done or worked and available and cp.get('transport_stalls',0)<2 else cp.get('feedback') or pending_error(cp)
    if error:operation_progress.report('validate','当前安排仍有待核对内容')
    if inputs.get('repair_task_id') and not done and not any(r['id']==inputs['repair_task_id'] for r in repair_items(cp)):
        error='已补写选中的任务，其余待补内容可以继续重试。'
    return Progress(cp,range_progress(cp),error)
