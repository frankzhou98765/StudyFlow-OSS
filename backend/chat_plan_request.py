"""Resolve explicit calendar answers and prepare a content-only author request."""
from datetime import date, datetime, timedelta, timezone
import re
from . import chat_prompts, chat_permissions, dialogue, explicit_dates, planning_ranges, study_time


DAILY = r'(?:(?:每日|每天|逐日|按天|每个学习日)(?:的)?(?:具体)?(?:学习)?(?:计划|安排|任务|做什么)|日计划)'
ASK = r'(?:我要|我想要?|我需要|请|帮我|给我|生成|制定|安排|补齐|补上|补全|细化|写出|列出|添加)'


def goal_duration(text):
    return re.search(r'(?:我(?:总共)?(?:只有|有)|总共(?:只有|有)?|总期限(?:是|为)?|目标周期(?:是|为)?|为期|用)\s*('
                     +study_time.NUMBER+r'\s*(?:周|个月|天))',text)


def daily_schedule_request(content):
    clauses = chat_prompts.request_clauses(content)
    text = '，'.join(clauses)
    if (chat_permissions.discussion_only(content) or
        re.search(r'(?:不要|别|不必|不用|无需|暂不)(?:再|给我|帮我|自动|直接|开始)*(?:生成|安排|制定)|'
                  r'新建|另建|独立计划|新(?:的)?(?:学习)?(?:目标|计划)|只改|了解|解释|查询|如何|怎么生成|如果|假如|是否|有没有|在哪', text)):
        return False
    return any(re.search(ASK + r'.{0,38}' + DAILY, part) or
               re.search(DAILY + r'.{0,12}(?:补齐|补全|生成|加入计划)|(?:细化|分解|拆分)(?:到|为)(?:每天|每个学习日)', part) for part in clauses)


def wants_daily_schedule(content):
    """Generating a preview does not grant permission to publish it."""
    return (daily_schedule_request(content) or resume_request(content)) and not re.search(
        r'预览|草案|草稿|先.{0,6}看|只看|仅看|查看|看看|总结|分析|评价|只展示|先确认|确认后|等.{0,5}确认|'
        r'(?:不|别|无需|暂缓).{0,8}(?:存|写入|入库|发布|加入|加到|添加)|替换|重排|改排|重新安排|修改|调整|改成|改为|能否|吗',
        '，'.join(chat_prompts.request_clauses(content)))


def resume_request(text):
    return bool(re.fullmatch(r'(?:请|帮我)?(?:继续(?:生成|安排|补齐)?|续排)[。！!\s]*',text.strip()))


def intent(text):
    clauses='，'.join(chat_prompts.request_clauses(text))
    if chat_permissions.discussion_only(text) or re.search(r'预览|草案|草稿|不(?:要)?保存|先看|先不建|别保存',text):
        return False
    return bool(re.search(r'(?:新建|创建|制定|生成|给我|帮我|做一份|写出|安排|规划).{0,30}(?:计划|路线|安排|每个学习日|每周|逐日)|(?:计划|路线).{0,10}(?:新建|创建|生成)|(?:请|帮我|先|只).{0,10}排.{0,12}(?:周|学习日)|(?:只|仅)(?:给|排到).{0,6}(?:阶段|周)',clauses))


def choose_level(text):
    if re.search(r'(?:只|先|仅)(?:要|给我?|看|列出|展示|做|生成|到|规划到|排到|安排到|出)*\s*(?:一份)?(?:阶段|路线)|阶段路线.{0,12}日期.{0,6}(?:以后|再定)',text):return 'route'
    if re.search(r'(?:只|仅|先)(?:给我?|要|看|列出|展示|规划到|排到|安排到)*\s*(?:每周|逐周|周主题|周级|周(?:[。！!，,\s]|$))',text):return 'week'
    return 'day'


