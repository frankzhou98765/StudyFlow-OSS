"""Resolve study-time answers before the model; acknowledgements use saved values."""
from decimal import Decimal
import re

MINUTES_MIN, MINUTES_MAX = 1, 1440
NUMBER = r'(?:\d+(?:\.\d+)?|半|[零〇一二两三四五六七八九十百千]+)'
DURATION = re.compile(r'(?<![\dA-Za-z_.])(-?'+NUMBER+r')\s*(?:个)?\s*(半)?\s*(分钟|小时半|小时|[hH])(?![a-zA-Z])')
DAILY = re.compile(r'每天|每日|每个?工作日|每日预算|每天预算|每日时长')
OTHER_TIME = re.compile(r'番茄钟|专注|休息|一轮|每次|本次|这次|单次|这个任务|视频|通勤|会议|讲解')


def number(text):
    if text == '半': return Decimal('0.5')
    if text.lstrip('-')[0].isdigit(): return Decimal(text)
    digits = dict(zip('零〇一二两三四五六七八九', [0,0,1,2,2,3,4,5,6,7,8,9]))
    total, current = 0, 0
    for char in text:
        if char in digits: current = digits[char]
        else:
            total += (current or 1)*{'十':10,'百':100,'千':1000}[char]
            current = 0
    return Decimal(total+current)


def extract(text, allow_bare=False):
    """Return an unbounded observation, not a silently clamped valid budget."""
    if re.search(r'\d+\s*[-–—~～到至]\s*\d+\s*(?:分钟|小时)',text):
        return dict(kind='ambiguous',text=text[:300])
    values = []
    for match in DURATION.finditer(text):
        value = number(match[1])+(Decimal('.5') if match[2] else 0)
        if match[3] in ('小时','小时半','h','H'):
            value = value*60+(30 if match[3]=='小时半' else 0)
        prefix = text[max(0,match.start()-12):match.start()]
        if re.search(r'不是|不要|不按|并非', prefix) and not re.search(r'改成|改为|而是|实际|调整为',prefix): continue
        values.append((value, match.start(), match.end()))
    tail=re.search(r'(?:改成|改为|调整为|换成|而是|实际是|还是)\s*(?:每天|每日)?\s*('+NUMBER+r')\s*[。！!]?\s*$',text)
    if tail and (values or allow_bare or DAILY.search(text)) and not re.search(r'考试|入学|日期|年份|科目|得分',text[max(0,tail.start()-8):tail.start()]):
        values.append((number(tail[1]),tail.start(1),tail.end(1)))
    if not values and allow_bare:
        match = re.fullmatch(r'\s*(?:(?:改成|改为|调整为|换成|就|实际是|是)\s*)?('+NUMBER+r')\s*[。！!]?\s*',text)
        if match: values = [(number(match[1]), match.start(), match.end())]
    if not values: return None
    if re.search(r'每周|每星期|一周|本周',text) and not DAILY.search(text):
        return dict(kind='weekly',text=text[:300])
    # Multiple budgets or learning-time components need a single daily total first.
    if len(values)>1:
        corrections=[v for v in values if re.search(r'改成|改为|调整为|换成|而是|实际|还是',text[max(0,v[1]-12):v[1]])]
        if not corrections: return dict(kind='ambiguous',text=text[:300])
        values = [corrections[-1]]
    value, start, _ = values[-1]
    if re.search(r'[?？]|够不够|够吗|可以吗|合适吗|是否|假设|如果|比如|例如',text):
        return dict(kind='discussion',text=text[:300])
    prefix=text[max(0,start-12):start]
    delta = 0
    if re.search(r'(?:增加|再加|多学|多出|减少|减去|少学)\s*$',prefix):
        delta=-1 if re.search(r'减少|减去|少学',prefix) else 1
    if value != value.to_integral_value(): return dict(kind='ambiguous',text=text[:300])
    return dict(kind='value',value=int(value),delta=delta,text=text[:300])


def pending(memory):
    return (memory.get('clarifications') or {}).get('daily_budget')


def question(text='请再确认本期每天实际要安排多少分钟（支持 1–1440 分钟）？'):
    return dict(field='daily_budget',text=text)


def observe(text, prompt, known, clarification, selected=False):
    asks = any(q.get('field')=='daily_budget' for q in prompt.get('questions',[]))
    prompt_text=prompt.get('content','')
    if not prompt.get('questions'):
        asks = asks or bool(re.search(r'(每天|每日|工作日).*(多少|投入|安排|核对|确认|预算|分钟|小时)',prompt_text))
    if not selected and OTHER_TIME.search(text) and not DAILY.search(text): return None
    if not (selected or known or clarification or asks or DAILY.search(text)): return None
    competing=any(q.get('field') in ('exam_year','enrollment_year','deadline') for q in prompt.get('questions',[]))
    explicit_correction=known and bool(re.match(r'\s*(?:改成|改为|调整为|换成)',text))
    allow_bare=selected or bool(clarification) or (not competing and bool(asks or explicit_correction))
    if competing and re.fullmatch(r'\s*20\d{2}\s*年?\s*',text): allow_bare=False
    return extract(text, allow_bare=allow_bare)


