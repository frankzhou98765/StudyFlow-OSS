"""Read-only judgments of actual proposed text, with one scoped text author.

This gate never mutates a stored plan. Piece receipts bind complete documents;
aggregation proves coverage rather than buying the same judgment again.
"""
from collections import Counter
from contextlib import closing
from copy import deepcopy
from datetime import date,timedelta,datetime
from hashlib import sha256
import json
from pathlib import Path
from pydantic import Field
from .contracts import StrictModel
from . import db,storage,llm,model_usage,method_review as review,review_protocol,learning_proposals as plans,chat_context,chat_time,proposal_context,proposal_wire,model_evaluation_budget,research
from .planner import today
from .data_paths import database

VERSION='proposal-teaching-1'
MAX_FIELDS=512
MAX_CHARACTERS=60000
AUTHOR_TOKENS=8192
TEXT_FIELDS=('content','repeat_reason')
REPAIR_REASONS={'validation','chapter_repair','reauthor_rejected_answer','proposal_teaching_reauthor'}
CONTEXT='''本次核查的是实际待展示的学习方案任务正文。candidate每段是一项白名单文字字段，proposal_context提供整份可见方案以及题干、前提、目标单元和既有进度，仅作只读上下文。
technical核对题目、给定条件、解答/预期结果与步骤是否一致，概念或解题场景不能互换；不要把方程求解和分母/定义域约束当同一问题。示例需有足够前提，必要的演示假设要明确是补充假设而不是用户已说；资料不足时给不同条件下可执行的分支，不能把专业猜测标作已验证。检查练习与其单元题型和隐含先修一致，不能让初学者凭记忆补出前文未教项目，须提供必要提示或资料。未核实的专业事实用needs_evidence阻断。
只判实际新/修改的candidate字段。其余旧计划、日期、分钟、身份、模块主题、依赖、用户条件和执行收据只读。发现问题引用真实candidate段ID与依据，不写编辑；作者另负责命中正文/前提/答案的受限文字修订。不存在的问题不要制造。完整核查本批所有字段，不仅首项；判定本身不是程序执行或专业认证。'''


def digest(data):return sha256(storage.dumps(data).encode('utf-8')).hexdigest()


def fields(data,baseline=None):
    result=[]
    def add(path,text):
        if baseline is not None:
            try:
                old=baseline
                for key in path:old=old[key]
            except (KeyError,IndexError,TypeError):old=None
            if old==text or not text and old in (None,''):return
        elif not text:return
        result.append(dict(path=path,text=text))
    for i,day in enumerate(data['days']):
        if day['kind']=='preserved':continue
        add(['days',i,'note'],day.get('note',''))
        for j,block in enumerate(day['blocks']):
            for name in TEXT_FIELDS:add(['days',i,'blocks',j,name],block.get(name,''))
    for i,rule in enumerate(data.get('recurring',[])):
        for name in TEXT_FIELDS:add(['recurring',i,'block',name],rule['block'].get(name,''))
    return result


def projection(data,baseline=None):
    selected=fields(data,baseline)
    if len(selected)>MAX_FIELDS or sum(len(item['text']) for item in selected)>MAX_CHARACTERS:
        raise review.ReviewError(f'本窗口{data["window_days"]}日、{len(selected)}项文字超过单批核查范围，尚未审完且未交付；请按日期分批生成。')
    candidate='\n\n'.join(json.dumps(dict(field=i,path=item['path'],text=item['text']),ensure_ascii=False) for i,item in enumerate(selected))
    units=[dict(id=f'p{i:03d}-'+sha256(text.encode()).hexdigest()[:10],text=text) for i,text in enumerate(candidate.split('\n\n'))] if selected else []
    return candidate,{unit['id']:item for unit,item in zip(units,selected)}


def prior_reauthor(op):
    path=database();usage=Path(str(path)+'.usage.db')
    if not usage.exists():return False
    with closing(model_usage.connect()) as con:
        rows=con.execute('SELECT payload FROM requests WHERE operation_id=?',(op['id'],)).fetchall()
    since=datetime.fromisoformat(op.get('proposal_review_started_at') or op.get('created_at') or '1970-01-01T00:00:00+00:00').timestamp()
    return any(item.get('retry_reason') in REPAIR_REASONS and item['started']>=since for item in (json.loads(row[0]) for row in rows))


