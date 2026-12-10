"""Account administration, isolated trials and short-lived support grants."""
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import sqlite3
import time
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, HTTPException, Request, Query
from pydantic import BaseModel, ConfigDict, Field
from . import accounts, data_paths, deployment

router = APIRouter(prefix='/api/admin')
auth = APIRouter(prefix='/api/auth')
ROLES = ('user', 'admin', 'owner')


def schema(con):
    con.executescript('''
    CREATE TABLE IF NOT EXISTS account_details(user_id TEXT PRIMARY KEY,role TEXT NOT NULL DEFAULT 'user',kind TEXT NOT NULL DEFAULT 'user',email TEXT,email_verified INTEGER NOT NULL DEFAULT 0,guest_until REAL,deletion_at REAL);
    CREATE UNIQUE INDEX IF NOT EXISTS verified_email_unique ON account_details(email) WHERE email_verified=1;
    CREATE TABLE IF NOT EXISTS session_details(token TEXT PRIMARY KEY,public_id TEXT UNIQUE NOT NULL,label TEXT NOT NULL,created REAL NOT NULL,elevated_until REAL NOT NULL DEFAULT 0,mfa_at REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS admin_audit(id TEXT PRIMARY KEY,created REAL NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL,reason TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS account_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS personal_model_keys(user_id TEXT NOT NULL,provider TEXT NOT NULL,encrypted TEXT NOT NULL,
        suffix TEXT NOT NULL,models TEXT NOT NULL,revision TEXT NOT NULL,PRIMARY KEY(user_id,provider));
    CREATE TABLE IF NOT EXISTS account_actions(digest TEXT PRIMARY KEY,user_id TEXT NOT NULL,kind TEXT NOT NULL,value TEXT NOT NULL,expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS account_mfa(user_id TEXT PRIMARY KEY,secret TEXT,pending TEXT,pending_until REAL,last_counter INTEGER NOT NULL DEFAULT -1,backups TEXT NOT NULL DEFAULT '[]');
    CREATE TABLE IF NOT EXISTS support_reports(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,created REAL NOT NULL,session_id TEXT,description TEXT NOT NULL,consent INTEGER NOT NULL,status TEXT NOT NULL,response TEXT NOT NULL,expires REAL NOT NULL,snapshot TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS debug_grants(user_id TEXT NOT NULL,session_id TEXT NOT NULL,expires REAL NOT NULL,PRIMARY KEY(user_id,session_id));
    ''')


def details(con, uid):
    row = con.execute('SELECT * FROM account_details WHERE user_id=?', (uid,)).fetchone()
    return dict(row) if row else dict(user_id=uid, role='user', kind='user', email=None, email_verified=0, guest_until=None, deletion_at=None)


def ensure_details(con, uid):
    con.execute('INSERT OR IGNORE INTO account_details(user_id) VALUES (?)', (uid,))


def audit(con, actor, action, target='', reason=''):
    con.execute('INSERT INTO admin_audit VALUES (?,?,?,?,?,?)', (uuid4().hex,time.time(),actor,action,target,str(reason)[:500]))
    con.execute('DELETE FROM admin_audit WHERE created<?', (time.time()-90*86400,))
    con.execute('DELETE FROM admin_audit WHERE id IN (SELECT id FROM admin_audit ORDER BY created DESC LIMIT -1 OFFSET 10000)')


def settings(con=None):
    value = dict(registration_open=os.getenv('PLANNER_REGISTRATION','closed')=='open', guest_enabled=os.getenv('PLANNER_GUEST_ENABLED','1')=='1', detail_success=150,detail_failed=50,detail_days=7,detail_mb=50)
    if con is None:
        with accounts.registry() as con:return settings(con)
    for row in con.execute('SELECT key,value FROM account_settings'):
        if row[0] in value:value[row[0]]=json.loads(row[1])
    return value


def is_guest(uid=None):
    if uid is None and data_paths.current_kind() is not None:return data_paths.current_kind()=='guest'
    uid = uid or data_paths.current_user_id()
    if not data_paths.account_mode() or not uid:return False
    with accounts.registry() as con:return details(con,uid)['kind']=='guest'