def followup_question(text):
    return chat_permissions.discussion_only(text) or bool(not intent(text) and re.search(
        r'[？?]\s*$|什么意思|什么是|如何理解|有什么(?:区别|不同)|为什么|怎么(?:选|填)',text))


def exam_materials(text):
    # A declarative subject/teacher list is also a planning opener in the collection chat.
    if chat_permissions.discussion_only(text) or re.search(r'[？?]|推荐|怎么样|好吗|是否|如果|比较',text):return {}
    result={m[1]:m[2].strip().removesuffix('的') for m in re.finditer(
        r'(数学[一二三]?|英语[一二]?|408|政治)\s*(?:我)?(?:跟着?|用|选|听)\s*([^，,。；;\n、！？!?]{1,40})',text)}
    # Compact teacher lists have an explicit label; ordinary subject prose does not.
    for line in text.splitlines():
        if re.search(r'(?:老师|资料|教材)[^：:]{0,10}[：:]',line):
            for m in re.finditer(r'(数学[一二三]?|英语[一二]?|408|政治)\s*[：:]?\s*([\u4e00-\u9fff]{2,12})(?=[，,。；;、\s*]|$)',line):
                result.setdefault(m[1],m[2])
    if '11408' in text and '数学' in result:result.setdefault('数学一',result.pop('数学'))
    return result


EXAM_FIELDS={
    'exam_year':('准备参加哪年哪月的初试？',[]),
    'baseline':('目前各科的学习基础如何？',['各科都还没系统开始','已经学过一轮']),
    'daily_budget':('每个学习日可以安排多长时间？',['3 小时','5 小时','7 小时以上']),
    'available_weekdays':('每周哪些天可以学习？',dialogue.WEEKDAYS),
}
PROFILE_TEXT_LIMITS={'subject':80,'outcome':300,'baseline':100,'preferred_method':200}


def collect_conditions(profile,facts,answers,text,mid,materials,*,exam=False):
    def remember(key,value,quote):
        if key in PROFILE_TEXT_LIMITS and len(value)>PROFILE_TEXT_LIMITS[key]:return
        facts[key]=dict(value=value,source='user',evidence=quote,message_id=mid)
        if key in profile:profile[key]=value
    if materials:
        previous=facts.get('subject_materials',{}).get('value') or {}
        remember('subject_materials',{**previous,**materials},text)
        if not facts.get('subject',{}).get('value'):
            remember('subject','、'.join(materials),text)
    for field in EXAM_FIELDS:
        answer=answers.get(field,{})
        source=str(answer.get('selected',answer.get('value',''))) if answer.get('status')=='answered' and answer.get('message_id')==mid else text
        if field=='exam_year':
            for clause in re.split('[，,。；;\n]',source):
                month=re.search(r'(20\d\d)\s*年\s*(1[0-2]|0?[1-9])\s*月',clause)
                if month and not re.search('入学|开学',clause) and (source!=text or re.search(r'初试|考试',clause) or exam and clause.strip()==month[0]):
                    remember(field,month[0],clause)
        elif field=='baseline':
            clause=next((s.strip() for s in re.split('[，,。；;\n]',source) if re.search(r'没(?:有)?系统(?:学|开始)|零基础|没学过|学过一轮|完成.{0,8}基础|基础(?:是|为|薄弱|一般|较好)',s)),None)
            if clause:remember(field,clause,clause)
        elif field=='daily_budget':
            for clause in re.split('[，,。；;\n]',source):
                if re.search(r'每天|每日|每个学习日|每学习日',clause) or source!=text:
                    if mins:=dialogue.minutes(clause):remember(field,mins,clause)
        elif re.search(r'可学|能学|学习|有空|可用',source) or source!=text:
            if days:=dialogue.weekdays(source):remember(field,days,source)
    known={k for k,v in facts.items() if v.get('source') in ('user','published_plan','draft') and v.get('value')}
    if 'deadline' in known or 'fixed_deadline' in known:known.add('exam_year')
    return known


