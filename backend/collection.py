"""Incremental goal collection. A conversation draft is not a confirmed Summary."""
from copy import deepcopy
from datetime import date
import json
import re

from pydantic import Field, StrictInt, ValidationError, field_validator,model_serializer

from .contracts import StrictModel, Summary
from .planner import today
from . import dialogue, study_time, question_options
from .availability import BudgetPeriod


class GoalDraft(StrictModel):
    # Empty text and a long-term deadline are valid while asking questions.
    # Summary remains the strict gate before outline creation and scheduling.
    subject: str = Field(default='', max_length=80)
    outcome: str = Field(default='', max_length=300)
    baseline: str = Field(default='', max_length=100)
    start_date: date
    deadline: date
    available_weekdays: list[StrictInt] = Field(min_length=1, max_length=7)
    daily_budget: StrictInt = Field(ge=1, le=1440)
    weekday_minutes: dict[str,StrictInt] | None = None
    weekday_minutes_from: date | None = None
    availability_history:list[BudgetPeriod]=Field(default_factory=list,max_length=256)
    buffer_percent: StrictInt = Field(default=10, ge=0, le=30)
    preferred_method: str = Field(default='练习与项目', max_length=200)
    fixed_deadline: date | None = None
    fixed_deadline_label: str = Field(default='', max_length=80)

    @model_serializer(mode='wrap')
    def sparse_availability(self,handler):
        from .availability import sparse_dump
        return sparse_dump(self,handler)

    @field_validator('weekday_minutes')
    @classmethod
    def weekday_budget(cls,value):
        from .availability import normalize
        return normalize(value)

    @field_validator('available_weekdays')
    @classmethod
    def weekdays(cls, value):
        if len(set(value)) != len(value) or any(day not in range(1, 8) for day in value):
            raise ValueError('可学习日必须为不重复的周一至周日')
        return value


INSTRUCTION = '''你是知序的学习目标访谈助手，通过自然对话逐步了解目标，而不是要求用户填写表单。
只收集目标，不生成正式计划、不假称已确认或已保存正式计划。每轮最多问两个问题；已经回答的问题不要重复问。
允许用户只说“11408考研”或岗位名称；不要擅自改为 Python。不确定的考试简称、年份、学校、科目或官方日期要向用户核对，不编造招生或岗位要求。
先回应本轮内容，再按需要了解具体目标/成果、现有基础、目标日期和每周可投入时间。学习偏好、框架、项目主题等细节记录在 details。
outcome记录最终学习/考试/求职目标；本期想先达到的阶段成果写到details.period_focus，不要用它清空或替换长期目标。deadline仅为本期排期结束日期，考试年和具体考试日单独记忆；本期结束不代表备考结束。
返回 JSON：{fields: {本轮明确新增或更正的摘要字段}, evidence: {字段名: "本轮用户原文中的依据"}, details: {补充细节}, reply: "简短中文回应，不在这里重复列问题", questions: [{field: "要了解的字段", text: "一个问题", type: "single/multiple/text", options: [{label: "候选回答"}]}]}。
questions 每轮0至2个。针对本轮情况动态提供2至5个简短、互不矛盾的可选回答；学习日和考试科目可以多选，其他通常单选；不适合选项的问题可让 options 为空。用户随时可以自由打字，不必强制选项。
field 可用 subject/outcome/baseline/daily_budget/available_weekdays/deadline/exam_year/enrollment_year/exam_subjects/framework/project_topic/weak_subjects/school。已记录字段不要再次笼统提问；需要细化基础时可问尚未了解的薄弱科目。
选项类型按问题含义决定：“是否就是这些科目”的是/否问题只能单选，“哪些科目薄弱”可以多选，不要仅根据字段名决定多选。
每日时长以 summary 和 study_time 中程序解析的本轮答案为准。memory.clarifications.daily_budget 表示尚未解决，需求不能擅自压到240，也不能当成已确认。纯数字回复结合上一问理解，修改旧答案时以本轮明确值为准。
memory.facts 是已记录的用户信息。明确说“2026考试”就是2026年参加考试，不再追问是考试还是入学；enrollment_year 单独记录，不据此猜考试年。具体考试日期未知时保留未知即可，不阻塞继续了解基础和时间。
本轮修改已有回答时提供 evidence 中的原话；未提及的信息保持原值。不同日期的学习预算先保留为补充细节，不擅自将用户不同预算改为同一个值。
fields 只能使用 draft_schema 中的字段；未回答的文字可以为空，未提及的字段省略，不能用空值覆盖已有信息。
summary 中 sources=default 的值仅是可修改建议，不表示用户已经回答。日期根据 today 和用户说法解释，不猜具体考试日。
支持跨年、多年规划，不限制半年或每天四小时；每日可用时间以用户回答为准（一天最多1440分钟）。不得为迁就旧限制缩短用户目标。最终摘要和大纲仍需用户确认。''' + '\n' + question_options.INSTRUCTION


