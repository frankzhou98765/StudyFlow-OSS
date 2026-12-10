"""Goal-owned weekday references; task estimates never supply availability."""
from datetime import date,timedelta
from copy import deepcopy
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator

OPTIONAL_FIELDS=('weekday_minutes','weekday_minutes_from','availability_history')


def sparse_dump(model,handler):
    result=handler(model)
    for key in OPTIONAL_FIELDS:
        if key not in model.model_fields_set and not result.get(key):result.pop(key,None)
    return result


def normalize(value):
    if value is None:return None
    if not isinstance(value,dict) or not value or len(value)>7:
        raise ValueError('各星期可用分钟须包含明确的星期条目')
    result={}
    for key,minutes in value.items():
        if not isinstance(key,str) or key not in tuple(str(x) for x in range(1,8)):
            raise ValueError('各星期可用分钟的键须为1至7')
        if type(minutes) is not int or not 0<=minutes<=1440:
            raise ValueError('各星期可用分钟须为0至1440的整数；0表示明确休息')
        result[key]=minutes
    return result


class BudgetPeriod(BaseModel):
    model_config=ConfigDict(extra='forbid')
    start:date
    minutes:StrictInt|None=Field(default=None,ge=1,le=1440)
    weekday_minutes:dict[str,StrictInt]|None=None
    weekdays:list[StrictInt]=Field(min_length=1,max_length=7)

    @field_validator('weekday_minutes')
    @classmethod
    def valid_pattern(cls,value):return normalize(value)

    @field_validator('weekdays')
    @classmethod
    def valid_days(cls,value):
        if len(set(value))!=len(value) or any(d not in range(1,8) for d in value):raise ValueError('无效学习星期')
        return value


def period(values,day):
    stamp=str(day)
    history=values.get('availability_history') or []
    selected=[entry for entry in history if entry['start']<=stamp]
    if selected:
        entry=max(selected,key=lambda row:row['start'])
        return dict(daily_minutes=entry.get('minutes'),weekday_minutes=entry.get('weekday_minutes'),weekdays=entry['weekdays'])
    if history:return dict(daily_minutes=None,weekday_minutes=None,weekdays=values.get('available_weekdays',values.get('weekdays',[])))
    return values


def weekdays(values):
    days=values.get('available_weekdays',values.get('weekdays',[])) or []
    pattern=values.get('weekday_minutes') or {}
    return sorted(day for day in set(days) if pattern.get(str(day))!=0)


def daily(values,day):
    stamp=date.fromisoformat(day) if isinstance(day,str) else day
    values=period(values,stamp)
    if stamp.isoweekday() not in values.get('available_weekdays',values.get('weekdays',[])):return 0
    pattern=values.get('weekday_minutes')
    if pattern is not None:return pattern.get(str(stamp.isoweekday()))
    return values.get('daily_budget',values.get('daily_minutes'))


def is_study(values,day):
    stamp=date.fromisoformat(day) if isinstance(day,str) else day
    selected=period(values,stamp)
    if selected.get('available_weekdays',selected.get('weekdays')) is None:return None
    return stamp.isoweekday() in weekdays(selected)


def dated(values,start,count):
    first=date.fromisoformat(start) if isinstance(start,str) else start
    return {str(first+timedelta(days=i)):daily(values,first+timedelta(days=i)) for i in range(count)}


def patch_history(profile,patch,effective,*,scalar_known=False,weekdays_update=None):
    """A weekday patch keeps other days and earlier effective periods intact."""
    history=deepcopy(profile.get('availability_history') or [])
    days=profile.get('available_weekdays',profile.get('weekdays',[]))
    if not history:
        history=[dict(start=min(profile['start_date'],effective),minutes=profile.get('daily_budget',profile.get('daily_minutes')) if scalar_known else None,
            weekday_minutes=deepcopy(profile.get('weekday_minutes')),weekdays=list(days))]
    previous=period({**profile,'availability_history':history},effective)
    def merged(value):
        old=value.get('weekday_minutes')
        if old is None:old={str(d):value['daily_minutes'] for d in value.get('weekdays',days)} if value.get('daily_minutes') is not None else {}
        return {**old,**patch}
    updated_days=weekdays_update if weekdays_update is not None else sorted(set(previous.get('weekdays',days))|{int(d) for d,v in patch.items() if v>0})
    item=dict(start=effective,minutes=previous.get('daily_minutes'),weekday_minutes=merged(previous),weekdays=list(updated_days))
    result=[row for row in history if row['start']<effective]+[item]
    remaining=dict(patch)
    prior_values=previous
    for row in sorted(history,key=lambda item:item['start']):
        if row['start']>effective:
            value=dict(daily_minutes=row.get('minutes'),weekday_minutes=row.get('weekday_minutes'),weekdays=row['weekdays'])
            def reference(v,d):
                if int(d) not in v.get('weekdays',days):return 0
                return v.get('weekday_minutes',{}).get(d) if v.get('weekday_minutes') is not None else v.get('daily_minutes')
            for day in list(remaining):
                if reference(value,day)!=reference(prior_values,day):remaining.pop(day)
            old=value.get('weekday_minutes')
            if old is None:old={str(d):value['daily_minutes'] for d in value['weekdays']} if value.get('daily_minutes') is not None else {}
            result.append({**row,'weekday_minutes':{**old,**remaining} if old or remaining else None,
                'weekdays':sorted(set(row['weekdays'])|{int(d) for d,v in remaining.items() if v>0})})
            prior_values=value
    return sorted(result,key=lambda row:row['start'])


def describe(values):
    pattern=values.get('weekday_minutes')
    if pattern is None:return f'每日可用 {values.get("daily_budget",values.get("daily_minutes"))} 分钟'
    labels='一二三四五六日'
    days=sorted(set(values.get('available_weekdays',values.get('weekdays',[])))|{int(k) for k in pattern})
    return '；'.join('周'+labels[d-1]+('休息' if pattern.get(str(d))==0 else
        f'{pattern[str(d)]}分钟' if str(d) in pattern else '时长未确定') for d in days)+(f'（{values["weekday_minutes_from"]}起）' if values.get('weekday_minutes_from') else '')
