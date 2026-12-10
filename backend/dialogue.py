"""User-owned conversation facts and bounded, answerable question cards."""
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import re

from fastapi import HTTPException
from .planner import today, uid
from . import study_time, question_options

FIELDS = {'subject', 'outcome', 'baseline', 'daily_budget', 'available_weekdays', 'deadline',
          'exam_year', 'enrollment_year', 'exam_subjects', 'framework', 'project_topic', 'weak_subjects', 'school',
          'start_date', 'buffer_percent', 'preferred_method', 'fixed_deadline', 'fixed_deadline_label'}
LABELS = dict(subject='学习方向', outcome='学习目标', baseline='学习基础', daily_budget='每日学习时间',
              available_weekdays='可学习日', deadline='本期范围', exam_year='参加考试年份',
              enrollment_year='入学年份', exam_subjects='考试科目', framework='技术框架',
              project_topic='项目主题', weak_subjects='薄弱科目', school='目标院校')
WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']


def question_field(text):
    if re.search(r'薄弱|最担心|需要加强', text): return 'weak_subjects'
    if re.search(r'基础|学过|复习过', text): return 'baseline'
    if re.search(r'年份|哪一年|哪年|20\d{2}.*(?:考试|入学)', text):
        return 'enrollment_year' if '入学' in text and not re.search(r'考试|考研', text) else 'exam_year'
    if re.search(r'每周|哪些天|星期|学习日', text): return 'available_weekdays'
    if re.search(r'每天|每日|多少分钟|投入多少时间', text): return 'daily_budget'
    if re.search(r'哪些科目|包含.*科目|考哪些', text): return 'exam_subjects'
    if re.search(r'框架|Flask|FastAPI', text, re.I): return 'framework'
    if re.search(r'项目.*(?:主题|功能)|主题.*项目',text): return 'project_topic'
    if re.search(r'院校|学校', text): return 'school'
    if re.search(r'期限|什么时候|哪段|哪一段|结束日期|本期.*(?:范围|安排)|180', text): return 'deadline'
    if re.search(r'成果|具体目标|达到什么', text): return 'outcome'
    if re.search(r'方向|学习什么|学会什么', text): return 'subject'
    return ''


def question_key(text):
    return 'question_'+hashlib.sha256(re.sub(r'\W','',text).encode()).hexdigest()[:16]


def last_questions(session):
    from .chat_context import goal_id
    assistant = next((m for m in reversed(session['messages']) if m['role']=='assistant' and not m.get('continues_questions') and ('active_goal_id' not in session or m.get('goal_id')==goal_id(session))), {})
    return question_options.for_session(session, assistant.get('questions', []))


def interactive_questions(raw_questions, facts, answers):
    """Normalize model-owned questions; special choices describe answers, not exam rules."""
    if not isinstance(raw_questions,list) or len(raw_questions)>64:
        raise ValueError('问题须为列表，单条回复最多包含64个问题')
    result=[];seen=set()
    other_labels={'其他','其它','自定义','自己填写','自行填写'}
    unsure_labels={'暂未确定','暂时未定','尚未确定','还没确定','不确定'}
    for raw in raw_questions:
        if not isinstance(raw,dict):raise ValueError('问题须为对象')
        text=raw.get('text');field=raw.get('field');labels=raw.get('options')
        if not isinstance(text,str) or not 1<=len(text.strip())<=1000:raise ValueError('问题文字须为1–1000字')
        if not isinstance(field,str) or not 1<=len(field.strip())<=100:raise ValueError('问题字段须为1–100字')
        field=field.strip()
        if type(raw.get('multiple')) is not bool:raise ValueError('须说明是否可以多选')
        for flag in ('allow_custom','allow_unsure','revisit'):
            if flag in raw and type(raw[flag]) is not bool:raise ValueError('问题选项配置须为布尔值')
        if field in seen:continue
        seen.add(field)
        known=facts.get(field,{})
        if not raw.get('revisit') and (field in answers or known.get('source')=='user'):continue
        if not isinstance(labels,list) or len(labels)>64 or any(not isinstance(v,str) or not 1<=len(v.strip())<=140 for v in labels):
            raise ValueError('候选答案须为1–140字的文字列表')
        labels=list(dict.fromkeys(v.strip() for v in labels))
        exclusive=raw.get('exclusive_options',[])
        if not isinstance(exclusive,list) or any(not isinstance(v,str) or v not in labels for v in exclusive):raise ValueError('互斥选项须来自候选答案')
        options=[];allow_custom=raw.get('allow_custom',True)
        for label in labels:
            kind='other' if label in other_labels else 'undecided' if label in unsure_labels else 'choice'
            if kind=='other' and not allow_custom:continue
            options.append(dict(id=uid(),label=label,kind=kind,exclusive=kind=='undecided' or label in exclusive))
        if raw.get('allow_unsure') and not any(o['kind']=='undecided' for o in options):
            options.append(dict(id=uid(),label='暂未确定',kind='undecided',exclusive=True))
        if options and allow_custom and not any(o['kind']=='other' for o in options):
            options.append(dict(id=uid(),label='其他',kind='other',exclusive=False))
        result.append(question_options.normalize(dict(id=uid(),field=field,text=text.strip(),type='multiple' if options and raw['multiple'] else 'single' if options else 'text',options=options,allow_custom=True,revisit=raw.get('revisit',False))))
    return result


