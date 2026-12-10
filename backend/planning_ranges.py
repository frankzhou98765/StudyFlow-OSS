"""One authoritative date scope for chat and explicit planning controls."""
from calendar import monthrange
from datetime import date,timedelta
import re
from pydantic import Field,StrictInt
from typing import Literal
from .contracts import Revision, ModelSelection
from .planner import today
from . import study_time,explicit_dates


class ScopeValidationError(ValueError):
    def __init__(self,code,message):
        self.diagnostics=[dict(kind='scope_validation',code=code)]
        super().__init__(message)


def explicit_span(content,evidence=None,*,_values_only=False):
    if evidence is not None and (not isinstance(evidence,str) or not evidence.strip() or evidence not in content):raise ScopeValidationError('scope_quote','范围依据须精确引用本轮请求')
    text=evidence or content
    matches=[]
    for match in re.finditer('(-?'+study_time.NUMBER+r')\s*个?\s*(学习日|自然日|天)',text):
        prefix=re.split(r'[。；，,;\n]',text[:match.start()])[-1]
        if prefix.endswith('第'):continue
        membership=re.search(r'(?:每周|每星期|每个星期|只有这|这|那|上述)\s*$',prefix)
        if membership and not re.search(r'安排|预览|生成|规划',prefix):continue
        matches.append(match)
    specific=[m for m in matches if m[2]!='天'];matches=specific or matches
    values=set()
    for match in matches:
        amount=study_time.number(match[1].lstrip('-'))*(-1 if match[1].startswith('-') else 1)
        if amount!=amount.to_integral_value():raise ValueError('安排天数须为正整数')
        values.add((int(amount),'study' if match[2]=='学习日' else 'calendar'))
    if _values_only:return values
    if evidence is not None and values and not values<=explicit_span(content,_values_only=True):raise ValueError('范围引用不能截取数量数字或改变原单位')
    if len(values)>1:raise ScopeValidationError('ambiguous_span','有多个范围长度，请用scope_evidence明确引用本次安排范围，不能猜测')
    if not values:
        if evidence is not None:return explicit_span(content)
        return None
    days,unit=values.pop()
    if days<1:raise ValueError('安排天数须为正整数')
    return dict(days=days,day_unit=unit)


def weekday_budget_mentions(content):
    """Yield literal weekday groups and their quoted duration, never a task estimate."""
    prefix=r'(?:周|星期|礼拜)';day=r'[一二三四五六日天]'
    group=re.compile(prefix+day+r'(?:(?:[、和及与/到至\-~～](?:'+prefix+r')?'+day+r')|(?:'+prefix+day+r'))*')
    padding=re.compile(r'\s*(?:(?:各自|各|每天|每次|可用|能学|可以学|学习|学|只有|最多|有|晚上|早上|上午|下午|中午)\s*)*')
    for match in group.finditer(content):
        tail=content[match.end():];lead=padding.match(tail)
        duration=study_time.DURATION.match(tail,lead.end())
        if not duration:continue
        amount=study_time.number(duration[1])+(study_time.number('半') if duration[2] else 0)
        if duration[3] in ('小时','小时半','h','H'):amount=amount*60+(30 if duration[3]=='小时半' else 0)
        yield match.group(), amount, content[match.start():match.end()+duration.end()]


def weekday_budget_values(content):
    return {amount for _,amount,_ in weekday_budget_mentions(content)}