def session_metadata(con, token, request=None):
    # Browser descriptions are untrusted labels, never precise device identities.
    agent = request.headers.get('user-agent','') if request else ''
    browser = next((label for key,label in [('Edg/','Edge'),('Firefox/','Firefox'),('Chrome/','Chrome'),('Safari/','Safari')] if key in agent),'浏览器')
    platform = next((label for key,label in [('Android','Android'),('iPhone','iOS'),('Windows','Windows'),('Macintosh','macOS'),('Linux','Linux')] if key in agent),'未知系统')
    con.execute('INSERT OR IGNORE INTO session_details(token,public_id,label,created) VALUES (?,?,?,?)',(token,uuid4().hex,browser+' · '+platform,time.time()))


def grant_role(login, role):
    if role not in ROLES:raise ValueError('无效角色')
    with accounts.registry() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM users WHERE username=?',(accounts.username(login),)).fetchone()
        if not row or not row['active']:raise ValueError('账号不存在或已禁用')
        protect_owner(con,row['id'],role=role)
        ensure_details(con,row['id'])
        if details(con,row['id'])['kind']=='guest':raise ValueError('游客不能成为管理员')
        con.execute('UPDATE account_details SET role=? WHERE user_id=?',(role,row['id']))
        con.execute('UPDATE session_details SET elevated_until=0 WHERE token IN (SELECT token FROM login_sessions WHERE user_id=?)',(row['id'],))
        audit(con,'operator','role.change',row['id'],role)


def protect_owner(con, uid, *, role=None, active=None):
    if details(con,uid)['role']=='owner' and (role not in (None,'owner') or active is False):
        count=con.execute("SELECT count(*) FROM users u JOIN account_details d ON u.id=d.user_id WHERE d.role='owner' AND u.active=1").fetchone()[0]
        if count<=1:raise HTTPException(409,'不能禁用、注销或降级最后一个站点所有者')


def administrator(request, *, owner=False, elevated=False):
    identity=accounts.identity(request)
    with accounts.registry() as con:
        current=con.execute('SELECT active FROM users WHERE id=?',(identity['user']['id'],)).fetchone()
        d=details(con,identity['user']['id'])
        if not current or not current['active'] or d['role'] not in ('admin','owner') or owner and d['role']!='owner':raise HTTPException(403,'没有此管理权限')
        meta=con.execute('SELECT * FROM session_details WHERE token=?',(identity['token_hash'],)).fetchone()
        if elevated and (not meta or meta['elevated_until']<time.time()):raise HTTPException(403,'请先验证管理身份，验证有效期为10分钟')
        if deployment.production():
            mfa=con.execute('SELECT secret FROM account_mfa WHERE user_id=?',(identity['user']['id'],)).fetchone()
            if not mfa or not mfa['secret']:raise HTTPException(403,'公开部署的管理账号须先在账号与安全中启用两步验证')
    return identity['user']


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Proof(Input):
    password:str=Field(min_length=6,max_length=256,repr=False)
    otp:str=Field(default='',max_length=100,repr=False)


class UserChange(Input):
    active:bool|None=None
    role:Literal['user','admin','owner']|None=None
    reason:str=Field(min_length=2,max_length=500)


class UserCreate(Input):
    username:str=Field(min_length=3,max_length=64)
    name:str=Field(min_length=1,max_length=80)


class Settings(Input):
    registration_open:bool
    guest_enabled:bool
    detail_success:int=Field(ge=0,le=1000)
    detail_failed:int=Field(ge=0,le=200)
    detail_days:int=Field(ge=1,le=30)
    detail_mb:int=Field(ge=1,le=100)


class ModelSettings(Input):
    model:Literal['deepseek-flash','deepseek-v4-pro']
    api_key:str=Field(default='',max_length=256,repr=False)


@router.put('/model')
def update_model(value:ModelSettings,request:Request):
    actor=administrator(request,owner=True,elevated=True)
    from urllib.parse import urlsplit
    from . import account_security
    if urlsplit(os.getenv('LLM_BASE_URL','https://api.deepseek.com')).hostname!='api.deepseek.com':raise HTTPException(409,'兼容服务请通过服务器配置管理，后台仅支持 DeepSeek 官方地址')
    encrypted=None
    if value.api_key:
        if not re.fullmatch(r'sk-[A-Za-z0-9_-]{10,200}',value.api_key):raise HTTPException(422,'密钥格式无效')
        encrypted=account_security.cipher().encrypt(value.api_key.encode()).decode()
    with accounts.registry() as con:
        con.execute('INSERT OR REPLACE INTO account_settings VALUES (?,?)',('model_name',json.dumps(value.model)))
        if encrypted:con.execute('INSERT OR REPLACE INTO account_settings VALUES (?,?)',('model_key_enc',json.dumps(encrypted)))
        audit(con,actor['id'],'model.update',reason=value.model+'；'+('替换密钥' if encrypted else '保留密钥'))
    return accounts.json_reply(dict(updated=True,model=value.model,key_changed=bool(encrypted)))


