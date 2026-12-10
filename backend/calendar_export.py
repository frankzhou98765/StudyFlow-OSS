"""RFC 5545 snapshot export; UTC timed events, exclusive all-day end dates."""
from datetime import date, timedelta, timezone
from . import reminders, scheduling, storage, workflow


def escape(value):
    return str(value).replace('\\','\\\\').replace('\r\n','\n').replace('\r','\n').replace('\n','\\n').replace(';','\\;').replace(',','\\,')


def fold(line):
    parts=[]; current=''
    for char in line:
        if len((current+char).encode('utf-8'))>75:
            parts.append(current); current=' '
        current+=char
    return '\r\n'.join([*parts,current])


def export(con, start, end, set_id, tasks, exams, blocks, alarm):
    if end<start or (end-start).days>366: raise ValueError('导出范围须在 367 天以内，结束日期不早于开始日期')
    if set_id: storage.require_active_set(con,set_id)
    if not any((tasks,exams,blocks)): raise ValueError('请至少选择一类安排')
    revisions={s['goal']['id']:s['revision'] for s in scheduling.goals(con)}
    lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Zhixu//Study Calendar//ZH','CALSCALE:GREGORIAN','X-WR-CALNAME:知序学习安排']
    count=0
    for item in sorted(reminders.sources(con),key=lambda s:(s['date'],s.get('start_time') or '',s['source_id'])):
        if not str(start)<=item['date']<=str(end) or set_id and item['set_id']!=set_id: continue
        if item['kind']=='allocation' and not tasks or item['kind']=='event' and not (exams if item['event_type']=='exam' else blocks): continue
        count+=1
        key=workflow.digest([item['kind'],item.get('goal_id'),item['source_id']])
        seq=revisions.get(item.get('goal_id'),1) if item['kind']=='allocation' else storage.setting(con,'calendar_revision',1)
        lines.extend(['BEGIN:VEVENT',f'UID:{key}@zhixu.local',
            'DTSTAMP:'+reminders.clock().astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),f'SEQUENCE:{seq}',
            'SUMMARY:'+escape(item['title']), 'DESCRIPTION:'+escape(item['set_name']+' · 知序手动导出。改期后请重新导出，并检查原日历条目。')])
        if item.get('start_time'):
            for prop,keytime in [('DTSTART','start_time'),('DTEND','end_time')]:
                lines.append(prop+':'+reminders.local_time(item['date'],item[keytime]).astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
            if alarm>=0:
                lines.extend(['BEGIN:VALARM','ACTION:DISPLAY','DESCRIPTION:'+escape(item['title']),f'TRIGGER:{"-" if alarm else ""}PT{alarm}M','END:VALARM'])
        else:
            day=date.fromisoformat(item['date'])
            lines.extend(['DTSTART;VALUE=DATE:'+day.strftime('%Y%m%d'),'DTEND;VALUE=DATE:'+(day+timedelta(days=1)).strftime('%Y%m%d')])
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(fold(line) for line in lines)+'\r\n',count
