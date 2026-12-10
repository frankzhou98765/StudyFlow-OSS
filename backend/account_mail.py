"""Verified email and one-time password reset, delivered through real SMTP only."""
from email.message import EmailMessage
from hashlib import sha256
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from . import accounts, account_management as management, account_security, server_secrets, deployment

router=APIRouter(prefix='/api/auth')


def ready():
    return bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM') and os.getenv('PLANNER_PUBLIC_URL'))


def address(value):
    value=value.strip().lower()
    if len(value)>254 or not re.fullmatch(r'[^\s@<>\r\n]+@[^\s@<>\r\n]+\.[^\s@<>\r\n]+',value):raise HTTPException(422,'请输入有效邮箱')
    return value


def new_action(con,uid,kind,value,ttl=1800):
    token=secrets.token_urlsafe(32)
    con.execute('DELETE FROM account_actions WHERE user_id=? AND kind=?',(uid,kind))
    con.execute('INSERT INTO account_actions VALUES (?,?,?,?,?)',(sha256(token.encode()).hexdigest(),uid,kind,value,time.time()+ttl))
    return token


def send(email,token,kind):
    if not ready():raise HTTPException(503,'邮件服务尚未配置，请使用恢复码找回账号')
    base=os.environ['PLANNER_PUBLIC_URL'].rstrip('/');url=urlsplit(base)
    if url.scheme!='https' and not (not deployment.production() and url.hostname in ('127.0.0.1','localhost')):raise HTTPException(503,'邮件链接必须使用已配置的 HTTPS 站点地址')
    if url.username or url.password or url.query or url.fragment:raise HTTPException(503,'邮件站点地址配置无效')
    message=EmailMessage();message['From']=os.environ['SMTP_FROM'];message['To']=email
    message['Subject']='知序：验证邮箱' if kind=='verify' else '知序：重置登录密码'
    message.set_content('请打开以下链接完成操作，30分钟内有效。若非本人操作，请忽略。\n'+base+'/account-action#kind='+kind+'&token='+token)
    host=os.environ['SMTP_HOST'];port=int(os.getenv('SMTP_PORT','465'));mode=os.getenv('SMTP_SECURITY','ssl')
    if mode not in ('ssl','starttls'):raise HTTPException(503,'邮件服务必须使用加密连接')
    try:
        cls=smtplib.SMTP_SSL if mode=='ssl' else smtplib.SMTP
        kwargs=dict(timeout=10)
        if mode=='ssl':kwargs['context']=ssl.create_default_context()
        with cls(host,port,**kwargs) as client:
            if mode=='starttls':client.starttls(context=ssl.create_default_context())
            if os.getenv('SMTP_USERNAME'):client.login(os.environ['SMTP_USERNAME'],server_secrets.value('SMTP_PASSWORD'))
            client.send_message(message)
    except (OSError,smtplib.SMTPException):raise HTTPException(503,'邮件暂时无法发送，请稍后重试或使用恢复码') from None


class Bind(management.Proof):email:str=Field(max_length=254)
class Confirm(management.Input):token:str=Field(min_length=20,max_length=100,repr=False)
class Reset(Confirm):
    password:str=Field(min_length=6,max_length=256,repr=False)
    otp:str=Field(default='',max_length=100,repr=False)
class Recover(management.Input):username:str=Field(min_length=1,max_length=64)


@router.post('/email/request')
def request_email(value:Bind,request:Request):
    if not ready():raise HTTPException(503,'邮件服务尚未配置')
    who=account_security.prove(request,value.password,value.otp);email=address(value.email)
    with accounts.registry() as con:
        accounts.throttle(con,'email:'+who['user']['id'],accounts.client_address(request))
        token=new_action(con,who['user']['id'],'verify',email)
    send(email,token,'verify')
    return accounts.json_reply(dict(sent=True))


@router.post('/email/confirm')
def confirm_email(value:Confirm,request:Request):
    with accounts.registry() as con:
        accounts.throttle(con,'email-confirm:'+accounts.client_address(request),accounts.client_address(request));con.execute('BEGIN IMMEDIATE')
        row=con.execute("SELECT a.* FROM account_actions a JOIN users u ON u.id=a.user_id WHERE digest=? AND kind='verify' AND expires>? AND u.active=1",(sha256(value.token.encode()).hexdigest(),time.time())).fetchone()
        if not row:raise HTTPException(400,'验证链接已失效，请重新发送')
        management.ensure_details(con,row['user_id'])
        try:con.execute('UPDATE account_details SET email=?,email_verified=1 WHERE user_id=?',(row['value'],row['user_id']))
        except sqlite3.IntegrityError:raise HTTPException(409,'此邮箱已绑定其他账号') from None
        con.execute('DELETE FROM account_actions WHERE digest=?',(row['digest'],));management.audit(con,row['user_id'],'email.verified',row['user_id'])
    return accounts.json_reply(dict(verified=True))


@router.post('/email/recover')
def recover_email(value:Recover,request:Request):
    if not ready():raise HTTPException(503,'邮件服务尚未配置，请使用恢复码')
    with accounts.registry() as con:
        accounts.throttle(con,'email-recover:'+value.username,accounts.client_address(request))
        row=con.execute('SELECT u.id,d.email FROM users u JOIN account_details d ON d.user_id=u.id WHERE u.username=? AND u.active=1 AND d.email_verified=1',(value.username.strip().lower(),)).fetchone()
        token=new_action(con,row['id'],'reset','') if row else None
    if row:
        try:send(row['email'],token,'reset')
        except HTTPException:pass # Same public response for existing and unknown accounts.
    return accounts.json_reply(dict(message='若账号绑定了已验证邮箱，将收到重置邮件；也可使用恢复码找回。'))


@router.post('/reset/confirm')
def confirm_reset(value:Reset,request:Request):
    hashed=accounts.password_hash(value.password)
    with accounts.registry() as con:
        accounts.throttle(con,'reset-confirm:'+accounts.client_address(request),accounts.client_address(request));con.execute('BEGIN IMMEDIATE')
        row=con.execute("SELECT a.* FROM account_actions a JOIN users u ON u.id=a.user_id WHERE digest=? AND kind='reset' AND expires>? AND u.active=1",(sha256(value.token.encode()).hexdigest(),time.time())).fetchone()
        if not row:raise HTTPException(400,'一次性重置凭据无效或已过期')
        account_security.check_mfa(con,row['user_id'],value.otp)
        con.execute('UPDATE users SET password=? WHERE id=?',(hashed,row['user_id']))
        con.execute('DELETE FROM login_sessions WHERE user_id=?',(row['user_id'],));con.execute('DELETE FROM account_actions WHERE user_id=?',(row['user_id'],))
        code=accounts.new_recovery(con,row['user_id']);management.audit(con,row['user_id'],'password.reset',row['user_id'])
    return accounts.json_reply(dict(changed=True,recovery_code=code))