def ready(fields):
    try:
        Summary.model_validate(fields)
        return True
    except ValidationError:
        return False


def condition_update_schema():
    """Same source-bearing update whether sent alone or with a proposal."""
    fields=GoalDraft.model_json_schema()['properties'];fields.pop('availability_history',None)
    ref=dict(type='object',additionalProperties=False,required=['source_session_id','source_message_id','quote'],properties={key:dict(type='string') for key in ('source_session_id','source_message_id','quote')})
    return dict(type='object',additionalProperties=False,required=['fields','evidence'],properties=dict(
        fields=dict(type='object',properties=fields,additionalProperties=False),evidence=dict(type='object',additionalProperties=dict(type='string')),
        availability_mode=dict(type='string',enum=['patch','uniform']),weekday_evidence=dict(type='object',additionalProperties=ref)))


def questions_for(fields, sources, memory=None):
    questions = []
    if len(fields['subject'].strip()) < 2:
        questions.append('你想学习什么方向，或准备哪一类考试／岗位？')
    if len(fields['outcome'].strip()) < 2:
        questions.append('你希望达到什么具体目标（备考的话，可告诉我年份与科目）？')
    if not fields['baseline'].strip():
        questions.append('你目前的基础怎么样，哪些内容已经学过？')
    if sources.get('daily_budget', 'default') == 'default' or sources.get('available_weekdays', 'default') == 'default':
        questions.append('每周哪些天可以学习，每天大约能投入多少分钟？')
    start, end = date.fromisoformat(fields['start_date']), date.fromisoformat(fields['deadline'])
    if start < today() or end < start:
        questions.insert(0, '请确认开始和结束日期：开始不能早于今天，结束不能早于开始。')
    elif fields.get('fixed_deadline') and fields['deadline'] > fields['fixed_deadline']:
        questions.insert(0, '本期结束日期晚于考试／面试日期，你希望把本期安排到哪一天？')
    elif sources.get('deadline', 'default') == 'default':
        questions.append('你希望什么时候达到目标？还没确定的话，我们可以先商量本期范围。')
    result = []
    for text in questions:
        field = dialogue.question_field(text)
        if text.startswith('你希望达到什么具体目标'):
            field = 'outcome'
            if (memory or {}).get('facts',{}).get('exam_year'):
                text = '本次备考包含哪些科目？' if not (memory or {}).get('facts',{}).get('exam_subjects') else '你希望通过备考达到什么具体成果？'
                field = 'exam_subjects' if text.startswith('本次备考') else 'outcome'
        result.append(dict(field=field, text=text))
    return result


