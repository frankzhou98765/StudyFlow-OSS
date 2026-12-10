"""Public, server-authored execution events. Never expose prompts or tool arguments."""
from copy import deepcopy
import time
from . import db,storage,model_usage

TERMINAL={'succeeded','failed','cancelled'}
LABELS={
    'remember_goal':'记录学习条件','ask_questions':'整理待确认问题',
    'present_sqlite_example':'执行并核对合成 SQL 示例',
    'read_plan':'读取原计划与安排','read_feedback':'读取学习记录与反馈',
    'read_history':'查找聊天记录','read_learning_proposal':'读取已有方案',
    'present_learning_proposal':'关联并校验学习方案','present_followup_window':'关联并校验后续安排',
    'repair_learning_proposal_dates':'校验日期修正','request_plan':'准备规划请求',
    'propose_adjustment':'校验调整草案','propose_feedback_adjustment':'校验反馈调整',
    'search_web':'搜索参考资料','fetch_web':'读取网页资料','read_source':'读取资料原文',
    'cite_sources':'核对资料引用','list_sources':'查找已有资料',
}

def close(op,status='succeeded'):
    now=time.time()
    for e in op.get('processing_events',[]):
        if e['status']=='running':e.update(status=status,ended_at=now)
    op['processing_seq']=op.get('processing_seq',0)+1

def step(op,key,title):
    if op['status'] not in ('queued','running'):return
    events=op.setdefault('processing_events',[])
    if events and events[-1]['key']==key and events[-1]['status']=='running':return
    close(op)
    seq=op['processing_seq']
    events.append(dict(id=op['id']+':'+str(seq),seq=seq,attempt=op.get('attempt',0),key=key,title=title,status='running',started_at=time.time(),ended_at=None))
    op.setdefault('processing_started_at',time.time())

def report(key,title=None,*,failed=False):
    scope=model_usage.current.get();oid=scope.get('operation_id')
    if not oid:return
    with db.atomic() as con:
        import json
        row=con.execute('SELECT payload FROM operations WHERE id=?',(oid,)).fetchone()
        if not row:return
        op=json.loads(row[0])
        if op['status']!='running' or op.get('owner')!=scope.get('owner'):return
        if failed:close(op,'failed')
        else:step(op,key,title or LABELS.get(key,'处理当前请求'))
        storage.put(con,'operations',op)

def finish(op,status,outcome=None):
    close(op, 'succeeded' if status=='succeeded' else status)
    op['processing_finished_at']=time.time()
    op['processing_outcome']=outcome or status


def pending_repairs(op):
    cp=op.get('checkpoint') or {}
    if op['status'] in ('failed','cancelled') and cp.get('content_version'):
        from .learning_content import repair_items
        return repair_items(cp)
    return []


def planning_route(op):
    cp=op.get('checkpoint') or {}
    if not cp.get('content_version') or op['status']=='succeeded':return None
    goal=cp['base']['goal']
    return dict(title=cp['route']['title'],start=goal['start_date'],end=goal['end_date'],
                stages=[{k:s[k] for k in ('name','focus')} for s in cp['route']['stages']])


def public(op):
    fields=('id','entity','kind','status','revision','attempt','processing_events','processing_seq',
            'processing_started_at','processing_finished_at','processing_outcome','partial_text','activity','progress','result','research_sources','research_events','validation_failures')
    result=deepcopy({k:op[k] for k in fields if k in op})
    if op['status']=='failed' and op.get('error'):result['error']=deepcopy(op['error'])
    from .partial_plans import available
    if route:=planning_route(op):result['planning_route']=route
    if prefix:=available(op):result['partial_plan']=prefix
    if pending:=pending_repairs(op):result['pending_task_repairs']=pending
    if (op.get('checkpoint') or {}).get('ai_schedule') and (op.get('checkpoint') or {}).get('content_version'):result['generated_plan']=True
    return result

def attach(con,op):
    """History is attached to this reply, or to its failed/cancelled user message."""
    if op['kind'] not in ('conversation','message','outline'):return
    session=storage.get(con,'sessions',op['entity'])
    role='assistant' if op['status']=='succeeded' else 'user'
    message=next((m for m in reversed(session['messages']) if m.get('operation_id')==op['id'] and m['role']==role),None)
    if message is not None:
        message['processing']=public(op)
        usage=model_usage.summary(op['id'],op)
        if usage:message['processing']['model_usage']=usage
        storage.put(con,'sessions',session)