@router.post('/verify')
def verify(value:Proof,request:Request):
    user=administrator(request)
    from . import account_security
    account_security.prove(request,value.password,value.otp)
    with accounts.registry() as con:
        con.execute('UPDATE session_details SET elevated_until=? WHERE token=?',(time.time()+600,accounts.identity(request)['token_hash']))
        audit(con,user['id'],'admin.verify')
    return accounts.json_reply(dict(verified=True,expires_in=600))


@router.get('/overview')
def overview(request:Request):
    user=administrator(request)
    from . import diagnostics, account_mail, llm
    with accounts.registry() as con:
        rows=con.execute("SELECT count(*),sum(active),sum(created>?) FROM users u WHERE NOT EXISTS(SELECT 1 FROM account_details d WHERE d.user_id=u.id AND d.kind='guest')",(time.time()-86400,)).fetchone()
        meta=con.execute('SELECT elevated_until FROM session_details WHERE token=?',(accounts.identity(request)['token_hash'],)).fetchone()
        metrics=diagnostics.overview()
        metrics['report_snapshot_bytes']=con.execute("SELECT COALESCE(SUM(length(CAST(snapshot AS BLOB))),0) FROM support_reports WHERE snapshot!='[]'").fetchone()[0]
        metrics['detail_bytes']+=metrics['report_snapshot_bytes']
        return accounts.json_reply(dict(role=details(con,user['id'])['role'],verified_until=meta[0] if meta else 0,users=rows[0],active_users=rows[1] or 0,new_users=rows[2] or 0,guests=con.execute("SELECT count(*) FROM account_details d JOIN users u ON u.id=d.user_id WHERE kind='guest' AND active=1").fetchone()[0],settings=settings(con),mail_ready=account_mail.ready(),model=llm.configuration(),diagnostics=metrics))


@router.get('/users')
def users(request:Request,q:str=Query(default='',max_length=100),offset:int=Query(default=0,ge=0),
          limit:int=Query(default=30,ge=1,le=100),status:Literal['all','active','disabled','deleting']='all'):
    administrator(request)
    conditions={
        'all':'',
        'active':' AND u.active=1 AND d.deletion_at IS NULL',
        'disabled':' AND u.active=0 AND d.deletion_at IS NULL',
        'deleting':' AND d.deletion_at IS NOT NULL',
    }
    with accounts.registry() as con:
        rows=con.execute("""SELECT u.id,u.username,u.name,u.active,u.created,COALESCE(d.role,'user') role,
                COALESCE(d.kind,'user') kind,d.deletion_at,
                (SELECT MAX(seen) FROM login_sessions s WHERE s.user_id=u.id) last_seen
                FROM users u LEFT JOIN account_details d ON d.user_id=u.id
                WHERE (instr(lower(u.username),lower(?)) OR instr(lower(u.name),lower(?)))"""
                + conditions[status] + ' ORDER BY u.created DESC LIMIT ? OFFSET ?',(q,q,limit,offset)).fetchall()
    return accounts.json_reply([dict(r) for r in rows])


@router.post('/users',status_code=201)
def create_user(value:UserCreate,request:Request):
    actor=administrator(request,elevated=True)
    # A one-time setup token is handed to the intended recipient; no shared password.
    user=accounts.create_user(value.username,secrets.token_urlsafe(48),value.name)
    from . import account_mail
    with accounts.registry() as con:
        token=account_mail.new_action(con,user['id'],'reset','',3600)
        audit(con,actor['id'],'user.create',user['id'])
    return accounts.json_reply(dict(user=user,setup_token=token,expires_in=3600),201)


@router.patch('/users/{uid}')
def change_user(uid:str,value:UserChange,request:Request):
    actor=administrator(request,owner=value.role is not None,elevated=True)
    with accounts.registry() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not row:raise HTTPException(404,'账号不存在')
        d=details(con,uid)
        if actor['role']!='owner' and d['role']!='user':raise HTTPException(403,'只能管理普通账号')
        if d['kind']=='guest' and value.role is not None:raise HTTPException(409,'游客不能获得管理权限')
        if d['deletion_at'] and value.active:raise HTTPException(409,'待注销账号须由本人取消注销')
        protect_owner(con,uid,role=value.role,active=value.active)
        if value.active is not None:con.execute('UPDATE users SET active=? WHERE id=?',(int(value.active),uid))
        if value.role is not None:
            ensure_details(con,uid);con.execute('UPDATE account_details SET role=? WHERE user_id=?',(value.role,uid))
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(uid,))
        con.execute('DELETE FROM work_hints WHERE user_id=?',(uid,))
        audit(con,actor['id'],'user.update',uid,value.reason+' '+json.dumps(value.model_dump(exclude={'reason'})))
    return accounts.json_reply(dict(updated=True))


