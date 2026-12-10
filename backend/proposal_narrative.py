"""Public proposal metadata comes from source conditions and accepted tasks.

Repair instructions and model repair reports never own these fields. This is
presentation arithmetic, not an evaluation of teaching effectiveness.
"""
from copy import deepcopy
from datetime import timedelta
import json

FIELDS=('explanation','review_rule','known','assumptions')
LABELS=dict(subject='方向',outcome='目标',baseline='基础',start_date='开始日期',deadline='目标日期',
    available_weekdays='可学习星期',daily_budget='每日参考分钟',preferred_method='学习偏好',
    fixed_deadline='固定期限',fixed_deadline_label='期限说明',buffer_percent='缓冲参考比例')
LABELS['weekday_minutes']='各星期可用时间'


def structural_schema(schema):
    result=deepcopy(schema)
    for field in FIELDS:result.get('properties',{}).pop(field,None)
    result['required']=[k for k in result.get('required',[]) if k not in FIELDS]
    return result


def conditions(context):
    """Do not carry arbitrary candidate prose across a structural correction."""
    context=context or {};known=[];assumptions=[]
    facts=context.get('facts') or {};profile=context.get('profile') or {}
    answers=context.get('answers') or {};sources=context.get('sources') or {}
    goal=(context.get('state') or {}).get('goal',{})
    target=context.get('target_goal_id',goal.get('id'))
    same=bool(goal.get('id') and target==goal['id'])
    published=deepcopy(goal.get('summary') or {}) if same else {}
    if same:
        for field,key in dict(daily_budget='daily_minutes',start_date='start_date',deadline='end_date',available_weekdays='weekdays',fixed_deadline='fixed_deadline').items():
            if key in goal:published[field]=goal[key]
    def append(target,text):
        # Preserve long user evidence without violating the public field limit.
        target.extend(text[i:i+600] for i in range(0,len(text),600))
    for key in dict.fromkeys([*profile,*facts]):
        if key in ('availability_history','weekday_minutes_from') or key=='daily_budget' and profile.get('weekday_minutes') is not None:continue
        item=facts.get(key,{})
        if item.get('goal_id') and item['goal_id']!=target:continue
        value=item.get('value',profile.get(key))
        if value is None or value=='':continue
        label=LABELS.get(key,'补充条件')
        if key=='weekday_minutes':
            from .availability import describe
            text=describe({**profile,'weekday_minutes':value})
        else:text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
        source=item.get('source',sources.get(key,'unconfirmed'))
        verified_published=key in published and value==published[key]
        if source!='user' and verified_published:source='published_plan'
        if answers.get(key,{}).get('status')=='undecided':
            append(assumptions,label+'：尚未确定。');continue
        if source=='user':
            append(known,label+'：'+text)
        elif source in ('published','published_plan') and verified_published:append(known,'当前正式计划的'+label+'：'+text)
        elif item.get('provisional'):append(assumptions,'暂按'+label+'：'+text+'（待确认）')
        else:append(assumptions,'待确认的'+label+'：'+text)
    if context.get('request'):append(known,'本次请求：'+context['request'])
    for key,value in (context.get('details') or {}).items():
        if key not in facts and value not in (None,'',[],{}):
            append(assumptions,'待核对的补充记录：'+(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)))
    basis=context.get('source_context') or {}
    for source in basis.get('sources',[]):append(assumptions,'资料“'+source['title']+'”：'+source['message'])
    if basis.get('notice'):append(assumptions,basis['notice'])
    return list(dict.fromkeys(known)),list(dict.fromkeys(assumptions))


def prepare(raw,context,validation_basis=None):
    """Fill schema-required metadata without adopting a repair's prose."""
    result=deepcopy(raw)
    result['known'],result['assumptions']=conditions(context)
    if validation_basis:
        # A presentation change must not erase constraints used by the existing
        # source/chapter checks. These private inputs are not the final metadata.
        for field in ('known','assumptions'):
            result[field]=list(dict.fromkeys([*result[field],*validation_basis.get(field,[])]))
    result.update(explanation='待确认预览；安排说明以最终任务表为准。',review_rule='复习活动以最终任务表为准。')
    return result


def render(raw,context):
    from . import learning_proposals as plans, proposal_quality
    result=prepare(raw,context);value=plans.window_value(raw)
    rows=list(plans.expanded(value));active=[(d,bs) for d,bs in rows if bs]
    first=value.window_start;last=first+timedelta(days=value.window_days-1)
    total=sum(b.minutes for _,bs in active for b in bs)
    rest=sum(d.kind=='rest' for d,_ in rows);preserved=sum(d.kind=='preserved' for d,_ in rows)
    receipt=plans.proposal_load_receipt(raw)['window']
    description=(f'本次待确认预览覆盖 {first} 至 {last}，共 {value.window_days} 个日历日；'
        f'新增或修订 {len(active)} 个学习日，任务预计合计 {total} 分钟，另有 {rest} 个休息日、{preserved} 个原样保留日。'
        f'同一日期窗口的可学习日参考合计 {receipt["reference_minutes"]} 分钟。')
    difference=receipt['difference_minutes']
    if difference is not None:
        description+=('本窗口任务预计投入与参考相同。' if difference==0 else
            f'任务预计投入比同窗参考多 {difference} 分钟，仅作负荷提醒。' if difference>0 else
            f'任务预计投入比同窗参考少 {-difference} 分钟。')
    topics=list(dict.fromkeys(b.topic for _,bs in active for b in bs if b.topic))
    if topics:
        # Summarize, never truncate a topic mid-name or imply omitted topics vanished.
        shown=[]
        for topic in topics:
            if len(' → '.join([*shown,topic]))>420:break
            shown.append(topic)
        description+='按任务表依次涉及：'+' → '.join(shown)+('；其余主题见逐日任务。' if len(shown)<len(topics) else '。')
    result['explanation']=description+'原样保留日的任务量不计入新增合计；确认保存后才生效。'
    reviews=[str(first+timedelta(days=d.day)) for d,bs in active if any(b.kind=='review' for b in bs)]
    result['review_rule']=(f'本窗口 {len(reviews)} 个日期列有复习活动，首次 {reviews[0]}，末次 {reviews[-1]}；内容与时长以各日任务为准。'
        if reviews else '本窗口未单列复习活动；任务中的核对步骤以各日具体内容为准。')
    return proposal_quality.execution_condition(result,(context or {}).get('state'))
