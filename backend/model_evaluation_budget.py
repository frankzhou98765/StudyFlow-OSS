"""Private, opt-in admission control for one explicitly authorized test account.

This is separate from normal usage telemetry and from historical evaluations.
No policy file means no changes to ordinary accounts or provider requests.
"""
from contextlib import contextmanager, closing
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4

from . import data_paths, model_usage

RUNTIME_ROOT=Path(__file__).resolve().parents[1]/'.runtime'
LIMIT_NANO=5_000_000_000
RATES=dict(input=2000,cached_input=40,output=8000)  # nanoyuan / token
FLASH='deepseek-flash'
PRO='deepseek-v4-pro'
PRICE_VERSION='deepseek-cny-peak-2026-11-07'
PRICE_SOURCE='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/'
MODEL_RATES={FLASH:RATES,PRO:dict(input=9000,cached_input=300,output=27000)}
# Exact documented API names and dated serving versions, never a substring match.
RETURNED_MODELS={FLASH:FLASH,'deepseek-v4.1-flash-1017':FLASH,PRO:PRO,'deepseek-v4-pro-0813':PRO}
OUTPUT_LIMIT=12000
POLICY_NAME='model-evaluation-budget.json'
BINDING_NAME='model-evaluation-budget-binding.json'


def runtime_root():
    # The local snapshot launcher derives this from the original private env
    # location, never from a model, policy file or request parameter. Ordinary
    # development keeps its existing workspace boundary.
    configured=os.getenv('PLANNER_PRIVATE_RUNTIME_ROOT')
    if configured is None:return RUNTIME_ROOT.resolve()
    path=Path(configured)
    if not path.is_absolute() or path.name!='.runtime':
        raise ValueError('私有运行目录须为受信任启动配置中的绝对 .runtime 路径')
    return path.resolve()


def ledger_path(value):
    path=Path(value)
    if not path.is_absolute():raise ValueError('实测费用账本必须使用绝对路径')
    resolved=path.resolve()
    boundary=runtime_root()
    if not resolved.is_relative_to(boundary) or resolved==boundary:
        raise ValueError('实测费用账本须保存在私有 .runtime 目录内')
    return resolved


def policy():
    uid=data_paths.current_user_id()
    if not uid:return None
    path=data_paths.tenant_database(uid).parent/POLICY_NAME
    if not path.exists():return None
    try:
        if path.stat().st_size>16384:raise ValueError()
        value=json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(value,dict):raise ValueError()
        if value.get('enabled') is False:return None
        if (value.get('enabled') is not True or value.get('version')!=1
                or type(value.get('limit_cny')) is not int or value['limit_cny'] not in (1,3,5)
                or not isinstance(value.get('authorization_id'),str)
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}',value['authorization_id'])
                or not isinstance(value.get('ledger_path'),str)):
            raise ValueError()
        return dict(account_id=uid,authorization_id=value['authorization_id'],path=ledger_path(value['ledger_path']),limit_nano=value['limit_cny']*1_000_000_000)
    except (OSError,UnicodeError,ValueError,TypeError):
        raise ValueError('专用账号实测费用配置无效，未发送付费请求') from None


def pro_review_enabled():
    auth=os.getenv('STUDYFLOW_PRO_REVIEW_AUTHORIZATION')
    scope=model_usage.current.get()
    if not auth or scope.get('purpose')!='method_review' or scope.get('review_scope')!='ordinary_teaching':return False
    config=policy()
    return bool(config and config['authorization_id']==auth)


def model_family(model):
    return RETURNED_MODELS.get(model.lower()) if isinstance(model,str) else None


def price_snapshot(model):
    return dict(model=model,version=PRICE_VERSION,source=PRICE_SOURCE,rates=dict(MODEL_RATES[model]))


def record_price(con,request_id,snapshot):
    # Side table preserves byte-for-byte row fingerprints that bind old unknown-usage audits.
    con.execute('CREATE TABLE IF NOT EXISTS evaluation_request_prices(request_id TEXT PRIMARY KEY,snapshot TEXT NOT NULL)')
    con.execute('INSERT INTO evaluation_request_prices VALUES (?,?)',(request_id,json.dumps(snapshot,sort_keys=True)))


def token_charge(usage,rates):
    hit=usage['prompt_cache_hit_tokens']
    return (usage['prompt_tokens']-hit)*rates['input']+hit*rates['cached_input']+usage['completion_tokens']*rates['output']


