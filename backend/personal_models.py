"""Personal model access and the request parameters used by both chat and planning."""
import asyncio
import json
from dataclasses import dataclass
from hashlib import sha256
import os
from uuid import uuid4

import httpx
from fastapi import HTTPException

from . import accounts, account_security, data_paths, model_evaluation_budget, model_usage

# All destinations are server-owned. Keys can only be used with their issuing platform.
PROVIDERS = {
    'deepseek': ('DeepSeek', 'https://api.deepseek.com'),
    'qwen': ('千问 · 阿里云百炼', 'https://dashscope.aliyuncs.com/compatible-mode/v1'),
    'kimi': ('Kimi · 月之暗面', 'https://api.moonshot.cn/v1'),
    'glm': ('智谱 GLM', 'https://open.bigmodel.cn/api/paas/v4'),
    'doubao': ('豆包 · 火山方舟', 'https://ark.cn-beijing.volces.com/api/v3'),
}

@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    levels: tuple[str, ...]

DEEPSEEK = ('off','low','high','max')
SWITCH = ('off','on')
KIMI = ('low','high','max')
MODELS = {
    'deepseek-flash': Model('deepseek','DeepSeek Flash',DEEPSEEK),
    'deepseek-v4-pro': Model('deepseek','DeepSeek V4 Pro',DEEPSEEK),
    'qwen4-max': Model('qwen','千问 Qwen4 Max',SWITCH),
    'qwen3.7-plus': Model('qwen','千问 Qwen3.7 Plus',SWITCH),
    'kimi-k3.1-pro': Model('kimi','Kimi K3.1 Pro',KIMI),
    'kimi-k3': Model('kimi','Kimi K3',KIMI),
    'glm-5.1': Model('glm','智谱 GLM-5.1',SWITCH),
    'doubao-seed-2-1-pro-260915': Model('doubao','豆包 Seed 2.1 Pro',('off','low','medium','high')),
}

def owner():
    if data_paths.account_mode():
        user=data_paths.current_user_id()
        if not user or data_paths.current_kind()=='guest':
            raise HTTPException(403,'请登录个人账号管理模型')
        return user
    return 'local:'+sha256(str(data_paths.database().resolve()).encode()).hexdigest()

def active():
    return model_usage.current.get().get('model_profile')

def base_url():
    profile=active()
    if profile:return PROVIDERS[MODELS[profile['model']].provider][1]
    return os.getenv('LLM_BASE_URL','https://api.deepseek.com').rstrip('/')

def catalog():
    if data_paths.account_mode() and data_paths.current_kind()=='guest':
        return dict(providers=[],models=[])
    uid=owner()
    with accounts.registry() as con:
        rows={r['provider']:r for r in con.execute(
            'SELECT provider,suffix,revision,models FROM personal_model_keys WHERE user_id=?',(uid,))}
    available={mid for row in rows.values() for mid in json.loads(row['models'])}
    providers=[dict(id=p,name=label,suffix=rows[p]['suffix'] if p in rows else None,
                    revision=rows[p]['revision'] if p in rows else None,
                    count=sum(m.provider==p and mid in available for mid,m in MODELS.items()))
               for p,(label,_) in PROVIDERS.items()]
    return dict(providers=providers, models=[dict(id=mid,name=m.name,provider=m.provider,levels=m.levels)
                for mid,m in MODELS.items() if mid in available])

def bind(selection):
    mid=selection['model'];level=selection.get('depth','auto');m=MODELS.get(mid)
    if not m or level!='auto' and level not in m.levels:
        raise HTTPException(422,'所选型号不支持此思考档位')
    uid=owner()
    with accounts.registry() as con:
        row=con.execute('SELECT models,revision FROM personal_model_keys WHERE user_id=? AND provider=?',(uid,m.provider)).fetchone()
    if not row or mid not in json.loads(row['models']):
        raise HTTPException(409,'该型号当前不可用，请重新选择模型')
    return dict(model=mid,depth=level,owner=uid,key_revision=row['revision'])

def key_for(profile):
    if profile['owner']!=owner():raise ValueError('模型配置不属于当前账号')
    provider=MODELS[profile['model']].provider
    with accounts.registry() as con:
        row=con.execute('SELECT encrypted FROM personal_model_keys WHERE user_id=? AND provider=? AND revision=?',
                        (profile['owner'],provider,profile['key_revision'])).fetchone()
    if not row:raise ValueError('本次任务使用的密钥已变更，请在设置中确认后重试')
    return account_security.cipher().decrypt(row['encrypted'].encode()).decode()

