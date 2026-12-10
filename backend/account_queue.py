"""Wakeup hints accelerate tenant selection; the tenant operation ledger is authoritative."""
import logging
import time
from . import accounts,data_paths

def lane(kind):return 'chat' if kind=='conversation' else 'imports' if kind in ('source_import','note_organize') else 'planning'

def mark(kind):
    user_id=data_paths.current_user_id()
    if not user_id:return
    try:
        with accounts.registry() as con:
            con.execute('INSERT INTO work_hints SELECT id,?,1,? FROM users WHERE id=? AND active=1 ON CONFLICT(user_id,lane) DO UPDATE SET version=version+1,updated=excluded.updated',(lane(kind),time.time(),user_id))
    except Exception as exc:logging.warning('Queue wakeup deferred: %s',type(exc).__name__)

def waiting(lane_name):
    with accounts.registry() as con:
        return [(r['user_id'],r['version']) for r in con.execute('SELECT h.user_id,h.version FROM work_hints h JOIN users u ON u.id=h.user_id WHERE h.lane=? AND u.active=1 ORDER BY h.updated,h.user_id',(lane_name,))]

def complete(user_id,lane_name,version,worked):
    if version is None:return
    try:
        with accounts.registry() as con:
            if worked:con.execute('UPDATE work_hints SET updated=? WHERE user_id=? AND lane=? AND version=?',(time.time(),user_id,lane_name,version))
            else:con.execute('DELETE FROM work_hints WHERE user_id=? AND lane=? AND version=?',(user_id,lane_name,version))
    except Exception as exc:logging.warning('Queue wakeup acknowledgement deferred: %s',type(exc).__name__)