def explicit_preview_calendar(content, profile, facts):
    """Build a dated preview from a stated start and named learning days.

    An incomplete weekly schedule does not remove other confirmed days. A date
    used as a lower bound may itself be a rest day.
    """
    from . import chat_permissions
    if ('学习日' not in content or not re.search(r'预览|安排|排期',content)
            or chat_permissions.discussion_only(content)):
        return None
    try:
        span = explicit_span(content)
        start = explicit_dates.start(content)
    except ValueError:
        return None  # Let the ordinary dialogue resolve conflicting dates or quantities.
    if not start or not span or span['day_unit'] != 'study' or not 1 <= span['days'] <= 31:
        return None
    if re.search(r'如果|假设|举例|比如|[“「].*(?:学习日|周[一二三四五六日])'
                 r'|(?:不是|不要|别按|并非|取消)\s*(?:每)?(?:周|星期|礼拜)'
                 r'|(?:其[他余]|剩下|别的)(?:的)?(?:日期|日子|时间|天|星期).{0,7}(?:未知|没定|未定|不确定|不知道|没确定|未确定)', content):
        return None
    refs = {}
    minutes = {}
    for group, amount, quote in weekday_budget_mentions(content):
        if not 0 < amount <= 1440 or amount != int(amount) or re.search(r'到|至|[-~～]',group):
            return None
        for name in re.findall(r'[一二三四五六日天]',group):
            day = str('一二三四五六日'.index(name.replace('天','日'))+1)
            if day in minutes and minutes[day] != amount:
                return None
            minutes[day] = int(amount)
            refs[day] = dict(source_session_id='current',source_message_id='current',quote=quote)
    reused=False
    if not minutes:
        from . import availability
        unknown=r'(?:不知道|待定|未定|不确定|未确定|没确定|不固定|还没定)'
        time_field=r'(?:时间|时长|多久|哪天|星期)'
        uncertain_time=re.search(time_field+r'[^，,。；;\n]{0,8}'+unknown+'|'+unknown+r'[^，,。；;\n]{0,8}'+time_field,content)
        if study_time.DURATION.search(content) or re.search(r'不再|取消|更正|改变|改为|改成|减半|翻倍|增加|减少',content) or uncertain_time:return None
        prior=facts.get('weekday_minutes',{})
        if prior.get('source') not in ('user','published_plan'):return None
        if prior.get('effective_from') and prior['effective_from']>start:return None
        try:pattern=availability.normalize(prior.get('value'))
        except ValueError:return None
        if not pattern or any(type(value) is not int for value in pattern.values()):return None
        minutes={day:value for day,value in pattern.items() if value>0}
        if not minutes:return None
        reused=True
    away = re.search(r'(?:其[他余]|剩下|别的)(?:的)?(?:日子|时间|天|星期)(?:都|一律|全部|也)?(?:用不了|不行|没空|休息|不学|不安排|没(?:有)?时间)',content)
    confirmed_days = facts.get('available_weekdays', {})
    if (not away and confirmed_days.get('source') in ('user','published_plan') and
            set(confirmed_days.get('value') or []) - {int(day) for day in minutes}):
        return None
    # If another weekday has been mentioned without an amount, let the normal
    # planner resolve it rather than silently turning it into a rest day.
    quoted = content
    for ref in refs.values():
        quoted = quoted.replace(ref['quote'], '')
    if re.search(r'(?:周|星期|礼拜)[一二三四五六日天末]|(?:其余|每天|每日|平时|工作日).{0,6}(?:分钟|小时)',quoted):
        return None
    first = date.fromisoformat(start)
    if first < today():
        return None
    deadline = facts.get('deadline',{})
    last = date.fromisoformat(deadline['value']) if deadline.get('source') in ('user','published_plan') and deadline.get('value') else None
    dates = {}
    for step in range(7 * span['days']):
        day = first+timedelta(days=step)
        if last and day > last:
            return None
        amount = minutes.get(str(day.isoweekday()))
        if reused and amount is None:
            actual=availability.daily(profile,day)
            if actual is not None and actual>0 and availability.is_study(profile,day):return None
        if amount:
            if reused and availability.daily(profile,day)!=amount:return None
            dates[str(day)] = amount
            if len(dates) == span['days']:
                break
    if reused:
        return dict(start=start,end=next(reversed(dates)),references=dates,updates=dict(fields={},evidence={}),
                    window_only=True,reuse_confirmed_week=True)
    positions = [(content.index(r['quote']),len(r['quote'])) for r in refs.values()]
    first_ref = min(pos for pos,_ in positions)
    last_ref = max(pos+size for pos,size in positions)
    updates = dict(fields=dict(available_weekdays=sorted(map(int,minutes)),weekday_minutes=minutes),
                   evidence=dict(available_weekdays=content[first_ref:last_ref]),
                   weekday_evidence=refs)
    if first > today():
        mention = next(item for item in explicit_dates.mentions(content) if item['value']==start)
        updates['fields']['weekday_minutes_from']=start
        updates['evidence']['weekday_minutes_from']=content[mention['start']:mention['end']]
    return dict(start=start,end=next(reversed(dates)),references=dates,updates=updates,
                window_only=not bool(away or re.search(r'(?:以后|今后|往后)(?:的)?每周',content)))


