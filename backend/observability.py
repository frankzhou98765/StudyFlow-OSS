"""Best-effort, tenant-scoped operational metadata. No prompts, sources or secrets."""
from contextlib import closing
from pathlib import Path
import json
import logging
import os
import sqlite3
import time
from . import data_paths,db

_beats={}

def path():return Path(str(data_paths.database())+'.ops.db')

def connect():
    target=path();target.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(target,timeout=2)
    con.executescript('''CREATE TABLE IF NOT EXISTS heartbeats(lane TEXT PRIMARY KEY,seen REAL NOT NULL,last_work REAL,pid INTEGER);
      CREATE TABLE IF NOT EXISTS http_metrics(route TEXT,method TEXT,requests INTEGER,errors INTEGER,slow INTEGER,total_ms REAL,max_ms REAL,PRIMARY KEY(route,method));''')
    return con

def heartbeat(lane,worked=False):
    key=(str(path()),lane,os.getpid());at=time.time()
    if not worked and at-_beats.get(key,0)<15:return
    try:
        with closing(connect()) as con:
            con.execute('INSERT INTO heartbeats VALUES (?,?,?,?) ON CONFLICT(lane) DO UPDATE SET seen=excluded.seen,pid=excluded.pid,last_work=COALESCE(excluded.last_work,last_work)',(lane,at,at if worked else None,os.getpid()));con.commit()
        _beats[key]=at
    except Exception as exc:logging.warning('Operational heartbeat unavailable: %s',type(exc).__name__)

def record_http(route,method,status,elapsed_ms):
    try:
        with closing(connect()) as con:
            con.execute('INSERT INTO http_metrics VALUES (?,?,?,?,?,?,?) ON CONFLICT(route,method) DO UPDATE SET requests=requests+1,errors=errors+excluded.errors,slow=slow+excluded.slow,total_ms=total_ms+excluded.total_ms,max_ms=MAX(max_ms,excluded.max_ms)',(route,method,1,int(status>=500),int(elapsed_ms>=1000),elapsed_ms,elapsed_ms));con.commit()
    except Exception as exc:logging.warning('Operational metric unavailable: %s',type(exc).__name__)

def usage_records():
    target=Path(str(data_paths.database())+'.usage.db')
    if not target.exists():return []
    with closing(sqlite3.connect(target.resolve().as_uri()+'?mode=ro',uri=True)) as con:
        return [json.loads(row[0]) for row in con.execute("SELECT json_remove(payload,'$.owner','$.error') FROM requests ORDER BY started")]

def report():
    with db.atomic() as con:
        queue=[dict(kind=r[0],status=r[1],count=r[2]) for r in con.execute("SELECT json_extract(payload,'$.kind'),json_extract(payload,'$.status'),COUNT(*) FROM operations GROUP BY 1,2 ORDER BY 1,2")]
        owners={r[0]:(r[1],r[2]) for r in con.execute("SELECT id,json_extract(payload,'$.status'),json_extract(payload,'$.owner') FROM operations")}
        counts={name:con.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in ('goals','study_sets','learning_notes','research_sources')}
    lanes=[];http=[];now=time.time()
    if path().exists():
        with closing(sqlite3.connect(path().resolve().as_uri()+'?mode=ro',uri=True)) as con:
            lanes=[dict(lane=r[0],last_seen=r[1],last_work=r[2],available=now-r[1]<60) for r in con.execute('SELECT lane,seen,last_work FROM heartbeats ORDER BY lane')]
            http=[dict(route=r[0],method=r[1],requests=r[2],server_errors=r[3],slow_requests=r[4],mean_ms=round(r[5]/r[2],2),max_ms=round(r[6],2)) for r in con.execute('SELECT * FROM http_metrics ORDER BY route,method')]
    # Missing provider usage stays unknown; no invented prices or billed amounts.
    usage=dict(requests=0,completed=0,failed=0,cancelled=0,running=0,usage_known=0,unknown_usage=0,prompt_tokens=0,completion_tokens=0,total_tokens=0)
    target=Path(str(data_paths.database())+'.usage.db')
    if target.exists():
        with closing(sqlite3.connect(target.resolve().as_uri()+'?mode=ro',uri=True)) as con:
            for payload, in con.execute('SELECT payload FROM requests'):
                row=json.loads(payload);status=row['status'];op=owners.get(row.get('operation_id'))
                if status=='running' and (row.get('operation_id') and (not op or op!=('running',row.get('owner'))) or not row.get('operation_id') and now-row['started']>900):status='failed'
                usage['requests']+=1;usage[status if status in ('completed','failed','cancelled','running') else 'failed']+=1
                values=row.get('usage') or {};known=all(type(values.get(k)) is int and values[k]>=0 for k in ('prompt_tokens','completion_tokens'))
                usage['usage_known' if known else 'unknown_usage']+=1
                for key in ('prompt_tokens','completion_tokens','total_tokens'):
                    value=values.get(key)
                    if key=='total_tokens' and value is None and known:value=values['prompt_tokens']+values['completion_tokens']
                    if type(value) is int and value>=0:usage[key]+=value
    enabled=os.getenv('PLANNER_WORKER','1')=='1' or os.getenv('PLANNER_EXTERNAL_WORKER','0')=='1'
    ready=all(any(item['lane']==lane and item['available'] for item in lanes) for lane in ('chat','planning','imports'))
    return dict(generated_at=now,counts=counts,queue=queue,worker=dict(enabled=enabled,status='disabled' if not enabled else 'available' if ready else 'unavailable',lanes=lanes),http=http,model_usage=usage)
