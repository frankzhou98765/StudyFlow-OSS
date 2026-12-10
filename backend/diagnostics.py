"""Bounded, redacted provider diagnostics, separate from learning history."""
from contextlib import closing, contextmanager, nullcontext
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4
from fastapi import APIRouter,HTTPException,Request,Query
from . import accounts,data_paths,account_management as management

router=APIRouter(prefix='/api/admin/diagnostics')
MAX_DETAIL=512*1024


def path():
    return data_paths.account_root()/'diagnostics.db' if data_paths.account_mode() else Path(str(data_paths.database())+'.diagnostics.db')


def connect():
    target=path();target.parent.mkdir(parents=True,exist_ok=True)
    if target.resolve()!=target.absolute():raise ValueError('诊断文件路径无效')
    con=sqlite3.connect(target,timeout=3);con.row_factory=sqlite3.Row
    con.execute('PRAGMA auto_vacuum=INCREMENTAL')
    con.execute('PRAGMA secure_delete=ON')
    con.executescript('''CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,operation_id TEXT,session_id TEXT,started REAL NOT NULL,status TEXT NOT NULL,metadata TEXT NOT NULL,detail TEXT,bytes INTEGER NOT NULL DEFAULT 0,expires REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS calls_started ON calls(started);
    CREATE INDEX IF NOT EXISTS calls_owner ON calls(user_id,session_id);
    CREATE TABLE IF NOT EXISTS operation_results(user_id TEXT,operation_id TEXT,status TEXT,reason TEXT,PRIMARY KEY(user_id,operation_id));''')
    return con


def sanitize(value):
    if isinstance(value,dict):return {str(k):('[REDACTED]' if str(k).lower() in ('password','current_password','api_key','authorization','access_token','refresh_token','csrf','recovery_code','secret','backup_codes','token','reasoning_content','encrypted_content') else sanitize(v)) for k,v in value.items()}
    if isinstance(value,list):return [sanitize(v) for v in value]
    if isinstance(value,str):
        if value.startswith('data:image/') and ';base64,' in value[:80]:return '[原图已脱敏]'
        value=re.sub(r'(?i)\b(?:sk-[a-z0-9_-]{8,}|bearer\s+[a-z0-9_.-]{8,}|SF-[a-z0-9_-]{20,}|ZX-[a-f0-9]{16})','[REDACTED]',value)
        # Bound both sides and require a boundary. An unbounded local-part search
        # on a long non-email response causes quadratic regex backtracking.
        if '@' in value:value=re.sub(r'(?i)(?<![\w.+-])[\w.+-]{1,64}@[a-z0-9][a-z0-9.-]{0,252}\.[a-z]{2,63}(?![\w.-])','[邮箱已脱敏]',value)
        value=re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)','[手机号已脱敏]',value)
    return value


def policy():
    return management.settings() if data_paths.account_mode() else dict(detail_success=150,detail_failed=50,detail_days=7,detail_mb=50)


def operation_session(operation_id):
    if not operation_id:return None
    from . import db,storage
    with db.atomic() as con:
        try:op=storage.get(con,'operations',operation_id,missing_ok=True)
        except (ValueError,KeyError):return None
    if not op:return None
    values=op.get('inputs',{})
    return op.get('entity') if op.get('kind') in ('conversation','message','outline','generate') else values.get('session_id') or values.get('conversation_id')


@contextmanager
def writable_call(operation_id):
    from . import db
    # Serialize late provider replies with the learning ledger deletion.
    with (db.atomic() if operation_id else nullcontext()) as learning:
        if learning and not learning.execute('SELECT 1 FROM operations WHERE id=?',(operation_id,)).fetchone():
            yield None
            return
        with closing(connect()) as con:
            yield con


def permitted(uid,sid):
    if not data_paths.account_mode():return True
    with accounts.registry() as con:
        d=management.details(con,uid)
        if d['role'] in ('admin','owner'):return True
        return bool(sid and con.execute('SELECT 1 FROM debug_grants WHERE user_id=? AND session_id=? AND expires>?',(uid,sid,time.time())).fetchone())


def allowed_detail(con,row,actor):
    if row['user_id']==actor['id']:return True
    sid=row['session_id']
    return bool(sid and con.execute('SELECT 1 FROM support_reports WHERE user_id=? AND session_id=? AND consent=1 AND expires>?',(row['user_id'],sid,time.time())).fetchone())


