"""Sparse edits of session-owned previews; never infer new neighbour relations."""
from copy import deepcopy
from datetime import date,timedelta
import re
from pydantic import Field,StrictInt
from .contracts import StrictModel
from . import chat_context,explicit_dates,learning_proposals as plans,study_time,workflow
from .planner import today


class Fields(StrictModel):
    content:str|None=Field(default=None,min_length=4)
    minutes:StrictInt|None=Field(default=None,ge=1)


class Change(StrictModel):
    date:date
    module:StrictInt|None
    plan_item_id:str|None=None
    target_quote:str=Field(min_length=1)
    fields:Fields


class Revision(StrictModel):
    proposal_id:str
    expected_revision:StrictInt=Field(ge=1)
    changes:list[Change]=Field(min_length=1)


class ScopedRevisionRequired(ValueError):pass


def belongs(session,record):
    gid=chat_context.goal_id(session)
    if record.get('target_goal_id') is not None:return record['target_goal_id']==gid
    if record.get('goal_id'):return record['goal_id']==gid
    if gid is None:return True
    # An explicitly independent, unsaved new plan may be discussed while an
    # existing goal is selected. Its actual delivery message owns that context.
    return any(m.get('learning_proposal_id')==record['id'] and m.get('goal_id')==gid for m in session.get('messages',[]))


DRAFT_NOUN = r'(?:份|个|张)(?=(?:预览|草案|方案|草稿|为准|[的改。，；！\s]|$))|版|稿|次(?:给我|给出|看到|展示|生成|发来|的)?(?:预览|草案|方案|草稿)'
DRAFT_ORDER = re.compile(
    r'(?:(?P<reverse>倒数)?第(?P<number>\d{1,4}|[一二两三四五六七八九十百]+)(?:' + DRAFT_NOUN + r')'
    r'|(?P<relative>最初|最早|最先|一开始|最新|最近|最后|中间)(?:的|那|一|的那|给我的)*'
    r'(?:一?版|一?份|一?稿|草案|草稿|方案|预览)|(?P<first>初稿|首稿))')
NAMED_DRAFT = re.compile(r'(?:标题(?:是|为|叫)?|名为|叫作|写着|含有|包含)\s*[“「‘"]([^”」’"\n]+)[”」’"]')
REF_NEGATION = re.compile(r'(?:不要|不以|不用|不是|并非|别|排除|放弃)(?:再|以|按|用|基于|采用|沿用|选|取|从|我|的)*$')


def user_source(session, content):
    """Resolve the user's reference in visible order before the model reads or edits a draft."""
    records = [p for p in session.get('learning_proposals', []) if belongs(session, p)]
    if not records:
        return {}
    ids = [p['id'] for p in records]
    chosen, excluded = set(), set()
    has_positive = False
    for clause in re.split(r'[，,。；;！？!?\n]|而是|但(?:是)?', content):
        for pattern in (DRAFT_ORDER, NAMED_DRAFT):
            for match in pattern.finditer(clause):
                if pattern is NAMED_DRAFT:
                    if not re.search(r'预览|草案|方案|草稿|底稿|那份|那版|为准', clause):
                        continue
                    phrase = match[1]
                    matches = {p['id'] for p in records if phrase in p['data']['goal']['title']
                               or any(phrase in (b.get('content') or '') or phrase in (b.get('topic') or '')
                                      for day in p['data'].get('days', []) for b in day.get('blocks', []))}
                else:
                    number, relative = match['number'], match['relative']
                    if number:
                        ordinal = int(study_time.number(number))
                        position = len(ids) - ordinal if match['reverse'] else ordinal - 1
                    elif relative == '中间':
                        position = len(ids) // 2 if len(ids) % 2 else -1
                    elif relative in ('最新', '最近', '最后'):
                        position = len(ids) - 1
                    else:
                        position = 0
                    matches = {ids[position]} if 0 <= position < len(ids) else set()
                if REF_NEGATION.search(clause[:match.start()]):
                    excluded.update(matches)
                else:
                    has_positive = True
                    chosen.update(matches)
    if not has_positive and not excluded:
        return {}
    remaining = (chosen if has_positive else set(ids)) - excluded
    if len(remaining) == 1:
        return {'proposal_id': remaining.pop()}
    return {'clarification': '请先向用户确认指哪份已展示的草案，可询问预览顺序或标题。'}


