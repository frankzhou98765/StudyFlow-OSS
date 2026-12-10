"""TOTP with encrypted server secrets, one-time recovery codes and replay checks."""
from hashlib import sha256
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import time
import hmac
import pyotp
import qrcode
import qrcode.image.svg
from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from . import accounts, account_management as management, data_paths, deployment, server_secrets

router=APIRouter(prefix='/api/auth')


def cipher():
    configured=server_secrets.value('ACCOUNT_ENCRYPTION_KEY')
    if configured:return Fernet(configured.encode())
    if deployment.production():raise HTTPException(503,'请先配置服务端 ACCOUNT_ENCRYPTION_KEY_FILE，才能启用两步验证')
    path=data_paths.account_root()/'.mfa.key'
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as handle:handle.write(Fernet.generate_key())
    except FileExistsError:pass
    if path.resolve()!=path or path.is_symlink():raise ValueError('两步验证密钥路径无效')
    return Fernet(path.read_bytes())


def check_mfa(con,uid,code,*,recent_token=None):
    row=con.execute('SELECT * FROM account_mfa WHERE user_id=?',(uid,)).fetchone()
    if not row or not row['secret']:return False
    if not code and recent_token:
        meta=con.execute('SELECT mfa_at FROM session_details WHERE token=?',(recent_token,)).fetchone()
        if meta and meta[0]>time.time()-300:return True
    backups=json.loads(row['backups']);digest=sha256(code.encode()).hexdigest()
    if code and any(hmac.compare_digest(digest,item) for item in backups):
        backups.remove(digest);con.execute('UPDATE account_mfa SET backups=? WHERE user_id=?',(json.dumps(backups),uid));return True
    secret=cipher().decrypt(row['secret'].encode()).decode();totp=pyotp.TOTP(secret);counter=int(time.time()//30)
    for tick in (counter-1,counter,counter+1):
        if tick>row['last_counter'] and hmac.compare_digest(totp.at(tick*30),code):
            con.execute('UPDATE account_mfa SET last_counter=? WHERE user_id=?',(tick,uid));return True
    raise HTTPException(401,'请输入有效的动态验证码或未使用的两步验证备用码')


def prove(request,password,otp=''):
    who=accounts.identity(request)
    with accounts.registry() as con:
        row=accounts.credential_row(con,request,password)
        con.execute('BEGIN IMMEDIATE')
        current=con.execute('SELECT password,active FROM users WHERE id=?',(row['id'],)).fetchone()
        if not current or not current['active'] or current['password']!=row['password']:raise HTTPException(409,'账号状态已改变，请重新登录')
        checked=check_mfa(con,row['id'],otp,recent_token=who['token_hash'])
        if checked:con.execute('UPDATE session_details SET mfa_at=? WHERE token=?',(time.time(),who['token_hash']))
    return who


@router.get('/mfa')
def mfa_status(request:Request):
    uid=accounts.identity(request)['user']['id']
    with accounts.registry() as con:
        row=con.execute('SELECT secret,backups FROM account_mfa WHERE user_id=?',(uid,)).fetchone()
    return accounts.json_reply(dict(enabled=bool(row and row['secret']),backup_count=len(json.loads(row['backups'])) if row else 0,required=deployment.production() and accounts.identity(request)['user']['role'] in ('admin','owner')))


@router.post('/mfa/setup')
def setup(value:management.Proof,request:Request):
    who=prove(request,value.password,value.otp);secret=pyotp.random_base32()
    uri=pyotp.TOTP(secret).provisioning_uri(name=who['user']['username'],issuer_name='知序 StudyFlow')
    encrypted=cipher().encrypt(secret.encode()).decode()
    with accounts.registry() as con:
        row=con.execute('SELECT secret FROM account_mfa WHERE user_id=?',(who['user']['id'],)).fetchone()
        if row and row[0]:raise HTTPException(409,'已启用两步验证，请先停用后重新设置')
        con.execute('INSERT INTO account_mfa(user_id,pending,pending_until) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET pending=excluded.pending,pending_until=excluded.pending_until',(who['user']['id'],encrypted,time.time()+600))
    image=qrcode.make(uri,image_factory=qrcode.image.svg.SvgPathImage);out=BytesIO();image.save(out)
    return accounts.json_reply(dict(secret=secret,qr_data='data:image/svg+xml;base64,'+base64.b64encode(out.getvalue()).decode(),expires_in=600))


class Code(management.Input):otp:str=Field(min_length=6,max_length=100,repr=False)


@router.post('/mfa/confirm')
def confirm(value:Code,request:Request):
    who=accounts.identity(request);uid=who['user']['id']
    with accounts.registry() as con:
        accounts.throttle(con,'mfa:'+uid,accounts.client_address(request));con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM account_mfa WHERE user_id=?',(uid,)).fetchone()
        if not row or not row['pending'] or row['pending_until']<time.time():raise HTTPException(409,'设置已过期，请重新开始')
        secret=cipher().decrypt(row['pending'].encode()).decode()
        counter=int(time.time()//30);totp=pyotp.TOTP(secret)
        matched=next((tick for tick in (counter+1,counter,counter-1) if hmac.compare_digest(totp.at(tick*30),value.otp)),None)
        if matched is None:raise HTTPException(401,'动态验证码不正确')
        codes=['ZX-'+secrets.token_hex(8) for _ in range(8)]
        con.execute('UPDATE account_mfa SET secret=pending,pending=NULL,pending_until=NULL,last_counter=?,backups=? WHERE user_id=?',(matched,json.dumps([sha256(c.encode()).hexdigest() for c in codes]),uid))
        con.execute('DELETE FROM login_sessions WHERE user_id=? AND token<>?',(uid,who['token_hash']))
        con.execute('UPDATE session_details SET mfa_at=? WHERE token=?',(time.time(),who['token_hash']))
        management.audit(con,uid,'mfa.enable',uid)
    return accounts.json_reply(dict(enabled=True,backup_codes=codes))


@router.post('/mfa/disable')
def disable(value:management.Proof,request:Request):
    who=prove(request,value.password,value.otp)
    if deployment.production() and who['user']['role'] in ('admin','owner'):raise HTTPException(409,'请先转交管理权限，公开部署的管理员必须启用两步验证')
    with accounts.registry() as con:
        con.execute('DELETE FROM account_mfa WHERE user_id=?',(who['user']['id'],))
        con.execute('DELETE FROM login_sessions WHERE user_id=? AND token<>?',(who['user']['id'],who['token_hash']))
        management.audit(con,who['user']['id'],'mfa.disable',who['user']['id'])
    return accounts.json_reply(dict(enabled=False))
