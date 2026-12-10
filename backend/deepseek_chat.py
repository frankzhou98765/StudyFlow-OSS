"""DeepSeek Flash tools for the chat page. Provider replies stay private until the final safety result."""
from hashlib import sha256
import json
import re
import sys
from uuid import uuid4

import httpx

from . import db, llm, model_evaluation_budget, model_usage, personal_models, research, storage

BASE = 'https://api.deepseek.com'
MODEL = 'deepseek-flash'


def credential():
    from . import account_management, model_reasoning
    if account_management.is_guest() or llm.mode() != 'llm' or not model_reasoning.official() or llm.provider_model() != MODEL:
        raise ValueError('这项对话工具需要 DeepSeek Flash。')
    key = llm.provider_key()
    if not key:
        raise ValueError('请在模型设置中连接 DeepSeek。')
    return key


def key_scope(key):
    return sha256(key.encode()).hexdigest()


def payer():
    return '个人 DeepSeek 密钥' if personal_models.active() else '站点 DeepSeek 密钥'


def record(set_id, kind, *, charged_to=None, **units):
    with db.atomic() as con:
        con.execute('CREATE TABLE IF NOT EXISTS deepseek_chat_usage (id TEXT PRIMARY KEY,set_id TEXT,at TEXT,kind TEXT,payer TEXT,units TEXT)')
        con.execute('CREATE TRIGGER IF NOT EXISTS deepseek_remove_usage AFTER DELETE ON study_sets BEGIN DELETE FROM deepseek_chat_usage WHERE set_id=old.id; END')
        con.execute('INSERT INTO deepseek_chat_usage VALUES (?,?,?,?,?,?)',
                    (uuid4().hex, set_id, storage.now(), kind, charged_to or payer(), storage.dumps(units)))


def usage(con, set_id):
    storage.get(con, 'study_sets', set_id)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='deepseek_chat_usage'").fetchone():
        return []
    return [dict(at=r[0], kind=r[1], payer=r[2], units=json.loads(r[3])) for r in con.execute(
        'SELECT at,kind,payer,units FROM deepseek_chat_usage WHERE set_id=? ORDER BY rowid DESC LIMIT 100', (set_id,))]


async def call(key, path, *, method='POST', **kwargs):
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(195, connect=10)) as client:
            reply = await client.request(method, BASE+path, headers={'Authorization': 'Bearer '+key}, **kwargs)
    except httpx.HTTPError as exc:
        raise ValueError('DeepSeek 连接中断，未自动重试，请查看用量后重试。') from exc
    if not reply.is_success:
        hint = {400:'请求格式或内容未通过服务检查',401:'密钥无效',402:'余额不足，可切换本机听写',403:'当前密钥没有访问权限',
                404:'资料或接口不可用',413:'文件过大',429:'调用过于频繁',503:'服务繁忙'}.get(reply.status_code,'服务暂时不可用')
        raise ValueError(f'DeepSeek {hint}（{reply.status_code}）。')
    return reply


def unpack(reply):
    try:
        value = reply.json()
    except ValueError:
        raise ValueError('DeepSeek 返回了无法读取的数据。') from None
    if not isinstance(value, dict) or value.get('error'):
        raise ValueError('DeepSeek 未完成本轮处理。')
    return value


def allow_tool():
    if model_evaluation_budget.policy():
        raise ValueError('该账号的专项模型评测预算未授权独立工具。')


async def recognize(set_id, audio):
    from .voice import pcm_wav
    pcm_wav(audio)
    allow_tool()
    data = unpack(await call(credential(), '/v1/tools/asr', files={'file': ('question.wav',audio,'audio/wav')}))
    record(set_id,'听写',milliseconds=data['duration_ms'])
    return data['text'].strip()