def previous_conditions(session,profile,facts):
    recovered={}
    for msg in reversed(session['messages'][:-1]):
        if msg.get('learning_proposal_id') or msg.get('goal_id')!=session.get('active_goal_id'):break
        if msg['role']!='user' or msg.get('delivery_status') in ('cancelled','failed'):continue
        text=msg['content']
        if chat_permissions.discussion_only(text) or re.search(r'[？?]|如果|假如',text):continue
        found={}
        collect_conditions({},found,{},text,msg.get('client_message_id'),exam_materials(text))
        for key,value in found.items():recovered.setdefault(key,value)
    for key,value in recovered.items():
        if facts.get(key,{}).get('source') not in ('user','published_plan','draft'):
            facts[key]=value
            if key in profile:profile[key]=value['value']


def inherit_draft(profile,facts,draft):
    data=draft['data'];goal=data['goal']
    values=dict(subject=goal['title'],outcome=goal['outcome'],start_date=goal['start_date'],
                daily_budget=goal['daily_minutes'],available_weekdays=goal['weekdays'])
    if not data.get('estimated_end'):values['deadline']=goal['end_date']
    if data.get('known'):values['baseline']='；'.join(data['known'])
    for key,value in values.items():
        if facts.get(key,{}).get('source') not in ('user','published_plan'):
            profile[key]=value
            facts[key]=dict(value=value,source='draft',evidence='当前草案')


def request_source(session,content):
    """Only user choices can narrow the delivery requested before a question card."""
    messages=session['messages']
    current=messages[-1] if messages and messages[-1].get('role')=='user' and messages[-1]['content']==content else {}
    card=bool(current.get('answers') or current.get('answer'))
    if not card and (chat_permissions.discussion_only(content) or re.search(r'什么意思|什么是|如何理解|先不做|取消计划|先不建',content)
                     or not intent(content) and re.search(r'[？?]|为什么|学多久|有多少',content)):return content
    if not (card or dialogue.last_questions(session) or resume_request(content) or re.match(r'^(?:现在|那就|请)?(?:开始|生成吧|就这样)',content)):
        return content
    for m in reversed(messages[:-1] if current else messages):
        if session.get('active_goal_id') and m.get('goal_id')!=session['active_goal_id']:continue
        if m.get('learning_proposal_id') or m.get('planning_session_id'):break
        if m['role']=='user' and not (m.get('answer') or m.get('answers')) and (intent(m['content']) or re.search('预览.*(?:计划|路线)|(?:计划|路线).*预览',m['content'])):
            if card:
                mid=current.get('client_message_id')
                choices=[str(a['value']) for k,a in session.get('question_answers',{}).items() if k in ('planning_scope','granularity','delivery_scope') and a.get('message_id')==mid and a.get('status')=='answered']
                return '\n'.join([m['content'],*choices])
            return m['content']+'\n'+content
    return '' if card else content


def message_date(session,mid):
    from .planner import today
    stamp=next((m.get('created_at') for m in reversed(session['messages']) if m.get('client_message_id')==mid),None)
    return datetime.fromisoformat(stamp).astimezone(timezone(timedelta(hours=8))).date() if stamp else today()


def exam_period(facts,answer,day,mid):
    """Keep the precision of a standalone exam answer, including a later month-only reply."""
    match=re.fullmatch(r'\s*(?:(今年|明年|后年|20\d\d\s*年?)\s*)?(?:(1[0-2]|0?[1-9]|十[一二]?|[一二三四五六七八九])\s*月)?\s*(?:的)?(?:初试|考试|考研)?[。！!\s]*',answer)
    if not match or not any(match.groups()):return
    year,month=match.groups()
    if year:
        offset={'今年':0,'明年':1,'后年':2}.get(year)
        year=day.year+offset if offset is not None else int(year[:4])
    else:
        known=re.match(r'20\d\d',str(facts.get('exam_year',{}).get('value','')))
        if not known:return
        year=int(known[0])
    if month:
        month=int(month) if month.isdigit() else int(study_time.number(month))
        facts['exam_month']=dict(value=f'{year}年{month}月',source='user',evidence=answer,message_id=mid)
    elif not str(facts.get('exam_month',{}).get('value','')).startswith(str(year)):
        facts.pop('exam_month',None)
    facts['exam_year']=dict(value=year,source='user',evidence=answer,message_id=mid)