def record(item,messages,tools,status,metrics,response=None,error=None):
    try:
        uid=data_paths.current_user_id() or 'local';oid=item.get('operation_id');sid=operation_session(oid)
        meta=dict(model=str(metrics.get('model',item['model']))[:120],elapsed_ms=metrics.get('elapsed_ms',max(0,round((time.time()-item['started'])*1000))),usage=metrics.get('usage'),http_status=metrics.get('http_status'),request_id=metrics.get('request_id'),error=error,purpose=item.get('purpose'),retry_reason=item.get('retry_reason'))
        for key in ('thinking_mode','reasoning_effort'):
            if key in metrics:meta[key]=metrics[key]
        payload=None;size=0
        if permitted(uid,sid):
            # Retain bounded context, not a new full-history copy on every tool turn.
            request=dict(messages=messages[-8:],tools=[t.get('function',{}).get('name') for t in tools or []],omitted_messages=max(0,len(messages)-8))
            payload=json.dumps(sanitize(dict(request=request,response=response)),ensure_ascii=False)
            encoded=payload.encode('utf-8')
            if len(encoded)>MAX_DETAIL:
                payload=json.dumps(dict(truncated=True,original_bytes=len(encoded),sha256=sha256(encoded).hexdigest(),preview=encoded[:MAX_DETAIL-2048].decode('utf-8','ignore')),ensure_ascii=False)
                while len(payload.encode('utf-8'))>MAX_DETAIL:payload=json.dumps(dict(truncated=True,original_bytes=len(encoded),preview=json.loads(payload)['preview'][:-4096]),ensure_ascii=False)
            size=len(payload.encode('utf-8'))
        p=policy()
        with writable_call(oid) as con:
            if con is None:return
            con.execute('INSERT OR REPLACE INTO calls VALUES (?,?,?,?,?,?,?,?,?,?)',(item['id'],uid,oid,sid,item['started'],status,json.dumps(sanitize(meta),ensure_ascii=False),payload,size,time.time()+p['detail_days']*86400));con.commit()
        prune(p)
    except Exception as exc:logging.warning('Model diagnostics unavailable: %s',type(exc).__name__)


def operation_result(operation_id,status,reason=''):
    try:
        if not path().exists():return
        with writable_call(operation_id) as con:
            if con is None:return
            con.execute('INSERT OR REPLACE INTO operation_results VALUES (?,?,?,?)',(data_paths.current_user_id() or 'local',operation_id,status,sanitize(str(reason)[:2000])));con.commit()
    except Exception as exc:logging.warning('Operation diagnostics unavailable: %s',type(exc).__name__)


def prune(p=None):
    if not path().exists() and not data_paths.account_mode():return
    p=p or policy()
    with closing(connect()) as con:
        now=time.time()
        con.execute('UPDATE calls SET detail=NULL,bytes=0 WHERE expires<? OR started<?',(now,now-p['detail_days']*86400))
        for failed,limit in [(False,p['detail_success']),(True,p['detail_failed'])]:
            where="status!='completed'" if failed else "status='completed'"
            con.execute('UPDATE calls SET detail=NULL,bytes=0 WHERE id IN (SELECT id FROM calls WHERE detail IS NOT NULL AND '+where+' ORDER BY started DESC LIMIT -1 OFFSET ?)',(limit,))
        total=con.execute('SELECT COALESCE(sum(bytes),0) FROM calls').fetchone()[0]
        for row in con.execute('SELECT id,bytes FROM calls WHERE detail IS NOT NULL ORDER BY started').fetchall():
            if total<=p['detail_mb']*1024*1024:break
            con.execute('UPDATE calls SET detail=NULL,bytes=0 WHERE id=?',(row[0],));total-=row[1]
        con.execute('DELETE FROM calls WHERE started<?',(now-30*86400,))
        con.execute('DELETE FROM calls WHERE id IN (SELECT id FROM calls ORDER BY started DESC LIMIT -1 OFFSET 10000)')
        con.execute('DELETE FROM operation_results WHERE NOT EXISTS(SELECT 1 FROM calls c WHERE c.user_id=operation_results.user_id AND c.operation_id=operation_results.operation_id)')
        con.commit();con.execute('PRAGMA incremental_vacuum(256)')
        total=con.execute('SELECT COALESCE(SUM(bytes),0) FROM calls').fetchone()[0]
    if data_paths.account_mode():
        with accounts.registry() as con:
            con.execute('DELETE FROM support_reports WHERE id IN (SELECT id FROM support_reports ORDER BY created DESC LIMIT -1 OFFSET 10000)')
            con.execute("UPDATE support_reports SET snapshot='[]' WHERE expires<?",(time.time(),))
            snapshots=con.execute("SELECT id,length(CAST(snapshot AS BLOB)) FROM support_reports WHERE snapshot!='[]' ORDER BY created").fetchall()
            stored=sum(r[1] for r in snapshots)
            for row in snapshots:
                if total+stored<=p['detail_mb']*1024*1024:break
                con.execute("UPDATE support_reports SET snapshot='[]' WHERE id=?",(row[0],));stored-=row[1]


