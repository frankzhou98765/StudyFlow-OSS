"""Dispatch durable content generation; retain old wire protocols for in-flight records."""
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import json
import re

import httpx

from pydantic import Field, StringConstraints
from typing import Annotated
from .contracts import StrictModel
from . import availability, db, llm, model_usage, planning_markdown, proposal_wire, scheduling, storage, study_subjects, task_format
from .planning_stream import BatchStream, checkpoint as save_stream
from .long_plans import Progress
from .planner import uid

VERSION = 'learning-content-1'
BATCH = 4
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Focus = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Stage(StrictModel):
    name: Name
    focus: Focus
    weeks: int | None = Field(default=None, gt=0, strict=True, description='可选：希望用几周学习此阶段')
    study_pattern: list[list[Name]] = Field(default_factory=list,description='按时间预算安排本阶段循环的学习日科目组合，每组是一日按顺序排列的任务科目。可隔日轮换或同科多项，单科可省略')
    subject_weights: dict[Name,Annotated[int,Field(ge=0,strict=True)]] = Field(default_factory=dict,description='本阶段各大科的相对时间份额，沿用用户指定的时间比例')


class Route(StrictModel):
    title: Name
    subjects: list[Name] = Field(default_factory=list,description='按用户实际科目列出名称，单科可省略')
    stages: list[Stage] = Field(min_length=1)


def dates(first, count):
    start = date.fromisoformat(first)
    return [str(start + timedelta(days=i)) for i in range(count)]


def calendar(profile, start, count, excluded=(), preserved=()):
    days = dates(start, count)
    return [[d for d in days[i:i+7] if availability.is_study(profile, d) and d not in excluded and d not in preserved]
            for i in range(0, count, 7)]


def week(n): return f'第{n+1}周'
def slot(n): return f'第{n+1}个学习日'


def obj(properties):
    return dict(type='object', properties=properties, additionalProperties=False, required=list(properties))


async def author(packet, schema, description, *, on_delta=None, metrics=None, max_tokens=4800):
    async def delta(_): pass
    tool = dict(type='function', function=dict(name='submit_learning_content', description='提交本批学习内容。', parameters=schema))
    messages = [dict(role='system', content=description),
                dict(role='user', content=storage.dumps(packet))]
    reply, usage = await llm.stream_chat(messages, [tool], on_delta or delta, json_mode=True, max_tokens=max_tokens)
    if metrics is not None:metrics.update(usage.get('usage') or {})
    calls = reply.get('tool_calls') or []
    if any(call['function']['name']!='submit_learning_content' for call in calls):
        raise ValueError('本批学习内容格式无法读取')
    result={}
    for text in ([call['function']['arguments'] for call in calls] if calls else [reply['content']]):
        try:
            data=proposal_wire.loads(text)
        except json.JSONDecodeError as exc:
            # Flash can append one closing brace after an otherwise complete native JSON reply.
            if calls or exc.msg!='Extra data' or exc.doc[exc.pos:].strip()!='}':raise
            data=proposal_wire.loads(exc.doc[:exc.pos])
        if not isinstance(data,dict):raise ValueError('学习内容应为对象')
        if result.keys() & data.keys():raise ValueError('本批学习内容重复提交同一字段，不能覆盖已生成任务')
        result.update(data)
    return result


def preferences(session, op):
    profile=session.get('assistant_goal') or session['summary']
    facts=session.get('assistant_facts',{})
    inputs=op['inputs']
    conditions={k:v.get('value') for k,v in facts.items() if v.get('source') in ('user','published_plan','draft')}
    for k in ('baseline','available_weekdays','daily_budget','weekday_minutes','preferred_method'):
        if session.get('sources',{}).get(k)=='user' and k in profile:conditions.setdefault(k,profile[k])
    request=inputs.get('user_request') or inputs.get('content') or inputs.get('instruction','')
    return dict(request=request,
                user_statements=list(dict.fromkeys(m['content'] for m in session.get('messages',[]) if m.get('role')=='user' and m['content']!=request and not (m.get('answer') or m.get('answers')) and m.get('delivery_status') not in ('failed','cancelled') and m.get('goal_id')==session.get('active_goal_id')))[-8:],
                goal=profile.get('outcome') or profile.get('subject'), subject=profile.get('subject'),
                conditions={k:v for k,v in conditions.items() if k not in ('subject','outcome')},
                answers={k:v.get('selected',v['value']) for k,v in session.get('question_answers',{}).items() if v.get('status')=='answered' and (k not in conditions or v.get('selected',v['value'])!=conditions[k])},
                details={k:v for k,v in session.get('details',{}).items() if k in ('framework','materials','preferences','learning_preference')},
                materials=[{k:m[k][:4000] for k in ('source_id','source_title','title','edition','content') if isinstance(m.get(k),str)}
                           for m in inputs.get('materials',[])])


def clean(text, limit=300):
    return text.strip() if isinstance(text,str) and 0<len(text.strip())<=limit and text.strip() not in ('待定','暂无','待安排','待生成','休息','—','-') else ''


def action_texts(entries):
    return [text for entry in entries for text in
            ([a['content'] for a in entry] if isinstance(entry,list) else [entry])]


def actions(texts):
    # Only an exact replay of the actual actions is actionable. Keep numbers inside exercises.
    def body(text):
        text=re.sub(r'(?:20\d\d[-/]\d{1,2}[-/]\d{1,2}|第[一二三四五六七八九十\d]+(?:周|天|个学习日))','',text)
        return re.sub(r'[\s，。；：、,.;:]+','',text).casefold()
    return Counter(body(text) for text in action_texts(texts))


def allows_repetition(packet):
    text=' '.join([packet['request'],*map(str,packet['conditions'].values()),*map(str,packet['answers'].values())])
    return bool(re.search(r'固定训练|重复训练|每天重复|每日重复|反复练|每天.{0,8}(?:相同|同一|一样)|(?:重复|固定).{0,6}(?:练习|打卡)',text))