@router.post('/users/{uid}/reset')
def reset_user(uid:str,request:Request):
    actor=administrator(request,elevated=True)
    from . import account_mail
    with accounts.registry() as con:
        row=con.execute('SELECT active FROM users WHERE id=?',(uid,)).fetchone()
        d=details(con,uid)
        if not row or not row['active']:raise HTTPException(404,'账号不存在或不可用')
        if d['role']!='user' or d['kind']=='guest':raise HTTPException(403,'后台重置仅适用于普通账号；管理账号使用恢复码或服务器恢复')
        token=account_mail.new_action(con,uid,'reset','',3600)
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(uid,))
        audit(con,actor['id'],'user.reset',uid,'核实身份后交付一次性重置凭据')
    return accounts.json_reply(dict(setup_token=token,expires_in=3600))


@router.put('/settings')
def update_settings(value:Settings,request:Request):
    actor=administrator(request,owner=True,elevated=True)
    with accounts.registry() as con:
        for k,v in value.model_dump().items():con.execute('INSERT OR REPLACE INTO account_settings VALUES (?,?)',(k,json.dumps(v)))
        audit(con,actor['id'],'settings.update',reason=json.dumps(value.model_dump()))
    from . import diagnostics
    diagnostics.prune()
    return accounts.json_reply(value.model_dump())


@router.get('/audit')
def audit_list(request:Request,offset:int=Query(default=0,ge=0)):
    administrator(request,elevated=True)
    with accounts.registry() as con:
        return accounts.json_reply([dict(r) for r in con.execute('SELECT * FROM admin_audit ORDER BY created DESC LIMIT 50 OFFSET ?',(offset,))])


@auth.post('/guest')
def guest(request:Request):
    accounts.require_accounts()
    if not settings()['guest_enabled']:raise HTTPException(403,'暂未开放游客体验')
    old=accounts.session(request)
    if old:return accounts.json_reply(dict(user=old['user'],csrf=old['csrf']))
    with accounts.registry() as con:
        accounts.throttle(con,'guest:'+accounts.client_address(request),accounts.client_address(request))
        uid=uuid4().hex
        con.execute('INSERT INTO users VALUES (?,?,?,?,1,?)',(uid,'guest_'+uid,'!guest','体验学习者',time.time()))
        con.execute("INSERT INTO account_details(user_id,kind,guest_until) VALUES (?,'guest',?)",(uid,time.time()+86400))
        raw,csrf=accounts.issue_session(con,uid,request)
        user=dict(id=uid,username='guest_'+uid,name='体验学习者',role='user',kind='guest')
    from . import db
    from .planner import sample_state
    demo=sample_state()
    with data_paths.tenant(uid):db.create(demo)
    return accounts.session_reply(raw,dict(user=user,csrf=csrf,demo_set_id=demo['goal']['study_set_id']),201)


@auth.get('/sessions')
def sessions(request:Request):
    who=accounts.identity(request)
    with accounts.registry() as con:
        rows=con.execute('SELECT s.token,s.created,s.seen,d.public_id,d.label FROM login_sessions s LEFT JOIN session_details d ON d.token=s.token WHERE s.user_id=? AND s.created>? AND s.seen>? ORDER BY s.seen DESC',(who['user']['id'],time.time()-accounts.SESSION_SECONDS,time.time()-accounts.IDLE_SECONDS)).fetchall()
        result=[]
        for row in rows:
            if not row['public_id']:session_metadata(con,row['token'])
            meta=con.execute('SELECT public_id,label FROM session_details WHERE token=?',(row['token'],)).fetchone()
            result.append(dict(id=meta[0],label=meta[1],created=row['created'],seen=row['seen'],current=row['token']==who['token_hash']))
    return accounts.json_reply(result)


