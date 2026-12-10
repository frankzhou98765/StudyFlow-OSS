"""Bounded explicit date mentions; no year inference or relative-date guessing."""
from datetime import date
import re


PATTERNS=[
    (re.compile(r'(?<![A-Za-z0-9])(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?(?!\d)'),(1,2,3)),
    (re.compile(r'(?<![A-Za-z0-9])(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)'),(1,2,3)),
    (re.compile(r'(?<![A-Za-z0-9])(20\d{2})/(\d{1,2})/(\d{1,2})(?!\d)'),(1,2,3)),
    (re.compile(r'(?<![A-Za-z0-9])(\d{1,2})月\s*(\d{1,2})[日号]\s*[（(]\s*(20\d{2})年\s*[）)]'),(3,1,2)),
]


def mentions(text):
    result=[]
    for pattern,order in PATTERNS:
        for match in pattern.finditer(text):
            try:value=str(date(*(int(match[index]) for index in order)))
            except ValueError as exc:raise ValueError('明确日期无效，请确认真实年月日') from exc
            item=dict(value=value,start=match.start(),end=match.end())
            if any(item['start']<old['end'] and item['end']>old['start'] and item['value']!=old['value'] for old in result):raise ValueError('同一日期存在相互冲突的年份，请明确年月日')
            result.append(item)
    return sorted(result,key=lambda item:item['start'])


def values(text):return {item['value'] for item in mentions(text)}


def end_role(prefix,suffix):
    ending=r'(?:截止(?:日期|时间|日)?|截至|结束(?:日期|时间|日)?|到)'
    return bool(re.search(ending+r'\s*(?:为|是|在|于|：|:)?\s*$',prefix) or
        re.match(r'\s*(?:是|为)\s*(?:(?:我|本次|本期|目标|本目标)的?\s*)?'+ending,suffix))


def start(text):
    """Only a locally marked start owns a start date, never a nearby deadline."""
    found=[]
    for item in mentions(text):
        prefix=re.split(r'[，,。；;！？\n]',text[:item['start']])[-1]
        suffix=text[item['end']:]
        if not end_role(prefix,suffix) and (re.search(r'(?:从|自)\s*$',prefix) or re.match(r'\s*(?:起|开始)',suffix)):found.append(item['value'])
    unique=set(found)
    if len(unique)>1:raise ValueError('本轮有多个开始日期，请明确本次目标与起点')
    return next(iter(unique),None)


def binds_start(text,value):
    chosen=start(text)
    if chosen:return chosen==value
    found=mentions(text)
    if len({item['value'] for item in found})!=1:return False
    item=found[0];prefix=re.split(r'[，,。；;！？\n]',text[:item['start']])[-1]
    if end_role(prefix,text[item['end']:]):return False
    return item['value']==value


def binds_start_quote(content,quote,value):
    if not quote or quote not in content:return False
    positions=[match.start() for match in re.finditer(re.escape(quote),content)]
    if len(positions)!=1:return False
    found=mentions(quote)
    if {item['value'] for item in found}!={value}:return False
    offset=positions[0]
    for item in found:
        prefix=re.split(r'[，,。；;！？\n]',content[:offset+item['start']])[-1]
        suffix=content[offset+item['end']:]
        if end_role(prefix,suffix):return False
        if re.search(r'(?:从|自)\s*$',prefix) or re.match(r'\s*(?:起|开始|生效)',suffix):continue
        if len(values(content))!=1:return False
    return True