def source(session,pid,revision,content_hash=None):
    record=next((p for p in session.get('learning_proposals',[]) if p['id']==pid),None)
    if not record or not belongs(session,record) or record.get('goal_id'):
        raise ValueError('原草案不属于当前对话目标；正式任务请读取反馈并走正式局部调整')
    if record['status']!='draft' or record['revision']!=revision:
        raise ValueError('原草案已保存或修订，请重新读取后明确本次修改')
    if content_hash is not None and workflow.digest(record['data'])!=content_hash:
        raise ValueError('原草案内容已变化，请重新读取后修改')
    return record


def local_request(session,content):
    # This protects a local preview edit, not general action routing. Date/route
    # edits retain their existing full-preview path.
    narrow=LOCAL_ACTION.search(content) or weekday_change(content)
    if not narrow and PRESERVE_OTHERS.search(content):
        records=[p for p in session.get('learning_proposals',[]) if p['status']=='draft' and belongs(session,p) and p.get('data')]
        reference=user_source(session,content)
        if reference.get('proposal_id'):records=[p for p in records if p['id']==reference['proposal_id']]
        narrow=any(referenced_dates(content,cells(p['data'])) or any(block.get('topic') and block['topic'] in content for _,_,block in cells(p['data'])) for p in records)
    date_edit=re.search(r'(?:只|仅)(?:修改|改|调整|更正).{0,4}(?:日期|起点|截止|星期|排期)|(?:移|挪|改)到|日期.{0,4}(?:改|调整)',content)
    condition_edit=re.search(r'(?:只|仅)(?:(?:把|将)\s*)?(?:修改|改|调整|更正)?(?:每天|每日|每周|预算|可学|目标|期限)',content)
    return bool(narrow and not date_edit and not condition_edit and any(p['status']=='draft' and belongs(session,p) and not p.get('goal_id') for p in session.get('learning_proposals',[])))


def cells(data):
    first=date.fromisoformat(data['window_start'])
    return [(str(first+timedelta(days=d.day)),b.module,b.model_dump(mode='json'))
            for d,blocks in plans.expanded(plans.window_value(data)) for b in blocks]

def weekday_change(text):
    if explicit_dates.values(text) or re.search(r'第.{1,3}周|本周|这周|下周|下个周末|这个周末|\d+月\s*\d+',text):return set()
    if not re.search(r'(?:少|多)排|排.{0,4}(?:少|多|轻|轻松)|减轻|减量|简化|减少|缩短',text):return set()
    if re.search(r'不要(?:减|少|多|简化)|不用(?:减|少|多)|不改|保持原样',text):return set()
    days=set()
    if '周末' in text:days.update((6,7))
    if '工作日' in text:days.update(range(1,6))
    for day in re.findall(r'(?:周|星期)([一二三四五六日天])',text):
        days.add(7 if day=='天' else '一二三四五六日'.index(day)+1)
    return days


def referenced_dates(quote,rows):
    dated=set(explicit_dates.values(quote))
    for stamp,_,_ in rows:
        day=date.fromisoformat(stamp)
        if (re.search(rf'(?<!\d){day.month}月\s*{day.day}(?:日|号|(?=的))',quote)
                or re.search(rf'(?<![\d-]){day.month}/{day.day}(?!\d)',quote)
                or '今天' in quote and day==today()):dated.add(stamp)
    return dated