def resolve_card_answers(session, answers):
    """Validate current IDs and render a canonical user message before queueing anything."""
    questions=last_questions(session);by_id={q['id']:q for q in questions};chosen={}
    if not answers:
        if not questions:raise HTTPException(409,'当前没有可以跳过的问题')
        return [],'先跳过，继续'
    for answer in answers:
        qid=answer['question_id']
        if qid not in by_id:raise HTTPException(409,'问题已变化，请回答当前问题')
        if qid in chosen:raise HTTPException(422,'同一个问题不能重复提交')
        q=by_id[qid];ids=answer.get('option_ids',[]);custom=answer.get('custom_text','').strip();options={o['id']:o for o in q['options']}
        if len(ids)!=len(set(ids)) or any(i not in options for i in ids):raise HTTPException(422,'请选择当前问题提供的有效选项')
        if q['type']!='multiple' and len(ids)>1:raise HTTPException(422,'这道问题只能选择一个选项')
        selected=[o for o in q['options'] if o['id'] in ids]
        if any(o.get('exclusive') or o.get('kind')=='undecided' for o in selected) and len(ids)>1:raise HTTPException(422,'互斥选项不能与其他答案一起选择')
        if not selected and not custom:raise HTTPException(422,'空白答案不能提交')
        labels=[o['label'] for o in selected]
        if custom:labels.append(custom)
        undecided=any(o.get('kind')=='undecided' for o in selected) or (
            all(o.get('kind')=='other' for o in selected) and (not custom or re.fullmatch(r'(?:暂时?|还)?(?:不确定|未定|没定|没想好|不知道)|先跳过',custom)))
        chosen[qid]=dict(question=q,option_ids=[o['id'] for o in selected],custom_text=custom,labels=labels,status='undecided' if undecided else 'answered')
    ordered=[chosen[q['id']] for q in questions if q['id'] in chosen]
    text='\n'.join(a['question']['text']+'：'+'、'.join(a['labels']) for a in ordered)
    return ordered,text


def card_memory(session, resolved, mid):
    from .chat_plan_request import followup_question
    memory=deepcopy(session.get('question_answers',{}))
    for a in resolved:
        q=a['question'];values=[o['label'] for o in q['options'] if o['id'] in a['option_ids'] and o.get('kind')!='other']
        if not values and followup_question(a['custom_text']):continue
        if a['custom_text']:values.append(a['custom_text'])
        memory[q['field']]=dict(value=values if q['type']=='multiple' else '、'.join(values),status=a['status'],resolved=False,question=q['text'],evidence=q['text']+'：'+'、'.join(a['labels']),message_id=mid)
    return memory


