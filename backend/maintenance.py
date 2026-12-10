"""Offline, verifiable SQLite backups; restore into a fresh directory only."""
from contextlib import closing
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
from . import data_paths,storage

def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=15)

def fingerprint(path):
    digest=sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()

def safe_file(root,name):
    allowed=name in ('accounts.db','planner.db','planner.db.usage.db','.mfa.key') or re.fullmatch(r'users/[0-9a-f]{32}/planner\.db(?:\.usage\.db)?',name)
    if not allowed:raise ValueError('备份文件名不受支持')
    candidate=root/name
    if candidate.resolve()!=candidate or not candidate.is_relative_to(root):raise ValueError('备份路径不能包含链接或目录穿越')
    return candidate

def fresh_directory(path):
    path=Path(path).resolve()
    if path.exists():raise ValueError('目标目录必须不存在，不能覆盖已有数据')
    path.mkdir(parents=True)
    (path/'.incomplete').write_text('Maintenance operation incomplete',encoding='utf-8')
    return path

def snapshot(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    with closing(readonly(source)) as source_con,closing(sqlite3.connect(target)) as output:
        source_con.backup(output)
    with closing(readonly(target)) as con:
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('SQLite 备份完整性检查失败')

def backup(destination):
    account_mode=data_paths.account_mode()
    output=fresh_directory(destination);files=[]
    def add(source,name,learning=False,registry=False):
        target=safe_file(output,name);snapshot(source,target)
        if registry:
            with sqlite3.connect(target) as con:
                con.execute('DELETE FROM login_sessions');con.execute('DELETE FROM login_attempts')
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_hints'").fetchone():con.execute('DELETE FROM work_hints')
                for table in ('session_details','account_actions','debug_grants'):
                    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():con.execute('DELETE FROM '+table)
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='support_reports'").fetchone():con.execute("UPDATE support_reports SET snapshot='[]',consent=0")
        if learning:
            with sqlite3.connect(target) as con:
                con.execute("UPDATE operations SET payload=json_remove(payload,'$.model_trace') WHERE json_type(payload,'$.model_trace') IS NOT NULL")
        with closing(readonly(target)) as con:
            version=con.execute('PRAGMA user_version').fetchone()[0]
            if learning and version!=storage.SCHEMA_VERSION:raise ValueError('请先完成学习数据库迁移再备份')
        files.append(dict(path=name,sha256=fingerprint(target),bytes=target.stat().st_size,schema_version=version,learning=learning))
        return target
    if account_mode:
        registry=data_paths.account_root()/'accounts.db'
        if not registry.is_file():raise ValueError('尚无账号登记库可备份')
        saved=add(registry,'accounts.db',registry=True)
        key=data_paths.account_root()/'.mfa.key'
        if key.exists():
            if key.resolve()!=key:raise ValueError('密钥文件不能包含链接')
            target=safe_file(output,'.mfa.key');shutil.copyfile(key,target)
            files.append(dict(path='.mfa.key',sha256=fingerprint(target),bytes=target.stat().st_size,schema_version=0,learning=False,secret_file=True))
        with closing(readonly(saved)) as con:ids=[r[0] for r in con.execute('SELECT id FROM users ORDER BY id')]
        for user_id in ids:
            source=data_paths.tenant_database(user_id)
            if source.is_file():add(source,f'users/{user_id}/planner.db',learning=True)
            usage=Path(str(source)+'.usage.db')
            if usage.is_file():add(usage,f'users/{user_id}/planner.db.usage.db')
    else:
        source=data_paths.database().resolve()
        if not source.is_file():raise ValueError('尚无学习数据库可备份')
        add(source,'planner.db',learning=True)
        usage=Path(str(source)+'.usage.db')
        if usage.is_file():add(usage,'planner.db.usage.db')
    manifest=dict(format='zhixu-backup',version=1,mode='accounts' if account_mode else 'local',created_at=datetime.now(timezone.utc).isoformat(),login_sessions_included=False,files=files)
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'.incomplete').unlink()
    return manifest

