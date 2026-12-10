from copy import deepcopy
from pathlib import Path
import json
import logging
import os
import re
import subprocess
import sys
import time
import sqlite3
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
import httpx
from . import db, llm, accounts, data_paths, observability, deployment
from .models import GoalInput, CheckinInput, AdjustInput, EditInput
from .planner import generate_demo, demo_adjust, validate_tasks, validate_proposal, snapshot, new_state, sample_state, today, uid

if not deployment.production():load_dotenv()
@asynccontextmanager
async def lifespan(app):
    data_paths.account_mode() # Invalid authentication modes must fail closed.
    accounts.registration_open()
    data_paths.ensure_ready()
    deployment.validate()
    from . import worker_runtime
    worker_runtime.identity()
    worker = None
    try:
        if os.getenv('PLANNER_WORKER','1') == '1':
            worker = subprocess.Popen([sys.executable,'-m','backend.worker'], env=dict(os.environ,PLANNER_WORKER_PARENT_PID=str(os.getpid())), creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            await worker_runtime.wait_started(worker,os.getpid())
        yield
    finally:
        if worker:
            worker_runtime.stop_owned_worker(worker,os.getpid())

app = FastAPI(title='知序 · 学习规划 API', version='0.2.0', lifespan=lifespan)
from . import chat_tools_api
app.include_router(chat_tools_api.router)
from fastapi.middleware.trustedhost import TrustedHostMiddleware
app.add_middleware(TrustedHostMiddleware,allowed_hosts=deployment.hosts())
app.add_middleware(deployment.BodyLimitMiddleware)
from .v1 import router
app.include_router(router)
app.include_router(accounts.router)
from . import account_management, account_security, account_mail, diagnostics
app.include_router(account_management.router)
app.include_router(account_management.auth)
app.include_router(account_security.router)
app.include_router(account_mail.router)
app.include_router(diagnostics.router)

@app.middleware('http')
async def local_origin(request,call_next):
    started=time.perf_counter()
    enabled=data_paths.account_mode();path=request.url.path
    if not enabled and request.client and not deployment.loopback(request.client.host):return JSONResponse(status_code=403,content={'detail':'个人空间只接受本机访问，请使用账号模式'})
    if deployment.production() and request.url.scheme!='https' and path!='/api/health':return JSONResponse(status_code=426,content={'detail':'请通过 HTTPS 访问学习空间'})
    if deployment.production() and path in ('/docs','/redoc'):return JSONResponse(status_code=404,content={'detail':'生产环境不提供交互式接口文档'})
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin')
        allowed=origin in {str(request.base_url).rstrip('/'),*filter(None,os.getenv('PLANNER_ORIGINS','').split(','))} if enabled else not origin or urlsplit(origin).hostname in ('127.0.0.1','localhost','testserver')
        if request.headers.get('sec-fetch-site')=='cross-site' or origin and not allowed:
            return JSONResponse(status_code=403,content={'detail':'请求来源不受信任'})
    private=(path.startswith('/api/') and path not in accounts.PUBLIC_PATHS) or path in ('/docs','/openapi.json','/redoc')
    if enabled and not accounts.secure_cookie() and request.url.hostname not in ('localhost','127.0.0.1','testserver'):
        return JSONResponse(status_code=503,content={'detail':'账号模式要求 HTTPS 与安全 Cookie'})
    if enabled and private:
        identity=accounts.session(request)
        if not identity:return JSONResponse(status_code=401,content={'detail':'请先登录学习空间'},headers={'Cache-Control':'no-store'})
        if request.headers.get('x-workspace-user') and request.headers['x-workspace-user']!=identity['user']['id']:
            return JSONResponse(status_code=401,content={'detail':'登录账号已变更，请重新打开学习空间'})
        request.state.identity=identity
        if request.method not in ('GET','HEAD','OPTIONS'):
            try:accounts.verify_write(request,'')
            except HTTPException:return JSONResponse(status_code=403,content={'detail':'会话校验失败，请刷新页面后重试'})
        with data_paths.tenant(identity['user']['id'],kind=identity['user'].get('kind','user')):
            result=await call_next(request)
            record_request(request,result,started)
    else:
        result=await call_next(request)
        if not enabled:record_request(request,result,started)
    if path.startswith('/api/'):
        result.headers['Cache-Control']='no-store'
        result.headers['X-Content-Type-Options']='nosniff'
    return result

@app.middleware('http')
async def secure_response_headers(request,call_next):
    try:result=await call_next(request)
    except Exception as exc:
        logging.error('Unhandled application failure: %s',type(exc).__name__)
        result=error_response(request,500,'SERVICE_ERROR','服务暂时无法处理请求，请稍后重试。已保存的学习记录会保留。')
    return deployment.headers(result,request.url.scheme=='https')

def record_request(request,result,started):
    if request.url.path.startswith('/api/v1'):
        route=getattr(request.scope.get('route'),'path','unknown')
        method=request.method if request.method in ('GET','POST','PATCH','PUT','DELETE','HEAD','OPTIONS') else 'OTHER'
        observability.record_http(route,method,result.status_code,(time.perf_counter()-started)*1000)

@app.exception_handler(ValueError)
async def validation_error(request: Request, exc: ValueError):
    return error_response(request,422,'VALIDATION_ERROR',str(exc))

@app.exception_handler(sqlite3.OperationalError)
@app.exception_handler(OSError)
async def storage_unavailable(request:Request,exc:Exception):
    logging.warning('Storage service unavailable: %s',type(exc).__name__)
    return error_response(request,503,'STORAGE_UNAVAILABLE','存储服务暂时不可用，请稍后重试。已保存的学习记录会保留。')

def error_response(request,status,code,message,details=None):
    if request.url.path.startswith('/api/v1'):
        return JSONResponse(status_code=status,content={'error':{'code':code,'message':message,'details':details or {},'retryable':status>=500},'request_id':request.headers.get('x-request-id',uid())})
    return JSONResponse(status_code=status,content={'detail':message})

@app.exception_handler(HTTPException)
async def http_error(request,exc):
    detail=exc.detail
    code=detail.get('code','VALIDATION_ERROR') if isinstance(detail,dict) else 'STALE_REVISION' if exc.status_code==409 else 'REQUEST_ERROR'
    return error_response(request,exc.status_code,code,detail.get('message','请求失败') if isinstance(detail,dict) else str(detail),detail.get('details') if isinstance(detail,dict) else None)

@app.exception_handler(RequestValidationError)
async def request_error(request,exc):
    if request.url.path.startswith(('/api/auth','/api/admin','/api/v1/personal-models')):
        labels={'password':'密码','current_password':'当前密码','username':'账号','name':'显示名称','otp':'动态验证码或备用码','api_key':'API Key','reason':'操作原因','email':'邮箱','description':'问题描述','token':'一次性凭据','model':'模型'}
        messages=[]
        for error in exc.errors():
            label=labels.get(str(error['loc'][-1]),'输入');kind=error['type'];context=error.get('ctx') or {}
            if kind=='missing':message='请填写'+label
            elif kind=='string_too_short':message=f'{label}至少需要{context.get("min_length",1)}个字符'
            elif kind=='string_too_long':message=f'{label}超过允许长度'
            elif kind=='extra_forbidden':message='请求包含不支持的字段'
            else:message=label+'格式或选项不正确，请检查后重试'
            if message not in messages:messages.append(message)
        return error_response(request,422,'VALIDATION_ERROR','；'.join(messages))
    if request.url.path.startswith(('/api/v1','/api/auth')):
        return error_response(request,422,'VALIDATION_ERROR','；'.join(e['msg'] for e in exc.errors()))
    from fastapi.exception_handlers import request_validation_exception_handler
    return await request_validation_exception_handler(request,exc)

def legacy_write(state):
    if state.get('planning_version') == 2:
        raise HTTPException(409,'该计划使用多日期安排，请在新版学习工作台操作')

def sync_legacy_allocations(state):
    from . import storage
    previous={a['task_id']:a for a in state.get('allocations',[])}
    state['allocations']=[{**previous.get(t['id'],{}),'id':previous.get(t['id'],{}).get('id',uid()),'task_id':t['id'],'date':t['date'],'minutes':t['minutes'],'step':t['description'],'acceptance':t['description'],'order':i,'locked':previous.get(t['id'],{}).get('locked',False) or t['status']=='done'} for i,t in enumerate(state['tasks']) if t.get('date')]

@app.exception_handler(httpx.HTTPError)
async def upstream_error(request: Request, exc: httpx.HTTPError):
    logging.warning('LLM upstream failure: %s', type(exc).__name__)
    return JSONResponse(status_code=502, content={'detail': '模型服务暂时不可用，请检查 API 配置或稍后重试。未修改现有计划。'})

@app.exception_handler(KeyError)
@app.exception_handler(TypeError)
async def malformed_model_error(request: Request, exc: Exception):
    logging.exception('Unexpected data format')
    return JSONResponse(status_code=502, content={'detail': '返回数据格式异常，未修改计划，请重试。'})

def public_state(state,*,copy=True):
    result = deepcopy(state) if copy else dict(state)
    result.pop('drafts', None)
    result.pop('inactive_version_progress', None)
    result['versions'] = [{k: v for k, v in version.items() if k != 'tasks'} for version in result['versions']]
    result['mode'] = llm.mode()
    result['today'] = today().isoformat()
    return result

@app.get('/api/health')
def health():
    from . import worker_runtime
    return {'status': 'ok', 'mode': llm.mode(),'runtime':worker_runtime.identity()}

@app.get('/api/state')
def get_state():
    return public_state(legacy_read())

def legacy_read():
    if data_paths.account_mode():
        with db.atomic() as con:
            from . import storage
            if not storage.setting(con,'active_goal_id'):raise HTTPException(404,'当前账号还没有学习计划，请先创建目标')
    return db.read()

@app.post('/api/goals', status_code=201)
async def create_goal(value: GoalInput, request: Request):
    goal = value.model_dump(mode='json',exclude={'model_selection'})
    goal['is_sample'] = False
    if llm.mode() == 'demo' and 'python' not in goal['subject'].lower():
        raise ValueError('演示模式仅支持 Python 入门；其他方向请配置真实模型模式')
    if llm.mode() != 'demo':
        from . import learning_content
        return public_state(await learning_content.create_from_form(goal,request.headers.get('Idempotency-Key'),value.model_selection))
    state = new_state(goal, generate_demo(goal))
    db.create(state)
    return public_state(state)

@app.post('/api/demo')
def load_demo():
    state = sample_state()
    db.create(state)
    return public_state(state)

@app.post('/api/tasks/{task_id}/checkins')
def checkin(task_id: str, value: CheckinInput):
    with db.transaction(writable=True) as state:
        t = next((t for t in state['tasks'] if t['id'] == task_id), None)
        if t is None:
            raise HTTPException(404, '任务不存在')
        t.update(status=value.status, actual_minutes=value.actual_minutes)
        from .task_records import scheduled_dates
        state['checkins'].append(dict(id=uid(), task_id=task_id, date=today().isoformat(), recorded_on=today().isoformat(),task_scheduled_dates=scheduled_dates(state,t),**value.model_dump()))
        state['revision'] += 1
    return public_state(state)

@app.patch('/api/tasks/{task_id}')
def edit_task(task_id: str, value: EditInput, goal_id: str | None = None):
    with db.transaction(goal_id=goal_id,writable=True) as state:
        legacy_write(state)
        t = next((t for t in state['tasks'] if t['id'] == task_id), None)
        if t is None:
            raise HTTPException(404, '任务不存在')
        if t['status'] == 'done':
            raise HTTPException(409, '已完成任务不可编辑，请保留学习记录')
        if value.date < today():
            raise ValueError('任务不能安排到过去')
        t.update(value.model_dump(mode='json'))
        future = [t for t in state['tasks'] if t.get('date') and t['date'] >= today().isoformat()]
        validate_tasks(future, state['goal']['daily_minutes'])
        state['goal']['end_date'] = max(state['goal']['end_date'], t['date'])
        state['versions'].append(snapshot(state, '手动编辑任务'))
        state['revision'] += 1
        sync_legacy_allocations(state)
    return public_state(state)

@app.post('/api/adjustments', status_code=201)
async def propose(value: AdjustInput):
    with db.transaction(writable=True) as live:
        state = deepcopy(live)
    legacy_write(state)
    if not any(t['status'] != 'done' for t in state['tasks']):
        raise ValueError('所有任务已完成，可以创建一个新的学习目标')
    from . import rollover,storage
    if rollover.requested(value.message):
        with db.atomic() as con:
            live=db.goal_read(con,state['goal']['id'])
            storage.require_active_set(con,live['goal']['study_set_id'])
            tasks,rows,conflicts=rollover.calculate(con,live,str(today()))
            before={t['id']:t for t in live['tasks']}
            draft=dict(id=uid(),base_revision=live['revision'],date_policy=rollover.POLICY,tasks=tasks,allocations=rows,
                       daily_minutes=live['goal']['daily_minutes'],end_date=live['goal']['end_date'],message=value.message,
                       summary='按项顺延漏做任务，保留已完成记录和手调安排。',trace=[],status='pending',rollover_conflicts=conflicts,
                       changes=[dict(before=before[t['id']],after=t) for t in tasks if t!=before[t['id']]])
            live['drafts'].append(draft)
            db.store_goal(con,live)
            return draft
    if llm.mode() == 'demo':
        tasks, budget, summary = demo_adjust(state, value.message)
        trace = ['读取当前目标与每日时间预算', f"读取 {len(state['checkins'])} 条打卡记录", '按用户反馈重新排期（演示规则）', '校验日期、任务完整性与每日预算']
    else:
        tasks, budget, summary, trace = await llm.adjust(state, value.message)
    validate_proposal(state, tasks, budget)
    old = {t['id']: t for t in state['tasks']}
    changes = [{'before': old.get(t['id']), 'after': t} for t in tasks if t != old.get(t['id'])]
    draft = dict(id=uid(), base_revision=state['revision'], tasks=tasks, daily_minutes=budget, summary=summary,
                 message=value.message, trace=trace, changes=changes, status='pending', end_date=max([state['goal']['end_date'],*(t['date'] for t in tasks if t.get('date'))]))
    with db.transaction(writable=True) as live:
        if live['goal']['id'] != state['goal']['id'] or live['revision'] != state['revision']:
            raise HTTPException(409, '计划已发生变化，请重新生成调整方案')
        live['drafts'] = (live['drafts'] + [draft])[-10:]
    return draft

@app.post('/api/adjustments/{draft_id}/apply')
def apply_draft(draft_id: str):
    from . import rollover,storage
    with db.atomic() as con:
        gid=storage.setting(con,'active_goal_id')
        if gid:
            current=db.goal_read(con,gid)
            draft=next((d for d in current['drafts'] if d['id']==draft_id),{})
            if rollover.requested(draft.get('message','')):
                legacy_write(current)
                storage.require_active_set(con,current['goal']['study_set_id'])
                if draft.get('date_policy')!=rollover.POLICY:
                    raise HTTPException(409,'请重新预览，按项核对漏做任务的顺延日期')
                if draft['status']=='applied':return public_state(current)
                tasks,rows,_=rollover.calculate(con,current,str(today()))
                if (draft['status']!='pending' or current['revision']!=draft['base_revision'] or
                        tasks!=draft['tasks'] or rows!=draft['allocations']):
                    raise HTTPException(409,'可用时段或学习进度已变化，请重新核对最新顺延差异')
                draft['status']='applied'
                current.update(tasks=tasks,allocations=rows,revision=current['revision']+1)
                current['versions'].append({**snapshot(current,draft['summary']),'allocations':deepcopy(rows)})
                db.goal_save(con,current)
                storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
                return public_state(current)
    with db.transaction(writable=True) as state:
        legacy_write(state)
        draft = next((d for d in state['drafts'] if d['id'] == draft_id), None)
        if draft is None:
            raise HTTPException(404, '调整草案不存在，请重新生成')
        if draft['status'] != 'pending' or draft['base_revision'] != state['revision']:
            raise HTTPException(409, '草案已失效，请基于最新学习记录重新生成')
        validate_proposal(state, draft['tasks'], draft['daily_minutes'])
        state['tasks'] = deepcopy(draft['tasks'])
        state['goal'].update(daily_minutes=draft['daily_minutes'], end_date=draft['end_date'])
        state['versions'].append(snapshot(state, draft['summary']))
        state['revision'] += 1
        draft['status'] = 'applied'
        sync_legacy_allocations(state)
    return public_state(state)

@app.get('/api/export')
def export():
    state = public_state(legacy_read())
    return JSONResponse(state, headers={'Content-Disposition': 'attachment; filename="learning-plan.json"'})

# After `pnpm build`, one backend process also serves the complete local app.
dist = Path(os.getenv('PLANNER_FRONTEND_DIR') or Path(__file__).resolve().parent.parent / 'dist').resolve()
if (dist / 'assets').exists():
    app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

@app.get('/')
def index():
    if (dist / 'index.html').exists():
        # The entry selects the current hashed assets. An older HTML document
        # must not keep returning the previous UI after a deployment/reload.
        return FileResponse(dist / 'index.html', headers={'Cache-Control':'no-store'})
    return JSONResponse({'message': '前端尚未构建。请运行 pnpm dev，或先运行 pnpm build。'}, headers={'Cache-Control':'no-store'})

@app.get('/{path:path}')
def workspace_route(path:str,request:Request):
    if path not in {'login','register','recover','today','plans','assistant','assistant/new','sets','notes','calendar','statistics','history','settings','admin','account-action'} and not re.fullmatch(r'sets/[A-Za-z0-9_-]{1,100}/(plan|daily|chat|requirements|route|notes|stats)', path):
        if ('text/html' in request.headers.get('accept','') and path.split('/',1)[0] not in {'api','assets','data','.runtime'}
                and (dist/'index.html').is_file()):
            return FileResponse(dist/'index.html',status_code=404,headers={'Cache-Control':'no-store'})
        raise HTTPException(404,'路径不存在')
    return index()