def reuse_week_timing(window,profile,facts):
    """Use confirmed minutes for this preview without declaring other days rest."""
    from copy import deepcopy
    from . import availability
    projected=deepcopy(profile);evidence=deepcopy(facts)
    pattern=availability.normalize(facts['weekday_minutes']['value'])
    days=sorted(int(day) for day,minutes in pattern.items() if minutes>0)
    projected['available_weekdays']=days
    projected['weekday_minutes']=pattern
    projected['availability_history']=availability.patch_history(profile,pattern,window['start'],weekdays_update=days)
    if facts.get('available_weekdays',{}).get('source') not in ('user','published_plan'):
        evidence['available_weekdays']=dict(value=days,source='suggested',provisional=True,
            evidence='本次只选择已有用户分钟记录的星期，其他日期的可用性仍未确认。',inherited_from=['weekday_minutes'])
    return projected,evidence


def limit_week_to_preview(window, original, projected):
    """Retain the dated slice and restore prior or unknown availability after it."""
    from . import availability
    resume = str(date.fromisoformat(window['end'])+timedelta(days=1))
    baseline = availability.period(original,resume)
    days = baseline.get('weekdays',baseline.get('available_weekdays')) or list(range(1,8))
    rows = [row for row in projected['availability_history'] if row['start'] <= window['end']]
    rows.append(dict(start=resume,minutes=baseline.get('daily_minutes',baseline.get('daily_budget')),
                     weekday_minutes=baseline.get('weekday_minutes'),weekdays=days))
    rows.extend(row for row in original.get('availability_history',[]) if row['start'] > resume)
    projected['availability_history'] = rows


WINDOW_TIMING = ('available_weekdays','weekday_minutes','weekday_minutes_from','availability_history','daily_budget')


def keep_window_timing(updates):
    """The user-sourced dated calendar already owns these slots for this request."""
    if not isinstance(updates,dict) or any(not isinstance(updates.get(key,{}),dict) for key in ('fields','evidence','notes')):
        raise ValueError('目标字段、原话依据和补充信息须为对象')
    result={key:value for key,value in updates.items() if key not in ('availability_mode','weekday_evidence')}
    for key in ('fields','evidence','notes'):
        if key in updates:result[key]={field:value for field,value in updates[key].items() if field not in WINDOW_TIMING}
    return result


def require_study_conditions(span,profile,facts,content,state=None):
    if not span or span['day_unit']!='study':return
    known=facts.get('available_weekdays',{}).get('source') in ('user','published_plan')
    known=known or bool(state and profile.get('available_weekdays')==state.get('learning_proposal',{}).get('goal',{}).get('weekdays'))
    if not known and not facts.get('available_weekdays',{}).get('provisional'):raise ValueError('学习日范围须先取得用户已给的可学星期来源；可随本工具condition_updates投影，不能用默认星期或任务反推')
    amounts=weekday_budget_values(content)
    if len(amounts)>1 and profile.get('weekday_minutes') is None:raise ValueError('本轮有不同的分钟条件，请用condition_updates及weekday_evidence分别投影，不能降为统一每日分钟')


