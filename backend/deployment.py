"""Explicit production checks and HTTP protections; no network connectivity probes."""
import ipaddress
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from . import data_paths,server_secrets

def production():
    value=os.getenv('PLANNER_DEPLOYMENT','development')
    if value not in ('development','production'):raise ValueError('PLANNER_DEPLOYMENT must be development or production')
    return value=='production'

def hosts():return [s.strip() for s in os.getenv('PLANNER_ALLOWED_HOSTS','127.0.0.1,localhost,testserver').split(',') if s.strip()]

def loopback(value):
    if value in ('testclient','testserver','localhost'):return True
    try:return ipaddress.ip_address(value).is_loopback
    except ValueError:return False

def proxy_ips():
    values=[s.strip() for s in os.getenv('PLANNER_PROXY_IPS','127.0.0.1,::1').split(',') if s.strip()]
    if not values:raise ValueError('请显式设置可信代理 IP')
    for value in values:
        try:
            network=ipaddress.ip_network(value,strict=False)
            if network.prefixlen==0:raise ValueError()
        except ValueError:raise ValueError('可信代理必须是明确的 IP 或网段，不能信任全部来源') from None
    return values

def validate():
    prod=production();data_paths.ensure_ready()
    if prod:
        if not data_paths.account_mode():raise ValueError('生产配置必须启用账号隔离')
        if os.getenv('PLANNER_COOKIE_SECURE','1')!='1':raise ValueError('生产配置必须启用安全 Cookie')
        if not os.getenv('PLANNER_ALLOWED_HOSTS') or not hosts() or any(not re.fullmatch('[A-Za-z0-9.-]+',h) or '*' in h for h in hosts()):raise ValueError('生产配置必须显式设置允许访问的主机，不能使用通配符')
        for origin in filter(None,os.getenv('PLANNER_ORIGINS','').split(',')):
            url=urlsplit(origin)
            if url.scheme!='https' or url.hostname not in hosts() or url.username is not None or url.password is not None or url.path or url.query or url.fragment:raise ValueError('生产来源必须为允许主机的 HTTPS 原点')
        root=Path(__file__).resolve().parents[1]
        if data_paths.account_root()==root or data_paths.account_root().is_relative_to(root/'dist'):raise ValueError('账号数据必须放在独立的非公开目录')
        url=urlsplit(os.getenv('LLM_BASE_URL','https://api.deepseek.com'))
        if url.scheme!='https' or not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment:raise ValueError('生产模型地址须为不带凭据或查询参数的 HTTPS 地址')
    for name in ('LLM_API_KEY','DEEPSEEK_SEARCH_API_KEY'):
        if os.getenv(name+'_FILE'):server_secrets.value(name)
    if os.getenv('ACCOUNT_ENCRYPTION_KEY') or os.getenv('ACCOUNT_ENCRYPTION_KEY_FILE'):
        from cryptography.fernet import Fernet
        try:Fernet(server_secrets.value('ACCOUNT_ENCRYPTION_KEY').encode())
        except Exception:raise ValueError('ACCOUNT_ENCRYPTION_KEY 配置无效，请使用有效的 Fernet 密钥文件') from None
    if prod:
        registry=data_paths.account_root()/'accounts.db'
        if registry.exists():
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(registry.as_uri()+'?mode=ro',uri=True)) as con:
                tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                encrypted=('account_mfa' in tables and con.execute('SELECT 1 FROM account_mfa WHERE secret IS NOT NULL OR pending IS NOT NULL LIMIT 1').fetchone()) or ('account_settings' in tables and con.execute("SELECT 1 FROM account_settings WHERE key='model_key_enc' LIMIT 1").fetchone())
            if encrypted and not server_secrets.value('ACCOUNT_ENCRYPTION_KEY'):raise ValueError('加密账号配置需要 ACCOUNT_ENCRYPTION_KEY_FILE；请从受保护的密钥备份配置后启动')
    mode=os.getenv('PLANNER_MODE','demo').lower()
    if mode not in ('demo','llm'):raise ValueError('PLANNER_MODE 应为 demo 或 llm')
    ready=bool(server_secrets.value('LLM_API_KEY')) if mode=='llm' else False
    if prod and mode=='llm' and not ready:raise ValueError('生产模型模式缺少服务端密钥')
    return dict(deployment='production' if prod else 'development',accounts=data_paths.account_mode(),hosts=hosts(),trusted_proxies=proxy_ips(),model_mode=mode,model_ready=ready,external_worker=os.getenv('PLANNER_EXTERNAL_WORKER','0')=='1')

def headers(response,https):
    if production():
        response.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'same-origin','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-src 'self' https://player.bilibili.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"})
        if https:response.headers['Strict-Transport-Security']='max-age=31536000'
    return response

class BodyLimitMiddleware:
    """Reject oversized JSON/chunked uploads before application body parsing."""
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        # This endpoint validates and caps the file as it writes incoming chunks.
        if scope.get('method')=='POST' and re.fullmatch(r'/api/v1/study-sets/[^/]+/source-imports/upload',scope.get('path','')):
            return await self.app(scope,receive,send)
        from starlette.responses import JSONResponse
        limit=20*1024*1024;length=dict(scope.get('headers',[])).get(b'content-length')
        if length:
            try:
                if int(length)>limit:return await JSONResponse({'detail':'请求正文最多 20MB，请拆分上传'},status_code=413)(scope,receive,send)
            except ValueError:return await JSONResponse({'detail':'请求长度无效'},status_code=400)(scope,receive,send)
        chunks=[];size=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect':return
            chunk=message.get('body',b'');size+=len(chunk)
            if size>limit:return await JSONResponse({'detail':'请求正文最多 20MB，请拆分上传'},status_code=413)(scope,receive,send)
            chunks.append(chunk)
            if not message.get('more_body'):break
        body=b''.join(chunks);used=False
        async def replay():
            nonlocal used
            if not used:used=True;return dict(type='http.request',body=body,more_body=False)
            return await receive()
        return await self.app(scope,replay,send)