def remove_details(uid,session_id=None):
    if not path().exists():return
    with closing(connect()) as con:
        if session_id:con.execute('UPDATE calls SET detail=NULL,bytes=0 WHERE user_id=? AND session_id=?',(uid,session_id))
        else:
            con.execute('DELETE FROM calls WHERE user_id=?',(uid,));con.execute('DELETE FROM operation_results WHERE user_id=?',(uid,))
        con.commit()


def remove_learning_scope(session_ids, operation_ids):
    if not (session_ids or operation_ids):return
    uid=data_paths.current_user_id() or 'local'
    sessions,operations=json.dumps(session_ids),json.dumps(operation_ids)
    if path().exists():
        with closing(connect()) as con:
            con.execute('''DELETE FROM calls WHERE user_id=? AND (session_id IN (SELECT value FROM json_each(?))
                OR operation_id IN (SELECT value FROM json_each(?)))''',(uid,sessions,operations))
            con.execute('DELETE FROM operation_results WHERE user_id=? AND operation_id IN (SELECT value FROM json_each(?))',(uid,operations))
            con.commit()
    if session_ids and data_paths.account_mode():
        with accounts.registry() as con:
            con.execute('PRAGMA secure_delete=ON')
            where='user_id=? AND session_id IN (SELECT value FROM json_each(?))'
            con.execute(f"UPDATE support_reports SET session_id=NULL,consent=0,snapshot='[]' WHERE {where}",(uid,sessions))
            con.execute(f'DELETE FROM debug_grants WHERE {where}',(uid,sessions))


def overview():
    if not path().exists():return dict(requests=0,failed=0,detail_count=0,detail_bytes=0,mean_ms=None)
    with closing(connect()) as con:
        rows=con.execute("SELECT status,metadata,bytes FROM calls WHERE started>?",(time.time()-86400,)).fetchall()
        details=con.execute('SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM calls WHERE detail IS NOT NULL').fetchone()
        times=[json.loads(r['metadata']).get('elapsed_ms') for r in rows];times=[t for t in times if isinstance(t,(float,int))]
        return dict(requests=len(rows),failed=sum(r['status']!='completed' for r in rows),detail_count=details[0],detail_bytes=details[1],mean_ms=round(sum(times)/len(times)) if times else None)


@router.get('')
def listing(request:Request,status:str=Query(default='',max_length=20),offset:int=Query(default=0,ge=0),user_id:str=Query(default='',max_length=64)):
    management.administrator(request)
    prune()
    with closing(connect()) as con:
        rows=con.execute('SELECT c.id,c.user_id,c.operation_id,c.session_id,c.started,c.status,c.metadata,c.bytes,r.status operation_status,r.reason FROM calls c LEFT JOIN operation_results r ON r.operation_id=c.operation_id AND r.user_id=c.user_id WHERE (?=\'\' OR c.status=?) AND (?=\'\' OR c.user_id=?) ORDER BY c.started DESC LIMIT 50 OFFSET ?',(status,status,user_id,user_id,offset)).fetchall()
    return accounts.json_reply([dict(**{k:r[k] for k in r.keys() if k not in ('metadata','reason')},**json.loads(r['metadata'])) for r in rows])


@router.get('/{cid}')
def detail(cid:str,request:Request):
    actor=management.administrator(request,elevated=True);prune()
    with closing(connect()) as con:
        row=con.execute('SELECT * FROM calls WHERE id=?',(cid,)).fetchone()
        result=con.execute('SELECT status,reason FROM operation_results WHERE user_id=? AND operation_id=?',(row['user_id'],row['operation_id'])).fetchone() if row else None
    if not row:raise HTTPException(404,'调用记录已过期或不存在')
    with accounts.registry() as con:
        if not allowed_detail(con,row,actor):raise HTTPException(403,'此调用没有用户的有效诊断授权')
        management.audit(con,actor['id'],'diagnostic.read',cid)
    return accounts.json_reply(dict(id=cid,detail=json.loads(row['detail']) if row['detail'] else None,local_result=dict(result) if result else None,message='详细内容已清理或本次未开启记录' if not row['detail'] else '已脱敏，可能省略部分上下文'))


@router.delete('')
def clear(request:Request):
    actor=management.administrator(request,owner=True,elevated=True)
    with closing(connect()) as con:con.execute('UPDATE calls SET detail=NULL,bytes=0');con.commit()
    with accounts.registry() as con:management.audit(con,actor['id'],'diagnostic.clear',reason='仅清理调试正文，学习记录和审计保留')
    return accounts.json_reply(dict(cleared=True))


def clean_legacy(uid):
    """Legacy model_trace is debug-only; checkpoints, messages and versions stay."""
    target=data_paths.tenant_database(uid)
    if not target.exists():return
    with closing(sqlite3.connect(target,timeout=2)) as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operations'").fetchone():
            con.execute("UPDATE operations SET payload=json_remove(payload,'$.model_trace') WHERE json_type(payload,'$.model_trace') IS NOT NULL")
            con.commit()