def direct_scope(data,profile,facts,content,*,state=None,evidence=None,requested_window=None):
    # Only the server's unambiguous calendar may own this override; tool arguments
    # cannot supply it. Optional model prose never replaces that confirmed range.
    span=dict(days=len(requested_window['references']),day_unit='study') if requested_window else explicit_span(content,evidence)
    if not span:return None
    if span['day_unit']=='study' and not state and facts.get('available_weekdays',{}).get('source') not in ('user','published_plan'):
        if not re.search(r'(?:周|星期|礼拜)[一二三四五六日天末]|工作日|周末',content):
            for source,target in (('available_weekdays','weekdays'),('daily_budget','daily_minutes')):
                if facts.get(source,{}).get('source') in ('user','published_plan'):continue
                profile[source]=data['goal'][target]
                facts[source]=dict(value=data['goal'][target],source='suggested',provisional=True,evidence='用户尚未确认，作为本次预览的明确建议，待确认')
    require_study_conditions(span,profile,facts,content,state)
    goal=data['goal'];start=data['window_start']
    confirmed_start=requested_window['start'] if requested_window else explicit_dates.start(content)
    if confirmed_start:start=confirmed_start
    temporary=dict(goal=dict(id='pending-preview',start_date=goal['start_date'],end_date=goal['end_date'],daily_minutes=goal['daily_minutes']),revision=1,learning_proposal=data,tasks=[],allocations=[],stages=[])
    _,scope=resolve(temporary,Request(expected_revision=1,scope='custom',start_date=start,time_reference='explicit',**span),profile)
    scope.pop('coverage',None)
    if requested_window and scope['end_date']!=requested_window['end']:
        raise ScopeValidationError('calendar_mismatch','已确认日历与本方案期限不一致，请保留原范围与目标期限核对，不能改用模型引文')
    if scope['clipped_to_deadline']:
        known_end=bool(state and state['goal']['end_date']==goal['end_date']) or any(facts.get(field,{}).get('source') in ('user','published_plan') and str(facts[field].get('value'))==goal['end_date'] for field in ('deadline','fixed_deadline'))
        if not known_end:raise ValueError('不能用候选自己设定的未确认截止日裁剪用户明确要求的范围；请补齐范围或取得用户期限确认')
    scope['availability_source']=facts.get('available_weekdays',{}).get('source','published_plan' if state else 'unconfirmed')
    actual_end=str(date.fromisoformat(data['window_start'])+timedelta(days=data['window_days']-1))
    if (data['window_start'],actual_end,data['window_days'])!=(scope['start_date'],scope['end_date'],scope['days']):
        raise ScopeValidationError('window_mismatch',f'用户要求{span["days"]}个'+('学习日' if span['day_unit']=='study' else '自然日')+f'；程序范围为{scope["start_date"]}至{scope["end_date"]}，共{scope["days"]}自然日。请补齐同一范围，不能仅交首周。')
    return scope

class Request(Revision):
    model_selection: ModelSelection | None = None
    scope:Literal['week','month','stage','full','custom']='week'
    start_date:date|None=None
    end_date:date|None=None
    days:StrictInt=Field(default=7,ge=1)
    month_mode:Literal['rolling','calendar']='rolling'
    stage_id:str|None=None
    daily_minutes:StrictInt|None=Field(default=None,ge=1,le=1440)
    replace_existing:bool=False
    time_reference:Literal['after_plan','today','next_week','explicit','after_window']|None=None
    day_unit:Literal['calendar','study']='calendar'
    reference_window_id:str|None=None
    action:Literal['continue','query','replan','fill_gaps']='continue'


