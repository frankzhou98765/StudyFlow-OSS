"""Request accounting without prompts, responses or credentials in the ledger."""
from contextlib import contextmanager, closing
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4
from .data_paths import database

current = ContextVar('model_operation', default={})
FIELDS = ('prompt_tokens', 'completion_tokens', 'total_tokens',
          'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens', 'reasoning_tokens')


@contextmanager
def context(**values):
    token = current.set({**current.get(), **values})
    try:
        yield
    finally:
        current.reset(token)


def connect():
    path = Path(str(database()) + '.usage.db')
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.execute('CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, operation_id TEXT, started REAL, payload TEXT NOT NULL)')
    con.execute('CREATE INDEX IF NOT EXISTS requests_operation ON requests(operation_id)')
    return con


def begin(model):
    item = dict(id=uuid4().hex, operation_id=current.get().get('operation_id'),
                purpose=current.get().get('purpose', 'chat'), model=model, started=time.time(),
                status='running', usage=None, owner=current.get().get('owner'),
                retry_reason=current.get().get('retry_reason'))
    with closing(connect()) as con:
        con.execute('INSERT INTO requests VALUES (?,?,?,?)',
                    (item['id'], item['operation_id'], item['started'], json.dumps(item)))
        con.commit()
    return item


def finish(item, status, metrics=None, error=None):
    metrics = metrics or {}
    usage = {k: v for k, v in (metrics.get('usage') or {}).items()
             if k in FIELDS and type(v) is int and v >= 0}
    value = dict(item, status=status, finished=time.time(),
                 elapsed_ms=metrics.get('elapsed_ms', round((time.time()-item['started'])*1000)),
                 model=metrics.get('model', item['model']), usage=usage or None, error=error)
    for key in ('thinking_mode','reasoning_effort','selected_depth','requested_model','returned_model'):
        if key in metrics:value[key]=metrics[key]
    with closing(connect()) as con:
        con.execute('UPDATE requests SET payload=? WHERE id=?', (json.dumps(value), item['id']))
        con.commit()


def summary(operation_id, operation=None):
    # Reading the UI must not create a telemetry database for demo/old tasks.
    path = Path(str(database()) + '.usage.db')
    if not path.exists():
        return None
    with closing(connect()) as con:
        rows = [json.loads(r[0]) for r in con.execute(
            'SELECT payload FROM requests WHERE operation_id=? ORDER BY started', (operation_id,))]
    if not rows:
        return None
    result = dict(requests=len(rows), completed=0, failed=0, cancelled=0, in_progress=0,
                  usage_known=0, unknown_usage=0, elapsed_ms=0,retries=0,
                  **{k: 0 for k in FIELDS}, cache_usage_known=0, reasoning_usage_known=0)
    for row in rows:
        status = row['status']
        if status=='running' and operation and (operation['status']!='running' or row.get('owner')!=operation.get('owner')):
            status='failed'
        result[{'running': 'in_progress'}.get(status, status)] += 1
        result['retries']+=int(row.get('retry_reason') in ('transport','validation','chapter_repair','review_protocol_recovery'))
        result['elapsed_ms'] += row.get('elapsed_ms', round((time.time()-row['started'])*1000))
        usage = row.get('usage') or {}
        known = 'prompt_tokens' in usage and 'completion_tokens' in usage
        result['usage_known' if known else 'unknown_usage'] += 1
        result['cache_usage_known'] += int('prompt_cache_hit_tokens' in usage)
        result['reasoning_usage_known'] += int('reasoning_tokens' in usage)
        for k in FIELDS:
            result[k] += usage.get(k, 0)
    return result