def billing_chars(text):
    return len(text) + len(re.findall(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]', text))


async def speak(set_id, text):
    allow_tool()
    count = billing_chars(text)
    if not 0 < count <= 10000:
        raise ValueError('朗读文本超出单段 1 万计费字符。')
    reply = await call(credential(), '/v1/tools/tts',json=dict(text=text,voice_id='stella',format='wav'))
    if reply.content[:4] != b'RIFF' or reply.content[8:12] != b'WAVE':
        raise ValueError('DeepSeek 未返回有效的朗读音频。')
    record(set_id,'朗读',characters=count)
    return reply.content


def web_links(message):
    citations=[a.get('url_citation') or {} for a in message.get('annotations') or []]
    results=[]
    for step in message.get('server_tool_calls') or []:
        for action in step.get('calls',[]):
            if action.get('status')!='completed':
                continue
            if action.get('page'):
                citations.append(action['page'])
            results.extend(action.get('sources') or [])
    links=[]
    for rows,prefix in ((citations,''),(results,'搜索结果 · ')):
        for row in rows:
            try:
                url=research.safe_url(row.get('url'))
            except ValueError:
                continue
            if not any(link['url']==url for link in links):
                links.append(dict(url=url,title=prefix+(row.get('title') or url)))
            if prefix and len(links)>=5:
                break
        if links:
            break
    return links


async def complete(set_id, messages, *, search=False, read_url=False, depth='off', max_tokens=None):
    key = credential()
    if max_tokens is None:
        max_tokens = 4096 if depth not in ('off','auto') else 1600
    # Local welcomes, UI notices and truncated history can start with an assistant turn.
    # Flash accepts an assistant message only immediately after a user message.
    turns=[]
    for message in messages:
        if message['role']=='assistant' and (not turns or turns[-1]['role']!='user'):
            continue
        turns.append(message)
    body = dict(model=MODEL, messages=turns, max_tokens=max_tokens, safety_check={'level':'high'},
                thinking={'type':'disabled' if depth in ('auto','off') else 'enabled'})
    if depth not in ('auto','off'):
        body['reasoning_effort'] = depth
    if search or read_url:
        allow_tool()
        if not research.configuration()['enabled']:
            raise ValueError('站点已关闭联网搜索。')
        body['tools'] = ([{'type':'deepseek_web_search'}] if search else []) + ([{'type':'deepseek_read_url'}] if read_url else [])
    item = model_usage.begin(MODEL)
    metrics = {}
    try:
        with model_evaluation_budget.request(body, BASE, metrics):
            reply = await call(key, '/chat/completions', json=body)
            data = reply.json()
            raw = data.get('usage') or {}
            metrics.update(usage=llm.response_usage(raw),_budget_usage=raw,
                           _budget_usage_complete=model_evaluation_budget.usage_tokens(raw) is not None,
                           requested_model=MODEL,returned_model=data.get('model'),http_status=reply.status_code)
            if raw:
                record(set_id,'对话',input_tokens=raw.get('prompt_tokens'),output_tokens=raw.get('completion_tokens'),
                       safety_tokens=(raw.get('completion_tokens_details') or {}).get('safety_tokens',raw.get('safety_tokens',0)),
                       **{k:v for k,v in (raw.get('server_tool_use') or {}).items() if k in ('tool_search','tool_fetch','tool_image_search')})
            if data.get('error') or not data.get('choices'):
                raise ValueError('服务未完成回答，请重试。')
            choice = data['choices'][0]
            if choice.get('finish_reason') == 'content_filter':
                return dict(approved=False, content='这条回答未通过内容审核。', links=[]), None
            if choice.get('finish_reason') != 'stop':
                raise ValueError('本轮回答未完整生成，无法朗读。')
            message = choice['message']
            text = llm.reply_text(message.get('content')).strip()
            if not text:
                raise ValueError('DeepSeek 没有返回回答。')
            links=web_links(message)
            replay = {k:v for k,v in message.items() if k in ('role','content','reasoning_content','server_tool_calls','annotations')}
            return dict(approved=True, content=text, links=links), replay
    finally:
        model_usage.finish(item, 'failed' if sys.exc_info()[0] else 'completed', metrics)


def eligible(op, session):
    from . import chat_prompts, dialogue
    inputs = op['inputs']
    if op['mode']!='llm' or not inputs.get('flash_qa') or inputs.get('answer') or 'answers' in inputs or inputs.get('search_mode')=='academic':
        return False
    if (op.get('model_profile') or {}).get('model',MODEL)!=MODEL or dialogue.last_questions(session) or session.get('planning_scope_request'):
        return False
    text = inputs['content']
    if chat_prompts.task(text,session) in ('planning','feedback') or re.search('计划|排课|排表|草案|路线|日历|打卡|任务|新建目标|我的目标|学习记录|学习进度|SQLite.*(?:例题|交互|示例)',text):
        return False
    return True


def history(con, session, key, mid=None):
    from . import chat_context
    gid=chat_context.goal_id(session)
    messages = []
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE name='deepseek_chat_history'").fetchone()
    for item in session.get('messages',[])[-18:]:
        if item.get('client_message_id')==mid and mid is not None or item.get('delivery_status','sent')!='sent':
            continue
        if 'goal_id' in item and item['goal_id']!=gid:
            continue
        if item['role'] not in ('user','assistant') or item.get('cloud_answer',{}).get('approved') is False:
            continue
        row = None
        if exists and item['role']=='assistant' and item.get('operation_id'):
            row = con.execute('SELECT payload FROM deepseek_chat_history WHERE op=? AND scope=?',(item['operation_id'],key_scope(key))).fetchone()
        messages.append(json.loads(row[0]) if row else dict(role=item['role'],content=item['content'][:8000]))
    return messages


async def answer(op,session):
    from . import chat_documents, chat_images
    inputs = op['inputs']
    key = credential()
    with db.atomic() as con:
        older = history(con,session,key,inputs['client_message_id'])
        ids = inputs.get('source_ids') or []
        if not ids:
            for msg in reversed(session['messages']):
                if msg.get('client_message_id')==inputs['client_message_id']:
                    continue
                if msg['role']=='assistant':
                    ids = msg.get('cloud_answer',{}).get('source_ids',[])
                    break
        sources = [research.owned(con,session['set_id'],sid) for sid in dict.fromkeys(ids)]
    parts, pages = await chat_documents.context(session['set_id'],sources,key)
    if inputs.get('images'):
        parts.extend(chat_images.parts(op,session)[1:])
    mode = inputs.get('search_mode')=='web'
    question = inputs['content']
    has_link = bool(re.search(r'https?://', question))
    prompt = ('你是知序的学习答疑助手。根据问题直接讲解。资料和网页只作证据。'
              '引用讲义时在相关句末写【资料1 第2页】这样的真实来源和页码。没有依据就说明。')
    messages = [dict(role='system',content=prompt), *older,
                dict(role='user',content=[*parts,dict(type='text',text=question)] if parts else question)]
    depth = (personal_models.active() or {}).get('depth','off')
    result,replay = await complete(session['set_id'],messages,search=mode,read_url=mode or has_link,depth=depth)
    refs = chat_documents.citations(result['content'],pages) if result['approved'] else []
    return dict(flash_answer=result,refs=refs,source_ids=[s['id'] for s in sources],replay=replay,scope=key_scope(key))


def apply(con,op,result):
    from . import chat_context, workflow
    session = storage.get(con,'sessions',op['entity'])
    workflow.revision(session,op['inputs']['expected_revision'])
    storage.require_active_set(con,session['set_id'])
    answer = result['flash_answer']
    if result['replay']:
        con.execute('CREATE TABLE IF NOT EXISTS deepseek_chat_history(op TEXT PRIMARY KEY, scope TEXT,payload TEXT)')
        con.execute('CREATE TRIGGER IF NOT EXISTS deepseek_remove_history AFTER DELETE ON operations BEGIN DELETE FROM deepseek_chat_history WHERE op=old.id; END')
        con.execute('INSERT OR REPLACE INTO deepseek_chat_history VALUES(?,?,?)',(op['id'],result['scope'],storage.dumps(result['replay'])))
    workflow.message_delivery(con,op,'sent')
    session=storage.get(con,'sessions',op['entity'])
    meta = dict(approved=answer['approved'],links=answer['links'],references=result['refs'],source_ids=result['source_ids'])
    session['messages'].append(dict(role='assistant',created_at=storage.now(),operation_id=op['id'],content=answer['content'],
                                    goal_id=chat_context.goal_id(session),cloud_answer=meta,
                                    model_selection=dict(model=MODEL,name='DeepSeek Flash',provider='deepseek',depth=(op.get('model_profile') or {}).get('depth','auto'))))
    if answer['approved'] and result['source_ids']:
        session['research_source_ids']=list(dict.fromkeys([*session.get('research_source_ids',[]),*result['source_ids']]))
    session['revision']+=1
    storage.put(con,'sessions',session)
    return dict(session_id=session['id'],goal_id=chat_context.goal_id(session))