def resolve_answer(session, answer):
    question = next((q for q in last_questions(session) if q['id']==answer['question_id']), None)
    if not question: raise HTTPException(409, '问题已变化，请刷新后回答当前问题')
    context=prepare(session)
    if answered(question['field'],context) and not (question.get('revisit') and clarification_pending(question['field'],context)):
        raise HTTPException(409,'这项信息已更新，请在当前对话继续补充')
    options = {o['id']: o['label'] for o in question['options']}
    chosen = answer['option_ids']
    if not chosen or len(set(chosen))!=len(chosen) or any(key not in options for key in chosen):
        raise HTTPException(422, '请选择当前问题提供的有效选项')
    if (question['type']!='multiple' or confirmation_options(question['options'])) and len(chosen)!=1:
        raise HTTPException(422, '这道问题只能选择一个选项')
    # Canonical ordering makes the human message and idempotent request unambiguous.
    labels = [o['label'] for o in question['options'] if o['id'] in chosen]
    return question, labels, question['text']+'：'+'、'.join(labels)


def minutes(text):
    item=study_time.extract(text)
    if item and item['kind']=='value' and not item['delta'] and 1<=item['value']<=1440: return item['value']


def horizon_end(text,start):
    """A requested duration is not an exam year or an invented exam date."""
    import calendar
    match=re.search(r'('+study_time.NUMBER+r')\s*(年|个月|月|周|天)',text)
    if not match: return None
    value=study_time.number(match[1])
    if value!=int(value) or value<=0: return None
    value=int(value);unit=match[2]
    if unit=='年' and value>=100: return None
    try:
        if unit in ('天','周'): return start+timedelta(days=value*(7 if unit=='周' else 1)-1)
        offset=value*(12 if unit=='年' else 1);month=start.year*12+start.month-1+offset
        end=date(month//12,month%12+1,min(start.day,calendar.monthrange(month//12,month%12+1)[1]))
        return end-timedelta(days=1)
    except (ValueError,OverflowError): return None


def confirmation_options(options):
    labels=[o['label'] if isinstance(o,dict) else o for o in options]
    return len(labels)>=2 and all(isinstance(s,str) and re.match(r'^(?:是|对|没错|确认|不是|不对|否|不确定|还没|暂不)',s) for s in labels)


def subjects(text):
    return list(dict.fromkeys(re.findall(r'数学[一二三]|英语[一二]|政治|(?<!\d)408(?!\d)',text)))


def weekdays(text):
    result = set()
    for index, name in enumerate(WEEKDAYS, 1):
        if name in text or (index==7 and '周天' in text): result.add(index)
    if '工作日' in text and not re.search(r'工作日[^，。；;]{0,5}(?:不|没空|没时间)', text): result.update(range(1,6))
    if '周末' in text and not re.search(r'周末[^，。；;]{0,5}(?:不|没空|没时间)', text): result.update([6,7])
    if any(word in text for word in ('每天都', '每天可以', '每天学习', '每天有', '每日都')): result.update(range(1,8))
    names = '一二三四五六日'
    for first,last in re.findall(r'(?:周|星期)([一二三四五六日])\s*(?:到|至|[-–])\s*(?:周|星期)?([一二三四五六日])',text):
        start,end=names.index(first)+1,names.index(last)+1
        result.update(range(start,end+1) if start<=end else [*range(start,8),*range(1,end+1)])
    for index,name in enumerate(WEEKDAYS,1):
        if re.search(name+r'[^，。；;]{0,4}(?:不能|没空|没时间|不学|不行)',text): result.discard(index)
    return sorted(result)


def is_exam(session, text=''):
    return bool(re.search(r'考研|考试|备考|考公|11408', str(session['summary'].get('subject',''))+text))


def prepare(session, content='', mid=None, answer=None):
    summary = deepcopy(session['summary']); sources = dict(session['sources'])
    memory = deepcopy(session.get('memory') or {'facts': {}, 'cursor': 0})
    facts = memory['facts']; fresh = not session.get('memory')
    seeded = set()
    # Older versions mistook selections of weak subjects for confirmed exam subjects.
    exam_fact=facts.get('exam_subjects',{})
    if exam_fact.get('message_id'):
        origin=next((m for m in session['messages'] if m.get('client_message_id')==exam_fact['message_id']),{})
        qid=(origin.get('answer') or {}).get('question_id')
        original_question=next((q for m in session['messages'] for q in m.get('questions',[]) if q['id']==qid),{})
        if qid and original_question and original_question['field']!='exam_subjects': facts.pop('exam_subjects',None)
    # Old sessions have no memory. Preserve recorded/manual fields without rewriting history.
    for key in ('subject','outcome','baseline','daily_budget','available_weekdays','deadline','start_date','buffer_percent','preferred_method','fixed_deadline','fixed_deadline_label'):
        if key not in facts and sources.get(key, 'default')!='default' and summary.get(key):
            facts[key] = dict(value=deepcopy(summary[key]), source='user' if sources[key]=='user' else 'recorded', evidence='已有目标摘要')
            seeded.add(key)

    def remember(key, value, evidence, message_id):
        if value in (None, '', []): return
        custom = [key for key in facts if key.startswith('question_')]
        if key.startswith('question_') and key not in facts and len(custom)>=20: facts.pop(custom[0])
        facts[key] = dict(value=value, source='user', evidence=evidence[:300], message_id=message_id)
        if key in summary:
            summary[key] = deepcopy(value); sources[key] = 'user'

    entries = session['messages'][max(0, memory.get('cursor',0)):]
    if not any(m.get('client_message_id')==mid for m in entries) and content:
        entries = [*entries, dict(role='user', content=content, client_message_id=mid, answer=answer)]
    known_context=dict(summary=summary,sources=sources,memory=memory)
    pending_fields = [q['field'] for q in last_questions(session) if not answered(q['field'],known_context)]
    for message in entries:
        if message['role']!='user' or message.get('delivery_status')=='cancelled': continue
        text = message['content']; message_id = message.get('client_message_id')
        selected = message.get('answer')
        target, labels = '', []
        if selected:
            # Find the original, persisted question, also when recovering an older failed turn.
            q = next((q for m in session['messages'] if m['role']=='assistant' for q in m.get('questions',[]) if q['id']==selected['question_id']), None)
            if q:
                target = q['field']; labels = [o['label'] for o in q['options'] if o['id'] in selected['option_ids']]
                value = labels if q['type']=='multiple' else (labels[0] if labels else '')
                if target in ('baseline','outcome','subject','framework','project_topic','weak_subjects','school'):
                    remember(target, '、'.join(value) if isinstance(value,list) else value, text, message_id)
                elif target=='exam_subjects':
                    if confirmation_options(q['options']):
                        if len(labels)==1 and re.match(r'^(?:是|对|没错|确认)',labels[0]):
                            remember(target,subjects(q['text']),text,message_id)
                    else: remember(target, labels, text, message_id)
                elif target.startswith('question_'): remember(target,value,text,message_id)
                text = '、'.join(labels)
        # An explicit exam year does not imply an official exam day or an enrollment year.
        enrollment = re.findall(r'(20\d{2})\s*年?\s*入学', text)
        if target=='enrollment_year': enrollment=re.findall(r'20\d{2}',text)
        if enrollment: remember('enrollment_year', int(enrollment[-1]), text, message_id)
        year_matches = list(re.finditer(r'(20\d{2})\s*年?\s*(?:\d{1,2}\s*月\s*)?(?:的|参加|参加的|年底|年末|年的)?\s*(?:\d{3,5}\s*)?(?:考试|考研|统考)', text))
        years = []
        for match in year_matches:
            if re.search(r'(?:不是|并非|不在|不考|非)\s*$',text[max(0,match.start()-5):match.start()]):
                if facts.get('exam_year',{}).get('value')==int(match[1]): facts.pop('exam_year',None)
            else: years.append(match[1])
        if target=='exam_year': years=re.findall(r'20\d{2}',text)
        if not years:
            years = re.findall(r'(?:考试年份|参加考试的年份|考试时间)[^\d，。；]{0,8}(20\d{2})', text)
        if not years and not enrollment and is_exam(session,text) and (re.fullmatch(r'\s*20\d{2}\s*年?\s*',text) or re.search(r'(?:改成|改为|换成)\s*20\d{2}',text)):
            years = re.findall(r'20\d{2}', text)
        if years: remember('exam_year', int(years[-1]), text, message_id)
        if re.search(r'(?:考试年份|哪年考试|哪一年考试).{0,5}(?:未定|没确定|没决定)', text): facts.pop('exam_year',None)
        if is_exam(session,text) and (not selected or target=='exam_subjects') and not re.search(r'薄弱|需要补|最需要|不擅长',text):
            named = subjects(text)
            if len(named)>1: remember('exam_subjects', named, text, message_id)
        # For legacy sessions, the user's latest manually edited summary wins for core fields.
        def can_update(key): return message_id==mid or not fresh or key not in seeded
        if target!='baseline' and can_update('baseline') and not re.search(r'不是零基础|并非零基础',text):
            match = re.search(r'零基础|完全没学过|没学过|学过[^，。；;\n]{0,35}|有基础[^，。；;\n]{0,20}', text)
            if match: remember('baseline', match[0], text, message_id)
        if can_update('available_weekdays'):
            value = weekdays('、'.join(labels) if target=='available_weekdays' else text)
            if value: remember('available_weekdays',value,text,message_id)
        if target=='deadline' or (not selected and re.search(r'规划|计划|安排|未来|接下来|为期|周期',text)):
            start=max(today(),date.fromisoformat(summary['start_date']))
            finish=horizon_end('、'.join(labels) if target=='deadline' else text,start)
            if finish:
                if start.isoformat()!=summary['start_date']:
                    remember('start_date',start.isoformat(),text,message_id)
                remember('deadline',finish.isoformat(),text,message_id)
        if not selected and len(pending_fields)==1 and pending_fields[0].startswith('question_') and len(text)<=300:
            remember(pending_fields[0],text,text,message_id)
    details = deepcopy(session.get('details') or {})
    if 'exam_year' not in facts: details.pop('exam_year',None)
    context=study_time.prepare(session,dict(summary=summary,sources=sources,details=details,memory=memory),entries,mid,fresh,seeded)
    memory['cursor'] = len(session['messages'])
    return context


def answered(field, context):
    if field=='daily_budget' and study_time.pending(context['memory']): return False
    if field in context['memory']['facts']: return True
    value = context['summary'].get(field)
    return bool(value) and context['sources'].get(field,'default')!='default'


def period_pending(context):
    fields=context['summary'];start=date.fromisoformat(fields['start_date']);end=date.fromisoformat(fields['deadline'])
    return start<today() or end<start or bool(fields.get('fixed_deadline') and fields['deadline']>fields['fixed_deadline'])


def clarification_pending(field, context):
    return period_pending(context) if field=='deadline' else bool(field=='daily_budget' and study_time.pending(context['memory']))


def fallback_options(field):
    return dict(baseline=['完全没学过','学过部分内容','已经系统学习过一轮'],
                daily_budget=['30分钟','60分钟','100分钟','240分钟','480分钟'],
                available_weekdays=WEEKDAYS,
                deadline=['先安排30天','先安排60天','先安排90天','规划1年','规划3年'],
                exam_year=[f'{today().year}年参加考试',f'{today().year+1}年参加考试',f'{today().year+2}年参加考试']).get(field,[])


def make_questions(raw_questions, reply, context, fallback):
    # Legacy model responses may still embed questions in reply. Split before filtering.
    intro, embedded, fragment = [], [], ''
    for chunk in re.split(r'(?<=[。！？!?\n])', reply):
        fragment += chunk
        if re.search(r'[？?]\s*$', fragment): embedded.append(fragment.strip()); fragment=''
        elif re.search(r'[。！!\n]\s*$', fragment): intro.append(fragment.strip()); fragment=''
    if fragment.strip(): intro.append(fragment.strip())
    candidates = list(raw_questions) if isinstance(raw_questions,list) else []
    candidates = embedded + candidates
    result, seen = [], set()

    def add(raw):
        if isinstance(raw,str): raw={'text':raw}
        if not isinstance(raw,dict): return
        text = raw.get('text',raw.get('question',''))
        if not isinstance(text,str) or not text.strip(): return
        text = text.strip()[:300]
        field = raw.get('field') if raw.get('field') in FIELDS else question_field(text)
        inferred = question_field(text)
        if not study_time.question_consistent(text,field,context): return
        if re.search(r'哪年|哪一年|20\d{2}.*(?:是指|还是|指的是)',text) and inferred=='exam_year': field='exam_year'
        if field=='available_weekdays' and not text.startswith('请再确认') and re.search(r'每天|每日|分钟',text):
            if answered(field,context) and not answered('daily_budget',context):
                field='daily_budget';text='每天大约能投入多少分钟？'
            elif not answered(field,context): text='每周哪些天可以学习？'
        # A recorded default period is not a substitute for clarifying an invalid long-term window.
        needs_review = clarification_pending(field,context)
        if field and answered(field,context) and not needs_review: return
        field = field or question_key(text)
        if answered(field,context) and not needs_review: return
        key = field
        if key in seen or len(result)>=2: return
        seen.add(key)
        options = []
        raw_options = raw.get('options',[])
        if isinstance(raw_options,list):
            for value in raw_options[:8]:
                label = value.get('label') if isinstance(value,dict) else value
                if not isinstance(label,str) or not label.strip() or len(label)>80: continue
                label = label.strip()
                if re.fullmatch(r'其他|其它|自定义|自己输入|自行填写',label): continue
                if field=='daily_budget' and minutes(label) is None: continue
                if field=='available_weekdays' and len(weekdays(label))!=1: continue
                if field in ('exam_year','enrollment_year') and len(re.findall(r'20\d{2}',label))!=1: continue
                if label not in [o['label'] for o in options]: options.append(dict(id=uid(),label=label))
        if len(options)<2:
            options = [dict(id=uid(),label=label) for label in fallback_options(field)]
        kind = raw.get('type') if raw.get('type') in ('single','multiple','text') else ('multiple' if field in ('available_weekdays','exam_subjects','weak_subjects') else 'single')
        if field not in ('available_weekdays','exam_subjects','weak_subjects'): kind='single'
        if options and kind=='text': kind='single'
        if confirmation_options(options): kind='single'
        elif field=='available_weekdays': kind='multiple'
        if not options: kind='text'
        result.append(question_options.normalize(dict(id=uid(),field=field,text=text,type=kind,options=options[:7],revisit=needs_review)))

    for raw in candidates: add(raw)
    # A duplicate question must not leave the turn stuck: advance to remaining information.
    for raw in fallback:
        if len(result)>=2: break
        add(raw)
    year = context['memory']['facts'].get('exam_year',{}).get('value')
    if year:
        kept = []
        for part in intro:
            unsure = re.search(r'年份.{0,15}(?:核对|确认|确定)|(?:核对|确认).{0,12}年份',part)
            wrong = re.search(r'(20\d{2})\s*年?\s*(?:参加)?考试',part)
            if unsure or wrong and int(wrong[1])!=year: continue
            kept.append(part)
        if len(kept)!=len(intro): kept.insert(0,f'已记下：{year}年参加考试。')
        intro = kept
    return '\n'.join(part for part in intro if part), result


def sync_summary(session):
    if not session.get('memory'): return
    for key,value in session['summary'].items():
        if value not in (None,'',[]): session['memory']['facts'][key] = dict(value=deepcopy(value),source='user',evidence='用户确认的目标摘要')
        else: session['memory']['facts'].pop(key,None)
    session['memory']['cursor'] = len(session['messages'])
    session['memory'].setdefault('clarifications',{}).pop('daily_budget',None)
    (session.get('details') or {}).pop('study_time_request',None)
    session['memory']['study_time_version']=1
    # Manual confirmation resolves old clarification cards without reopening them in the UI.
    for question in last_questions(session):
        question['revisit']=False