def claim_author(op):
    epoch=op.get('proposal_review_epoch') or op['id']
    with db.atomic() as con:
        current=storage.get(con,'operations',op['id'])
        if current['status']!='running' or current.get('owner')!=op.get('owner'):raise review.ReviewError('任务已停止，不能修订正文')
        cp=current.setdefault('checkpoint',{});old=cp.get('proposal_review_author',{})
        if old.get('epoch')==epoch:raise review.ReviewError('本次用户操作已使用一次正文作者，不能跨批次重置')
        cp['proposal_review_author']=dict(epoch=epoch,owner=op.get('owner'),attempt=op.get('attempt'),at=storage.now())
        storage.put(con,'operations',current)


class TextReplacement(StrictModel):
    segment_id:str=Field(min_length=1,max_length=32)
    replacement:str


class TextPatch(StrictModel):
    changes:list[TextReplacement]=Field(min_length=1,max_length=12)


def merged_patch(data,lookup,issues,raw):
    patch=TextPatch.model_validate(raw)
    expected={item['segment_id'] for item in issues};ids=[item.segment_id for item in patch.changes]
    if len(ids)!=len(set(ids)) or set(ids)!=expected:raise review.ReviewError('语义作者只能完整修订命中的文字字段，不增减其他任务。')
    result=deepcopy(data)
    for change in patch.changes:
        if change.segment_id not in lookup:raise review.ReviewError('语义作者引用的字段已失效')
        target=lookup[change.segment_id];method=target['path'][-1]
        if (method=='content' and len(change.replacement.strip())<4) or (method in ('note','repeat_reason') and len(change.replacement)>200):raise review.ReviewError('语义修订超过原文字字段边界')
        destination=result
        for key in target['path'][:-1]:destination=destination[key]
        destination[method]=change.replacement
    return result


async def author(op,data,lookup,verdict,evidence):
    ids={item['segment_id'] for item in verdict['issues']}
    payload=dict(proposal_context=data,evidence=evidence,issues=verdict['issues'],targets=[dict(segment_id=key,**lookup[key]) for key in lookup if key in ids],response_schema=TextPatch.model_json_schema())
    instruction=('你是受限的任务文字作者。仅依据真实题干、用户条件和只读判定，返回JSON changes。每个命中segment_id恰好一条replacement，字段原边界不变。'
        '可纠正助手自编的题目答案、说明或明确补充示例假设，不把假设冒充用户事实。用户原始代码、原话、执行收据只读。'
        '保留具体练习、题干和可检查产出；不得改日期、分钟、身份、主题、先修、范围或其他字段，不重发整份方案，不调用工具。')
    async def hidden(_):pass
    with model_usage.context(purpose='proposal_teaching_reauthor',reasoning_task='complex',retry_reason='proposal_teaching_reauthor'):
        reply,metrics=await llm.stream_chat([dict(role='system',content=instruction),dict(role='user',content=storage.dumps(payload))],[],hidden,json_mode=True,max_tokens=AUTHOR_TOKENS)
    if (reply.get('tool_calls') or metrics.get('http_status')!=200 or metrics.get('finish_reason')!='stop'
            or metrics.get('usage_complete') is not True or model_evaluation_budget.usage_tokens(metrics.get('usage')) is None):
        raise review.ReviewError('计划文字修订未完整返回或用量未知，本轮不再发起判定')
    return proposal_wire.loads(reply.get('content') or '')


def seal(op,data,count,*,changed=False):
    return dict(version=VERSION,operation_id=op['id'],document_sha256=digest(data),field_count=count,reauthored=changed,
        author_epoch=op.get('proposal_review_epoch') or op['id'],attempt=op.get('attempt'),owner=op.get('owner'),
        scope=dict(start=data['window_start'],days=data['window_days'],meaning='实际新/修改文字；语义判定，不是执行或专业认证'))


def verified(op,data,receipt):
    return isinstance(receipt,dict) and receipt.get('version')==VERSION and receipt.get('operation_id')==op['id'] and receipt.get('document_sha256')==digest(data)