def coverage(state):
    route=state.get('learning_proposal') or {}
    task_ids={t['id'] for t in state.get('tasks',[])}
    ends=[a['date'] for a in state.get('allocations',[]) if a['task_id'] in task_ids]
    if route.get('window_start') and route.get('granularity') not in ('route','week'):
        ends.append(str(date.fromisoformat(route['window_start'])+timedelta(days=route['window_days']-1)))
    ends.extend(w['end_date'] for w in state.get('planning_windows',[]) if w.get('end_date'))
    end=max(ends,default=str(date.fromisoformat(state['goal']['start_date'])-timedelta(days=1)))
    return dict(goal_id=state['goal']['id'],goal_revision=state['revision'],last_scheduled_date=end,
                next_start_date=str(date.fromisoformat(end)+timedelta(days=1)),task_count=len(state.get('tasks',[])),
                complete_plan=True,includes_rest_days=True)


def rest_dates(proposal):
    if not proposal.get('window_start') or proposal.get('granularity') in ('route','week'):return set()
    from . import availability
    start=date.fromisoformat(proposal['window_start'])
    rests={str(start+timedelta(days=d['day'])) for d in proposal.get('days',[]) if d['kind']=='rest' and not d.get('blocks')}
    return {d for d in rests if availability.is_study(proposal['goal'],d) and d not in proposal.get('excluded_dates',[])}


def scheduled_dates(state):
    ids={t['id'] for t in state.get('tasks',[])}
    slots=[a for a in state.get('allocations',[]) if a['task_id'] in ids]
    allocated={a['task_id'] for a in slots}
    return {a['date'] for a in slots}|{t['date'] for t in state.get('tasks',[]) if t.get('date') and t['id'] not in allocated}


def moved_allocation_origins(state):
    rows=state.get('allocations',[])
    originals={a['id']:a['original_study_date'] for a in rows if a.get('original_study_date')}
    versions=state.get('versions',[])
    # Older manual moves recorded before/after snapshots without an original-date field.
    live={a['id'] for a in rows if a.get('id') and not a.get('original_study_date')}
    if live and any(v.get('reason')=='移动学习安排' for v in versions):
        previous={}
        for v in versions:
            if 'allocations' not in v:continue
            current={a['id']:a['date'] for a in v['allocations'] if a.get('id') in live}
            if v.get('reason')=='移动学习安排':
                for aid,day in current.items():
                    if aid in previous and previous[aid]!=day:originals.setdefault(aid,previous[aid])
            previous=current
    return originals


def moved_study_dates(state):
    return set(moved_allocation_origins(state).values())


def covered_dates(state):
    """A saved window is a range, not evidence of a task on every date."""
    tasks={t['id']:t for t in state.get('tasks',[])}
    allocated=set();result=set()
    for row in state.get('allocations',[]):
        if task:=tasks.get(row['task_id']):
            allocated.add(task['id'])
            result.add(task.get('original_study_date') or row.get('original_study_date') or row['date'])
    result.update(t.get('original_study_date') or t['date'] for t in tasks.values() if t.get('date') and t['id'] not in allocated)
    result.update(moved_study_dates(state))
    result.update(rest_dates(state.get('learning_proposal') or {}))
    for w in state.get('planning_windows',[]):result.update(w.get('rest_dates',[]))
    return result


def relative_start(content):
    """Prefer the latest stated anchor when the learner corrects a request."""
    clauses = re.split(r'[，,。！？；;\n]|改为|改成|而是', content)
    for clause in reversed(clauses):
        if re.search(r'(?:不是|并非|不要|不用|别|不)(?:从|自)?今天', clause):
            return 'after_plan'
        if re.search(r'从今天|(?:自)?今天(?:开始|起)', clause):
            return 'today'
        if re.search(r'(?:不要|不用|别|不是|并非|不)(?:再)?(?:接着|沿着|接在|从)', clause):
            continue
        if re.search(r'(?:接着|沿着).*?(?:计划|安排)|(?:接在|从).*?(?:计划|安排).*?(?:后|接下来)|计划上的接下来|已有(?:计划|安排).*?(?:后|继续)|(?:从|接着|接在).{0,8}已保存.{0,6}(?:末日|末尾|最后一天|结束日期)', clause):
            return 'after_plan'
        if '下周' in clause and not re.search(r'计划|接着|接下来|继续', content):
            return 'next_week'
    return None