def prepare(session, context, entries, mid, fresh, seeded):
    fields,sources,memory=context['summary'],context['sources'],context['memory']
    facts=memory['facts']; before=session['summary']['daily_budget']
    clarification=memory.setdefault('clarifications',{})
    old=facts.get('daily_budget',{})
    evidence=extract(old.get('evidence',''),allow_bare=True)
    # Repair only demonstrably inconsistent legacy evidence, never a manual summary.
    repair=not memory.get('study_time_version') and old.get('source')=='user' and evidence and (
        evidence['kind']!='value' or evidence['value']!=old.get('value') or not MINUTES_MIN<=evidence['value']<=MINUTES_MAX)
    if repair:
        facts.pop('daily_budget',None);fields['daily_budget']=60;sources['daily_budget']='default'
        clarification.pop('daily_budget',None)
        entries=list(session['messages'])+[m for m in entries if m not in session['messages']]
    memory['study_time_version']=1
    prompts={};questions={};previous={}
    for message in session['messages']:
        prompts[id(message)]=previous
        if message['role']=='assistant':
            previous=message
            questions.update({q['id']:q for q in message.get('questions',[])})
    observation=None
    for message in entries:
        if message['role']!='user' or message.get('delivery_status')=='cancelled': continue
        message_id=message.get('client_message_id')
        if fresh and 'daily_budget' in seeded and message_id!=mid and not repair: continue
        answer=message.get('answer'); selected=False;text=message['content']
        if answer:
            q=questions.get(answer['question_id'])
            if not q or q['field']!='daily_budget': continue
            text='、'.join(o['label'] for o in q['options'] if o['id'] in answer['option_ids']);selected=True
        known='daily_budget' in facts or sources.get('daily_budget','default')!='default'
        item=observe(text,prompts.get(id(message),previous),known,pending(memory),selected)
        if not item: continue
        if item['kind']=='value' and item['delta']:
            if known: item['value']=fields['daily_budget']+item['delta']*item['value']
            else: item['kind']='ambiguous'
        if item['kind']=='value' and not MINUTES_MIN<=item['value']<=MINUTES_MAX: item['kind']='out_of_range'
        observation={**item,'before':before,'message_id':message_id}
        if item['kind']=='value':
            fields['daily_budget']=item['value'];sources['daily_budget']='user'
            facts['daily_budget']=dict(value=item['value'],source='user',evidence=text[:300],message_id=message_id)
            clarification.pop('daily_budget',None)
            context['details'].pop('study_time_request',None)
        else:
            clarification['daily_budget']={**item,'message_id':message_id}
            details=context['details']
            if 'study_time_request' in details or len(details)<20: details['study_time_request']=text[:300]
    context['study_time']=dict(observation=observation,before=before,recovered=bool(repair))
    return context


def guard_model(context, supplied, reply):
    """A model field/evidence pair cannot overwrite deterministic duration parsing."""
    state=context.setdefault('study_time',dict(observation=None,before=context['summary']['daily_budget']))
    if 'daily_budget' in supplied and supplied['daily_budget']!=context['summary']['daily_budget']:
        state['model_conflict']=True
        if not state.get('observation') and context['sources'].get('daily_budget','default')=='default':
            context['memory'].setdefault('clarifications',{})['daily_budget']=dict(kind='model_output',text='每日学习时间尚未明确')
    if re.search(r'(每天|每日|工作日|时长|预算).*(\d|分钟|小时)',reply): state['model_time_claim']=True


def question_consistent(text,field,context):
    """Do not let a follow-up question assert a different daily budget either."""
    if field=='daily_budget' or not DAILY.search(text): return True
    if re.search(r'支持|上限|范围',text): return True
    for match in DURATION.finditer(text):
        if match[1]=='240' and re.search(r'15\s*[-–—至到]\s*$',text[:match.start()]): continue
        if not DAILY.search(text[max(0,match.start()-20):match.start()]): continue
        value=number(match[1])+(Decimal('.5') if match[2] else 0)
        if match[3] in ('小时','小时半','h','H'): value=value*60+(30 if match[3]=='小时半' else 0)
        if value!=context['summary']['daily_budget']: return False
    return True


def acknowledgement(intro, context):
    state=context.get('study_time') or {};item=state.get('observation');issue=pending(context['memory'])
    value=context['summary']['daily_budget'];known=context['sources'].get('daily_budget','default')!='default'
    if not (item or issue or state.get('model_conflict') or state.get('model_time_claim')): return intro
    # Keep other acknowledgements, but never mix an unchecked time claim with saved state.
    other=[s.strip() for s in re.split(r'(?<=[。！!\n])',intro) if s.strip() and not re.search(r'\d|每天|每日|工作日|分钟|小时|时长|预算|时间',s)]
    if issue:
        reason=issue['kind']
        if reason=='out_of_range': note=f"你提出每天 {issue['value']} 分钟，超出当前支持的 1–1440 分钟，本次预算修改尚未生效。"
        elif reason=='weekly': note='已保留你的每周总时长，需要先确认本期的统一每日预算。'
        elif reason=='discussion': note='这轮先讨论时间是否合适，每日预算尚未按这个假设修改。'
        elif reason=='model_output': note='每日学习时间还需要你确认。'
        else: note='你的时间安排包含不同口径，需要先确认本期的统一每日预算。'
        note+=f'当前已记录每天 {value} 分钟。' if known else '本期每日预算仍待确认。'
    elif item:
        before=state.get('before',value)
        note=f'已把每日学习时间从 {before} 分钟改为 {value} 分钟。' if before!=value and known else f'已记录：每天 {value} 分钟。'
    else:
        note=f'当前记录为每天 {value} 分钟，本轮未修改这项安排。' if known else '每日学习时间还需要你确认。'
    return '\n'.join([*other,note])
