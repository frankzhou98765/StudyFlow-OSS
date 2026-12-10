"""Small planning context and deterministic calendar wording, no provider requests."""
from copy import deepcopy
from datetime import date,timedelta
import re
from .planner import today
from . import availability

WEEKDAYS='一二三四五六日'
REVIEW_DAY=re.compile(r'(?:每周|星期|礼拜|周)([一二三四五六日天])(?=[^。；，\n]{0,8}(?:复盘|回顾|总结))')
REST_DAY=re.compile(r'(?:每周|星期|礼拜|周)([一二三四五六日天])(?=[^。；，\n]{0,8}(?:休息|放松))')


def narrative_labels(raw):
    """Human wording for planning metadata; teaching actions/code are untouched."""
    labels={'last_planned':'已排主题','last_recorded':'最近实际记录','next_unplanned':'后续尚未安排的主题',
        'recorded_unfinished':'有记录的未完成部分','stage_progress':'阶段进度','module_handoffs':'模块接续信息','future_schedule':'未来预排'}
    result=deepcopy(raw)
    def clean(text):
        for name,label in labels.items():text=re.sub(r'(?<![A-Za-z0-9_])'+name+r'(?![A-Za-z0-9_])',label,text)
        return text
    for field in ('explanation','review_rule'):result[field]=clean(result[field])
    for field in ('known','assumptions'):result[field]=[clean(t) for t in result.get(field,[])]
    return result


def calendar(start,days):
    first=date.fromisoformat(start)
    return dict(start_date=start,end_date=str(first+timedelta(days=days-1)),start_weekday=first.isoweekday(),
        weekday_cycle=[(first.isoweekday()-1+i)%7+1 for i in range(7)],
        rule='day 从0起；weekday_cycle[day % 7] 是该日实际星期。复盘和休息按此日期安排，不能把窗口末日一律称为周日。')


def baseline(profile,state=None,facts=None):
    text=str(profile.get('baseline') or (state or {}).get('goal',{}).get('level') or '未确定')
    fact=(facts or {}).get('baseline',{})
    unknown=bool(re.search(r'未定|未知|(?:未|尚未|没有)(?:明确|确认|确定|提供|了解|评估)|待.{0,4}(?:诊断|确认|评估|了解)|不确定|不清楚',text))
    recorded=any(t.get('status') in ('done','partial') or t.get('actual_minutes') for t in (state or {}).get('tasks',[])) or bool((state or {}).get('checkins'))
    result=dict(description=text,unassessed=unknown,has_execution_evidence=recorded,
        evidence_scope=dict(user_quote=fact.get('evidence') if fact.get('source')=='user' else None,
            reported_description=deepcopy(fact.get('value',text)),source=fact.get('source','supplied'),
            source_message_id=fact.get('source_message_id') or fact.get('message_id'),
            mastery_assessed=False,inferred_competencies=[],
            rule='基础描述只支持原话范围；程度模糊的自述不能推出具体知识点已掌握，学习或计时记录也不是掌握证明。先回答能回答的方法，必要前置用条件分支或短诊断，不强制问卷或重复入门。'),
        policy='依据已有学习记录定位缺口，基础不明的相关能力先简短诊断；不把未打卡当作零基础或失败。' if state else
        '基础未确认时不把推测写成事实；不假定零基础、不强制每科重新摸底、不用加速章节来填满预算。' if unknown else
        '按用户已说明的基础推进，只有必要前置未知时才诊断；上限不等于每天必须填满。')
    if unknown and not state:
        result['first_window_scope']='完整范围保存在阶段与paths目录；首周尚无自测结果，各模块以同一早期自然主题的相邻小节跨天试学，不能把目录里的大章每天换一个扫完。剩余时间可以练习和休息，不必填满上限。'
    return result