@auth.delete('/sessions/{sid}')
def revoke_session(sid:str,request:Request):
    who=accounts.identity(request)
    with accounts.registry() as con:
        row=con.execute('SELECT s.token FROM login_sessions s JOIN session_details d ON d.token=s.token WHERE s.user_id=? AND d.public_id=?',(who['user']['id'],sid)).fetchone()
        if not row:raise HTTPException(404,'登录会话不存在')
        con.execute('DELETE FROM login_sessions WHERE token=?',(row[0],))
    return accounts.json_reply(dict(revoked=True,current=row[0]==who['token_hash']))


@auth.post('/deletion')
def request_deletion(value:Proof,request:Request):
    who=accounts.identity(request)
    from . import account_security
    account_security.prove(request,value.password,value.otp)
    with accounts.registry() as con:
        con.execute('BEGIN IMMEDIATE');uid=who['user']['id'];protect_owner(con,uid,active=False)
        ensure_details(con,uid)
        con.execute('UPDATE account_details SET deletion_at=? WHERE user_id=?',(time.time()+7*86400,uid))
        con.execute('UPDATE users SET active=0 WHERE id=?',(uid,))
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(uid,));con.execute('DELETE FROM work_hints WHERE user_id=?',(uid,))
        con.execute('DELETE FROM account_actions WHERE user_id=?',(uid,));con.execute('DELETE FROM debug_grants WHERE user_id=?',(uid,))
        audit(con,uid,'account.deletion.request',uid,'7天撤回期')
    reply=accounts.json_reply(dict(requested=True,grace_days=7));reply.delete_cookie(accounts.COOKIE,path='/');return reply


class CancelDeletion(accounts.Login):pass


@auth.post('/deletion/cancel')
def cancel_deletion(value:CancelDeletion,request:Request):
    from . import account_security
    with accounts.registry() as con:
        accounts.throttle(con,'cancel:'+value.username,accounts.client_address(request))
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM users WHERE username=?',(value.username.strip().lower(),)).fetchone()
        d=details(con,row['id']) if row else {}
        if not row or not d.get('deletion_at') or d['deletion_at']<=time.time() or not accounts.matches_password(value.password,row['password']):raise HTTPException(401,'无法恢复此账号，请核对账号、密码和撤回期限')
        account_security.check_mfa(con,row['id'],value.otp)
        con.execute('UPDATE users SET active=1 WHERE id=?',(row['id'],));con.execute('UPDATE account_details SET deletion_at=NULL WHERE user_id=?',(row['id'],))
        audit(con,row['id'],'account.deletion.cancel',row['id'])
    return accounts.json_reply(dict(restored=True))


class Report(Input):
    description:str=Field(min_length=2,max_length=2000)
    session_id:str|None=Field(default=None,max_length=64)
    consent:bool=False


@auth.post('/reports')
def report_problem(value:Report,request:Request):
    who=accounts.identity(request);snapshot=[]
    from . import db,storage
    from .diagnostics import sanitize
    # Hold the learning lock until the snapshot has been recorded for this owner.
    with (db.atomic() if value.session_id else nullcontext()) as learning:
        if learning:
            conversation=storage.get(learning,'sessions',value.session_id)
            if value.consent:snapshot=[dict(role=m['role'],content=m['content'][:2000]) for m in conversation.get('messages',[])[-8:]]
        with accounts.registry() as con:
            accounts.throttle(con,'report:'+who['user']['id'],accounts.client_address(request))
            rid=uuid4().hex
            con.execute('INSERT INTO support_reports VALUES (?,?,?,?,?,?,?,?,?,?)',(rid,who['user']['id'],time.time(),value.session_id,value.description,int(value.consent),'open','',time.time()+7*86400,json.dumps(sanitize(snapshot),ensure_ascii=False)))
            if value.consent and value.session_id:con.execute('INSERT OR REPLACE INTO debug_grants VALUES (?,?,?)',(who['user']['id'],value.session_id,time.time()+900))
    from . import diagnostics
    diagnostics.prune()
    return accounts.json_reply(dict(id=rid,debug_minutes=15 if value.consent and value.session_id else 0),201)


@auth.get('/reports')
def own_reports(request:Request):
    uid=accounts.identity(request)['user']['id']
    with accounts.registry() as con:return accounts.json_reply([dict(r) for r in con.execute('SELECT id,created,description,status,response,consent FROM support_reports WHERE user_id=? ORDER BY created DESC LIMIT 30',(uid,))])


@auth.get('/reports/{rid}')
def own_report(rid:str,request:Request):
    uid=accounts.identity(request)['user']['id']
    with accounts.registry() as con:
        row=con.execute('SELECT id,created,description,status,response,consent FROM support_reports WHERE user_id=? AND id=?',(uid,rid)).fetchone()
    if not row:raise HTTPException(404,'反馈不存在')
    return accounts.json_reply(dict(row))