def block_research():
    if policy():raise ValueError('本轮实测已禁用付费联网 Search/Fetch；联网能力未验收，可使用已有资料')


def connect(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(path,timeout=10,isolation_level=None)
    con.row_factory=sqlite3.Row
    return con


def binding(path,authorization_id,account_id,*,create):
    """Pin this account to one ledger identity; moving/deleting it cannot reset spend."""
    target=data_paths.tenant_database(account_id).parent/BINDING_NAME
    expected=dict(authorization_id=authorization_id,account_id=account_id,ledger_path=str(path.resolve()))
    created=False
    if create and not target.exists():
        try:
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('x',encoding='utf-8') as stream:
                json.dump(dict(expected,binding_id=uuid4().hex),stream)
                stream.flush();os.fsync(stream.fileno())
            created=True
        except FileExistsError:pass
    try:
        value=json.loads(target.read_text(encoding='utf-8'))
        if any(value.get(k)!=v for k,v in expected.items()) or not re.fullmatch('[0-9a-f]{32}',value.get('binding_id','')):raise ValueError()
    except (OSError,ValueError,TypeError,AttributeError):
        raise ValueError('专用账号已绑定的授权或账本不一致，不能替换、重置费用账本') from None
    return value['binding_id'],created


def initialize(con,authorization_id,account_id=None,*,path,limit_nano=None):
    con.execute('CREATE TABLE IF NOT EXISTS evaluation_budget(id INTEGER PRIMARY KEY CHECK(id=1),authorization_id TEXT NOT NULL,account_id TEXT NOT NULL,binding_id TEXT NOT NULL,limit_nano INTEGER NOT NULL,rates TEXT NOT NULL,frozen INTEGER NOT NULL DEFAULT 0,freeze_reason TEXT)')
    if 'initial_limit_nano' not in {r[1] for r in con.execute('PRAGMA table_info(evaluation_budget)')}:
        con.execute('ALTER TABLE evaluation_budget ADD COLUMN initial_limit_nano INTEGER NOT NULL DEFAULT 5000000000')
    con.execute('''CREATE TABLE IF NOT EXISTS evaluation_requests(
        request_id TEXT PRIMARY KEY,account_id TEXT NOT NULL,operation_id TEXT,started REAL NOT NULL,
        finished REAL,status TEXT NOT NULL,input_upper_bound INTEGER NOT NULL,output_limit INTEGER NOT NULL,
        reserved_nano INTEGER NOT NULL,charged_nano INTEGER NOT NULL,body_sha256 TEXT NOT NULL,
        usage TEXT,error TEXT,overrun_nano INTEGER NOT NULL DEFAULT 0,provider_metadata TEXT)''')
    con.execute('''CREATE TABLE IF NOT EXISTS evaluation_amendments(
        amendment_id TEXT PRIMARY KEY,amended_at REAL NOT NULL,previous_limit_nano INTEGER NOT NULL,
        new_limit_nano INTEGER NOT NULL,reason TEXT NOT NULL,evidence TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS evaluation_reconciliations(
        source_usage_id TEXT PRIMARY KEY,account_id TEXT NOT NULL,operation_id TEXT NOT NULL,
        started REAL,reconciled_at REAL NOT NULL,status TEXT NOT NULL,charged_nano INTEGER NOT NULL,
        usage TEXT NOT NULL,provider_metadata TEXT NOT NULL,evidence TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS evaluation_unknown_reviews(
        request_id TEXT PRIMARY KEY,reviewed_at REAL NOT NULL,authorization_id TEXT NOT NULL,
        account_id TEXT NOT NULL,binding_id TEXT NOT NULL,ledger_path TEXT NOT NULL,
        reserved_nano INTEGER NOT NULL,row_sha256 TEXT NOT NULL,reason TEXT NOT NULL,evidence TEXT NOT NULL)''')
    row=con.execute('SELECT * FROM evaluation_budget WHERE id=1').fetchone()
    uid=account_id or (row['account_id'] if row else None)
    if not uid:raise ValueError('新实测账本须明确绑定专用账号')
    identity,created=binding(path,authorization_id,uid,create=row is None)
    if row is None:
        if not created:raise ValueError('已绑定的实测账本缺失或已被替换，不能清零历史费用')
        con.execute('INSERT INTO evaluation_budget(id,authorization_id,account_id,binding_id,limit_nano,rates,initial_limit_nano) VALUES (1,?,?,?,?,?,?)',
                    (authorization_id,account_id,identity,limit_nano or LIMIT_NANO,json.dumps(RATES,sort_keys=True),limit_nano or LIMIT_NANO))
        row=con.execute('SELECT * FROM evaluation_budget WHERE id=1').fetchone()
    latest=con.execute('SELECT new_limit_nano FROM evaluation_amendments ORDER BY rowid DESC LIMIT 1').fetchone()
    audited_limit=latest[0] if latest else row['initial_limit_nano']
    if (row['authorization_id']!=authorization_id or account_id and row['account_id']!=account_id
            or row['binding_id']!=identity or row['limit_nano']!=audited_limit or row['rates']!=json.dumps(RATES,sort_keys=True)):
        raise ValueError('实测费用账本的授权、账号、上限或费率不一致，不能重置账本')
    return row


def charged_total(con):
    return con.execute('SELECT (SELECT COALESCE(SUM(charged_nano),0) FROM evaluation_requests)+(SELECT COALESCE(SUM(charged_nano),0) FROM evaluation_reconciliations)').fetchone()[0]


def request_fingerprint(row):
    return sha256(json.dumps(dict(row),sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')).hexdigest()


def covered_unknown(row,review,meta,path):
    """An audited reservation remains unknown and fully included in the cap."""
    return bool(review and row['status']=='unknown' and row['usage'] is None and row['finished'] is not None
        and row['reserved_nano']>0 and row['charged_nano']==row['reserved_nano'] and row['overrun_nano']==0
        and review['request_id']==row['request_id'] and review['account_id']==row['account_id']==meta['account_id']
        and review['authorization_id']==meta['authorization_id'] and review['binding_id']==meta['binding_id']
        and review['ledger_path']==str(path.resolve()) and review['reserved_nano']==row['reserved_nano']
        and review['row_sha256']==request_fingerprint(row))


def acknowledge_unknown_reservation(path,authorization_id,*,account_id,request_id,reason,evidence):
    """Local coordinator review only; never a website/model action or a usage settlement.

    Preserve the complete failed request and its maximum reserved charge. An
    explicit, separate unfreeze is still required before any further admission.
    """
    try:
        if (not isinstance(account_id,str) or not re.fullmatch('[0-9a-f]{32}',account_id)
                or not isinstance(request_id,str) or not re.fullmatch('[0-9a-f]{32}',request_id)
                or not isinstance(reason,str) or not reason.strip() or len(reason)>2000
                or not isinstance(evidence,dict) or not evidence):raise ValueError()
        encoded=json.dumps(evidence,ensure_ascii=False,sort_keys=True,allow_nan=False)
        if len(encoded.encode('utf-8'))>16384:raise ValueError()
    except (ValueError,TypeError):raise ValueError('未知用量审核须提供账号、请求、说明和审计证据') from None
    path=ledger_path(path)
    with closing(connect(path)) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            meta=initialize(con,authorization_id,account_id,path=path)
            row=con.execute('SELECT * FROM evaluation_requests WHERE request_id=?',(request_id,)).fetchone()
            if (row is None or row['account_id']!=account_id or row['status']!='unknown' or row['usage'] is not None
                    or row['finished'] is None or row['reserved_nano']<=0 or row['charged_nano']!=row['reserved_nano']
                    or row['overrun_nano']!=0):
                raise ValueError('只能审核已结束、保留全额预留且无超额的未知用量请求')
            old=con.execute('SELECT * FROM evaluation_unknown_reviews WHERE request_id=?',(request_id,)).fetchone()
            if old:
                if not covered_unknown(row,old,meta,path) or old['reason']!=reason or old['evidence']!=encoded:
                    raise ValueError('未知用量审核已有不同记录，不能覆盖或沿用失效审核')
                con.commit();return
            con.execute('INSERT INTO evaluation_unknown_reviews VALUES (?,?,?,?,?,?,?,?,?,?)',
                (request_id,time.time(),authorization_id,account_id,meta['binding_id'],str(path.resolve()),
                 row['reserved_nano'],request_fingerprint(row),reason,encoded))
            con.commit()
        except BaseException:con.rollback();raise


def reserve(body,base):
    config=policy()
    if not config:return None
    model=body.get('model')
    if (base.rstrip('/') not in ('https://api.deepseek.com','https://api.deepseek.com/v1')
            or model not in (FLASH,PRO) or model==PRO and not pro_review_enabled()):
        raise ValueError('本轮费用防护仅允许官方 HTTPS Flash 或已授权的 Pro 普通教学审校，未发送请求')
    if model==PRO and (body.get('thinking')!={'type':'disabled'} or body.get('tools') or 'reasoning_effort' in body
            or body.get('response_format')!={'type':'json_object'} or body.get('max_tokens')!=8192):
        raise ValueError('Pro 审校只允许无工具、直接 JSON、8192 上限的已授权请求')
    price=price_snapshot(model)
    rates=price['rates']
    limit=body.get('max_tokens',OUTPUT_LIMIT)
    if type(limit) is not int or limit<=0:raise ValueError('本轮输出上限须为正整数且不超过12000')
    body['max_tokens']=min(limit,OUTPUT_LIMIT)
    try:encoded=json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (ValueError,TypeError):raise ValueError('模型请求格式无效，未发送付费请求') from None
    upper=len(encoded)+4096
    charge=upper*rates['input']+body['max_tokens']*rates['output']
    rid=uuid4().hex
    with closing(connect(config['path'])) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            meta=initialize(con,config['authorization_id'],config['account_id'],path=config['path'],limit_nano=config['limit_nano'])
            if meta['initial_limit_nano']!=config['limit_nano']:raise ValueError('本轮实测上限与已绑定账本不一致，未发送请求')
            for outstanding in con.execute("SELECT * FROM evaluation_requests WHERE status IN ('pending','unknown') OR overrun_nano>0"):
                review=con.execute('SELECT * FROM evaluation_unknown_reviews WHERE request_id=?',(outstanding['request_id'],)).fetchone()
                if not covered_unknown(outstanding,review,meta,config['path']):
                    raise ValueError('实测账本有未完成、未审核的未知用量或超额请求，保留预留并停止')
            if meta['frozen']:raise ValueError('本轮实测费用账本已冻结，未发送后续请求')
            total=charged_total(con)
            if total+charge>meta['limit_nano']:raise ValueError('本次实测费用预留不足，未发送后续请求')
            con.execute('''INSERT INTO evaluation_requests(request_id,account_id,operation_id,started,status,
                input_upper_bound,output_limit,reserved_nano,charged_nano,body_sha256,provider_metadata) VALUES (?,?,?,?,'pending',?,?,?,?,?,?)''',
                (rid,config['account_id'],model_usage.current.get().get('operation_id'),time.time(),upper,body['max_tokens'],charge,charge,sha256(encoded).hexdigest(),json.dumps(dict(requested_model=model))))
            record_price(con,rid,price)
            con.commit()
        except BaseException:con.rollback();raise
    return dict(config,request_id=rid,price=price)


def usage_tokens(usage):
    if not isinstance(usage,dict):return None
    if any(type(v) is not int or v<0 for k,v in usage.items() if k in model_usage.FIELDS):return None
    prompt=usage.get('prompt_tokens');completion=usage.get('completion_tokens');hit=usage.get('prompt_cache_hit_tokens',0)
    if any(type(v) is not int or v<0 for v in (prompt,completion,hit)) or hit>prompt:return None
    if 'total_tokens' in usage and usage['total_tokens']!=prompt+completion:return None
    miss=usage.get('prompt_cache_miss_tokens')
    if miss is not None and (miss>prompt or 'prompt_cache_hit_tokens' in usage and miss+hit!=prompt):return None
    reasoning=usage.get('reasoning_tokens')
    if reasoning is not None and reasoning>completion:return None
    details=usage.get('completion_tokens_details')
    if details is not None:
        if not isinstance(details,dict):return None
        if 'reasoning_tokens' in details:
            nested=details['reasoning_tokens']
            if type(nested) is not int or not 0<=nested<=completion or reasoning is not None and reasoning!=nested:return None
    return dict(prompt_tokens=prompt,completion_tokens=completion,prompt_cache_hit_tokens=hit)


def valid_usage(metrics):
    return usage_tokens(metrics.get('_budget_usage',metrics.get('usage'))) if metrics.get('_budget_usage_complete') is True else None


def finish(item,metrics=None,error=None):
    if item is None:return None
    if data_paths.current_user_id()!=item['account_id']:raise ValueError('不能结算其他账号的实测请求')
    metrics=metrics or {};usage=valid_usage(metrics)
    provider={}
    for key in ('model','request_id','thinking_mode','reasoning_effort'):
        if isinstance(metrics.get(key),str):provider[key]=metrics[key][:120]
    if type(metrics.get('http_status')) is int:provider['http_status']=metrics['http_status']
    with closing(connect(item['path'])) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            initialize(con,item['authorization_id'],item['account_id'],path=item['path'])
            row=con.execute('SELECT * FROM evaluation_requests WHERE request_id=?',(item['request_id'],)).fetchone()
            if row is None or row['account_id']!=item['account_id']:raise ValueError('实测请求不存在或不属于当前账号')
            if row['status']!='pending':con.commit();return row['status']
            has_prices=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evaluation_request_prices'").fetchone()
            saved=con.execute('SELECT snapshot FROM evaluation_request_prices WHERE request_id=?',(item['request_id'],)).fetchone() if has_prices else None
            # An already-dispatched pre-migration request carried no price snapshot.
            expected=item.get('price')
            quoted=bool(saved and expected and saved[0]==json.dumps(expected,sort_keys=True))
            prior_provider=json.loads(row['provider_metadata'] or '{}')
            legacy=saved is None and expected is None and 'requested_model' not in prior_provider
            returned=metrics.get('returned_model')
            identity_ok=quoted and model_family(returned)==expected['model'] and not metrics.get('_conflicting_models')
            if expected:provider.update(requested_model=expected['model'],returned_model=returned)
            elif prior_provider.get('requested_model'):provider['requested_model']=prior_provider['requested_model']
            if metrics.get('_conflicting_models'):provider['conflicting_models']=True
            observed_charge=0
            if not (legacy or identity_ok):
                if usage and model_family(returned):
                    observed_charge=token_charge(usage,MODEL_RATES[model_family(returned)])
                usage=None
            status='unknown' if usage is None else 'failed' if error else 'completed'
            charge=row['reserved_nano'] if usage is None else token_charge(usage,RATES if legacy else expected['rates'])
            charge=max(charge,observed_charge)
            excess=max(0,charge-row['reserved_nano'])
            overrun=excess>0 or usage is not None and (usage['prompt_tokens']>row['input_upper_bound'] or usage['completion_tokens']>row['output_limit'])
            from .llm import OutputCapacityError
            recoverable_capacity=(isinstance(error,OutputCapacityError) and usage is not None and not overrun
                                  and type(metrics.get('http_status')) is int and metrics['http_status']==200)
            if usage is None or error and not recoverable_capacity or overrun:
                reason='provider_exceeded_reservation' if overrun else 'unknown_usage_full_reservation_retained' if usage is None else 'failed_request_requires_review'
                con.execute('UPDATE evaluation_budget SET frozen=1,freeze_reason=? WHERE id=1',(reason,))
            con.execute('UPDATE evaluation_requests SET finished=?,status=?,charged_nano=?,usage=?,error=?,overrun_nano=?,provider_metadata=? WHERE request_id=?',
                        (time.time(),status,charge,json.dumps(usage) if usage else None,type(error).__name__ if error else None,excess,json.dumps(provider),item['request_id']))
            con.commit()
            return 'overrun' if overrun else status
        except BaseException:con.rollback();raise


@contextmanager
def request(body,base,metrics):
    item=reserve(body,base)
    try:yield
    except BaseException as exc:
        finish(item,metrics,exc)
        raise
    else:
        outcome=finish(item,metrics)
        if outcome in ('unknown','overrun'):
            raise ValueError('模型费用用量未完整确认或超过预留，本轮账本已冻结，停止后续请求')


def set_frozen(path,authorization_id,frozen,*,account_id=None):
    """Local coordinator API, never exposed as a website endpoint."""
    if type(frozen) is not bool:raise ValueError('冻结状态须为布尔值')
    if account_id is not None and not re.fullmatch('[0-9a-f]{32}',account_id):raise ValueError('专用账号ID无效')
    path=ledger_path(path)
    with closing(connect(path)) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            initialize(con,authorization_id,account_id,path=path)
            con.execute('UPDATE evaluation_budget SET frozen=?,freeze_reason=? WHERE id=1',(int(frozen),'coordinator_frozen' if frozen else None))
            con.commit()
        except BaseException:con.rollback();raise


def amend_authorization(path,authorization_id,*,amendment_id,new_limit_cny,reason,evidence):
    """Coordinator-only explicit authorization revision; never resets spend."""
    try:
        amount=Decimal(str(new_limit_cny))*1_000_000_000
        if type(new_limit_cny) not in (int,float,str) or not amount.is_finite() or amount!=amount.to_integral_value() or not 0<amount<2**63:raise ValueError()
        new_limit=int(amount)
        if not amendment_id or not isinstance(amendment_id,str) or len(amendment_id)>200 or not reason or not isinstance(evidence,dict):raise ValueError()
        encoded=json.dumps(evidence,ensure_ascii=False,sort_keys=True,allow_nan=False)
    except (ValueError,TypeError,InvalidOperation):raise ValueError('授权修订的金额、说明或证据无效') from None
    path=ledger_path(path)
    with closing(connect(path)) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            meta=initialize(con,authorization_id,path=path)
            old=con.execute('SELECT * FROM evaluation_amendments WHERE amendment_id=?',(amendment_id,)).fetchone()
            if old:
                if old['new_limit_nano']!=new_limit or old['reason']!=reason or old['evidence']!=encoded:raise ValueError('同一授权修订ID已有不同内容，不能覆盖')
                con.commit();return
            if new_limit<charged_total(con):raise ValueError('修订上限低于已记录费用及保留预留')
            con.execute('INSERT INTO evaluation_amendments VALUES (?,?,?,?,?,?)',(amendment_id,time.time(),meta['limit_nano'],new_limit,reason,encoded))
            con.execute('UPDATE evaluation_budget SET limit_nano=? WHERE id=1',(new_limit,))
            con.commit()
        except BaseException:con.rollback();raise


def reconcile_usage(path,authorization_id,*,source_usage_id,account_id,operation_id,usage,provider_metadata=None,evidence=None,started_at=None,status='completed'):
    """Append a known past request honestly: no fabricated admission reservation."""
    value=usage_tokens(usage)
    if value is None or status not in ('completed','failed','cancelled') or not isinstance(source_usage_id,str) or not source_usage_id or not isinstance(operation_id,str) or not operation_id:
        raise ValueError('追记须提供原请求ID、操作ID及完整可信用量')
    safe={k:v for k,v in usage.items() if k in model_usage.FIELDS}
    provider={k:v[:120] for k,v in (provider_metadata or {}).items() if k in ('model','requested_model','returned_model','request_id','thinking_mode','reasoning_effort') and isinstance(v,str)}
    if type((provider_metadata or {}).get('http_status')) is int:provider['http_status']=provider_metadata['http_status']
    encoded=json.dumps(dict(usage=safe,provider_metadata=provider,evidence=evidence or {}),sort_keys=True,ensure_ascii=False,allow_nan=False)
    path=ledger_path(path)
    with closing(connect(path)) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            meta=initialize(con,authorization_id,account_id,path=path)
            old=con.execute('SELECT * FROM evaluation_reconciliations WHERE source_usage_id=?',(source_usage_id,)).fetchone()
            if old:
                previous=json.dumps(dict(usage=json.loads(old['usage']),provider_metadata=json.loads(old['provider_metadata']),evidence=json.loads(old['evidence'])),sort_keys=True,ensure_ascii=False,allow_nan=False)
                if old['account_id']!=account_id or old['operation_id']!=operation_id or old['status']!=status or old['started']!=started_at or previous!=encoded:
                    raise ValueError('原用量ID已存在不同追记，不能覆盖或重复计费')
                con.commit();return
            family=model_family(provider.get('returned_model'))
            if family is None or provider.get('requested_model')!=family or (provider_metadata or {}).get('_conflicting_models'):raise ValueError('追记缺少可核对费率的实际模型')
            price=price_snapshot(family)
            charge=token_charge(value,price['rates'])
            record_price(con,'reconciled:'+source_usage_id,price)
            con.execute('INSERT INTO evaluation_reconciliations VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (source_usage_id,account_id,operation_id,started_at,time.time(),status,charge,json.dumps(safe),json.dumps(provider),json.dumps(evidence or {})))
            if charged_total(con)>meta['limit_nano'] or status!='completed':
                con.execute("UPDATE evaluation_budget SET frozen=1,freeze_reason='reconciled_usage_requires_review' WHERE id=1")
            con.commit()
        except BaseException:con.rollback();raise


def read_status(path,authorization_id):
    """Read-only private evidence: no prompts, replies, credentials or actual bill."""
    path=ledger_path(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=10)) as con:
        con.row_factory=sqlite3.Row
        meta=dict(con.execute('SELECT * FROM evaluation_budget WHERE id=1').fetchone())
        if meta['authorization_id']!=authorization_id:raise ValueError('实测授权不一致')
        rows=[dict(r) for r in con.execute('SELECT * FROM evaluation_requests ORDER BY started,request_id')]
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        prices={}
        if 'evaluation_request_prices' in tables:
            for rid,raw in con.execute('SELECT request_id,snapshot FROM evaluation_request_prices'):
                try:prices[rid]=json.loads(raw)
                except (TypeError,ValueError):prices[rid]=None
        amendments=[dict(r) for r in con.execute('SELECT * FROM evaluation_amendments ORDER BY rowid')] if 'evaluation_amendments' in tables else []
        reconciled=[dict(r) for r in con.execute('SELECT * FROM evaluation_reconciliations ORDER BY reconciled_at,source_usage_id')] if 'evaluation_reconciliations' in tables else []
        reviews=[dict(r) for r in con.execute('SELECT * FROM evaluation_unknown_reviews ORDER BY reviewed_at,request_id')] if 'evaluation_unknown_reviews' in tables else []
    review_by_id={r['request_id']:r for r in reviews}
    requests=[]
    for row in rows:
        row['unknown_reservation_acknowledged']=covered_unknown(row,review_by_id.get(row['request_id']),meta,path)
        for key in ('reserved','charged','overrun'):row[key+'_cny']=row.pop(key+'_nano')/1_000_000_000
        row['usage']=json.loads(row['usage']) if row['usage'] else None
        row['provider_metadata']=json.loads(row['provider_metadata']) if row['provider_metadata'] else None
        row['preflight_reserved']=True
        requests.append(row)
    for row in reconciled:
        row.update(request_id='reconciled:'+row['source_usage_id'],input_upper_bound=None,output_limit=None,reserved_cny=0,charged_cny=row.pop('charged_nano')/1_000_000_000,
                   overrun_cny=0,preflight_reserved=False,origin='usage_reconciliation_not_preflight_reserved')
        for key in ('usage','provider_metadata','evidence'):row[key]=json.loads(row[key])
        requests.append(row)
    for row in requests:
        price=prices.get(row['request_id'])
        if row['request_id'] not in prices and 'requested_model' not in (row.get('provider_metadata') or {}):
            price=dict(model=FLASH,version='legacy-flash',rates=json.loads(meta['rates']))
        row['price_snapshot']=price
    for row in amendments:
        row['previous_limit_cny']=row.pop('previous_limit_nano')/1_000_000_000;row['new_limit_cny']=row.pop('new_limit_nano')/1_000_000_000
        row['evidence']=json.loads(row['evidence'])
    for row in reviews:
        row['reserved_cny']=row.pop('reserved_nano')/1_000_000_000
        row['evidence']=json.loads(row['evidence'])
    unknown=[r for r in requests if r['status']=='unknown']
    return dict(authorization_id=meta['authorization_id'],account_id=meta['account_id'],configured_model='deepseek-flash',output_token_cap=OUTPUT_LIMIT,limit_cny=meta['limit_nano']/1_000_000_000,
                rates_cny_per_million=dict(input=2,cached_input=.04,output=8),
                rates_by_model={model:{k:v/1000 for k,v in rate.items()} for model,rate in MODEL_RATES.items()},frozen=bool(meta['frozen']),freeze_reason=meta['freeze_reason'],
                request_count=len(requests),charged_cny=sum(r['charged_cny'] for r in requests),requests=requests,amendments=amendments,actual_provider_bill_cny=None,
                unknown_count=len(unknown),acknowledged_unknown_count=sum(r.get('unknown_reservation_acknowledged',False) for r in unknown),
                unknown_reserved_cny=sum(r['charged_cny'] for r in unknown),unknown_reviews=reviews)