def matches(quote,data,rows=None):
    """A quoted date/item must identify one real cell, never a guessed sibling."""
    rows=cells(data) if rows is None else rows;dated=referenced_dates(quote,rows)
    selected=[r for r in rows if r[0] in dated] if dated else rows
    named=[r for r in selected if any(r[2].get(k) and r[2][k] in quote for k in ('topic','subject','content'))]
    if named:selected=named
    else:
        modules=[r for r in selected if r[1] is not None and data['modules'][r[1]]['name'] in quote]
        if modules:selected=modules
        elif not dated:
            selected=[r for r in selected if len(quote.strip())>=4 and quote.strip() in r[2]['content']]
    return [(stamp,module,b.get('plan_item_id') or '') for stamp,module,b in selected]


FIELD_TERMS=dict(content=r'内容|正文|例子|题目|题干|表述|说明|自检|核对|检查|验收|步骤|标准|动作',minutes=r'分钟|时长|预计投入|后续投入|预计时间')
ACTION_WORDS=r'修改|改写|调整|替换|缩小|简化|减少|缩短|更正|改|换|补充|更新|写清楚|说清楚|讲清楚|列明|细化|明确|完善|补齐|补全'
ACTION=re.compile(ACTION_WORDS)
NEGATIVE=re.compile(r'(?:不是|并非|没有|不要|不允许|不准|无需|不必|不能|禁止|别|勿|不)(?:说|要|想|请|希望|要求|需要|让|你|您|再|去|做|进行)*\s*$')
LOCAL_ACTION=re.compile(r'(?:只|仅)(?:想|要|希望|需要|请|先|这次|现在|帮我|替我)*\s*(?:(?:'+ACTION_WORDS+r')|(?:把|将)[^，,。；;\n]{1,120}?(?:'+ACTION_WORDS+r'))')
PRESERVE_OTHERS=re.compile(r'(?:其他|其余|剩余|剩下)[^，,。；;\n]{0,40}(?:任务|练习|日期|内容|关联|依赖|安排)[^，,。；;\n]{0,40}(?:不变|照旧|不动|原样|保持|保留)')


def positive_action(clause):
    return bool(weekday_change(clause)) or any(not NEGATIVE.search(clause[:m.start()]) and not re.search(r'(?:不要|不允许|不准|无需|不必|不能|禁止|别|勿)(?:再)?(?:把|将)[^，,。；;\n]{0,120}$',clause[:m.start()]) for m in ACTION.finditer(clause))


def permitted_fields(content,quote,data,key,rows):
    # Inspect the complete surrounding user clause, not a model-chosen excerpt
    # of a protected item. Exact quoting alone is evidence of mention, not consent.
    spans=[m for m in re.finditer(r'[^，,。；;\n]+',content)]
    focused=[s.group() for s in spans if positive_action(s.group()) and (LOCAL_ACTION.search(s.group()) or PRESERVE_OTHERS.search(content))]
    if focused:
        authorized={cell for clause in focused for cell in matches(clause,data,rows)}
        if key not in authorized and not any(date.fromisoformat(key[0]).isoweekday() in weekday_change(clause) for clause in focused):raise ValueError('所选任务不属于本轮明确聚焦的修改对象，请澄清范围')
    selected=[]
    for match in re.finditer(re.escape(quote),content):
        selected.extend(span.group() for span in spans if span.start()<=match.start() and match.end()<=span.end())
    selected=[s for s in selected if positive_action(s) and not re.search(r'照旧|保持原样|不动|原样保留',s)]
    if not selected:raise ValueError('本轮引用仅提到或要求保留该项，没有明确授权修改；请澄清范围')
    allowed=set(FIELD_TERMS)
    # An explicit content-only or effort-only instruction is not a blank cheque
    # for the other field. Specific small time boxes may still change both.
    named={field for field,term in FIELD_TERMS.items() if any(re.search(term,s) for s in selected)}
    if named:allowed &= named
    elif weekday_change(quote):allowed.discard('minutes')
    scope=set()
    for span in spans:
        clause=span.group();dates=referenced_dates(clause,rows)
        if dates or any(m['name'] in clause for m in data['modules']):scope=set(matches(clause,data,rows))
        global_fields=bool(re.search(r'所有|全部|每次|各次',clause))
        if scope and key not in scope and not global_fields:continue
        for field,term in FIELD_TERMS.items():
            protect=(re.search(r'(?:不允许|不要|不准|无需|不必|禁止|别|不)(?:再)?(?:改|改动|修改|调整|变动).{0,14}(?:'+term+')',clause)
                     or re.search(r'(?:'+term+r').{0,30}(?:不变|照旧|原样|保持|保留|不动)',clause)
                     or re.search(r'(?:保持|保留)(?:所有|全部|原有|原来的)?(?:'+term+')',clause))
            if protect:allowed.discard(field)
    return allowed