async def check(op,data,session,state=None,*,baseline=None,allow_author=True):
    original=deepcopy(data);candidate,lookup=projection(original,baseline)
    if not lookup:return original,seal(op,original,0)
    content=op['inputs'].get('content') or op['inputs'].get('instruction','')
    gid=chat_context.goal_id(session)
    history=[m for m in session.get('messages',[]) if m.get('delivery_status') not in ('failed','queued','running','cancelled')
        and m.get('goal_id') in (None,gid) and ('active_goal_id' not in session or m.get('goal_id')==gid)]
    conditions=chat_context.discussion_conditions(session,session.get('summary',{}),session.get('assistant_facts',{}),state=state,answers=session.get('question_answers',{}))
    evidence=review.evidence_packet(content,history,conditions,None,None,[])
    prior=[];size=0;omitted=0
    for message in reversed(history):
        text=message.get('content','')
        if message.get('role')!='assistant' or not text:continue
        if len(prior)>=12 or size+len(text)>8000:omitted+=1;continue
        prior.append(text);size+=len(text)
    if prior:evidence['prior_teaching']=dict(kind='assistant_history_not_user_fact',value=list(reversed(prior)),coverage=dict(messages=len(prior),omitted_messages=omitted,meaning='本会话已交付的教学正文；非用户事实、非执行证明'))
    materials=deepcopy(op['inputs'].get('materials') or [])
    ids=list(dict.fromkeys([*op['inputs'].get('source_ids',[]),*session.get('research_source_ids',[])]))
    if ids:
        with db.atomic() as con:
            for sid in ids:
                source=research.owned(con,session['set_id'],sid)
                materials.append(dict(title=source['title'],content=source.get('content',''),source_id=sid))
    excerpts=[];characters=0
    for item in materials:
        text=item.get('content','')
        if not isinstance(text,str) or not text:continue
        used=min(len(text),2000,12000-characters)
        if used<=0:break
        excerpts.append(dict(title=item.get('title',''),content=text[:used],truncated=used<len(text)));characters+=used
    if excerpts:evidence['provided_materials']=dict(kind='provided_source_excerpt_not_execution',value=excerpts,coverage='仅所列原文摘录；截取外的题干或专业事实未知，不声称全资料已核实')
    evidence['proposal_context']=dict(kind='proposal_context_not_execution',value=deepcopy(original))
    if baseline is not None:evidence['previous_proposal_context']=dict(kind='previous_assistant_proposal_not_user_fact',value=deepcopy(baseline))
    if state:
        evidence['saved_state']=dict(kind='server_receipt',value=chat_time.plan_facts(state,session,today()))
        evidence['learning_progress']=dict(kind='server_receipt',value=proposal_context.chat_reference(state,today().isoformat()))
    for round_index in range(2):
        units=[dict(id=key,text=text) for key,text in zip(lookup,candidate.split('\n\n'))]
        judgment=await review.judge_teaching(op,candidate,evidence,round_index=round_index,context_instruction=CONTEXT,candidate_segments=units)
        issues=judgment['assessment']['issues']
        if not issues:return original,seal(op,original,len(lookup),changed=bool(round_index))
        inherited=op['inputs'].get('proposal_author_used') and not op.get('proposal_review_epoch')
        if round_index or not allow_author or inherited or prior_reauthor(op) or not judgment['can_reauthor'] or any(i['resolution']=='needs_evidence' for i in issues):
            raise review.ReviewError('本批学习任务正文仍有错误或缺少依据，未交付预览且未保存原计划。')
        claim_author(op)
        revised=merged_patch(original,lookup,issues,await author(op,original,lookup,judgment['assessment'],evidence))
        from .teaching_answers import preserve_user_material
        for field in fields(original,baseline):
            after=revised
            for key in field['path']:after=after[key]
            preserve_user_material(field['text'],after,evidence)
        validated=plans.validate_generated(revised,state=state)
        # The author changed exactly the selected strings; normalisation may
        # validate them but may not silently change any other field.
        if validated!=revised:raise review.ReviewError('语义修订校验改变了非授权结构，未交付。')
        original=validated;candidate,lookup=projection(original,baseline)
        evidence['proposal_context']['value']=deepcopy(original)
    raise review.ReviewError('任务正文核查未完成')