@auth.delete('/reports/{rid}/consent')
def revoke_consent(rid:str,request:Request):
    uid=accounts.identity(request)['user']['id']
    with accounts.registry() as con:
        row=con.execute('SELECT session_id FROM support_reports WHERE id=? AND user_id=?',(rid,uid)).fetchone()
        if not row:raise HTTPException(404,'反馈不存在')
        con.execute("UPDATE support_reports SET consent=0,snapshot='[]' WHERE id=?",(rid,))
        con.execute('DELETE FROM debug_grants WHERE user_id=? AND session_id=?',(uid,row[0]))
    from . import diagnostics
    if row[0]:diagnostics.remove_details(uid,session_id=row[0])
    return accounts.json_reply(dict(revoked=True))


@router.get('/reports')
def reports(request:Request):
    administrator(request)
    with accounts.registry() as con:return accounts.json_reply([dict(r) for r in con.execute('SELECT id,user_id,created,session_id,description,consent,status,response FROM support_reports ORDER BY created DESC LIMIT 100')])


@router.get('/reports/{rid}')
def report_detail(rid:str,request:Request):
    actor=administrator(request,elevated=True)
    with accounts.registry() as con:
        row=con.execute('SELECT * FROM support_reports WHERE id=?',(rid,)).fetchone()
        if not row:raise HTTPException(404,'反馈不存在')
        result=dict(row);result['snapshot']=json.loads(row['snapshot']) if row['consent'] and row['expires']>time.time() else []
        audit(con,actor['id'],'report.read',rid)
    return accounts.json_reply(result)


class ReportReply(Input):
    response:str=Field(min_length=1,max_length=2000)
    status:Literal['open','investigating','resolved']='resolved'


@router.patch('/reports/{rid}')
def reply_report(rid:str,value:ReportReply,request:Request):
    actor=administrator(request,elevated=True)
    with accounts.registry() as con:
        if not con.execute('SELECT 1 FROM support_reports WHERE id=?',(rid,)).fetchone():raise HTTPException(404,'反馈不存在')
        con.execute('UPDATE support_reports SET response=?,status=? WHERE id=?',(value.response,value.status,rid));audit(con,actor['id'],'report.reply',rid)
    return accounts.json_reply(dict(updated=True))


def purge_space(uid):
    # Every deletion revalidates the literal tenant directory and all descendants.
    directory=data_paths.tenant_database(uid).parent
    if directory.exists():
        if directory.resolve()!=directory or any(p.is_symlink() or p.resolve()!=p for p in directory.rglob('*')):raise ValueError('拒绝清理包含链接的账号空间')
        shutil.rmtree(directory)


def maintain():
    """Idempotent worker maintenance; no deletion of ordinary learning records."""
    now=time.time()
    with accounts.registry() as con:
        due=[r[0] for r in con.execute("SELECT user_id FROM account_details WHERE (kind='guest' AND guest_until<?) OR deletion_at<?",(now,now))]
        con.execute("UPDATE support_reports SET snapshot='[]',consent=0 WHERE expires<?",(now,))
        con.execute('DELETE FROM support_reports WHERE created<?',(now-30*86400,))
        con.execute('DELETE FROM debug_grants WHERE expires<?',(now,));con.execute("DELETE FROM account_actions WHERE expires<? AND kind!='save-recovery'",(now,))
        con.execute('DELETE FROM session_details WHERE token NOT IN (SELECT token FROM login_sessions)')
        con.execute('DELETE FROM admin_audit WHERE created<?',(now-90*86400,))
    for uid in due:
        # Serialize against guest conversion and deletion cancellation.
        with accounts.registry() as con:
            con.execute('BEGIN IMMEDIATE');d=details(con,uid)
            if not ((d['kind']=='guest' and (d['guest_until'] or now+1)<now) or (d['deletion_at'] or now+1)<now):continue
            con.execute('UPDATE users SET active=0 WHERE id=?',(uid,))
            purge_space(uid)
            from . import diagnostics
            diagnostics.remove_details(uid)
            for table,col in [('login_sessions','user_id'),('recovery_codes','user_id'),('work_hints','user_id'),('account_details','user_id'),('account_mfa','user_id'),('account_actions','user_id'),('debug_grants','user_id'),('support_reports','user_id'),('personal_model_keys','user_id'),('users','id')]:con.execute('DELETE FROM '+table+' WHERE '+col+'=?',(uid,))