def prepare(session,args,content,*,state=None):
    value=Revision.model_validate(args);record=source(session,value.proposal_id,value.expected_revision)
    reference = user_source(session, content)
    if 'clarification' in reference:
        raise ValueError(reference['clarification'])
    if reference.get('proposal_id', record['id']) != record['id']:
        raise ValueError('本轮用户选定的底稿为 ' + reference['proposal_id'] + '，请读取这份草案后局部修改。')
    data=deepcopy(record['data']);changes={};proof=[];rows=cells(data)
    for change in value.changes:
        stamp=str(change.date);quote=change.target_quote
        candidates=[(d,m,b.get('plan_item_id') or '') for d,m,b in rows if d==stamp and m==change.module
                    and (not change.plan_item_id or b.get('plan_item_id')==change.plan_item_id)]
        grouped=change.date.isoweekday() in weekday_change(quote) and weekday_change(quote)==weekday_change(content)
        if not grouped:candidates=[k for k in candidates if k in matches(quote,data,rows)]
        if quote not in content or len(candidates)!=1 or (not grouped and matches(quote,data,rows)!=candidates):
            raise ValueError('修改项须由本轮原话唯一定位日期和科目或题目；有歧义请先澄清')
        key=candidates[0]
        fields=change.fields.model_dump(exclude_unset=True)
        if not fields or any(v is None for v in fields.values()):raise ValueError('只提供实际要改的内容或预计分钟，不能清空任务')
        if not fields.keys()<=permitted_fields(content,quote,data,key,rows):raise ValueError('修改超出用户指定字段，已明确保留的内容或分钟不能改动')
        if key in changes:raise ValueError('同一任务不能重复修改')
        changes[key]=fields;proof.append(dict(date=key[0],module=key[1],fields=list(fields),target_quote=quote))
    if data.get('recurring'):
        # Expand compressed rules once; effective tasks and links are preserved.
        data['days']=[dict(day=d.day,kind=d.kind,note=d.note,blocks=[b.model_dump(mode='json') for b in blocks]) for d,blocks in plans.expanded(plans.window_value(data))]
        data['recurring']=[]
    first=date.fromisoformat(data['window_start'])
    for day in data['days']:
        stamp=str(first+timedelta(days=day['day']))
        for block in day['blocks']:
            key=(stamp,block['module'],block.get('plan_item_id') or '')
            if key in changes:
                fields=changes[key]
                block.update(fields)
                if 'minutes' in fields:block.pop('estimate_known',None)
    # No association/finalize pass: original source/prerequisite links are owned
    # by the accepted preview. Validation can reject, but cannot rewrite them.
    data=plans.validate_generated(data,state=state if record.get('target_goal_id') else None)
    ref=dict(proposal_id=record['id'],revision=record['revision'],content_hash=workflow.digest(record['data']),changes=proof)
    return data,record,ref


def tool_definition():
    schema=Revision.model_json_schema()
    return dict(type='function',function=dict(name='revise_learning_proposal',
        description='修改当前待确认草案。先 read_learning_proposal 并按 next_cursor 读全所需日期。changes 只列修改的任务正文或用户指定的分钟。target_quote 引用原话中的日期、题目或明确的一组学习日，如“周末少排一点”。分组调整逐日列出变轻或加深的具体练习。',parameters=schema))