def intake_messages(session,content,mid,*,questions=(),skipped=False):
    from . import storage
    facts={k:v['value'] for k,v in session['assistant_facts'].items() if v.get('source') in ('user','published_plan','draft')}
    answers={k:a['value'] for k,a in session['question_answers'].items() if a.get('status')=='answered' and k not in facts and a.get('message_id')!=mid}
    evidence={v.get('evidence') for v in session['assistant_facts'].values()}
    previous=list(dict.fromkeys(m['content'] for m in session['messages'] if m['role']=='user' and m.get('goal_id')==session.get('active_goal_id')
              and m.get('client_message_id')!=mid and m.get('delivery_status') not in ('failed','cancelled')
              and not (m.get('answer') or 'answers' in m) and m['content'] not in (content,session.get('intake_request')) and m['content'] not in evidence
              and re.search(r'目标|教材|老师|每天|每周|周[一二三四五六末日]|基础|考试|考研|打算|想学|希望',m['content'])))[-4:]
    data=dict(today=str(message_date(session,mid)),confirmed=facts)
    if answers:data['selected']=answers
    if questions:
        data.update(questions={q['field']:q['text'] for q in questions},skipped=skipped)
        previous_prompt=next((m for m in reversed(session['messages']) if m['role']=='assistant' and m.get('goal_id')==session.get('active_goal_id')), {})
        if previous_prompt.get('planning_intake'):data['goal_request']=previous_prompt['planning_intake']['request']
        if previous_prompt.get('continues_questions'):data['last_reply']=previous_prompt['content']
    elif previous:data['previous_user_statements']=previous
    return [dict(role='system',content='用户要求新建学习计划。从原话及已确认信息中提取目标、各科教材或老师、基础、期限和可用时间。'
                 '只问影响排期的缺项，集中一次 ask_questions，并用 condition_updates 携带已明确的条件及原话证据。'
                 '可用时长、学习星期和截止日期的 field 分别用 daily_budget、available_weekdays 和 deadline。'
                 '科目、老师和考试简称已经说清时直接沿用；出现冲突只问冲突项。选项给出可直接用于排期的明确值。'
                 '卡片可跳过或只答一部分。结合问题和消息日期理解原话，反问直接解答。只记明确的条件，年份和月份可以分开给，勿猜具体考试日。需要月份时只问月份，用 exam_month。'
                 '有目标就可 request_plan，期限未定按学习日估排。跳过的题本轮不用再问。还没有学习方向时可先交流。'+storage.dumps(data)),
            dict(role='user',content=content)]


def needed_questions(questions,facts):
    target=any(facts.get(k,{}).get('source') in ('user','published_plan','draft') for k in ('subject','outcome'))
    explicit_goal=any(re.search(r'考研|备考|考试|目标是|目标为',str(facts.get(k,{}).get('evidence',''))) for k in ('subject','outcome'))
    result=[]
    for q in questions:
        # A conflict may revisit a single fact. A yes/no paraphrase of the goal contributes no condition.
        field=q.get('field')
        known=facts.get(field,{}).get('source') in ('user','published_plan','draft')
        if (known or field=='outcome' and target and explicit_goal) and not q.get('revisit'):continue
        result.append(q)
    if not target and not any(q.get('field') in ('subject','outcome') for q in result):
        result.append(dict(field='subject',text='你要学习什么，或准备哪项考试？',multiple=False,options=[]))
    return result