def normalize(session, result, context=None, content=''):
    """Merge only valid supplied fields; omissions never erase previous answers."""
    if isinstance(result, dict) and 'fields' not in result and (result.get('reply') or result.get('questions')):
        result = {**result, 'fields': {}}
    if not isinstance(result, dict) or not isinstance(result.get('fields'), dict):
        raise ValueError('AI 回复格式不完整，消息已保留，请重试。')
    context = deepcopy(context) if context is not None else dialogue.prepare(session)
    raw_reply=result.get('reply') if isinstance(result.get('reply'),str) else ''
    study_time.guard_model(context,result['fields'],raw_reply)
    known = GoalDraft.model_fields
    fields = {key: deepcopy(value) for key, value in context['summary'].items() if key in known}
    details = dict(context['details'])
    facts = context['memory']['facts']
    supplied = result['fields']
    labels = dict(subject='学习方向', outcome='具体目标', baseline='学习基础', start_date='开始日期', deadline='本期结束日期', available_weekdays='每周学习日', daily_budget='每日时长', buffer_percent='预留缓冲', preferred_method='学习偏好', fixed_deadline='考试／面试日期', fixed_deadline_label='考试／面试名称')
    invalid, accepted = [], {}
    for key, value in supplied.items():
        if key=='daily_budget': continue
        if key not in known:
            continue
        if value is None and key != 'fixed_deadline':
            continue
        if isinstance(value, str):
            value = value.strip()
            if not value:
                continue
        previous = facts.get(key,{})
        evidence = result.get('evidence',{}).get(key) if isinstance(result.get('evidence'),dict) else None
        if key=='fixed_deadline' and value is not None and value!=fields.get(key):
            if not re.search(r'20\d{2}(?:-\d{1,2}-\d{1,2}|年\d{1,2}月\d{1,2}[日号])',content):
                continue
        if previous.get('source')=='user' and value!=fields.get(key):
            if not isinstance(evidence,str) or not evidence.strip() or evidence not in content:
                continue
        candidate = {**fields, key: value}
        try:
            # Per-field types and bounds still apply during collection.
            parsed = GoalDraft.model_validate(candidate).model_dump(mode='json')
            fields[key] = parsed[key]
            accepted[key] = parsed[key]
            if isinstance(evidence,str) and evidence.strip() and evidence in content:
                facts[key] = dict(value=parsed[key],source='user',evidence=evidence[:300])
        except ValidationError:
            invalid.append(dict(field=key,text=f'请再确认一下{labels[key]}，刚才的格式无法识别。'))
    extras = {key: value for key, value in supplied.items() if key not in known}
    if isinstance(result.get('details'), dict):
        extras.update(result['details'])
    for key, value in extras.items():
        if key=='study_time_request': continue
        if not isinstance(key, str) or not key.strip() or len(key) > 64 or value is None or value == '':
            continue
        if key not in details and len(details) >= 20:
            continue
        details[key] = (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))[:500]
    for key, label in (('exam_year','年参加考试'),('enrollment_year','年入学')):
        if key in facts:
            details[key] = str(facts[key]['value'])+label+'（用户已说明）'
    changes = accepted
    sources = {**context['sources'], **{key: 'user' if facts.get(key,{}).get('source')=='user' else 'inferred' for key in changes}}
    for key in changes:
        if key in dialogue.FIELDS and fields[key] and facts.get(key,{}).get('source')!='user':
            facts[key] = dict(value=deepcopy(fields[key]),source='recorded',evidence='对话中已记录')
    context.update(summary=fields,sources=sources)
    missing = invalid + questions_for(fields, sources,context['memory'])
    if study_time.pending(context['memory']):
        missing.insert(0,study_time.question())
    reply = result.get('reply')
    reply = reply.strip()[:1300] if isinstance(reply, str) else ''
    raw_questions = result.get('questions',[])
    if invalid: raw_questions = invalid + (raw_questions if isinstance(raw_questions,list) else [])
    if study_time.pending(context['memory']):
        raw_questions=[study_time.question()]+(raw_questions if isinstance(raw_questions,list) else [])
    intro, questions = dialogue.make_questions(raw_questions,reply,context,missing)
    intro=study_time.acknowledgement(intro,context)
    if not intro:
        intro = '已记下你的想法，我们继续把目标说清楚。' if questions else '目标信息已整理，可以预览并确认摘要，再生成大纲。'
    text = (intro+'\n\n'+'\n'.join(q['text'] for q in questions)).strip()[:2000]
    marks = list(re.finditer('[？?]', text))
    if len(marks) > 2:
        text = text[:marks[1].end()]
    return dict(fields=fields, changed=changes, details=details, reply=text, sources=sources, memory=context['memory'], questions=questions, display_content=intro)