def coverage(data):
    """Complete dated teaching cells, including immutable timing and links."""
    result=Counter();start=date.fromisoformat(data['window_start'])
    for day,blocks in plans.expanded(plans.window_value(data)):
        if day.kind=='preserved':continue
        stamp=str(start+timedelta(days=day.day))
        result[(stamp,'day',day.kind,day.note)]+=1
        for block in blocks:
            result[(stamp,'block',storage.dumps(block.model_dump(mode='json')))]+=1
    return result


def piece_seal(op,piece,reviewed,receipt,*,working=None,original=None):
    expected=deepcopy(reviewed)
    if working is not None:
        from .proposal_batches import portable_relations
        expected=portable_relations(expected,working,original)
    if (not verified(op,reviewed,receipt) or not {'window_start','window_days','days','recurring'}<=piece.keys()
            or set(piece)-expected.keys() or piece!={key:expected[key] for key in piece}):
        raise review.ReviewError('分批文字核查后内容或非授权结构发生漂移')
    result=seal(op,piece,receipt['field_count'],changed=receipt['reauthored'])
    result['reviewed_context_sha256']=receipt['document_sha256']
    return result


def merged_seal(op,merged,pieces,receipts):
    if len(pieces)!=len(receipts) or any(not verified(op,p,r) for p,r in zip(pieces,receipts)):raise review.ReviewError('学习窗口存在未核查或变更的批次')
    combined=Counter()
    for piece in pieces:combined.update(coverage(piece))
    if combined!=coverage(merged):raise review.ReviewError('合并后任务正文与已核查批次不一致')
    result=seal(op,merged,sum(r['field_count'] for r in receipts),changed=any(r['reauthored'] for r in receipts))
    result.update(pieces=[dict(document_sha256=r['document_sha256'],scope=r['scope'],field_count=r['field_count']) for r in receipts])
    return result


async def gate(op,result):
    if llm.mode()!='llm' or not isinstance(result,dict) or not result.get('learning_proposal'):return result
    data=result['learning_proposal']
    if verified(op,data,result.get('_proposal_teaching_receipt')):return mark_reauthored_protocol(result)
    with db.atomic() as con:
        session=storage.get(con,'sessions',op['entity']);gid=chat_context.goal_id(session)
        state=db.goal_read(con,gid) if gid else None
        baseline=None;reference=result.get('learning_proposal_revision_source')
        if reference:
            from . import proposal_revisions
            baseline=proposal_revisions.source(session,reference['proposal_id'],reference['revision'],reference['content_hash'])['data']
    session=deepcopy(session)
    if 'profile' in result:session['summary']=deepcopy(result['profile'])
    if 'facts' in result:session['assistant_facts']=deepcopy(result['facts'])
    if state:
        scope=plans.save_scope(state,data,'update_current' if op['inputs'].get('next_window') else result.get('learning_proposal_mode'))
        if not scope['target_goal_id']:state=None
    checked,receipt=await check(op,data,session,state,baseline=baseline,allow_author=not result.pop('_proposal_reauthor_used',False))
    return mark_reauthored_protocol({**result,'learning_proposal':checked,'_proposal_teaching_receipt':receipt})


def mark_reauthored_protocol(result):
    if result.get('_proposal_teaching_receipt',{}).get('reauthored') and result.get('_model_protocol'):
        result={**result,'_model_protocol':deepcopy(result['_model_protocol'])}
        result['_model_protocol']['public_answer_revised']=True
    return result


def public_scope(result,data=None):
    receipt=result.get('_proposal_teaching_receipt')
    if not receipt or not receipt['field_count']:return None
    if receipt['document_sha256']!=digest(data if data is not None else result['learning_proposal']):raise review.ReviewError('可见草案与已核查正文不一致')
    scope=receipt['scope']
    return dict(version=VERSION,**scope,end=str(date.fromisoformat(scope['start'])+timedelta(days=scope['days']-1)),
        field_count=receipt['field_count'],batches=len(receipt.get('pieces',[])) or 1)