def request_context(profile,*,state=None,window=None,facts=None,defaults=(),answers=None,user_statement=None):
    """The same evidence boundaries for first plans, chat tools and follow-ups."""
    facts=facts or {};answers=answers or {};origins={}
    for field in dict.fromkeys([*profile,*facts,*answers]):
        fact=facts.get(field,{})
        origin=fact.get('source','supplied') if isinstance(fact,dict) else 'supplied'
        if field in defaults and origin!='user':origin='default'
        if answers.get(field,{}).get('status')=='undecided':origin='undecided'
        origins[field]=origin
    first=window['start'] if window else str(profile.get('start_date') or today())
    info=calendar(first,window['days'] if window else 7)
    allowed=profile.get('available_weekdays') or (state or {}).get('goal',{}).get('weekdays',list(range(1,8)))
    info['first_week']=[dict(day=i,date=str(date.fromisoformat(first)+timedelta(days=i)),weekday=day,
        label='星期'+WEEKDAYS[day-1],available=availability.is_study({**profile,'available_weekdays':allowed},date.fromisoformat(first)+timedelta(days=i)),reference_minutes=availability.daily({**profile,'available_weekdays':allowed},date.fromisoformat(first)+timedelta(days=i))) for i,day in enumerate(info['weekday_cycle'])
        if not window or i<window['days']]
    previous_available=None
    for entry in info['first_week']:
        stamp=date.fromisoformat(entry['date'])
        entry['previous_available_date']=str(previous_available) if previous_available else None
        entry['days_since_previous_available']=(stamp-previous_available).days if previous_available else None
        if entry['available']:
            previous_available=stamp
    info['offset_rule']='day是从window_start起的偏移，不是星期序号；必须使用此表的实际星期，不能固定day=5为周六。不可用日期只休息。'
    if not window:
        info.pop('end_date');info['scope']='仅提供起始星期和计算规则，不限制用户指定的任务范围。'
    return dict(baseline_policy=baseline(profile,state,facts),calendar=info,condition_sources=origins,
        technical_exercise_contract=dict(program_executed=False,program_verified_technical_claims=False,
            declared_conditions={k:deepcopy(v) for k,v in facts.items() if k not in profile},
            applicability='补充条件保留各自source和evidence；suggested只是试用建议，不是用户确认。未提供的工具、引擎和版本保持未知，不继承网站服务器环境；历史推荐按原假设延续，变更须说明。',
            check='分别核对每个对象的参数签名、有效输入与数据前提、输出或副作用、环境适用范围；可运行不等于结果语义正确。错误练习明确预期异常，未知时查约束或缩小到可确认的例子，不泛化同组API行为、不声称已执行。'),
        advice_evidence=dict(target_outcome=profile.get('outcome',''),timebox_suggestions_are_parameters=True,
            current_user_statement=user_statement,recommended_order_is_technical_prerequisite=False,
            completion_duration_established=False,learner_cause_assessed=False,exclusive_method_established=False,
            capacity_alone_justifies_scope_reduction=False,
            estimation_protocol='日历容量按已知条件计算；方法问答不主动补未经确认或实测支持的成果工期，用户问估计时再说明任务范围、前提与观察依据。具体分钟试做、任务预计投入和已确认工期仍可讨论；未知不判够或不够、不推固定轮数或占比，判断就地说明条件，不用末尾“可调”掩盖确定断言。',
            decision_boundary='保留完整目标范围。小样本或方法建议是可选尝试，不自动成为技术先修、唯一学法或用户实际工期；局部卡住不证明唯一原因。当前用户原话与偏好优先旧助手意见，可组合示范、讲解和练习，按观察结果调整；历史建议不是效果测量或用户确认。改变范围需用户确认。'),
        planning_scope=dict(mode='followup' if state else 'new_goal',has_prior_plan=bool(state),
            note='新目标只使用本会话条件；学习集名称和其他旧计划不代表本次需求或学习进度。' if not state else
                 '当前目标的已排安排与学习事实分别读取，未打卡保持未知。'),
        source_boundary='资料仅作用户提供或检索摘录；尚未独立核验适用年份、地区或岗位。未核验不能声称官方范围已完整验证，不能把往年公告当作当年要求。')


def review_dates(data):
    from .learning_proposals import window_value,expanded
    value=window_value(data)
    return [str(value.window_start+timedelta(days=day.day)) for day,blocks in expanded(value)
            if day.kind=='review' or any(b.kind=='review' and re.search('复盘|回顾|总结',b.content) for b in blocks)]


def calendar_issues(data):
    from .learning_proposals import window_value,expanded
    value=window_value(data);rest=[str(value.window_start+timedelta(days=day.day)) for day,blocks in expanded(value)
        if day.kind=='rest' or '休息' in day.note and sum(b.minutes for b in blocks)<data['goal']['daily_minutes']]
    issues=[]
    for pattern,dates,label in ((REVIEW_DAY,review_dates(data),'复盘'),(REST_DAY,rest,'休息')):
        actual={date.fromisoformat(d).isoweekday() for d in dates}
        claims=[m for field in ('review_rule','explanation') for m in pattern.finditer(data[field]) if (7 if m[1] in '日天' else WEEKDAYS.index(m[1])+1) not in actual]
        if dates and claims:issues.append(dict(kind='review_calendar',severity='warning',module=label+'日期',dates=dates,content=data['review_rule'],
            message=label+'规则提到的星期与本窗口任务表不一致，请以实际日期核对；本地未移动任务'))
    return issues


def align_review_wording(raw):
    """The task dates are authoritative; correct only contradictory generated weekday claims."""
    if not calendar_issues(raw):return raw
    result=deepcopy(raw)
    for issue in calendar_issues(raw):
        pattern=REST_DAY if issue['module']=='休息日期' else REVIEW_DAY
        actual={date.fromisoformat(d).isoweekday() for d in issue['dates']}
        def replace(match):
            number=7 if match[1] in '日天' else WEEKDAYS.index(match[1])+1
            return match[0] if number in actual else '按任务表列出的'+issue['module'][:2]+'日'
        for field in ('review_rule','explanation'):result[field]=pattern.sub(replace,result[field])
    return result


def execution_condition(raw,state):
    if not state:return raw
    from .proposal_continuity import task_dates
    dates=task_dates(state);checked={c['task_id'] for c in state.get('checkins',[])}
    unknown=any(t['status']=='pending' and not t.get('actual_minutes') and t['id'] not in checked
                and any(d<raw['window_start'] for d in dates[t['id']]) for t in state['tasks'])
    if not unknown:return raw
    result=deepcopy(raw)
    note='此前未打卡的安排尚未确认完成；其后继内容按原安排能够完成的前提预排，执行前应核对进度，必要时调整相关安排。'
    if note not in result['assumptions']:result['assumptions'].append(note)
    return result
