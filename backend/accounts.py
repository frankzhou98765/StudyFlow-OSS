"""Account registration, recovery and private workspaces with revocable sessions."""
from contextlib import contextmanager, nullcontext
from hashlib import scrypt,sha256
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from uuid import uuid4
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel,Field,ConfigDict
from . import data_paths

router=APIRouter(prefix='/api/auth')
COOKIE='zhixu_session'
SESSION_SECONDS=8*60*60
IDLE_SECONDS=60*60
MIN_PASSWORD_LENGTH=6
PUBLIC_PATHS={'/api/health','/api/auth/login','/api/auth/status','/api/auth/register','/api/auth/recover','/api/auth/guest','/api/auth/deletion/cancel','/api/auth/email/recover','/api/auth/email/confirm','/api/auth/reset/confirm'}

@contextmanager
def registry():
    root=data_paths.account_root();root.mkdir(parents=True,exist_ok=True)
    if (root/'.incomplete').exists():raise RuntimeError('账号空间迁移或恢复尚未完成，暂时不能开放')
    con=sqlite3.connect(root/'accounts.db',timeout=10)
    con.row_factory=sqlite3.Row
    con.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,password TEXT NOT NULL,name TEXT NOT NULL,active INTEGER NOT NULL,created REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS login_sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL,csrf TEXT NOT NULL,created REAL NOT NULL,seen REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS login_attempts(bucket TEXT PRIMARY KEY,started REAL NOT NULL,count INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS work_hints(user_id TEXT,lane TEXT,version INTEGER NOT NULL,updated REAL NOT NULL,PRIMARY KEY(user_id,lane));
      CREATE TABLE IF NOT EXISTS recovery_codes(user_id TEXT PRIMARY KEY,digest TEXT NOT NULL,created REAL NOT NULL);
      CREATE INDEX IF NOT EXISTS sessions_user ON login_sessions(user_id);''')
    from .account_management import schema
    schema(con)
    try:
        with con:yield con
    finally:con.close()

def secure_cookie():return os.getenv('PLANNER_COOKIE_SECURE','1')!='0'

def registration_open():
    value=os.getenv('PLANNER_REGISTRATION','closed')
    if value not in ('open','closed'):raise ValueError('PLANNER_REGISTRATION 必须为 open 或 closed')
    if not data_paths.account_mode():return False
    from .account_management import settings
    return settings()['registration_open']

def require_accounts():
    if not data_paths.account_mode():raise HTTPException(404,'当前为本地个人空间')

def display_name(value):
    value=value.strip()
    if not value or len(value)>80 or any(ord(c)<32 for c in value):raise ValueError('请填写 1–80 字符的显示名称')
    return value

def username(value):
    value=value.strip().lower()
    if not re.fullmatch('[a-z0-9_.-]{3,64}',value):raise ValueError('账号需为 3–64 位字母、数字、点、横线或下划线')
    return value

def password_hash(password,salt=None):
    if not MIN_PASSWORD_LENGTH<=len(password)<=256:raise ValueError(f'密码需为 {MIN_PASSWORD_LENGTH}–256 个字符')
    salt=salt or secrets.token_bytes(16)
    digest=scrypt(password.encode('utf-8'),salt=salt,n=32768,r=8,p=3,maxmem=64*1024*1024,dklen=32)
    return salt.hex()+':'+digest.hex()

def matches_password(password,stored):
    # Unknown accounts perform the same KDF work and receive the same failure message.
    if stored=='!guest':return False
    salt=bytes.fromhex(stored.split(':')[0]) if stored else bytes(16)
    actual=password_hash(password,salt)
    return bool(stored) and hmac.compare_digest(actual,stored)

def create_user(login,password,name):
    login=username(login);name=display_name(name)
    hashed=password_hash(password);user_id=uuid4().hex
    with registry() as con:
        try:con.execute('INSERT INTO users VALUES (?,?,?,?,1,?)',(user_id,login,hashed,name,time.time()))
        except sqlite3.IntegrityError:raise ValueError('账号已存在') from None
    return dict(id=user_id,username=login,name=name)

def active_user_ids():
    with registry() as con:return [r[0] for r in con.execute('SELECT id FROM users WHERE active=1 ORDER BY created,id')]

def manage_user(login,*,password=None,active=None):
    login=username(login);hashed=password_hash(password) if password is not None else None
    with registry() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT id FROM users WHERE username=?',(login,)).fetchone()
        if not row:raise ValueError('账号不存在')
        from .account_management import protect_owner
        protect_owner(con,row['id'],active=active)
        if hashed:
            con.execute('UPDATE users SET password=? WHERE id=?',(hashed,row['id']))
            con.execute('DELETE FROM recovery_codes WHERE user_id=?',(row['id'],))
        if active is not None:con.execute('UPDATE users SET active=? WHERE id=?',(int(active),row['id']))
        if active is False:con.execute('DELETE FROM work_hints WHERE user_id=?',(row['id'],))
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(row['id'],))

def public_user(row):
    from .account_management import details
    with registry() as con:d=details(con,row['id'])
    return dict(id=row['id'],username=row['username'],name=row['name'],role=d['role'],kind=d['kind'])

def session(request,touch=True,con=None):
    raw=request.cookies.get(COOKIE,'')
    if not raw or len(raw)>100:return None
    token=sha256(raw.encode()).hexdigest();now=time.time()
    with (registry() if con is None else nullcontext(con)) as con:
        row=con.execute('SELECT s.*,u.id,u.username,u.name,u.active FROM login_sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?',(token,)).fetchone()
        if not row:return None
        from .account_management import details,session_metadata
        d=details(con,row['id'])
        if d['deletion_at'] or d['kind']=='guest' and (d['guest_until'] or 0)<now:
            con.execute('DELETE FROM login_sessions WHERE token=?',(token,));return None
        if not row['active'] or now-row['created']>=SESSION_SECONDS or now-row['seen']>=IDLE_SECONDS:
            con.execute('DELETE FROM login_sessions WHERE token=?',(token,));return None
        if touch:
            session_metadata(con,token,request)
            if now-row['seen']>=60:con.execute('UPDATE login_sessions SET seen=? WHERE token=?',(now,token))
            if d['kind']=='guest':con.execute('UPDATE account_details SET guest_until=? WHERE user_id=?',(now+86400,row['id']))
        return dict(user=dict(id=row['id'],username=row['username'],name=row['name'],role=d['role'],kind=d['kind']),csrf=row['csrf'],token_hash=token)

def csrf_token(request,local_token):
    identity=getattr(request.state,'identity',None)
    return identity['csrf'] if identity else local_token

def verify_write(request,local_token):
    value=request.headers.get('x-session-token','')
    if not hmac.compare_digest(value,csrf_token(request,local_token)):raise HTTPException(403,'会话校验失败，请刷新页面后重试')

class Login(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=1,max_length=64)
    password:str=Field(min_length=MIN_PASSWORD_LENGTH,max_length=256,repr=False)
    otp:str=Field(default='',max_length=100,repr=False)

class Register(Login):
    name:str=Field(min_length=1,max_length=80)
    guest_id:str|None=Field(default=None,pattern='^[a-f0-9]{32}$')

class SignIn(Login):
    expected_user_id:str|None=Field(default=None,pattern='^[a-f0-9]{32}$')

class Recover(Login):
    recovery_code:str=Field(min_length=1,max_length=100,repr=False)

class Profile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=80)

class PasswordChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password:str=Field(min_length=MIN_PASSWORD_LENGTH,max_length=256,repr=False)
    password:str=Field(min_length=MIN_PASSWORD_LENGTH,max_length=256,repr=False)
    otp:str=Field(default='',max_length=100,repr=False)

class PasswordProof(BaseModel):
    model_config=ConfigDict(extra='forbid')
    current_password:str=Field(min_length=MIN_PASSWORD_LENGTH,max_length=256,repr=False)
    otp:str=Field(default='',max_length=100,repr=False)

def json_reply(data,status=200):return JSONResponse(dict(data=data),status_code=status,headers={'Cache-Control':'no-store'})

@router.get('/status')
def status(request:Request):
    enabled=data_paths.account_mode();identity=session(request) if enabled else None
    from . import account_management,account_mail
    upgraded=None
    recovery_pending=False
    if enabled and request.cookies.get(COOKIE):
        with registry() as con:
            if identity:
                recovery_pending=bool(con.execute("SELECT 1 FROM account_actions WHERE digest=? AND kind='save-recovery'",('save-recovery:'+identity['user']['id'],)).fetchone())
            else:
                row=upgrade_receipt(con,request)
                if row:upgraded=row['user_id']
    return json_reply(dict(enabled=enabled,registration_open=registration_open(),guest_enabled=enabled and account_management.settings()['guest_enabled'],mail_ready=account_mail.ready(),
                           user=identity['user'] if identity else None,csrf=identity['csrf'] if identity else None,upgraded_guest_id=upgraded,recovery_pending=recovery_pending))

def upgrade_receipt(con,request):
    token=sha256(request.cookies.get(COOKIE,'').encode()).hexdigest()
    return con.execute("SELECT user_id FROM account_actions WHERE digest=? AND kind='guest-upgrade' AND expires>?",('upgrade:'+token,time.time())).fetchone()

def throttle(con,login,client):
    now=time.time()
    con.execute('BEGIN IMMEDIATE')
    con.execute('DELETE FROM login_attempts WHERE started<?',(now-900,))
    category=login.split(':',1)[0]
    if category not in ('guest','register','recover','reauth','report','mfa','email','email-confirm','email-recover','reset-confirm','cancel'):category='login'
    keys=[('user:'+login,8),('ip:'+category+':'+client,30)]
    for label,limit in keys:
        key=sha256(label.encode()).hexdigest();row=con.execute('SELECT count FROM login_attempts WHERE bucket=?',(key,)).fetchone()
        if row and row[0]>=limit:raise HTTPException(429,'尝试次数过多，请 15 分钟后重试')
    for label,_ in keys:con.execute('INSERT INTO login_attempts VALUES (?,?,1) ON CONFLICT(bucket) DO UPDATE SET count=count+1',(sha256(label.encode()).hexdigest(),now))
    con.commit()

@router.post('/login')
def login(value:SignIn,request:Request):
    require_accounts()
    name=value.username.strip().lower()
    with registry() as con:
        throttle(con,name,request.client.host if request.client else 'unknown')
        row=con.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
    valid=matches_password(value.password,row['password'] if row else None)
    if not valid or not row['active']:raise HTTPException(401,'账号或密码不正确')
    with registry() as con:
        con.execute('BEGIN IMMEDIATE')
        con.execute('DELETE FROM login_attempts WHERE bucket=?',(sha256(('user:'+name).encode()).hexdigest(),))
        # Recheck the credential inside the write transaction: a concurrent password
        # reset/disable cannot leave a newly issued session using old credentials.
        current=con.execute('SELECT * FROM users WHERE id=?',(row['id'],)).fetchone()
        if not current or not current['active'] or current['password']!=row['password']:raise HTTPException(401,'账号或密码不正确')
        if value.expected_user_id and value.expected_user_id!=current['id']:
            raise HTTPException(409,'请输入刚刚为原游客空间注册的账号')
        if owner:=request.headers.get('x-workspace-user'):
            source=session(request,touch=False,con=con)
            if not source or source['user']['id']!=owner or source['csrf']!=request.headers.get('x-session-token'):
                raise HTTPException(409,'当前学习空间已切换，请重新核对身份')
        from .account_security import check_mfa
        checked=check_mfa(con,row['id'],value.otp)
        raw,csrf=issue_session(con,row['id'],request)
        if checked:con.execute('UPDATE session_details SET mfa_at=? WHERE token=?',(time.time(),sha256(raw.encode()).hexdigest()))
    return session_reply(raw,dict(user=public_user(current),csrf=csrf))

def issue_session(con,user_id,request=None):
    raw=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);now=time.time()
    con.execute('DELETE FROM login_sessions WHERE created<? OR seen<?',(now-SESSION_SECONDS,now-IDLE_SECONDS))
    con.execute('INSERT INTO login_sessions VALUES (?,?,?,?,?)',(sha256(raw.encode()).hexdigest(),user_id,csrf,now,now))
    from .account_management import session_metadata
    session_metadata(con,sha256(raw.encode()).hexdigest(),request)
    return raw,csrf

def session_reply(raw,data,status=200):
    reply=json_reply(data,status)
    reply.set_cookie(COOKIE,raw,max_age=SESSION_SECONDS,httponly=True,secure=secure_cookie(),samesite='lax',path='/')
    return reply

def new_recovery(con,user_id):
    # High-entropy secret, not a short numeric code. Plaintext is returned once.
    code='SF-'+secrets.token_urlsafe(32)
    con.execute('INSERT OR REPLACE INTO recovery_codes VALUES (?,?,?)',(user_id,sha256(code.encode()).hexdigest(),time.time()))
    return code

def client_address(request):return request.client.host if request.client else 'unknown'

def identity(request):
    require_accounts()
    value=getattr(request.state,'identity',None)
    if not value:raise HTTPException(401,'请先登录学习空间')
    return value

def credential_row(con,request,password):
    value=identity(request)
    throttle(con,'reauth:'+value['user']['id'],client_address(request))
    row=con.execute('SELECT * FROM users WHERE id=?',(value['user']['id'],)).fetchone()
    if not row or not row['active'] or not matches_password(password,row['password']):raise HTTPException(401,'当前密码不正确')
    return row

@router.post('/register')
def register(value:Register,request:Request):
    require_accounts()
    if not registration_open():raise HTTPException(403,'当前暂未开放注册，请联系管理员获取账号')
    name=username(value.username);label=display_name(value.name)
    with registry() as con:throttle(con,'register:'+name,client_address(request))
    hashed=password_hash(value.password);user_id=uuid4().hex
    with registry() as con:
        con.execute('BEGIN IMMEDIATE')
        from .account_management import settings
        if not settings(con)['registration_open']:raise HTTPException(403,'当前暂未开放注册')
        prior=session(request,touch=False,con=con)
        guest_id=prior['user']['id'] if prior and prior['user']['kind']=='guest' else None
        expected=value.guest_id or request.headers.get('x-workspace-user')
        if (expected and expected!=guest_id) or (prior and not guest_id) or (not prior and (request.headers.get('x-session-token') or upgrade_receipt(con,request))):
            raise HTTPException(409,'当前注册会话已改变，请核对原游客空间或使用刚注册的账号登录')
        if guest_id and not hmac.compare_digest(request.headers.get('x-session-token',''),prior['csrf']):
            raise HTTPException(403,'请从当前游客空间注册并保存')
        try:
            if guest_id:
                user_id=guest_id
                con.execute('UPDATE users SET username=?,password=?,name=? WHERE id=? AND active=1',(name,hashed,label,user_id))
                con.execute("UPDATE account_details SET kind='user',guest_until=NULL WHERE user_id=?",(user_id,))
                # This owner-only reminder ends when acknowledged; it contains no recovery credential.
                con.execute("INSERT INTO account_actions VALUES (?,?,'save-recovery','',0)",('save-recovery:'+user_id,user_id))
                # The revoked cookie can report completion, never authenticate or retrieve the code.
                con.execute("INSERT INTO account_actions SELECT 'upgrade:'||token,user_id,'guest-upgrade','',? FROM login_sessions WHERE user_id=?",(time.time()+86400,user_id))
                con.execute('DELETE FROM login_sessions WHERE user_id=?',(user_id,))
            else:con.execute('INSERT INTO users VALUES (?,?,?,?,1,?)',(user_id,name,hashed,label,time.time()))
        except sqlite3.IntegrityError:raise HTTPException(409,'该账号已被使用，请换一个账号，或使用原账号登录') from None
        recovery=new_recovery(con,user_id);raw,csrf=issue_session(con,user_id,request)
    return session_reply(raw,dict(user=dict(id=user_id,username=name,name=label,role='user',kind='user'),csrf=csrf,recovery_code=recovery),201)

@router.post('/recover')
def recover(value:Recover,request:Request):
    require_accounts();name=value.username.strip().lower()
    with registry() as con:
        throttle(con,'recover:'+name,client_address(request))
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT u.*,r.digest FROM users u LEFT JOIN recovery_codes r ON r.user_id=u.id WHERE u.username=?',(name,)).fetchone()
        expected=row['digest'] if row and row['digest'] else '0'*64
        valid=hmac.compare_digest(sha256(value.recovery_code.strip().encode()).hexdigest(),expected)
        if not valid or not row or not row['active']:raise HTTPException(401,'账号或恢复码不正确，或恢复码已失效')
        from .account_security import check_mfa
        check_mfa(con,row['id'],value.otp)
        hashed=password_hash(value.password)
        con.execute('UPDATE users SET password=? WHERE id=?',(hashed,row['id']))
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(row['id'],))
        recovery=new_recovery(con,row['id'])
    reply=json_reply(dict(changed=True,recovery_code=recovery))
    reply.delete_cookie(COOKIE,path='/',secure=secure_cookie(),httponly=True,samesite='lax')
    return reply

@router.get('/profile')
def profile(request:Request):
    value=identity(request)
    with registry() as con:
        has_recovery=bool(con.execute('SELECT 1 FROM recovery_codes WHERE user_id=?',(value['user']['id'],)).fetchone())
        count=con.execute('SELECT count(*) FROM login_sessions WHERE user_id=? AND created>? AND seen>?',(value['user']['id'],time.time()-SESSION_SECONDS,time.time()-IDLE_SECONDS)).fetchone()[0]
        imported=None
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_workspace_migrations'").fetchone():
            row=con.execute('SELECT payload FROM personal_workspace_migrations WHERE user_id=? ORDER BY rowid DESC LIMIT 1',(value['user']['id'],)).fetchone()
            if row:imported=json.loads(row[0])['summary']
        from .account_management import details
        d=details(con,value['user']['id'])
    from .account_mail import ready
    return json_reply(dict(user=value['user'],has_recovery_code=has_recovery,active_sessions=count,imported_workspace=imported,email=d['email'],email_verified=bool(d['email_verified']),mail_ready=ready()))

@router.patch('/profile')
def update_profile(value:Profile,request:Request):
    owner=identity(request)['user'];name=display_name(value.name)
    with registry() as con:con.execute('UPDATE users SET name=? WHERE id=?',(name,owner['id']))
    return json_reply(dict(user={**owner,'name':name}))

@router.post('/password')
def change_password(value:PasswordChange,request:Request):
    from .account_security import prove
    prove(request,value.current_password,value.otp)
    with registry() as con:
        row=credential_row(con,request,value.current_password)
        con.execute('BEGIN IMMEDIATE')
        updated=con.execute('UPDATE users SET password=? WHERE id=? AND password=? AND active=1',(password_hash(value.password),row['id'],row['password']))
        if updated.rowcount!=1:raise HTTPException(409,'账号状态已改变，请重新登录')
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(row['id'],))
    reply=json_reply(dict(changed=True))
    reply.delete_cookie(COOKIE,path='/',secure=secure_cookie(),httponly=True,samesite='lax')
    return reply

@router.post('/recovery-code')
def rotate_recovery(value:PasswordProof,request:Request):
    from .account_security import prove
    prove(request,value.current_password,value.otp)
    with registry() as con:
        row=credential_row(con,request,value.current_password)
        con.execute('BEGIN IMMEDIATE')
        current=con.execute('SELECT password,active FROM users WHERE id=?',(row['id'],)).fetchone()
        if not current['active'] or current['password']!=row['password']:raise HTTPException(409,'账号状态已改变，请重新登录')
        code=new_recovery(con,row['id'])
    return json_reply(dict(recovery_code=code))

@router.post('/recovery-code/acknowledge')
def acknowledge_recovery(request:Request):
    uid=identity(request)['user']['id']
    with registry() as con:con.execute("DELETE FROM account_actions WHERE user_id=? AND kind='save-recovery'",(uid,))
    return json_reply(dict(saved=True))

@router.post('/sessions/revoke-others')
def revoke_others(request:Request):
    value=identity(request)
    with registry() as con:con.execute('DELETE FROM login_sessions WHERE user_id=? AND token<>?',(value['user']['id'],value['token_hash']))
    return json_reply(dict(revoked=True))

@router.post('/logout')
def logout(request:Request):
    identity=getattr(request.state,'identity',None)
    if identity:
        with registry() as con:con.execute('DELETE FROM login_sessions WHERE token=?',(identity['token_hash'],))
    reply=json_reply(dict(signed_out=True));reply.delete_cookie(COOKIE,path='/',secure=secure_cookie(),httponly=True,samesite='lax');return reply
