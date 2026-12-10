"""Request/task scoped storage; account mode never falls back to the local database."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import os
import re

_tenant=ContextVar('learning_tenant',default=None)
_kind=ContextVar('learning_tenant_kind',default=None)

def account_mode():
    value=os.getenv('PLANNER_AUTH_MODE','local')
    if value not in ('local','accounts'):raise RuntimeError('PLANNER_AUTH_MODE must be local or accounts')
    return value=='accounts'

def account_root():return Path(os.getenv('PLANNER_AUTH_ROOT','data/accounts')).resolve()

def current_user_id():return _tenant.get() if account_mode() else None
def current_kind():return _kind.get() if account_mode() else None

def ensure_ready():
    root=account_root() if account_mode() else Path(os.getenv('PLANNER_DB','data/planner.db')).resolve().parent
    if (root/'.incomplete').exists():raise RuntimeError('数据恢复未完成，请先检查恢复报告，不能启动学习服务')

def tenant_database(user_id):
    if not re.fullmatch('[0-9a-f]{32}',user_id):raise ValueError('Invalid internal user ID')
    root=account_root();candidate=root/'users'/user_id/'planner.db';path=candidate.resolve()
    if not path.is_relative_to(root) or path!=candidate:raise ValueError('Account database path contains a link or escapes account storage')
    return path

def database():
    ensure_ready()
    if account_mode():
        user_id=_tenant.get()
        if not user_id:raise RuntimeError('Account storage requires an authenticated request or worker context')
        return tenant_database(user_id)
    return Path(os.getenv('PLANNER_DB','data/planner.db'))

@contextmanager
def tenant(user_id,kind='user'):
    tenant_database(user_id)
    token=_tenant.set(user_id)
    kind_token=_kind.set(kind)
    try:yield
    finally:
        _kind.reset(kind_token);_tenant.reset(token)