def project(profile,facts,answers,content,mid,*,saved_goal=False):
    updates={};evidence={}
    for k,a in answers.items():
        if a.get('message_id')!=mid or a.get('status')!='answered':continue
        text='、'.join(a['value']) if isinstance(a['value'],list) else str(a['value'])
        if k=='available_weekdays':value=dialogue.weekdays(text)
        elif k=='daily_budget':value=dialogue.minutes(text)
        elif k in ('start_date','fixed_deadline','deadline'):
            try:
                stamps=explicit_dates.values(text)
                value=next(iter(stamps)) if len(stamps)==1 else None
                if k=='deadline' and not value:value=dialogue.horizon_end(text,date.fromisoformat(profile['start_date']))
            except (ValueError,OverflowError):
                continue  # The model still receives the literal and can clarify an invalid date.
            if k=='deadline' and not value and re.search(r'20\d\d\s*年\s*\d{1,2}\s*月',text):a['resolved']=True
        elif k in PROFILE_TEXT_LIMITS:
            value=text if len(text)<=PROFILE_TEXT_LIMITS[k] else None
        else:continue
        if value:
            a.setdefault('selected',a['value'])
            updates[k]=str(value) if isinstance(value,date) else value;evidence[k]=a['evidence']
    # Only unconditional, literal scheduling restrictions. Keep arbitrary free text
    # as evidence for the chat model instead of treating every mentioned weekday as available.
    fixed=list(re.finditer(r'(?:只(?:在|能在|能|有)?|仅(?:在|能)?)(周末|工作日|(?:周|星期|礼拜)[一二三四五六日天](?:[、和及与到至](?:(?:周|星期|礼拜))?[一二三四五六日天])*)(?=学|有空|可以|能学|[，。；,;！!\s]|$)',content))
    if fixed:
        hit=fixed[-1];normalized=re.sub(r'星期|礼拜','周',hit[1])
        normalized=re.sub(r'([、和及与])([一二三四五六日天])',r'\1周\2',normalized)
        days=dialogue.weekdays(normalized)
        if days:updates['available_weekdays']=days;evidence['available_weekdays']=hit[0]
    duration=goal_duration(content)
    if (not saved_goal or duration or re.search(r'目标期限|目标日期|为期|新建',content)) and not chat_permissions.discussion_only(content) and (duration or intent(content)):
        start=explicit_dates.start(content) or profile['start_date']
        if re.search(r'从下(?:一个|个)?周一(?:开始|起)',content):
            from .planner import today
            start=str(today()+timedelta(days=7-today().weekday()))
        if start!=profile['start_date']:updates['start_date']=start;evidence['start_date']=content
        for stamp in explicit_dates.mentions(content):
            if explicit_dates.end_role(content[:stamp['start']],content[stamp['end']:]):
                updates['deadline']=stamp['value'];evidence['deadline']=content[stamp['start']:stamp['end']]
        match=duration
        if match:
            end=dialogue.horizon_end(match[1],date.fromisoformat(start))
            if end:updates['deadline']=str(end);evidence['deadline']=match[0]
    goal=re.search(r'(?:想学(?:习)?|准备学(?:习)?|学习方向是|[周天]学)\s*([^，,。；;！？!?\n]{1,70})',content)
    if not goal and not saved_goal:
        goal=re.search(r'(?:生成|制定|给我一份)\s*([^，,。；;！？!?\n]{1,70}?)(?:入门阶段路线|学习路线|学习计划|考研计划)',content)
    named=re.search(r'(?:我的)?(?:学习目标|目标|备考方向)(?:是|为)[：: ]*([^，。；,;！？!?\n]{1,80})',content)
    if named and not saved_goal and not re.search('什么|哪些|多久|多长',named[1]):
        updates['outcome']=named[1].strip();evidence['outcome']=named[0]
        if not goal and facts.get('subject',{}).get('source') not in ('user','published_plan'):goal=named
    if goal and not re.search('什么|哪些|多久|多长',goal[1]):
        updates.setdefault('subject',goal[1].strip());evidence.setdefault('subject',goal[0])
    for k,v in updates.items():
        profile[k]=v;facts[k]=dict(value=v,source='user',evidence=evidence[k],message_id=mid)
        if k in answers:answers[k].update(value=v,status='answered',resolved=True,evidence=evidence[k],message_id=mid)
    if 'available_weekdays' in updates and profile.get('availability_history'):
        from . import availability
        from .planner import today
        p=availability.period(profile,str(today()));effective=str(today())
        prior=[r for r in profile['availability_history'] if r['start']<effective]
        profile['availability_history']=[*prior,dict(start=effective,minutes=p.get('daily_minutes'),weekday_minutes=p.get('weekday_minutes'),weekdays=updates['available_weekdays']),
             *[{**r,'weekdays':updates['available_weekdays']} for r in profile['availability_history'] if r['start']>effective]]
    return updates