def route_for_ledger(route, profile):
    length=(date.fromisoformat(profile['deadline'])-date.fromisoformat(profile['start_date'])).days+1
    if length<1: raise ValueError('目标期限无效')
    stages=route['stages']
    if len(stages)>length:raise ValueError('阶段数量超过可安排的日历天数')
    total=sum(s.get('weeks') or 1 for s in stages);weight=0;start=0;result=[]
    for i,s in enumerate(stages):
        weight+=s.get('weeks') or 1
        # Respect authored week lengths when they cover the horizon, including a short last week.
        boundary=weight*7 if total==(length+6)//7 else round(length*weight/total)
        end=min(length-(len(stages)-i-1),max(start+1,boundary))
        result.append(dict(name=s['name'],focus=s['focus'],start_day=start,end_day=end-1,modules=[0]))
        start=end
    return result


def new_base(session, route, undated, groups=None):
    p=session['summary']
    goal=dict(title=route['title'],outcome=p.get('outcome') or p.get('subject') or route['title'],start_date=p['start_date'],
              end_date=p['deadline'],fixed_deadline=p.get('fixed_deadline'),weekdays=p['available_weekdays'],daily_minutes=p['daily_budget'])
    for k in ('weekday_minutes','weekday_minutes_from','availability_history'):
        if p.get(k):goal[k]=deepcopy(p[k])
    subjects=list(dict.fromkeys(route.get('subjects') or [route['title']]))
    modules=study_subjects.modules(groups,subjects)
    stages=route_for_ledger(route,p)
    for stage,original in zip(stages,route['stages']):
        stage['modules']=list(range(len(modules)))
        if original.get('study_pattern'):stage['study_pattern']=original['study_pattern']
        if original.get('subject_weights'):stage['subject_weights']=original['subject_weights']
    return dict(goal=goal,known=[session['assistant_facts']['baseline']['value']] if session.get('assistant_facts',{}).get('baseline',{}).get('source')=='user' else [],
                assumptions=[],modules=modules,
                stages=stages,recurring=[],review_rule='可按学习反馈调整。',
                explanation='学习内容按本次请求整理。',undated_route=undated)


def study_window(op,session,base,state):
    from . import planning_ranges
    from .planner import today
    if state:return dict(op['inputs']['next_window'])
    goal=base['goal'];request=dict(op['inputs'].get('planning_scope') or dict(scope='full'))
    if request.get('scope')=='stage':
        index=request.pop('stage_index',0)
        if not 0<=index<len(base['stages']):raise ValueError('指定阶段不存在')
        request.update(stage_id=str(index),start_date=dates(goal['start_date'],base['stages'][index]['start_day']+1)[-1])
    stages=[dict(id=str(i),start_date=str(date.fromisoformat(goal['start_date'])+timedelta(days=s['start_day'])),
                 end_date=str(date.fromisoformat(goal['start_date'])+timedelta(days=s['end_day']))) for i,s in enumerate(base['stages'])]
    temp=dict(goal={**goal,'id':'draft','start_date':goal['start_date'],'end_date':goal['end_date']},revision=1,
              learning_proposal=base,stages=stages,tasks=[],allocations=[])
    request.setdefault('start_date',max(str(today()),goal['start_date']))
    window,scope=planning_ranges.resolve(temp,planning_ranges.Request(expected_revision=1,**request),session['summary'])
    return dict(start=str(window.start_date),days=window.days,budget=goal['daily_minutes'],scope=scope)


def prior_work(state,start,end=None):
    if not state:return []
    tasks={t['id']:t for t in state['tasks']}
    rows=sorted(((a['date'],tasks[a['task_id']]) for a in state['allocations'] if a['task_id'] in tasks),key=lambda row:row[0])
    rows=[r for r in rows if r[0]<start][-28:]+[r for r in rows if end and start<=r[0]<=end]
    from .task_records import latest_user_notes
    latest_feedback=latest_user_notes(state.get('checkins',[]))
    modules={m['id']:m['name'] for m in state.get('modules',[])}
    result=[]
    for d,t in rows:
        fact=dict(date=d,study_date=t.get('original_study_date') or t.get('date') or d,task=t['description'],status=t['status'],ref=t.get('plan_item_id') or t['id'])
        subject=t.get('subject') or modules.get(t.get('module_id'))
        if subject:fact['subject']=subject
        if t.get('learning_topic'):fact['topic']=t['learning_topic']
        if c:=latest_feedback.get(t['id']):
            fact['feedback']={k:c[k] for k in ('note','difficulty') if c.get(k) is not None}
            fact['feedback']['recorded_on']=c.get('recorded_on') or c['date']
        fact['accumulated_minutes']=t.get('actual_minutes',0)
        result.append(fact)
    return result


def complete_day(entries):
    return bool(entries) and (isinstance(entries,str) or all(a['content'] for a in entries))


def ready_day(row,key):
    if row.get('ai_schedule'):
        return (key in row.get('closed',[]) and not row.get('day_errors',{}).get(key)
                and (key in row.get('rest',{}) and not row['tasks'].get(key) or complete_day(row['tasks'].get(key))))
    entries=row['tasks'].get(key)
    return (key not in row.get('unclosed',[]) and complete_day(entries)
            and (isinstance(entries,str) or not row.get('slots') or len(entries)==len(row['slots'][key])))


def pending_actions(cp, item_id=None):
    for i, stamps in enumerate(cp['calendar']):
        tasks=cp['rows'][str(i)]['tasks']
        for j, stamp in enumerate(stamps):
            key=slot(j);entries=tasks.get(key)
            if not isinstance(entries,list):continue
            for item in entries:
                if not item['content'] and (item_id is None or item['plan_item_id']==item_id):
                    yield i,key,stamp,item,item.get('format_errors') or task_format.validate(item)[1]


def repair_items(cp):
    if cp.get('ai_schedule'):
        from . import planning_schedule
        return planning_schedule.repair_items(cp)
    return [dict(id=a['plan_item_id'],ref=a['ref'],date=d,topic=task_format.title(a.get('topic')),errors=list(errors.values()))
            for _,_,d,a,errors in pending_actions(cp)]