def validate_backup(source):
    source=Path(source).resolve()
    if (source/'.incomplete').exists():raise ValueError('备份未完成，不能恢复')
    value=json.loads((source/'manifest.json').read_text('utf-8'))
    if value.get('format')!='zhixu-backup' or value.get('version')!=1 or value.get('mode') not in ('local','accounts'):raise ValueError('不支持的备份格式')
    entries=value.get('files',[]);names=[item['path'] for item in entries]
    if not entries or len(set(names))!=len(names):raise ValueError('备份文件清单为空或重复')
    if ('accounts.db' if value['mode']=='accounts' else 'planner.db') not in names:raise ValueError('备份缺少主数据库')
    for item in entries:
        learning=item['path'].endswith('planner.db')
        if item.get('learning') is not learning:raise ValueError('备份文件类型不一致')
        if value['mode']=='local' and item['path'] not in ('planner.db','planner.db.usage.db'):raise ValueError('个人备份包含其他空间的文件')
        if value['mode']=='accounts' and item['path'] not in ('accounts.db','.mfa.key') and not item['path'].startswith('users/'):raise ValueError('账号备份包含其他空间的文件')
        path=safe_file(source,item['path'])
        if not path.is_file() or fingerprint(path)!=item['sha256']:raise ValueError('备份文件校验不一致')
        if item['path']=='.mfa.key':
            if not item.get('secret_file') or path.stat().st_size!=44:raise ValueError('两步验证密钥备份无效')
            continue
        with closing(readonly(path)) as con:
            if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('备份数据库损坏')
            if item.get('learning') and con.execute('PRAGMA user_version').fetchone()[0]!=storage.SCHEMA_VERSION:raise ValueError('备份版本与当前程序不一致')
    return value

def cancel_restored_work(path):
    count=0
    with sqlite3.connect(path) as con:
        for key,payload in con.execute('SELECT id,payload FROM operations').fetchall():
            value=json.loads(payload)
            if value.get('status') not in ('queued','running'):continue
            value.update(status='cancelled',error='从备份恢复，生成任务已停止，请检查后手动重试',lease_until=0,revision=value.get('revision',1)+1)
            value.pop('owner',None)
            con.execute('UPDATE operations SET payload=? WHERE id=?',(storage.dumps(value),key));count+=1
        for key,payload in con.execute('SELECT id,payload FROM sessions').fetchall():
            value=json.loads(payload);changed=False
            for item in value.get('messages',[]):
                if item.get('delivery_status') in ('queued','running'):item['delivery_status']='cancelled';changed=True
            if changed:con.execute('UPDATE sessions SET payload=? WHERE id=?',(storage.dumps(value),key))
    return count

def restore(source,destination):
    source=Path(source).resolve();manifest=validate_backup(source)
    output=fresh_directory(destination);cancelled=0
    for entry in manifest['files']:
        original=safe_file(source,entry['path']);target=safe_file(output,entry['path']);target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(original,target)
        if fingerprint(target)!=entry['sha256']:raise ValueError('恢复期间备份发生变化')
        if entry.get('learning'):cancelled+=cancel_restored_work(target)
        elif target.name=='accounts.db':
            with sqlite3.connect(target) as con:
                con.execute('DELETE FROM login_sessions');con.execute('DELETE FROM login_attempts')
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_hints'").fetchone():con.execute('DELETE FROM work_hints')
                for table in ('session_details','account_actions','debug_grants'):
                    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():con.execute('DELETE FROM '+table)
        elif target.name.endswith('.usage.db'):
            with sqlite3.connect(target) as con:
                for key,payload in con.execute('SELECT id,payload FROM requests').fetchall():
                    value=json.loads(payload)
                    if value.get('status')=='running':
                        at=datetime.fromisoformat(manifest['created_at']).timestamp()
                        value.update(status='cancelled',error='restored_without_running_request',finished=at,elapsed_ms=value.get('elapsed_ms',max(0,round((at-value['started'])*1000))))
                        con.execute('UPDATE requests SET payload=? WHERE id=?',(json.dumps(value),key))
    report=dict(mode=manifest['mode'],files=len(manifest['files']),cancelled_operations=cancelled,login_sessions_revoked=True,restored_at=datetime.now(timezone.utc).isoformat())
    (output/'restore-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'.incomplete').unlink()
    return report
