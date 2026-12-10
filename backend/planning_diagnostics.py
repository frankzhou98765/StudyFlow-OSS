"""Bounded private rejection facts, without model values or exception prose."""
from copy import deepcopy
import json
from pydantic import ValidationError
from . import db,storage,model_usage


STAGES={'tool_arguments','condition_updates','proposal_shape','proposal_paths','request_scope','window_coverage','content_quality','condition_consistency','narrative'}


def issues(error):
    if getattr(error,'diagnostics',None):return deepcopy(error.diagnostics[:8])
    if isinstance(error,ValidationError):
        from .learning_proposals import Proposal
        schema=Proposal.model_json_schema();allowed=set(schema.get('properties',{}))
        for item in schema.get('$defs',{}).values():allowed.update(item.get('properties',{}))
        return [dict(kind='schema_validation',code=row['type'][:64],path=[part if type(part) is int and 0<=part<10000 or isinstance(part,str) and part in allowed else '<field>' for part in row['loc'][:8]]) for row in error.errors(include_input=False,include_context=False,include_url=False)[:8]]
    return [dict(kind='planning_validation',code=type(error).__name__[:64])]


def record(con,operation,error,*,attempt,stage):
    from . import storage
    current=storage.get(con,'operations',operation['id'])
    if current.get('owner')!=operation.get('owner') or current['status']!='running':return
    row=dict(attempt=attempt,issues=issues(error),stage=stage if stage in STAGES else 'tool_arguments')
    rows=current.setdefault('checkpoint',{}).setdefault('planning_checks',[])
    # Preserve the first and latest failure, even if a later flow gains more
    # attempts. Never append raw tool arguments, user text or exception messages.
    current['checkpoint']['planning_checks']=[rows[0],row] if rows else [row]
    storage.put(con,'operations',current)


def describe(exc,attempt,window=None):
    """Keep the dedicated generator's existing diagnostics/repair interface."""
    if isinstance(exc,json.JSONDecodeError):
        category='format';message=f'AI 返回的方案 JSON 不完整或存在多余内容（第 {exc.lineno} 行，第 {exc.colno} 列）'
    elif hasattr(exc,'errors'):
        category='structure'
        rows=exc.errors(include_input=False,include_url=False)
        message='；'.join('.'.join(map(str,r['loc']))+'：'+r['msg'] for r in rows[:3])
    else:
        category='content' if 'Content' in type(exc).__name__ or 'Chapter' in type(exc).__name__ else 'validation'
        message=str(exc)
    item=dict(attempt=attempt+1,category=category,message=message[:700],at=storage.now())
    if window:item.update(window_start=window['start'],window_days=window['days'])
    scope=model_usage.current.get();oid=scope.get('operation_id')
    if oid:
        with db.atomic() as con:
            row=con.execute('SELECT payload FROM operations WHERE id=?',(oid,)).fetchone()
            if row:
                op=json.loads(row[0])
                if op['status']=='running' and op.get('owner')==scope.get('owner'):
                    op['validation_failures']=[*op.get('validation_failures',[]),item][-6:]
                    storage.put(con,'operations',op)
    return item