def owned_continuation(state,content,daily_minutes):
    """Only an unequivocal current saved-plan continuation owns program dispatch."""
    from . import chat_permissions,chat_prompts,chat_plan_request
    if not state or not state.get('learning_proposal') or chat_permissions.discussion_only(content):return None
    clauses=chat_prompts.request_clauses(content);text='，'.join(clauses)
    repair=re.fullmatch(r'(?:请)?补齐前\s*('+study_time.NUMBER+r')\s*周[，,\s]*再排(?:完)?第\s*('+study_time.NUMBER+r')\s*周[。！!]*',text)
    if repair and study_time.number(repair[2])>=study_time.number(repair[1]):
        return Request(expected_revision=state['revision'],scope='custom',start_date=state['goal']['start_date'],
                       days=int(study_time.number(repair[2]))*7,action='fill_gaps',time_reference='explicit',daily_minutes=daily_minutes)
    if re.fullmatch(r'(?:请|帮我)?(?:继续排|续排)(?:一周|1周)?[。！!]*',text):
        from . import availability
        first=max(str(today()),state['goal']['start_date']);end=coverage(state)['last_scheduled_date']
        covered=covered_dates(state)
        profile={**state['learning_proposal']['goal'],**(state['goal'].get('summary') or {})}
        cursor=date.fromisoformat(first)
        while str(cursor)<=end:
            if availability.is_study(profile,cursor) and str(cursor) not in covered:break
            cursor+=timedelta(days=1)
        gap=str(cursor)<=end
        return Request(expected_revision=state['revision'],scope='custom' if gap else 'week',
                       start_date=cursor if gap else None,days=(date.fromisoformat(end)-cursor).days+1 if gap else 7,
                       action='fill_gaps',time_reference='explicit' if gap else 'after_plan',daily_minutes=daily_minutes)
    # An unqualified request expands the saved goal through its existing deadline.
    # Leave requests with dates, workload changes or other qualifications to from_chat.
    if (chat_plan_request.resume_request(text) or chat_plan_request.wants_daily_schedule(content)
        and re.fullmatch(r'(?:请|帮我|把|将|剩下的|剩余的|未排的|我的|一份|'+chat_plan_request.ASK+r')*'+chat_plan_request.DAILY+r'(?:补齐|补全|排好)?[。！!]*',text)):
        return Request(expected_revision=state['revision'],scope='full',action='fill_gaps',time_reference='today',daily_minutes=daily_minutes)
    if (relative_start(text)!='after_plan' or
            re.search(r'查询|只查|只看|查看已有|看看已有|有没有|是否|是不是|想知道|想了解|想问|在哪里|在哪|哪儿|何处|先回答|仅讨论|只讨论|新建|另建|新目标|只改|仅改|只把|只将|局部|更正|改成|调整|搜索|检索|查资料|[?？]|吗|呢',text)):
        return None
    actions=[m for part in clauses for m in re.finditer(r'安排|续排|排期|预览|生成',part) if not chat_prompts.NEGATED_ACTION.search(part[:m.start()]) and not chat_prompts.META_REQUEST.search(part) and not re.search(r'如果|假如|假设|以后再|下次再',part[:m.start()])]
    if not actions:return None
    try:span=explicit_span(text)
    except ValueError:return None
    if not span:return None
    # A bare condition change accompanying the request still needs the normal
    # source projection; do not silently ignore a newly supplied workload.
    if study_time.DURATION.search(text) or re.search(r'(?:周|星期|礼拜)[一二三四五六日天末]|周末|工作日|每天|每日|每次|每周|以后|今后|期限|截止|可用|只能|只有|有空|有时间|能学|能用|目标|基础|科目|方向|教材|资料|上限',text):return None
    return from_chat(state,dict(scope='custom',action='continue'),text,daily_minutes)