def progress_signature(cp):
    # A different invalid reply does not count as completing a field.
    ready=sum(bool(row['theme']) for row in cp['rows'].values())
    complete=sum(1 if isinstance(entries,str) else sum(bool(a['content']) for a in entries)
                 for row in cp['rows'].values() for entries in row['tasks'].values())
    pending=tuple((a['plan_item_id'],tuple(sorted(errors))) for _,_,_,a,errors in pending_actions(cp))
    closed=sum(ready_day(row,k) for row in cp['rows'].values() for k in row['tasks'])
    saved_steps=sum(sum(bool(task_format.step(s)) for s in a['steps']) for _,_,_,a,_ in pending_actions(cp) if isinstance(a.get('steps'),list))
    return ready,complete,pending,closed,saved_steps


def requested(cp, *, available=False):
    result={};remaining=cp.get('day_batch',12)
    # Finish the outstanding batch before asking for wholly new weeks.
    active=set(cp.get('open_batch',[]))
    order=[i for i in range(len(cp['calendar'])) if i in active]+[i for i in range(len(cp['calendar'])) if i not in active]
    for i in order:
        if i not in active and result and any(j in active for j in result):break
        stamps=cp['calendar'][i]
        row=cp['rows'][str(i)]
        missing=[slot(j) for j in range(len(stamps)) if not ready_day(row,slot(j))] if cp['level']=='day' else []
        if available and 'slots' in row:
            missing=[key for key in missing if planning_markdown.available(row,key)]
        if not row.get('theme') or missing:
            result[i]=missing[:remaining]
            remaining-=len(result[i])
            if remaining==0 or len(result)>=cp.get('batch',BATCH):break
    return result


def range_progress(cp):
    if cp.get('ai_schedule'):
        from . import planning_schedule
        return planning_schedule.range_progress(cp)
    missing=requested({**cp,'open_batch':[]})
    first=min(missing,default=len(cp['calendar']))
    done=min(first*7,cp['window']['days'])
    accepted=sum(ready_day(row,k) for row in cp['rows'].values() for k in row['tasks'])
    if cp['level']=='day' and missing and cp['rows'][str(first)]['theme']:
        start=date.fromisoformat(cp['window']['start'])
        bucket=cp['calendar'][first]
        while done<min((first+1)*7,cp['window']['days']):
            stamp=str(start+timedelta(days=done))
            if stamp in bucket and not ready_day(cp['rows'][str(first)],slot(bucket.index(stamp))):break
            done+=1
    total=sum(map(len,cp['calendar']))
    label=f'已连续完成 {first}/{len(cp["calendar"])} 周'
    if cp['level']=='day':label+=f'，已保留 {accepted}/{total} 个学习日'
    if missing:
        label+=f'；待补第 {first+1} 周'
        if missing[first]:label+='（'+', '.join(d for j,d in enumerate(cp['calendar'][first]) if slot(j) in missing[first])+'）'
    return dict(done=done,total=cp['window']['days'],label=label)


def handoff(cp, targets):
    # Keep the latest verified action for each subject, including infrequent subjects.
    last={}
    for i in range(max(targets)+1):
        row=cp['rows'][str(i)]
        for j,stamp in enumerate(cp['calendar'][i]):
            source=row['tasks'].get(slot(j))
            if isinstance(source,str):source=cp.get('draft_days',{}).get(stamp) or [dict(content=source)]
            for action in source or []:
                if action.get('content'):
                    subject=action.get('subject','')
                    last[subject]=dict(date=stamp,subject=subject,topic=action.get('topic',''),content=action['content'],
                                       ref=action.get('ref') or action.get('plan_item_id'))
    return list(last.values())


def stage_at(cp,stamp):
    offset=(date.fromisoformat(stamp)-date.fromisoformat(cp['base']['goal']['start_date'])).days
    stages=cp.get('stage_schedule',cp['base']['stages'])
    return max((i for i,s in enumerate(stages) if s['start_day']<=offset<=s['end_day']),key=lambda i:stages[i]['start_day'])


def new_action(value, ref, *, item_id=None, steps_open=False):
    if not isinstance(value,dict):value={'content':value}
    action=dict(plan_item_id=item_id or uid(),ref=ref,subject=clean(value.get('subject'),100),prerequisites={},
                topic=value.get('topic'),steps=deepcopy(value.get('steps')))
    if 'completion_standard' in value:
        action.update(daily_task=value.get('daily_task',''),completion_standard=value['completion_standard'])
    if steps_open:action['steps_open']=True
    original=dict(topic=value.get('topic'),steps=deepcopy(value.get('steps')))
    if 'content' in value:original['content']=value['content']
    task_format.normalize(action)
    action['content'],action['format_errors']=task_format.validate(action)
    if action['format_errors']:action['original']=original
    return action


