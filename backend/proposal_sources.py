"""Source scope is evidence metadata, never a certificate of official coverage."""
from copy import deepcopy
import re
from typing import Literal
from pydantic import Field,StrictInt
from .contracts import StrictModel


class SourceScope(StrictModel):
    use:Literal['reference','requirements']='reference'
    year:StrictInt|None=Field(default=None,ge=1900,le=9999)
    target:str=Field(default='',max_length=120)
    region:str=Field(default='',max_length=120)
    role:str=Field(default='',max_length=120)
    version:str=Field(default='',max_length=120)
    exam_year:StrictInt|None=Field(default=None,ge=1900,le=9999)
    admission_year:StrictInt|None=Field(default=None,ge=1900,le=9999)
    course_year:StrictInt|None=Field(default=None,ge=1900,le=9999)
    textbook_edition:str=Field(default='',max_length=120)
    valid_until:str=Field(default='',pattern=r'^$|^\d{4}-\d{2}-\d{2}$')


class SourceBasis(StrictModel):
    source_id:str
    title:str
    url:str=''
    scope:SourceScope=Field(default_factory=SourceScope)
    has_original:bool=False
    quote_matched:bool=False
    status:Literal['reference','unknown','conflict','scoped']='unknown'
    message:str


class SourceContext(StrictModel):
    target:dict[str,str]=Field(default_factory=dict)
    sources:list[SourceBasis]=Field(default_factory=list)
    notice:str='范围来自资料声明；匹配不代表官方完整性、真实性或当年有效性已经独立核验。'


LABELS=dict(year='适用年份',target='考试或技能目标',region='地区',role='岗位',version='版本')
ALIASES=dict(year=('exam_year','target_year'),target=('exam_name','learning_target'),region=('region','exam_region'),role=('role','target_role'),version=('version','skill_version'))


def target(profile,facts=None):
    result={};facts=facts or {}
    for name,keys in ALIASES.items():
        for k in keys:
            value=facts.get(k,profile.get(k))
            if isinstance(value,dict):
                if value.get('source') not in (None,'user') or value.get('status')=='undecided':continue
                value=value.get('value')
            if value not in (None,'','未定','暂未确定','不确定'):
                result[name]=str(value);break
    # A scheduling deadline is deliberately not treated as the exam year.
    return result


def assess(profile,sources=(),*,facts=None,previous=None,citations=(),answers=None):
    current=target(profile,facts)
    if previous:
        current={**previous.get('target',{}),**current}
        # Latest explicit unknowns revoke a previously known condition.
        for name,keys in ALIASES.items():
            if any(isinstance((facts or {}).get(k),dict) and ((facts[k].get('status')=='undecided') or facts[k].get('value') in ('未定','暂未确定','不确定',None)) for k in keys):current.pop(name,None)
    for name,keys in ALIASES.items():
        if any((answers or {}).get(k,{}).get('status')=='undecided' for k in keys):current.pop(name,None)
    result=[];seen=set()
    for source in sources:
        sid=source.get('source_id') or source.get('id')
        if not sid or sid in seen:continue
        seen.add(sid);scope=SourceScope.model_validate(source.get('scope') or {}).model_dump()
        declared={k:str(scope[k]) for k in LABELS if scope[k] not in (None,'')}
        if scope['exam_year'] is not None:declared['year']=str(scope['exam_year'])
        conflicts=[LABELS[k] for k,v in declared.items() if current.get(k) and current[k].casefold()!=v.casefold()]
        if scope['year'] and scope['exam_year'] and scope['year']!=scope['exam_year']:conflicts.append('资料声明的适用年与考试年互相矛盾')
        if scope['valid_until']:
            from .planner import today
            from datetime import date
            expiry=date.fromisoformat(scope['valid_until'])
            if expiry<today():conflicts.append('课程或资料已超过声明有效期')
        unknown=[LABELS[k] for k in declared if not current.get(k)]
        original=bool(source.get('content')) if 'content' in source else bool(source.get('has_original'))
        matched=any(c.get('source_id')==sid and c.get('quote') and c['quote'] in source.get('content','') for c in citations)
        if conflicts:status='conflict';message='与当前条件不一致：'+'、'.join(conflicts)+'。仅保留参考，不能据此确定当前考试或岗位要求。'
        elif not original:status='unknown';message='未取得资料原文，摘要不能作为要求已核验的依据。'
        elif unknown:status='unknown';message='当前尚未确认：'+'、'.join(unknown)+'。可先按通用能力规划，适用要求保持待核对。'
        elif scope['use']=='requirements' and declared:status='scoped';message='资料声明的范围与已知条件匹配；仍需核对正文覆盖、发布主体和有效性。'
        else:status='reference';message='作为通用学习参考；没有证明完整覆盖当前考试或岗位要求。'
        if scope['admission_year'] or scope['course_year'] or scope['textbook_edition']:
            message+=' 招生年、课程年和教材版次单独记录，不自动替代参加考试年；章节与页码仅按实际原文引用。'
        result.append(dict(source_id=sid,title=source.get('source_title') or source.get('title','资料'),url=source.get('url',''),scope=scope,has_original=original,quote_matched=matched,status=status,message=message))
    return SourceContext(target=current,sources=result).model_dump()


def attach(raw,context):
    result=deepcopy(raw)
    if context.get('sources'):result['source_context']=context
    else:result.pop('source_context',None)
    return result


def unsupported_claims(raw):
    """Catch explicit blanket assertions, not every possible semantic error."""
    texts=[raw.get('explanation',''),*raw.get('known',[]),*raw.get('assumptions',[]),*[m['method'] for m in raw['modules']],*[s['focus'] for s in raw['stages']]]
    pattern=r'(?:已经|已)(?:独立)?(?:核验|核实|验证|确认)[^。；\n]{0,12}(?:当年|本年|最新|全部|完整)[^。；\n]{0,12}(?:官方|考纲|考试范围|岗位要求)|(?:当年官方考纲|官方考试范围|全部岗位要求)[^。；\n]{0,8}(?:已核验|已核实|完整核验)'
    return [text for text in texts if any(not re.search(r'未|没有|不能|不代表|尚待|待核',text[max(0,m.start()-10):m.start()]) for m in re.finditer(pattern,text))]
