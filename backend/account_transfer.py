"""Operator-only whole-workspace transfer. No HTTP route, model call or ID rewrite."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import os
import sqlite3
import shutil
from uuid import uuid4
from . import maintenance, storage

DERIVED={'plan_query_headers','plan_query_tasks','plan_query_allocations'}
TRANSIENT={'login_sessions','login_attempts','work_hints','session_details','account_actions','debug_grants'}
RECEIPT_TABLE='personal_workspace_migrations'

def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def digest(value):return sha256(canonical(value).encode()).hexdigest()

def exact_path(value):
    path=Path(os.path.abspath(value))
    if path.resolve()!=path:raise ValueError('迁移路径不能包含链接或重解析点')
    return path

def quoted(name):return '"'+name.replace('"','""')+'"'

def inventory(path,ignored=()):
    path=exact_path(path)
    if not path.is_file():return None
    if path.name=='.mfa.key':
        from cryptography.fernet import Fernet
        if path.stat().st_size!=44:raise ValueError('账号加密密钥文件无效')
        try:Fernet(path.read_bytes())
        except Exception:raise ValueError('账号加密密钥文件无效') from None
        return dict(version=0,counts={},digest=maintenance.fingerprint(path))
    with closing(maintenance.readonly(path)) as con:
        con.execute('BEGIN')
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('源数据库完整性检查失败')
        schema=con.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
        tables={r[1] for r in schema if r[0]=='table'}
        counts={};hashes={}
        for name in sorted(tables-set(ignored)):
            rows=sorted(repr(row) for row in con.execute('SELECT * FROM '+quoted(name)))
            counts[name]=len(rows);hashes[name]=sha256('\n'.join(rows).encode()).hexdigest()
        return dict(version=con.execute('PRAGMA user_version').fetchone()[0],counts=counts,
                    digest=digest(dict(schema=[r for r in schema if r[1] not in ignored],tables=hashes)))

def ensure_idle(path):
    with closing(maintenance.readonly(path)) as con:
        for (payload,) in con.execute('SELECT payload FROM operations'):
            if json.loads(payload).get('status') in ('queued','running'):
                raise ValueError('空间中仍有排队或运行的操作，请先停止或完成后重新预览')

def ensure_empty(path):
    value=inventory(path,DERIVED)
    if value and any(count for table,count in value['counts'].items() if table!='app_settings'):
        raise ValueError('接收账号已有学习内容，不能覆盖或自动合并，请选择新的空账号')
    usage=inventory(str(path)+'.usage.db')
    if usage and any(usage['counts'].values()):raise ValueError('接收账号已有用量账本，不能覆盖')

def summary(path):
    with closing(maintenance.readonly(path)) as con:
        goals=[json.loads(r[0]) for r in con.execute('SELECT payload FROM goals ORDER BY id')]
        counts={t:con.execute('SELECT count(*) FROM '+quoted(t)).fetchone()[0] for t in storage.TABLES}
    return dict(goals=len(goals),tasks=sum(len(g.get('tasks',[])) for g in goals),
                checkins=sum(len(g.get('checkins',[])) for g in goals),versions=sum(len(g.get('versions',[])) for g in goals),
                chats=counts['sessions'],notes=counts['learning_notes'],focus_sessions=counts['focus_sessions'],
                study_sets=counts['study_sets'],events=counts['events'],sources=counts['research_sources'])

def prepare(source,account_root,login,destination,output):
    source,account_root,destination,output=map(exact_path,(source,account_root,destination,output))
    public_roots={Path(__file__).resolve().parents[1]/'dist',Path.cwd().resolve()/'dist',source.parent.parent/'dist'}
    if any(path.is_relative_to(public) for path in (destination,output) for public in public_roots):raise ValueError('迁移副本和账号数据不能放入公开网页目录')
    if not source.is_file() or not (account_root/'accounts.db').is_file():raise ValueError('个人数据库和账号登记库必须已经存在')
    if source.is_relative_to(account_root):raise ValueError('旧个人空间不能是账号目录中的数据库')
    if destination.exists():raise ValueError('正式账号目录必须是尚不存在的新目录，不能覆盖')
    for original in (source,account_root):
        if destination==original or destination.is_relative_to(original) or original.is_relative_to(destination):raise ValueError('目标目录与源数据重叠')
        if output==original or output.is_relative_to(original) or original.is_relative_to(output):raise ValueError('预览目录不能覆盖或嵌入源空间')
    if output==destination or output.is_relative_to(destination) or destination.is_relative_to(output):raise ValueError('预览与正式目录必须分开')
    with closing(maintenance.readonly(account_root/'accounts.db')) as con:
        con.row_factory=sqlite3.Row
        owner=con.execute('SELECT id,username,name,active FROM users WHERE username=?',(login.strip().lower(),)).fetchone()
        if not owner or not owner['active']:raise ValueError('接收账号不存在或已禁用')
        owner=dict(owner)
        users=[r[0] for r in con.execute('SELECT id FROM users')]
    import re
    if any(not re.fullmatch('[0-9a-f]{32}',uid) for uid in users):raise ValueError('账号内部标识无效')
    target=account_root/'users'/owner['id']/'planner.db';ensure_empty(target)
    value=inventory(source,DERIVED)
    if value['version']!=storage.SCHEMA_VERSION:raise ValueError('请先单独升级旧个人空间，再迁入账号')
    ensure_idle(source)
    maintenance.fresh_directory(output)
    staged=output/'staged';staged.mkdir();sources=[];files=[]
    def capture(original,relative=None,ignored=()):
        original=exact_path(original);expected=inventory(original,ignored)
        sources.append(dict(path=str(original),ignored=sorted(ignored),expected=expected))
        if expected is None:return
        saved=output/'original'/str(len(sources))/original.name
        if original.name=='.mfa.key':
            saved.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,saved)
        else:maintenance.snapshot(original,saved)
        # A live writer between the inventory and snapshot makes this preview stale.
        if inventory(saved,ignored)!=expected:raise ValueError('源空间发生变化，请重新生成预览')
        if relative:
            dest=maintenance.safe_file(staged,relative);dest.parent.mkdir(parents=True,exist_ok=True)
            if original.name=='.mfa.key':shutil.copyfile(saved,dest)
            else:maintenance.snapshot(saved,dest)
            files.append(relative)
    capture(account_root/'accounts.db','accounts.db',TRANSIENT)
    capture(account_root/'.mfa.key','.mfa.key')
    for uid in users:
        path=account_root/'users'/uid/'planner.db'
        if path.is_file():ensure_idle(path)
        capture(path,None if uid==owner['id'] else f'users/{uid}/planner.db',DERIVED)
        capture(str(path)+'.usage.db',None if uid==owner['id'] else f'users/{uid}/planner.db.usage.db')
    capture(source,f'users/{owner["id"]}/planner.db',DERIVED)
    capture(str(source)+'.usage.db',f'users/{owner["id"]}/planner.db.usage.db')
    preview=dict(id=uuid4().hex,owner=owner,summary=summary(staged/'users'/owner['id']/'planner.db'),
                 source=str(source),destination=str(destination),source_retained=True,model_calls=0)
    with sqlite3.connect(staged/'accounts.db') as con:
        for table in TRANSIENT:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():con.execute('DELETE FROM '+table)
        con.execute(f'CREATE TABLE IF NOT EXISTS {RECEIPT_TABLE}(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,payload TEXT NOT NULL)')
        con.execute(f'INSERT INTO {RECEIPT_TABLE} VALUES (?,?,?)',(preview['id'],owner['id'],canonical(preview)))
    plan=dict(format='studyflow-account-transfer',version=1,preview=preview,sources=sources,
              files=[dict(path=name,sha256=maintenance.fingerprint(maintenance.safe_file(staged,name))) for name in files])
    plan['confirmation']=digest(plan)
    (output/'preview.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'.incomplete').unlink()
    return plan

def load_preview(output,confirmation):
    output=exact_path(output)
    if (output/'.incomplete').exists():raise ValueError('迁移预览尚未完整生成')
    plan=json.loads((output/'preview.json').read_text(encoding='utf-8'))
    recorded=plan.pop('confirmation',None)
    if plan.get('format')!='studyflow-account-transfer' or plan.get('version')!=1 or digest(plan)!=recorded or recorded!=confirmation:
        raise ValueError('确认标识与迁移预览不一致，不能发布')
    names=[item['path'] for item in plan['files']]
    owner=plan['preview']['owner']
    if len(names)!=len(set(names)) or 'accounts.db' not in names or f'users/{owner["id"]}/planner.db' not in names:raise ValueError('迁移文件清单无效')
    for item in plan['files']:
        path=maintenance.safe_file(output/'staged',item['path'])
        if not path.is_file() or maintenance.fingerprint(path)!=item['sha256']:raise ValueError('待迁入的数据已改变，请重新预览')
    return plan

def acquire_lock(path):
    stream=path.open('a+b')
    try:
        if stream.tell()==0:stream.write(b'0');stream.flush()
        stream.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return stream
    except OSError:
        stream.close()
        raise ValueError('另一项迁移正在执行，请等待后再重试') from None

def apply(output,confirmation,*,fail_after=None):
    output=exact_path(output);plan=load_preview(output,confirmation);preview=plan['preview']
    destination=exact_path(preview['destination']);marker=destination/'.incomplete';receipt=destination/'account-transfer.json'
    if destination.exists() and not marker.exists():
        registry=destination/'accounts.db'
        if registry.is_file():
            with closing(maintenance.readonly(registry)) as con:
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(RECEIPT_TABLE,)).fetchone():
                    row=con.execute(f'SELECT user_id,payload FROM {RECEIPT_TABLE} WHERE id=?',(preview['id'],)).fetchone()
                    if row and row[0]==preview['owner']['id'] and json.loads(row[1])==preview:return dict(status='already_applied',**preview)
        raise ValueError('目标目录已有数据，不能覆盖')
    for source in plan['sources']:
        if inventory(source['path'],source['ignored'])!=source['expected']:raise ValueError('源空间或账号已改变，预览已过期，请重新预览')
    if not destination.exists():
        destination.mkdir(parents=True,exist_ok=False);marker.write_text(confirmation,encoding='utf-8')
    elif not marker.is_file() or marker.read_text('utf-8')!=confirmation:
        raise ValueError('目标目录属于另一项未完成操作，不能继续')
    # OS releases this lock even after process termination; a matching incomplete
    # transfer can resume without deleting or overwriting any published data.
    lock=destination/'.transfer-lock'
    stream=acquire_lock(lock)
    try:
        for index,item in enumerate(plan['files']):
            target=maintenance.safe_file(destination,item['path']);original=maintenance.safe_file(output/'staged',item['path'])
            if target.exists():
                if maintenance.fingerprint(target)!=item['sha256']:raise ValueError('未完成目录中有不同的数据，拒绝覆盖')
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                temporary=target.with_name(target.name+'.transfer-'+uuid4().hex)
                with original.open('rb') as source_stream,temporary.open('xb') as target_stream:
                    import shutil
                    shutil.copyfileobj(source_stream,target_stream)
                if maintenance.fingerprint(temporary)!=item['sha256']:raise ValueError('迁移复制完整性校验失败')
                if os.name=='nt':temporary.rename(target) # Windows rename refuses an existing target.
                else:
                    os.link(temporary,target) # Atomic no-replace publication on POSIX.
                    temporary.unlink()
            if fail_after is not None and index+1==fail_after:raise OSError('simulated interrupted transfer')
        # A writer during copying invalidates publication too; the incomplete
        # marker keeps the destination unavailable until a fresh preview is made.
        for source in plan['sources']:
            if inventory(source['path'],source['ignored'])!=source['expected']:raise ValueError('源空间在迁移期间变化，尚未开放目标空间')
        report=dict(status='applied',confirmation=confirmation,**preview)
        receipt.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        marker.unlink()
        return report
    finally:stream.close()