def controls(model,level):
    m=MODELS[model]
    if level=='auto':return {}
    if level not in m.levels:raise ValueError('无效的思考档位')
    if m.provider=='qwen':return {'enable_thinking':level=='on'}
    if m.provider=='kimi':return {'reasoning_effort':level}
    fields={'thinking':{'type':'disabled' if level=='off' else 'enabled'}}
    if level not in ('on','off'):fields['reasoning_effort']=level
    elif level=='off' and m.provider=='doubao':fields['reasoning_effort']='minimal'
    return fields

def check_revision(con,uid,provider,expected):
    row=con.execute('SELECT revision FROM personal_model_keys WHERE user_id=? AND provider=?',(uid,provider)).fetchone()
    if (row['revision'] if row else None)!=expected:
        raise HTTPException(409,'这份密钥配置已更新，请刷新后再试')

async def accessible(provider,key):
    ids=[mid for mid,m in MODELS.items() if m.provider==provider]
    base=PROVIDERS[provider][1]
    headers={'Authorization':'Bearer '+key}
    try:
        async with httpx.AsyncClient(timeout=9,follow_redirects=False) as client:
            if provider in ('deepseek','kimi'):
                reply=await client.get(base+'/models',headers=headers)
                if reply.status_code in (401,403):raise HTTPException(422,'密钥无效或没有访问权限')
                reply.raise_for_status()
                listed={m.get('id') for m in reply.json()['data'] if isinstance(m,dict)}
                return [mid for mid in ids if mid in listed]
            async def test(mid):
                body=dict(model=mid,messages=[dict(role='user',content='1')],max_tokens=1,**controls(mid,'off'))
                metrics={}
                with model_evaluation_budget.request(body,base,metrics):
                    reply=await client.post(base+'/chat/completions',headers=headers,json=body)
                    if reply.status_code==401:raise HTTPException(422,'密钥无效')
                    if reply.status_code in (403,404):return None
                    if reply.status_code==400:
                        err=reply.json().get('error',{})
                        if str(err.get('code','')).lower() in ('model_not_found','modelnotopen','1211','1212'):return None
                    reply.raise_for_status()
                    payload=reply.json()
                    if not payload.get('choices'):raise ValueError('服务商未返回有效验证结果')
                    usage=payload.get('usage')
                    metrics.update(_budget_usage=usage,_budget_usage_complete=model_evaluation_budget.usage_tokens(usage) is not None,
                                   returned_model=payload.get('model'),requested_model=mid,http_status=200)
                return mid
            results=await asyncio.gather(*(test(mid) for mid in ids),return_exceptions=True)
            for result in results:
                if isinstance(result,BaseException):raise result
            return [mid for mid in results if mid]
    except (httpx.HTTPError,KeyError,TypeError,ValueError):
        raise HTTPException(502,'暂时无法向服务商核验权限，请检查密钥、已开通型号或稍后重试') from None

async def update(provider,key,expected):
    uid=owner()
    if provider not in PROVIDERS:raise HTTPException(404,'未知服务商')
    with accounts.registry() as con:check_revision(con,uid,provider,expected)
    key=key.strip()
    if not key or not key.isascii() or any(ord(c)<33 or ord(c)>126 for c in key):
        raise HTTPException(422,'密钥格式无效')
    ids=await accessible(provider,key)
    if not ids:raise HTTPException(422,'这份密钥尚无可用的已适配型号')
    encrypted=account_security.cipher().encrypt(key.encode()).decode()
    with accounts.registry() as con:
        con.execute('BEGIN IMMEDIATE');check_revision(con,uid,provider,expected)
        con.execute('INSERT OR REPLACE INTO personal_model_keys(user_id,provider,encrypted,suffix,models,revision) VALUES (?,?,?,?,?,?)',
                    (uid,provider,encrypted,key[-4:],json.dumps(ids),uuid4().hex))
    return catalog()

def remove(provider,expected):
    uid=owner()
    if provider not in PROVIDERS:raise HTTPException(404,'未知服务商')
    with accounts.registry() as con:
        con.execute('BEGIN IMMEDIATE');check_revision(con,uid,provider,expected)
        con.execute('DELETE FROM personal_model_keys WHERE user_id=? AND provider=?',(uid,provider))
    return catalog()