async def fill(cp, packet, item_id=None, *, save=None):
    targets=requested(cp);props={};needed={};repairs={};authoring=False
    pending=list(pending_actions(cp,item_id))
    if item_id:
        i,key,*_=pending[0]
        targets={i:[key]}
    else:cp['open_batch']=list(targets)
    counts=Counter(row.get('study_date',row['date']) for row in cp['prior'])
    single=bool(counts) and max(counts.values())==1 and not re.search(r'多科|分别|分开|独立任务|(?:每天|每日|学习日).{0,8}(?:多项|多条|[二三四五六七八九十2-9]\s*[项条])',packet['request'])
    for i,key,stamp,a,errors in pending:
        if key in targets.get(i,[]):repairs.setdefault((i,key),[]).append((stamp,a,errors))
    topic_schema=dict(type='string',minLength=1,maxLength=task_format.TOPIC_LIMIT,description='教材有明确目录时沿用原章名，否则用简短主题名')
    step_schema=dict(type='string',minLength=1)
    steps_schema=dict(type='array',minItems=1,items=step_schema)
    repair_schema={'topic':topic_schema,'steps':steps_schema,'steps_tail':{**steps_schema,'minItems':0}}
    action=dict(type='object',required=['topic','steps'],additionalProperties=False,properties=dict(
        topic=topic_schema,steps=steps_schema,subject=dict(type='string',maxLength=100)))
    for i,missing in targets.items():
        row=cp['rows'][str(i)];fields={};missing_actions=[]
        if not item_id and not row.get('theme'):
            fields['theme']=dict(type='string',maxLength=120);authoring=True
        if missing:
            day_fields={}
            for key in missing:
                patch=repairs.get((i,key),[])
                tail=key in row.get('unclosed',[]) and not item_id
                if patch or tail:
                    day_fields[key]=obj({a['ref']:obj({field:repair_schema.get(field,step_schema) for field in errors})
                                         for _,a,errors in patch})
                    for stamp,a,errors in patch:
                        current={k:a.get(k) for k in ('topic','steps')}
                        original=a.get('original',current)
                        missing_actions.append(dict(ref=a['ref'],date=stamp,subject=a['subject'],original=original,errors=errors,
                            **({'retained':current} if any(original.get(k)!=v for k,v in current.items()) else {})))
                    if tail:
                        day_fields[key]['properties']['remaining_tasks']=dict(type='array',items={'$ref':'#/$defs/continued_task'})
                        day_fields[key]['required'].append('remaining_tasks');authoring=True
                else:
                    day_fields[key]=dict(type='array',minItems=1,**({'maxItems':1} if single else {}),items={'$ref':'#/$defs/task'})
                    authoring=True
            fields['days']=obj(day_fields)
        props[week(i)]=obj(fields)
        week_start=(date.fromisoformat(cp['window']['start'])-date.fromisoformat(cp['base']['goal']['start_date'])).days+7*i
        stages=[s['name'] for s in cp.get('stage_schedule',cp['base']['stages']) if s['start_day']<=week_start+6 and s['end_day']>=week_start]
        needed[week(i)]=dict(study_days=len(cp['calendar'][i]),stages=stages,requested_days=missing,
                             dates={slot(j):d for j,d in enumerate(cp['calendar'][i]) if slot(j) in missing},
                             daily_stages={slot(j):cp['base']['stages'][stage_at(cp,d)]['name'] for j,d in enumerate(cp['calendar'][i]) if slot(j) in missing},
                             **({'week_goal':row['theme']} if row.get('theme') else {}))
        dates_needed=needed[week(i)]['dates']
        needed[week(i)]['available_minutes']={key:availability.daily(cp['base']['goal'],d) for key,d in dates_needed.items()}
        if missing_actions:needed[week(i)]['missing_actions']=missing_actions
        tails={key:dict(next_ref=f'W{i+1}D{cp["calendar"][i].index(d)+1}.{len(row["tasks"].get(key,[]))+1}',
                        retained=[dict(ref=a['ref'],topic=a.get('topic')) for a in row['tasks'].get(key,[])])
               for key,d in dates_needed.items() if key in row.get('unclosed',[]) and not item_id}
        if tails:needed[week(i)]['continuations']=tails
    start=date.fromisoformat(cp['window']['start'])
    first=str(start+timedelta(weeks=min(targets)));end=str(start+timedelta(weeks=max(targets)+1))
    prior=[r for r in cp['prior'] if r['date']<first][-28:]+[r for r in cp['prior'] if first<=r['date']<end]
    inputs=dict(requested_weeks=needed,request=packet['request'])
    if authoring:
        stage_names={name for w in needed.values() for name in w['stages']}
        active_stages=[{k:s[k] for k in ('name','focus') if k in s} for s in cp['base']['stages'] if s['name'] in stage_names]
        inputs.update(**packet,stages=active_stages,subjects=[m['name'] for m in cp['base'].get('modules',[])],prior_schedule=prior,current_work=handoff(cp,targets),granularity=cp['level'])
        if single:inputs['task_unit']='沿用已保存计划每个学习日一项任务的粒度；当天同一学习方向的连续动作放在这一项的 steps 数组中。'
        if cp.get('replay'):inputs['repair']={week(i):cp['replay'][str(i)] for i in targets if str(i) in cp['replay']}
    elif materials:=packet.get('materials'):
        if any('topic' in errors for patches in repairs.values() for _,_,errors in patches):
            inputs['materials']=materials
        else:inputs['materials']=[{k:m[k] for k in ('title','edition') if k in m} for m in materials]
    if cp.get('feedback'):inputs['last_error']=cp['feedback']
    schema=obj(props)
    if authoring and any(targets.values()):
        schema['$defs']={'task':action}
        if any(w.get('continuations') for w in needed.values()):
            schema['$defs']['continued_task']=dict(allOf=[{'$ref':'#/$defs/task'}],required=['ref'])
            action['properties']['ref']=dict(type='string',description='续写时从 next_ref 连续编号')
    receiver=BatchStream(cp,targets,repairs,single,new_action,save,item_id)
    metrics={}
    cp.pop('feedback',None)
    with model_usage.context(reasoning_task='daily_arrangement' if cp['level']=='day' else 'weekly_arrangement'):
        raw=await author(inputs,schema,
        '有明确教材目录时 topic 沿用对应章名，否则写“链表”这样的简短主题名。'
        'steps 按执行顺序写，每步写清一个可核对的动作，数组项内省去序号。'
        '长题干和代码可引用已提供的资料，任务保留动作、题量和验收要求。'
        '同日不同科目或可独立打卡的任务分为不同数组项，subject 沿用提供的科目名称。'
        '引用此前批次提供的 ref；本批使用 W周D学习日.项号，如 W1D2.1。编号从1起。'
        '补写只填 missing_actions 指定编号和字段，step_2 只改第2步，steps_tail 只接续已有步骤。保留日期、题量、资料和验收。'
        '有 continuations 时，remaining_tasks 只写该日尚缺的新任务，从 next_ref 连续编号；当天已写完返回空数组。',**(dict(on_delta=receiver.delta,metrics=metrics) if save else {}))
    receiver.finish(raw)
    if authoring and (used:=metrics.get('completion_tokens')) and not repairs:
        received=sum(len(w['dates']) for w in needed.values())
        if received:cp['day_batch']=max(1,min(28,int(received*3800/used)))
    for i,missing in targets.items():
        value=raw.get(week(i));row=cp['rows'][str(i)]
        if not isinstance(value,dict):
            cp['feedback']=f'{week(i)} 必须是对象，按 schema 填写 theme 和 days。'
        elif not row['theme'] and not item_id:
            cp['feedback']=f'{week(i)} 缺少1至120字的 theme 字符串。'
        elif missing and not isinstance(value.get('days'),dict):
            cp['feedback']=f'{week(i)} 的 days 须为按学习日命名的对象。'
        elif not cp.get('feedback'):
            for key in missing:
                if not ready_day(row,key):
                    cp['feedback']=f'{week(i)} {key} 的任务、步骤或列表结尾尚未收齐。'
                    break
    if all(cp['rows'][str(i)]['theme'] and all(ready_day(cp['rows'][str(i)],key) for key in keys) for i,keys in targets.items()):
        cp['open_batch']=[]
    check_repeated_weeks(cp,targets,packet)


