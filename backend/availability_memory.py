"""Resolve weekday patches against real same-goal user messages, not summaries."""
from copy import deepcopy
from datetime import date
import re
from . import availability,explicit_dates
from .study_time import DURATION,number


def merge(profile,facts,args,content,*,messages=(),session_id=None,message_id=None,as_of):
    patch=availability.normalize(args['fields']['weekday_minutes'])
    if patch is None:raise ValueError('清除分日条件须明确提供统一每日条件，不能用空值覆盖')
    refs=args.get('weekday_evidence',{})
    if not isinstance(refs,dict) or set(refs)-set(patch):raise ValueError('星期来源须与更新条目对应')
    trusted={}
    for index,message in enumerate(messages):
        if message.get('role')!='user':continue
        mid=message.get('client_message_id') or message.get('source_message_id')
        sid=message.get('source_session_id') or session_id
        if mid:trusted[(sid,mid)]=(index,message['content'])
    trusted[(session_id,message_id)]=(len(messages),content)
    old=facts.get('weekday_minutes',{});entries=deepcopy(old.get('entries',{}));new_entries={}
    effective=args['fields'].get('weekday_minutes_from') or str(as_of)
    effective=str(date.fromisoformat(str(effective)))
    if effective<str(as_of):raise ValueError('过去的回顾不能覆盖当前及未来可用时间；历史参考保持原记录')
    effective_source='system_today'
    if effective!=str(as_of):
        quote=args.get('evidence',{}).get('weekday_minutes_from','')
        if not explicit_dates.binds_start_quote(content,quote,effective):raise ValueError('非本日生效时间须引用本轮明确日期原话；相对日期请先确认具体日期')
        effective_source='user'
    for day,value in patch.items():
        ref=refs.get(day)
        if ref is None:
            ref=dict(source_session_id='current',source_message_id='current',quote=args.get('evidence',{}).get('weekday_minutes',''))
        if not isinstance(ref,dict) or set(ref)!={'source_session_id','source_message_id','quote'}:raise ValueError('星期来源须包含原用户会话、消息与精确片段')
        sid=session_id if ref['source_session_id']=='current' else ref['source_session_id']
        mid=message_id if ref['source_message_id']=='current' else ref['source_message_id']
        source=trusted.get((sid,mid));quote=ref['quote']
        if source is None or not isinstance(quote,str) or not quote.strip() or quote not in source[1]:raise ValueError('星期条件必须引用当前目标真实用户消息中的原文')
        duration_text=re.sub(r'(?:星期|礼拜|周)[一二三四五六日天]',' ',quote)
        durations=list(DURATION.finditer(duration_text))
        if value and not durations:raise ValueError('恢复星期分钟须引用具体时长原话，不能仅引用“沿用”')
        amounts=[]
        for match in durations:
            amount=number(match[1])+(number('半') if match[2] else 0)
            if match[3] in ('小时','小时半','h','H'):amount=amount*60+(30 if match[3]=='小时半' else 0)
            amounts.append(amount)
        if value and value not in amounts:raise ValueError('星期分钟与所引时长不一致')
        if value==0 and 0 not in amounts and not re.search(r'休息|不学|不安排|没(?:有)?时间|无可用时间',quote):raise ValueError('0分钟须有明确休息或无可用时间原话')
        previous=entries.get(day,{})
        prior=trusted.get((previous.get('source_session_id'),previous.get('source_message_id')))
        if previous and previous.get('source_session_id')!=sid and mid!=message_id:raise ValueError('跨会话旧消息不能重新覆盖已确认星期；请使用本轮更正')
        if prior and source[0]<prior[0]:raise ValueError('较旧的星期来源不能覆盖已记录的新更正')
        if ref['source_message_id']!='current' and mid!=message_id and old.get('source')=='user' and day in (old.get('value') or {}) and not prior:
            raise ValueError('无法核对旧星期来源的顺序，请使用本轮明确更正')
        new_entries[day]=dict(value=value,source='user',source_session_id=sid,source_message_id=mid,evidence=quote,effective_from=effective,effective_source=effective_source)
    scalar=facts.get('daily_budget',{});days=facts.get('available_weekdays',{})
    scalar_known=scalar.get('source') in ('user','published_plan') and scalar.get('value')==profile.get('daily_budget') and days.get('source') in ('user','published_plan')
    revised=deepcopy(profile)
    added={int(day) for day,value in patch.items() if value>0}
    revised['available_weekdays']=sorted(set(args['fields'].get('available_weekdays',profile['available_weekdays']))|added)
    history=availability.patch_history(profile,patch,effective,scalar_known=scalar_known,weekdays_update=revised['available_weekdays'])
    current=availability.period({'availability_history':history},effective)
    pattern=current['weekday_minutes'];entries.update(new_entries)
    if scalar_known:
        for day in pattern:
            if day not in entries:entries[day]=dict(value=pattern[day],source=scalar['source'],evidence=scalar.get('evidence',''),inherited_from=['daily_budget','available_weekdays'],source_session_id=scalar.get('source_session_id'),source_message_id=scalar.get('source_message_id') or scalar.get('message_id'))
    result=deepcopy(revised);result.update(weekday_minutes=pattern,weekday_minutes_from=effective,availability_history=history)
    updated=deepcopy(facts)
    updated['weekday_minutes']=dict(value=deepcopy(pattern),source='user',entries=entries,
        evidence='；'.join(dict.fromkeys(item['evidence'] for item in new_entries.values())),effective_from=effective,effective_source=effective_source)
    if revised['available_weekdays']!=profile['available_weekdays']:
        updated['available_weekdays']=dict(value=revised['available_weekdays'],source='user',evidence=updated['weekday_minutes']['evidence'],inherited_from=deepcopy(days))
    return result,updated