def from_chat(state,args,content,daily_minutes):
    """A model-supplied date cannot silently replace a semantic continuation."""
    raw=dict(args);raw.pop('model_selection',None)
    span=explicit_span(content,raw.pop('scope_evidence',None))
    relative = relative_start(content)
    confirmed_start=explicit_dates.start(content)
    if confirmed_start:raw['start_date']=confirmed_start
    explicit=explicit_dates.binds_start(content,raw.get('start_date'))
    if confirmed_start:reference='explicit'
    elif relative:reference=relative
    elif explicit:reference='explicit'
    else:reference=raw.get('time_reference') or 'after_plan'
    if reference=='explicit' and not explicit:
        raise ValueError('明确日期需要用户本轮提供年月日；接着计划续排请使用 after_plan，不猜测开始日期')
    raw['time_reference']=reference
    if relative=='after_plan' and raw.get('action')=='query' and not re.search(r'查询|查看|看看|看一下|先查|有没有|是否|哪些|什么|不要生成|不生成|不安排|只看|只查',content):
        raw['action']='continue'
    if reference!='explicit':raw.pop('start_date',None)
    if span:
        if raw.get('scope','week') not in ('week','custom'):
            raise ValueError('明确天数与整月、阶段或全周期范围冲突；请按用户本次范围改用custom，若用户同时要求两种范围则先澄清')
        raw.update(span)
        if raw.get('scope','week')=='week':raw['scope']='custom'
    if raw.get('replace_existing') and not re.search(r'替换|重排|改排|重做|重新安排|调整',content):
        raise ValueError('替换已有安排需要用户明确要求，不能把续排自动变成改排')
    return Request.model_validate({**raw,'expected_revision':state['revision'],'daily_minutes':raw.get('daily_minutes') or daily_minutes})