def check_repeated_weeks(cp,targets,packet):
    if cp['level']!='day' or allows_repetition(packet):return
    # Detect verbatim weeks only. The preceding week and its exact actions are immutable.
    first_day=date.fromisoformat(cp['window']['start']);saved={}
    for prior in cp['prior']:
        if prior['date']>=cp['window']['start'] and prior['date'] not in cp['window'].get('preserved_dates',[]):continue
        number=(date.fromisoformat(prior['date'])-first_day).days//7
        saved.setdefault(number,[]).append(prior['task'])
    for i in sorted(targets):
        stamps=cp['calendar'][i]
        row=cp['rows'][str(i)]
        if not stamps or len(row['tasks'])!=len(stamps) or not all(ready_day(row,k) for k in row['tasks']) or any(d in cp.get('draft_days',{}) for d in stamps):continue
        if i:
            prev=cp['rows'][str(i-1)]
            if len(prev['tasks'])!=len(cp['calendar'][i-1]) or not all(ready_day(prev,k) for k in prev['tasks']):continue
            earlier=[*saved.get(i-1,[]),*prev['tasks'].values()]
        else:earlier=saved.get(-1,[])
        if earlier and actions(earlier)==actions([*saved.get(i,[]),*row['tasks'].values()]):
            cp.setdefault('replay',{})[str(i)]=dict(previous_week_actions=action_texts(earlier),week_goal=row['theme'],
                instruction='这周的实际行动与前周完全相同。按本周目标改写这些学习日，保留前周。')
            if cp.get('task_format')=='markdown':
                for entries in row['tasks'].values():
                    for a in entries:
                        a.update(steps=[],content='')
                        if 'completion_standard' in a:a.update(daily_task='',completion_standard='')
                        a['format_errors']=task_format.validate(a)[1]
            else:row['tasks']={}