def request(args,content,session,profile,study_window,state):
    source=session.get('intake_request') or request_source(session,content)
    scope_text='，'.join(chat_prompts.request_clauses(source))
    if not session.get('submitted_intake'):
        project(profile,session.setdefault('assistant_facts',{}),{},source,None,saved_goal=bool(state))
    deadline=session['assistant_facts'].get('deadline',{})
    quote=deadline.get('evidence') or ''
    if (not state and not goal_duration(source) and quote and quote in source
            and re.search(r'(?:先|只|仅).{0,10}(?:排|安排|生成).{0,10}周',quote)
            and not explicit_dates.values(quote)):
        deadline['source']='suggested'
    level=choose_level(scope_text)
    scope=dict(scope='full')
    if study_window:scope=dict(scope='custom',start_date=study_window['start'],end_date=study_window['end'])
    else:
        limited=r'(?:只|先|仅)(?:给我?|排|安排|生成|写|看|做|规划|列出)*\s*'
        weeks=re.search(limited+r'(?:前|头)?\s*('+study_time.NUMBER+r')\s*周',scope_text)
        if weeks:scope=dict(scope='custom',days=int(study_time.number(weeks[1])*7))
        elif re.search(limited+r'(?:首周|第一周|本周|这周)',scope_text):scope=dict(scope='week')
        elif re.search(limited+r'(?:首|第一)(?:个)?阶段',scope_text):scope=dict(scope='stage',stage_index=0)
        elif re.search(limited+r'(?:首月|第一个月)',scope_text):scope=dict(scope='month')
        elif level=='day' and re.search(r'(?:先排|只排|安排|预览|生成|接下来)\s*(?:随后|前|接下来|未来|头)?\s*'+study_time.NUMBER+r'\s*(?:个)?(?:学习日|自然日|天)',scope_text):
            span=planning_ranges.explicit_span(scope_text)
            if span:scope=dict(scope='custom',**span)
    if not (profile.get('subject') or profile.get('outcome')):raise ValueError('请把本轮学习目标随 condition_updates 一起提供，或先询问学习方向')
    if not profile.get('subject'):profile['subject']=profile['outcome'][:80]
    if not profile.get('outcome'):profile['outcome']=profile['subject']
    auto=intent(source) and not args.get('replace_current') and (not state or bool(re.search(r'另建|新建|独立计划|创建新',content)))
    confirmed_end=any((session.get('assistant_facts',{}).get(k,{}).get('source') or session.get('sources',{}).get(k)) in ('user','published_plan','draft') for k in ('deadline','fixed_deadline'))
    return dict(granularity=level,planning_scope=scope,auto_create=auto,user_request=source,estimate_deadline=not state and not confirmed_end,
                undated_route=level=='route' and bool(re.search(r'以后再定|暂不.{0,4}日期|日期.{0,6}(?:再定|未定)|不排日期',source) or not session.get('assistant_facts',{}).get('deadline')))