def resolve(state,value,availability_profile=None):
    from .learning_proposals import Next
    from . import availability
    route=state.get('learning_proposal')
    if not route:raise ValueError('此目标没有可接续的阶段路线，请先创建学习方案')
    first=date.fromisoformat(state['goal']['start_date']);last=date.fromisoformat(state['goal']['end_date'])
    frontier=date.fromisoformat(coverage(state)['next_start_date'])
    reference=value.time_reference
    if reference=='after_window':
        window=next((w for w in state.get('planning_windows',[]) if w.get('proposal_id')==value.reference_window_id),None)
        if not window:raise ValueError('请明确当前目标中要接续的已保存窗口')
        start=date.fromisoformat(window['end_date'])+timedelta(days=1)
    elif reference=='today':start=today()
    elif reference=='next_week':start=today()+timedelta(days=7-today().weekday())
    elif reference=='after_plan':start=frontier
    elif reference=='explicit':
        if not value.start_date:raise ValueError('请选择明确的开始日期')
        start=value.start_date
    else:start=value.start_date or max(today(),frontier)
    stage_id=None
    if value.scope=='week':end=start+timedelta(days=6)
    elif value.scope=='month':
        if value.month_mode=='calendar':
            start=start.replace(day=1)
            end=start.replace(day=monthrange(start.year,start.month)[1])
        else:
            year=start.year+int(start.month==12);month=start.month%12+1
            end=date(year,month,min(start.day,monthrange(year,month)[1]))-timedelta(days=1)
    elif value.scope=='stage':
        phases=state['stages']
        phase=next((p for p in phases if p['id']==value.stage_id),None) if value.stage_id else next((p for p in phases if p.get('start_date','')<=str(start)<=p.get('end_date','')),None)
        if phase is None:raise ValueError('请选择此目标的有效阶段')
        stage_id=phase['id'];start=max(start,date.fromisoformat(phase['start_date']))
        end=date.fromisoformat(phase['end_date'])
        if start<date.fromisoformat(phase['start_date']) or start>end:raise ValueError('所选开始日期不在阶段内')
    elif value.scope=='full':start=max(start,first);end=last
    else:end=value.end_date or start+timedelta(days=value.days-1)
    calendar={**route['goal'],**(availability_profile or {})}
    if value.day_unit=='study':
        if value.scope not in ('week','custom') or value.end_date:raise ValueError('学习日数量用于一周或自定义天数，请勿同时指定结束日期')
        if not calendar.get('available_weekdays',calendar.get('weekdays')) and not calendar.get('availability_history'):raise ValueError('请先确定可以学习的星期')
        end=start;count=int(availability.is_study(calendar,end))
        while count<value.days and end<last:
            end+=timedelta(days=1);count+=int(availability.is_study(calendar,end))
        if not count:raise ValueError('目标期限内没有可学习日期，请先确认学习日')
        if count<value.days:end=last+timedelta(days=1)
    if start<today() and value.action!='query' or start<first or start>last or end<start:raise ValueError('请选择目标期限内尚可安排的日期；历史学习记录保留')
    requested_end=end;end=min(end,last)
    result=Next(model_selection=value.model_selection,expected_revision=value.expected_revision,start_date=start,days=(end-start).days+1,daily_minutes=value.daily_minutes,replace_existing=value.replace_existing,fill_gaps=value.action=='fill_gaps')
    return result,dict(scope=value.scope,start_date=str(start),end_date=str(end),days=result.days,stage_id=stage_id,stage_index=state['stages'].index(phase) if value.scope=='stage' else None,
                       requested_end_date=str(requested_end),clipped_to_deadline=requested_end!=end,daily_minutes=value.daily_minutes or state['goal']['daily_minutes'],
                       detail='daily',long_term_forecast=value.scope!='week',historical_records_preserved=True,
                       time_reference=reference or ('explicit' if value.start_date else 'after_plan'),action=value.action,day_unit=value.day_unit,
                       requested_study_days=value.days if value.day_unit=='study' else None,
                       study_days=sum(availability.is_study(calendar,start+timedelta(days=i)) for i in range(result.days)),coverage=coverage(state))

def prepare(con,gid,value):
    from . import db,storage,workflow,learning_proposals,chat_context
    state=db.goal_read(con,gid);workflow.revision(state,value.expected_revision)
    budget_explicit=value.daily_minutes is not None
    if value.daily_minutes is None:value=value.model_copy(update=dict(daily_minutes=chat_context.planning_budget(con,state)))
    request,scope=resolve(state,value,chat_context.planning_availability(con,state))
    if value.action=='query':
        _,tasks=learning_proposals.window_key(state,request,allow_past=True)
        return dict(existing=bool(tasks),scope=scope,tasks=tasks,task_count=len(tasks),generated=False)
    result=learning_proposals.next_window(con,gid,request,budget_explicit=budget_explicit)
    if result.get('session_id'):
        session=storage.get(con,'sessions',result['session_id'])
        session['planning_scope_request']=scope;storage.put(con,'sessions',session)
    return {**result,'scope':scope}

def tool():
    from . import llm
    schema=Request.model_json_schema()['properties'];schema.pop('expected_revision');schema.pop('model_selection')
    from .collection import condition_update_schema
    schema['condition_updates']=condition_update_schema();schema['scope_evidence']=dict(type='string')
    return llm.tool_definition('request_schedule','查询或准备当前目标的安排。接着计划选time_reference=after_plan，程序依据完整已保存范围计算，不能取分页末日。今天选today，下周选next_week；用户明确提供年月日才选explicit并给start_date。7个学习日选day_unit=study，7天选calendar。scope选week/month/stage/full/custom；仅明确改排才replace_existing=true。冲突或缺少条件会返回可继续处理的结果；不直接保存。',schema,['scope'])