def day_blocks(cp,n,stamp):
    if cp.get('ai_schedule'):
        from . import planning_schedule
        return planning_schedule.day_blocks(cp,stamp)
    bucket=cp['calendar'][n//7]
    if cp['level']!='day' or stamp not in bucket:return []
    content=cp['rows'][str(n//7)]['tasks'].get(slot(bucket.index(stamp)))
    seed=cp.get('draft_days',{}).get(stamp,[])
    if seed and not isinstance(content,list):return deepcopy(seed)
    if not ready_day(cp['rows'][str(n//7)],slot(bucket.index(stamp))):return []
    base=cp['base'];si=stage_at(cp,stamp)
    modules=base['stages'][si]['modules']
    default_module=modules[0] if len(modules)==1 else None
    if isinstance(content,str): # A checkpoint written before per-action identities.
        return [dict(module=default_module,stage=si,content=content,minutes=0,estimate_known=False)] if content.strip() else []
    seeded={b.get('plan_item_id'):b for b in seed}
    result=[]
    courses=cp.get('course_owners') or study_subjects.owners(base['modules'])
    budget=availability.daily(base['goal'],stamp) if cp.get('budget_known',True) else 0
    budgets=study_subjects.allocate([a['subject'] for a in content],courses,budget,
                                    base['stages'][si].get('subject_weights',{})) if cp.get('short_cards') else []
    for position,entry in enumerate(content or []):
        if entry['plan_item_id'] in seeded:
            result.append(deepcopy(seeded[entry['plan_item_id']]))
            continue
        subject=entry['subject']
        parent=courses.get(subject,subject)
        module=next((m for m in modules if base['modules'][m]['name']==subject),None)
        if module is None:module=next((m for m in modules if base['modules'][m]['name']==parent),default_module)
        block=dict(plan_item_id=entry['plan_item_id'],stage=si,module=module,subject=entry['subject'],topic=task_format.text(entry.get('topic')),
                   content=entry['content'],minutes=0,estimate_known=False,
                   prerequisites={})
        if 'completion_standard' in entry:
            if parent!=subject:block['exam_subject']=parent
            minutes=budgets[position]
            block.update(completion_standard=entry['completion_standard'],minutes=minutes,estimate_known=minutes>0)
        elif entry.get('steps'):block['steps']=[dict(content=task_format.step(part)) for part in entry['steps']]
        result.append(block)
    return result


def build(cp, count=None):
    if cp.get('ai_schedule'):
        from . import planning_schedule
        return planning_schedule.build(cp,count)
    from . import learning_proposals as plans
    data=deepcopy(cp['base']);w=cp['window'];first=w['start'];count=count or w['days']
    data.update(granularity=cp['level'],repetition_requested=cp.get('allow_repeats',False),window_start=first,window_days=count,days=[],recurring=[],week_themes=[])
    stamps=dates(first,count);preserved=set(w.get('preserved_dates',[]))
    for i,bucket in enumerate(cp['calendar'][:(count+6)//7]):
        row=cp['rows'][str(i)]
        if row.get('theme'):data['week_themes'].append(dict(start=stamps[i*7],theme=row['theme']))
    for n,stamp in enumerate(stamps):
        blocks=day_blocks(cp,n,stamp)
        if cp['level']=='day' and stamp in cp['calendar'][n//7] and not blocks:raise ValueError(f'{stamp} 的学习内容尚未补齐')
        data['days'].append(dict(day=n,kind='preserved' if stamp in preserved else 'study' if blocks else 'rest',blocks=blocks))
    data['excluded_dates']=[d for d in cp['excluded'] if d in stamps]
    return plans.validate_generated(data,state=cp.get('_state'))


async def step(op,session,state=None):
    """One bounded author request per worker turn, including sparse repairs."""
    from . import learning_proposals as plans, proposal_sources, calendar_times
    checkpoint=op.get('checkpoint') or {}
    historical=(state or {}).get('learning_proposal') or {}
    stages=historical.get('stages',[])
    # The earliest undated records need their existing phase-identity migration.
    legacy_overlap=(historical.get('schedule_authorship')!='model' and len(stages)>1 and
                    all((s['start_day'],s['end_day'],s['modules'])==(stages[0]['start_day'],stages[0]['end_day'],[0]) for s in stages))
    if checkpoint.get('ai_schedule') or (op.get('content_protocol',0)>=4 and not checkpoint.get('content_version') and not legacy_overlap and op['inputs'].get('granularity','day')=='day'):
        from . import planning_schedule
        return await planning_schedule.step(op,session,state)
    inputs=op['inputs'];packet=preferences(session,op);cp=deepcopy(op.get('checkpoint') or {})
    cards=op.get('content_protocol',0)>=3
    if state and not calendar_times.goal_matches(state,inputs['goal_revision']):raise ValueError('计划或学习进度已变化，请载入最新安排')
    if 'content_version' not in cp:
        if state:
            base=deepcopy(state['learning_proposal']);base['goal']['daily_minutes']=inputs['next_window']['budget']
            plans.bind_availability(base,session['summary'])
            base['goal']['weekdays']=deepcopy(session['summary']['available_weekdays'])
            route=dict(title=base['goal']['title'],stages=[{k:s[k] for k in ('name','focus','study_pattern','subject_weights') if k in s} for s in base['stages']])
        else:
            p=session['summary']
            if p.get('fixed_deadline') and session.get('assistant_facts',{}).get('deadline',{}).get('source')!='user':
                p={**p,'deadline':p['fixed_deadline']};session={**session,'summary':p}
            undated=bool(inputs.get('undated_route'))
            schema=Route.model_json_schema()
            groups=study_subjects.exam_courses(packet) if cards else {}
            estimate=inputs.get('estimate_deadline',False)
            route_input=dict(**packet,granularity=inputs['granularity'],start_date=p['start_date'],
                             availability={k:p[k] for k in ('available_weekdays','daily_budget','weekday_minutes','availability_history') if p.get(k) and k not in packet['conditions']})
            month_target=None
            if estimate:
                terms=[str(v) for source in (packet['conditions'],packet['answers']) for k,v in source.items() if k in ('exam_year','exam_month','exam_date','deadline')]
                year=packet['conditions'].get('exam_year')
                year_pattern=str(year) if type(year) is int else r'20\d\d'
                period='('+year_pattern+r')\s*年\s*(1[0-2]|0?[1-9])\s*月'
                exam=re.search(period,' '.join(terms))
                if not exam:
                    exam=re.search(period+r'\s*(?:初试|考试)',
                                   ' '.join([packet['request'],*map(str,packet['answers'].values())]))
                if exam:
                    # Keep the existing first-of-month planning estimate for an unspecified exam day.
                    candidate=date(int(exam[1]),int(exam[2]),1)
                    if candidate>=date.fromisoformat(p['start_date']):month_target=candidate
            if estimate and not month_target:
                schema['$defs']['Stage']['properties']['weeks']=dict(type='integer',minimum=1,description='根据目标、基础和可用时间估算阶段所需周数')
                schema['$defs']['Stage']['required'].append('weeks')
                route_input['duration_instruction']='根据达到目标所需的工作量估算每个阶段的周数。'
            elif not undated:
                deadline=month_target or date.fromisoformat(p['deadline'])
                horizon=(deadline-date.fromisoformat(p['start_date'])).days+1
                with db.atomic() as con:excluded=scheduling.occupied(con)[2]
                cal=calendar(p,p['start_date'],horizon,excluded)
                route_input.update(deadline=str(deadline),calendar_summary=dict(weeks=len(cal),study_days=sum(map(len,cal))))
            route=cp.pop('pending_route',None)
            if route:
                missing={s['name']:dict(type='integer',minimum=1) for s in route['stages'] if not s.get('weeks')}
                durations=await author(dict(**route_input,route=route),obj(missing),'仅估算列出阶段的周数，保留已经生成的路线。',max_tokens=None)
                for s in route['stages']:
                    value=durations.get(s['name'])
                    if not s.get('weeks') and type(value) is int and value>0:s['weeks']=value
            else:
                if op.get('content_protocol',0)>=2:
                    route_input.pop('user_statements',None)
                    subjects=set(packet['conditions'].get('subject_materials') or [])
                    for k in ('materials','details','answers','availability'):
                        if not route_input.get(k):route_input.pop(k,None)
                    if packet['materials']:
                        route_input['materials']=planning_markdown.material_excerpts(packet['materials'],subjects,subjects,4000)
                instruction='根据已确认的条件，为完整周期安排各阶段目标、主题顺序和阶段成果。'
                if cards:
                    instruction+=' study_pattern 只写实际课程，按阶段轮换。同一门的阅读、练习和复习属于学习内容。'
                    if groups:
                        route_input['courses']=groups
                        instruction+=' 从 courses 选适合该阶段的具体课程，整条路线覆盖各门。时间份额按大科给出。章名优先用提供的教材目录。'
                raw=await author(route_input,schema,instruction,max_tokens=None)
                route=Route.model_validate(raw).model_dump(exclude_none=True)
                if op.get('content_protocol',0)>=2 and not route.get('subjects'):
                    named=list(packet['conditions'].get('subject_materials') or {})
                    pattern=[name for stage in route['stages'] for group in stage['study_pattern'] for name in group]
                    route['subjects']=list(dict.fromkeys(named or pattern or [p.get('subject') or route['title']]))
            if estimate:
                names=[s['name'] for s in route['stages'] if not s.get('weeks') and not month_target]
                if names:
                    cp.update(pending_route=route,stalls=cp.get('stalls',0)+1)
                    label='已保留阶段路线，待估算阶段周数：'+'、'.join(names)
                    return Progress(cp,dict(done=0,total=len(route['stages']),label=label),label if cp['stalls']>=3 else None)
                end=month_target or date.fromisoformat(p['start_date'])+timedelta(weeks=sum(s['weeks'] for s in route['stages']),days=-1)
                p={**p,'deadline':str(end)}
                session={**session,'summary':p}
            base=new_base(session,route,undated,groups)
            if estimate:base['estimated_end']=True
            if inputs.get('materials'):
                base=proposal_sources.attach(base,proposal_sources.assess(p,inputs['materials'],facts=session.get('assistant_facts',{}),answers=session.get('question_answers',{})))
        w=study_window(op,session,base,state)
        with db.atomic() as con:excluded=scheduling.occupied(con)[2]
        level=inputs.get('granularity','day');cal=calendar(base['goal'],w['start'],w['days'],excluded,w.get('preserved_dates',[]))
        cp.update(content_version=VERSION,window=w,route=route,base=base,level=level,allow_repeats=allows_repetition(packet),calendar=cal,excluded=sorted(excluded.intersection(dates(w['start'],w['days']))),
                  rows={str(i):dict(theme='',tasks={}) for i in range(len(cal))},prior=prior_work(state,w['start'],dates(w['start'],w['days'])[-1]))
        if state and w.get('preserved_dates') and level=='day':
            themes={t['start']:t['theme'] for t in (state.get('learning_calendar') or {}).get('themes',[])}
            for i,bucket in enumerate(cal):
                first=str(date.fromisoformat(w['start'])+timedelta(weeks=i))
                if first in themes:cp['rows'][str(i)]['theme']=themes[first]
                elif bucket and (theme:=next((text for day,text in themes.items() if day<=bucket[0] and bucket[-1]<=str(date.fromisoformat(day)+timedelta(days=6))),None)):
                    cp['rows'][str(i)]['theme']=theme
                elif not bucket:
                    offset=(date.fromisoformat(first)-date.fromisoformat(base['goal']['start_date'])).days
                    cp['rows'][str(i)]['theme']=next(s['name'] for s in base['stages'] if s['start_day']<=offset<=s['end_day'])
        if inputs.get('draft_days') or w.get('missing_items'):
            cp['draft_days']=deepcopy(inputs.get('draft_days',{}))
            for d,blocks in w.get('missing_items',{}).items():
                existing=cp['draft_days'].setdefault(d,[])
                known={b.get('plan_item_id') for b in existing}
                existing.extend(b for b in blocks if b['plan_item_id'] not in known)
            for i,bucket in enumerate(cal):
                row=cp['rows'][str(i)]
                stamp=str(date.fromisoformat(w['start'])+timedelta(weeks=i))
                row['theme']=row['theme'] or inputs.get('draft_themes',{}).get(stamp,'') or next(
                    (t['theme'] for t in (state or {}).get('learning_calendar',{}).get('themes',[]) if t['start']==stamp),'')
                row['tasks'].update({slot(j):'；'.join(b['content'] for b in cp['draft_days'][d]) for j,d in enumerate(bucket) if d in cp['draft_days']})
        for i,bucket in enumerate(cal):
            for j,d in enumerate(bucket):
                if d in inputs.get('unclosed_dates',[]):cp['rows'][str(i)].setdefault('unclosed',[]).append(slot(j))
                if partial:=inputs.get('partial_days',{}).get(d):
                    seeded=cp.get('draft_days',{}).get(d,[])
                    for block in seeded:
                        if not block.get('plan_item_id'):block['plan_item_id']=uid()
                    ids={b.get('plan_item_id') for b in seeded}
                    cp['rows'][str(i)]['tasks'][slot(j)]=[
                        dict(plan_item_id=b['plan_item_id'],ref=b['plan_item_id'],subject=b.get('subject',''),topic=b.get('topic',''),
                             content=b['content'],**({k:b[k] for k in ('completion_standard','steps') if k in b})) for b in seeded
                    ]+[a for a in partial if a['plan_item_id'] not in ids]
        # Early undated routes gave every sequential stage the entire goal period.
        stages=base['stages'];goal=base['goal']
        horizon=(date.fromisoformat(goal['end_date'])-date.fromisoformat(goal['start_date'])).days+1
        if (state and level=='day' and base.get('granularity') and 1<len(stages)<=horizon
                and all((s['start_day'],s['end_day'],s['modules'])==(0,horizon-1,[0]) for s in stages)
                and any(d not in cp.get('draft_days',{}) for bucket in cal for d in bucket)):
            if not base.get('stage_weeks'):
                labels=[f"第{i}阶段 · {s['name']}" for i,s in enumerate(stages,1)]
                durations=await author(dict(**packet,route=route,start_date=goal['start_date'],deadline=goal['end_date'],
                                            available_weekdays=goal['weekdays'],prior_schedule=cp['prior']),
                                       obj({key:dict(type='integer',minimum=1) for key in labels}),
                                       '沿用已有阶段的顺序和内容，只估算各阶段需要几周，用于新增学习日的阶段归属。',max_tokens=None)
                if any(type(durations.get(key)) is not int or durations[key]<1 for key in labels):
                    raise ValueError('旧路线的阶段周数尚未补齐，请重试。')
                base['stage_weeks']=[durations[key] for key in labels]
            weighted=dict(stages=[{**s,'weeks':n} for s,n in zip(stages,base['stage_weeks'])])
            cp['stage_schedule']=route_for_ledger(weighted,dict(start_date=goal['start_date'],deadline=goal['end_date']))
        if level=='day' and op.get('content_protocol',0)>=2:
            if state and cards:cp['budget_known']=True
            planning_markdown.initialize(cp,cards=cards,packet=packet)
        if level!='route':return Progress(cp,range_progress(cp))
    else:
        if cards and cp.get('level')=='day' and not cp.get('short_cards'):
            planning_markdown.initialize(cp,cards=True,packet=packet)
        # Queued drafts may still carry errors calculated with the former body limit.
        for _,_,_,a,_ in list(pending_actions(cp)):
            task_format.normalize(a)
            a['content'],a['format_errors']=task_format.validate(a)
    if cp['level']!='route' and requested(cp):
        before=progress_signature(cp)
        item_id=inputs.get('repair_task_id')
        if item_id and not any(pending_actions(cp,item_id)):
            return Progress(cp,range_progress(cp),'选中的任务已在本地校验通过，其余待补内容可继续重试。')
        def save(progress,weeks):
            if op.get('owner'):save_stream(op,progress,weeks)
        markdown=cp.get('task_format')=='markdown'
        try:
            if markdown:await planning_markdown.fill(cp,packet,item_id,save=save)
            else:await fill(cp,packet,item_id,save=save)
        except (httpx.TransportError, TimeoutError, ValueError) as exc:
            cp['feedback']='本批生成中断：'+str(exc)[:300]
            if isinstance(exc,llm.OutputCapacityError):
                gained=progress_signature(cp)[3]-before[3]
                cp['day_batch']=max(1,min(cp.get('day_batch',12),gained or cp.get('day_batch',12)//2))
        if requested(cp):
            cp['stalls']=cp.get('stalls',0)+1 if before==progress_signature(cp) else 0
            progress=range_progress(cp)
            if item_id and not any(pending_actions(cp,item_id)):
                return Progress(cp,progress,'已补写选中的任务。其余待补内容可继续重试。')
            blocked=markdown and not requested(cp,available=True)
            stalled=(cp['stalls']>=2 if not markdown else cp.get('transport_stalls',0)>=2
                     or bool(item_id and any(a.get('misses',0)>=2 for _,_,_,a,_ in pending_actions(cp,item_id))))
            error=progress['label']+'。'+(cp.get('feedback') or '还有任务内容未收齐，可按编号重试。') if blocked or stalled else None
            return Progress(cp,progress,error)
        return Progress(cp,{**range_progress(cp),'label':'本次请求的学习内容已备齐，正在整理到计划。'})
    data=build({**cp,'_state':state})
    if state:
        if cp['level']=='day':data.pop('undated_route',None)
        return dict(reply='后续安排已准备好，请核对后保存。',questions=[],profile=session['summary'],facts=session.get('assistant_facts',{}),
                    question_answers=session.get('question_answers',{}),profile_changed=False,proposal=None,planning=None,feedback=None,learning_proposal=data)
    return dict(learning_proposal=data,content_scope=cp['window'].get('scope'))



async def create_from_form(goal,key=None,selection=None):
    """The original goal form has no chat turns. Publish through the same ledger."""
    from fastapi import HTTPException
    from . import learning_proposals as plans, workflow
    if key and len(key)>120:raise ValueError('请求编号过长')
    choice=selection.model_dump() if selection else None
    body_hash=workflow.digest({**goal,'model_selection':choice} if choice else goal)
    receipt_id='goal-form:'+workflow.digest(key) if key else None
    def existing(con):
        row=con.execute("SELECT payload FROM receipts WHERE id=?",(receipt_id,)).fetchone() if receipt_id else None
        if row:
            receipt=proposal_wire.loads(row[0])
            if receipt['body_hash']!=body_hash:raise HTTPException(409,'相同请求编号不能创建不同目标')
            return db.goal_read(con,receipt['goal_id'])
    with db.atomic() as con:
        previous=existing(con)
        if previous:return previous
    from . import personal_models
    model_profile=personal_models.bind(choice) if choice else None
    profile=dict(subject=goal['subject'],outcome=goal['title'],baseline=goal['level'],start_date=goal['start_date'],
                 deadline=goal['end_date'],daily_budget=goal['daily_minutes'],available_weekdays=list(range(1,8)))
    facts={k:dict(value=v,source='user') for k,v in profile.items() if k!='available_weekdays'}
    with model_usage.context(model_profile=model_profile):
        if not llm.provider_key():raise ValueError('尚未配置服务端 LLM_API_KEY')
        data=await plans.generate(profile,dict(facts=facts),'根据表单中的目标和日期，给出每个学习日的安排。')
    data['goal']['title']=goal['title']
    with db.atomic() as con:
        previous=existing(con)
        if previous:return previous
        group=dict(id=workflow.uid(),name=goal['title'],subject=goal['subject'],description='',archived=False,color='#4161eb',revision=1,created_at=storage.now())
        storage.put(con,'study_sets',group);session=workflow.new_session(group['id'])
        session['summary'].update(profile);session['assistant_facts']=facts
        if choice:session['model_selection']=choice
        record=plans.record(session,data);storage.put(con,'sessions',session)
        saved=plans.publish(con,session['id'],record['id'],plans.Publish(expected_revision=record['revision'],
                confirmed=True,content_hash=workflow.digest(record['data']),calendar_revision=storage.setting(con,'calendar_revision',1)))
        if receipt_id:storage.put(con,'receipts',dict(id=receipt_id,body_hash=body_hash,goal_id=saved['goal_id']))
        state=db.goal_read(con,saved['goal_id'])
        state['goal'].update(subject=goal['subject'],level=goal['level'])
        state['goal']['summary'].update(subject=goal['subject'],baseline=goal['level'])
        db.goal_save(con,state)
        return state
