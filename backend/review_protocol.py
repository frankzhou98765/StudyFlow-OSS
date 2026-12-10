"""Lossless review transport and program-owned edit addresses, no judgments."""
from copy import deepcopy
from hashlib import sha256
import json
import math
import re

MAX_SEGMENTS=128
MAX_RESPONSE_CHARS=120000


class SyntaxFailure(ValueError):
    def __init__(self,diagnostic):self.diagnostic=diagnostic;super().__init__('复核JSON语法无效')


class AmbiguousResponse(ValueError):pass
class InvalidReference(ValueError):pass


def segments(candidate):
    ranges=[(m.start(),m.end()) for m in re.finditer(r'\S[\s\S]*?(?=\n[ \t]*\n|\Z)',candidate)]
    ranges.extend((m.start(),m.end()) for m in re.finditer(r'(?ms)^\s*(`{3,}|~{3,})[^\n]*\n.*?(?:^\s*\1\s*$|\Z)',candidate))
    merged=[]
    for start,end in sorted(ranges):
        if merged and start<merged[-1][1]:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
        else:merged.append((start,end))
    if len(merged)>MAX_SEGMENTS:
        stride=math.ceil(len(merged)/MAX_SEGMENTS)
        merged=[(merged[i][0],merged[min(i+stride,len(merged))-1][1]) for i in range(0,len(merged),stride)]
    result=[]
    for i,(start,end) in enumerate(merged):
        text=candidate[start:end];lines=[line for line in text.splitlines() if line.strip()]
        readonly=text.lstrip().startswith(('```','~~~')) or bool(lines) and all(line.lstrip().startswith('|') for line in lines)
        result.append(dict(id=f'p{i:03d}-'+sha256(text.encode()).hexdigest()[:10],start=start,end=end,text=text,editable=not readonly))
    return result


def schema(base):
    result=deepcopy(base)
    result['$defs']['Check']['properties']['status']['enum']=['not_applicable','clear','blocked']
    result['$defs']['Check']['properties']['status']['description']='仅报告尚未解决的异议；修改是否已接受及归属维度由程序验证实际edits后计算。'
    for name in ('Edit','BlockingIssue'):
        item=result['$defs'][name];item['properties'].pop('original')
        item['properties']['segment_id']=dict(type='string',maxLength=32,description='精确引用candidate_segments中程序提供的ID')
        item['required']=[key for key in item['required'] if key!='original']+['segment_id']
        if name=='Edit':
            categories=next(part for part in item['properties']['category']['anyOf'] if part.get('type')=='string')
            item['properties'].pop('category')
            item['properties']['categories']=dict(type='array',items=categories,minItems=1,maxItems=6,uniqueItems=True,description='本次原子替换实际纠正的全部主张类别；同段多类仅提交一条修改')
            item['required']=[key for key in item['required'] if key!='category']+['categories']
    return result


def validate_wire(value):
    if not isinstance(value,dict):raise InvalidReference('复核协议须为对象')
    for item in value.get('edits',[]) if isinstance(value.get('edits'),list) else []:
        if not isinstance(item,dict) or 'segment_id' not in item or 'categories' not in item or 'original' in item or 'category' in item:
            raise InvalidReference('在线复核必须使用段落ID和完整类别集合；旧原文协议仅供历史回放')
    blocked=value.get('blocking_issue')
    if isinstance(blocked,dict) and ('segment_id' not in blocked or 'original' in blocked):raise InvalidReference('在线阻断必须引用段落ID')


def resolve(candidate,value):
    """Keep legacy audit replay readable; the advertised wire format uses IDs."""
    result=deepcopy(value);locations={}
    if not isinstance(result,dict):return result,locations
    lookup={s['id']:s for s in segments(candidate)}
    for index,item in enumerate(result.get('edits',[]) if isinstance(result.get('edits'),list) else []):
        if not isinstance(item,dict) or 'segment_id' not in item:continue
        if 'original' in item:raise InvalidReference('复核定位不能同时使用ID与原文')
        segment=lookup.get(item.pop('segment_id'))
        if segment is None or not segment['editable']:raise InvalidReference('复核修改未引用有效可编辑段落')
        item['original']=segment['text'];locations[index]=segment
    blocked=result.get('blocking_issue')
    if isinstance(blocked,dict) and 'segment_id' in blocked:
        if 'original' in blocked:raise InvalidReference('复核阻断定位不明确')
        segment=lookup.get(blocked.pop('segment_id'))
        if segment is None:raise InvalidReference('复核阻断未引用有效段落')
        blocked['original']=segment['text']
    return result,locations


def diagnostic(text,metrics=None):
    text=text if isinstance(text,str) else '';metrics=metrics or {}
    stripped=text.strip()
    shape='blank' if not stripped else 'fenced' if stripped.startswith(('```','~~~')) else 'object' if stripped.startswith('{') else 'other'
    return dict(characters=len(text),sha256=sha256(text.encode()).hexdigest(),shape=shape,
        finish_reason=metrics.get('finish_reason'),http_status=metrics.get('http_status'),usage_complete=metrics.get('usage_complete') is True)


def loads(text,metrics=None):
    info=diagnostic(text,metrics)
    if text is None:text=''
    if not isinstance(text,str) or len(text)>MAX_RESPONSE_CHARS:raise AmbiguousResponse('复核响应类型或长度无效')
    payload=text.strip();wrapper=re.fullmatch(r'```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```',payload,re.I)
    if wrapper:payload=wrapper[1];info['lossless_wrapper_removed']=True
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise AmbiguousResponse('复核JSON含重复字段')
            result[key]=value
        return result
    try:value=json.loads(payload,object_pairs_hook=unique)
    except json.JSONDecodeError as exc:
        if exc.msg=='Extra data':raise AmbiguousResponse('复核响应含多个结构或尾随内容') from exc
        first_object=payload.find('{')
        if first_object>0:
            try:embedded,_=json.JSONDecoder(object_pairs_hook=unique).raw_decode(payload[first_object:])
            except json.JSONDecodeError:pass
            else:
                if isinstance(embedded,dict):raise AmbiguousResponse('复核响应将完整对象与外壳说明混合') from exc
        info.update(category='syntax',position=exc.pos,line=exc.lineno,column=exc.colno,syntax_code=exc.msg[:80])
        raise SyntaxFailure(info) from exc
    if not isinstance(value,dict):raise AmbiguousResponse('复核结果须为单个对象')
    return value,info
