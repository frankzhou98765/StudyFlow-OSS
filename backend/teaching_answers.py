"""A complete required answer and separately reviewed optional teaching extras."""
import ast,re
from difflib import SequenceMatcher
from hashlib import sha256
import asyncio
from copy import deepcopy
from . import llm,method_review,model_usage,proposal_wire,storage,planning_prompts

MAX_REQUIRED=6000
MAX_EXTENSION=1200
CONCISE_PLAIN=1200
REQUIRED_COMPONENTS=(
    '把本轮教学答复整理成一个 JSON 对象，required_answer 为独立完整的正文，optional_extensions 为至多两段可选补充字符串。'
    '以用户的原话为准，勿把刚才候选回答中的猜测当作用户经历。先讨论如何入门时，给一项适合其基础的具体练习、'
    '如何自查和遇到困难怎么缩小练习即可，无需展开额外的代码或路线。用户明确要求的推导、代码或整题须在正文完整解答。'
    '不要改写用户的条件，不要承诺完成时间。只输出这份 JSON。')

FIRST_STEP_LIMIT=600


def asks_for_a_start(content):
    if re.search(r'逐[行项步]|完整(?:代码|推导|讲解)|详细|解释.{0,12}(?:代码|原理)|给.{0,4}代码',content):
        return False
    return bool(re.search(r'入门|从哪(?:里)?开始|第一步|怎么起步|开始练|缩小.{0,8}练习',content))


async def first_exercise(evidence):
    """Author one new, bounded exercise from the learner's own conditions."""
    instruction=('用户问如何开始或缩小第一步。根据用户自己的最新陈述写一个能马上动手的练习。'
        '若用户缩短可用时间，请明确只保留哪一步、推迟哪一步；保留其他已给条件。'
        '只返回JSON对象，三个字符串字段：action（结合当前基础和可用时间，只做一件事，最多220字），'
        'check（观察什么、怎样核对，最多150字），next_step（卡住怎么再缩小或做对后怎样继续，最多130字）。'
        '不要加完整课程、多种代码题、未证实的学习经历、效果比较或工期预测。')
    source={k:v for k,v in evidence.items() if k.startswith(('user_','condition_')) or v.get('kind')=='server_receipt'}
    messages=[dict(role='system',content=instruction),dict(role='user',content=storage.dumps(source))]
    async def hold_draft(_):pass
    with model_usage.context(purpose='teaching_first_exercise',retry_reason='focus_on_first_exercise',reasoning_task='complex'):
        reply,_=await llm.stream_chat(messages,[],hold_draft,json_mode=True,max_tokens=8192)
    value=proposal_wire.loads(reply.get('content') or '')
    limits={'action':220,'check':150,'next_step':130}
    if not isinstance(value,dict) or set(value)!=set(limits) or any(not isinstance(value[k],str) or not 0<len(value[k].strip())<=n for k,n in limits.items()):
        raise ValueError('未生成完整的起步练习，请重试。')
    return dict(required_answer='\n\n'.join(value[k].strip() for k in limits),optional_extensions=[])


async def reauthor(evidence,*,candidate=None,judgment=None,starter=False):
    """One author may change assistant-owned examples, never source evidence."""
    instruction=(REQUIRED_COMPONENTS+planning_prompts.DATE_REFERENCE_RULES+
        '前一份候选经只读判定存在问题。本次依据用户原话、已确认条件、原候选和有依据的问题重新完整作答。'
        '可以纠正助手自己编的示例代码与解释；用户原始代码/逐字引文、已执行收据与条件不能改成别的事实。'
        '程序学习记录是实际反馈，不能因用户本轮没有重复说而当作缺失；记录日期、任务排期和累计用时各保留语义。'
        '完整回答本轮明确要求，纠正条件时说明对应改变；若只是问今天先做什么，给一个结合真实困难的小步与自查。'
        '未要求的异常演示或比较无需展开，不能以缩短回答省略用户要求的代码、推导或整题。')
    if 'sqlite_visible_cards' in evidence:
        from .sqlite_examples import SQL_REVIEW_CONTEXT
        instruction+=SQL_REVIEW_CONTEXT+'只重写 required_answer；已有可选段由程序保管，本次 optional_extensions 留空。'
    if starter:instruction+='这是首个起步练习，主文最多600字，保留一个具体动作、可观察的自检和卡住时的下一步，不额外展开完整路线。'
    payload=dict(evidence=deepcopy(evidence),previous_candidate=deepcopy(candidate),read_only_judgment=deepcopy(judgment))
    messages=[dict(role='system',content=instruction),dict(role='user',content=storage.dumps(payload))]
    async def hold_draft(_):pass
    with model_usage.context(purpose='teaching_answer_recovery',retry_reason='reauthor_rejected_answer',reasoning_task='complex'):
        reply,metrics=await llm.stream_chat(messages,[],hold_draft,json_mode=True,max_tokens=8192)
    if reply.get('tool_calls') or not method_review.completed_request(metrics):
        raise method_review.ReviewError('教学重写未完整返回或用量未知，本轮不再发起判定。')
    return validate(proposal_wire.loads(reply.get('content') or ''))


def tool_definition():
    return llm.tool_definition('present_teaching_answer',
        '终态提交普通教学讨论或方法答疑。required_answer必须独立完整回答用户明确所问：要解释代码、原因、步骤或整题时都留在主干，不能移入可选段后删掉。首轮入门讨论先给简明、能试做的具体步骤和观察办法，不无故展开作品路线或代码改写题；用户要求深入时完整说明。optional_extensions最多2段，只放未被要求的额外延伸，通常可省略；不可靠附练可整段不展示。一次复核联合检查必答覆盖并逐段决定额外内容，不改变用户/程序事实，不声称代码执行或技术验证。独立调用，不与保存或其他动作并发。',
        dict(required_answer=dict(type='string',minLength=1,maxLength=MAX_REQUIRED),
             optional_extensions=dict(type='array',maxItems=2,items=dict(type='string',minLength=1,maxLength=MAX_EXTENSION))),['required_answer'])


def validate(value):
    if not isinstance(value,dict) or set(value)-{'required_answer','optional_extensions'}:raise ValueError('教学答复字段无效')
    main=value.get('required_answer');extras=value.get('optional_extensions',[])
    if not isinstance(main,str) or not main.strip() or len(main)>MAX_REQUIRED:raise ValueError('教学答复须包含完整且有界的必答正文')
    if not isinstance(extras,list) or len(extras)>2 or any(not isinstance(text,str) or not text.strip() or len(text)>MAX_EXTENSION for text in extras):raise ValueError('可选补充须为最多两段有界文字')
    return dict(required_answer=main,optional_extensions=list(extras))


QUOTED_MATERIAL=re.compile(r'“([^”\n]{1,500})”|「([^」\n]{1,500})」|『([^』\n]{1,500})』|‘([^’\n]{1,500})’|"([^"\n]{1,500})"|(?<!\w)\'([^\'\n]{1,500})\'(?!\w)')


def quoted_material(text):
    return [next(group for group in m.groups() if group is not None) for m in QUOTED_MATERIAL.finditer(text)]


def code_material(text):
    for item in method_review.code_evidence(text).values():
        code=text[item['start']:item['end']].strip()
        fenced=re.fullmatch(r'(`{3,}|~{3,})[^\n]*\n([\s\S]*?)\n\1',code)
        body=fenced[2] if fenced else code.strip('`')
        if body.strip():yield body.strip('\r\n')
        yield from (line.strip() for line in body.splitlines() if line.strip())


def code_or_formula(text):
    # Only identify literal syntax for ownership, never interpret its result.
    if re.search(r'[=<>\[\]{}]|\w\s*\([^\n]*\)|\b(?:SELECT|INSERT|UPDATE|DELETE|FROM)\b',text):return True
    try:
        nodes=ast.parse(text).body
        return bool(nodes) and any(not isinstance(node,ast.Expr) or not isinstance(node.value,(ast.Name,ast.Constant)) for node in nodes)
    except (SyntaxError,ValueError,RecursionError):return False


def has_code_role(source,body):
    for match in re.finditer(re.escape(body),source):
        prefix=source[max(0,match.start()-80):match.start()]
        if re.search(r'(?:代码|语句|公式|表达式|原式|查询|命令|指令)\s*[:：]?\s*[`“「『"\']*$',prefix):return True
    return False


def has_verbatim_role(source,body):
    for match in re.finditer(re.escape(body),source):
        nearby=source[max(0,match.start()-80):min(len(source),match.end()+40)]
        if re.search(r'逐字|原话|原句|原文|引文|题干|原样(?:保留|不变)|(?:不要|不得|不能)改写',nearby):return True
    return False


def source_code_material(source):
    for item in method_review.code_evidence(source).values():
        code=source[item['start']:item['end']].strip();fenced=code.startswith(('```','~~~'))
        for body in code_material(code):
            if fenced or code_or_formula(body) or has_code_role(source,body) or has_verbatim_role(source,body):yield body


def source_multiline_material(source,original):
    source_lines=source.splitlines()
    for code in set(code_material(original)):
        if '\n' not in code:continue
        lines=code.splitlines()
        for block in SequenceMatcher(None,source_lines,lines,autojunk=False).get_matching_blocks():
            if block.size<2:continue
            body='\n'.join(source_lines[block.a:block.a+block.size])
            if body.strip() and (code_or_formula(body) or has_code_role(source,body)):yield body


def requests_verbatim(evidence):
    text=evidence.get('user_current',{}).get('value','')
    if not isinstance(text,str):return False
    for match in re.finditer(r'逐字|原样(?:引用|保留)|照抄|引用原文',text):
        clause=re.split(r'[，,。；;！？!?\n]',text[max(0,match.start()-40):match.start()])[-1]
        if not re.search(r'(?:无需|不用|不必|不要|不需要|不是要).{0,6}$',clause):return True
    return False


def preserve_user_material(original,replacement,evidence,*,op=None):
    """Freeze attributable source bodies, never assistant-added punctuation."""
    candidates=set(code_material(original))|set(quoted_material(original))
    missing=[];literal_citation=requests_verbatim(evidence)
    for key,item in evidence.items():
        if not isinstance(item,dict):continue
        if key.startswith('user_'):source=item.get('value','')
        elif item.get('kind')=='matched_source_excerpt_not_execution':source=item.get('value',{}).get('content','')
        else:continue
        if not isinstance(source,str):continue
        owned={body:'explicit_quote' for body in quoted_material(source) if has_verbatim_role(source,body)}
        owned.update({body:'source_code' for body in source_code_material(source)})
        owned.update({body:'source_multiline_code' for body in source_multiline_material(source,original)})
        if literal_citation and item.get('kind')=='matched_source_excerpt_not_execution':
            value=item['value']
            if value.get('coverage')=='已匹配引用':owned[source]='matched_citation'
            for citation in value.get('citations',[]):
                body=source[citation['start']:citation['end']]
                if body:owned[body]='matched_citation'
        for body in candidates:
            if body in source and (code_or_formula(body) or has_code_role(source,body)):owned.setdefault(body,'source_code_or_formula')
        for body,kind in owned.items():
            if body in original and body not in replacement:
                missing.append(dict(source_id=key,material_kind=kind,sha256=sha256(body.encode()).hexdigest(),characters=len(body),
                    candidate_occurrences=original.count(body),replacement_occurrences=0))
    if missing:
        diagnostic=dict(kind='missing_source_material',hits=missing[:8],omitted_hits=max(0,len(missing)-8))
        if op is not None:method_review.audit(op,status='failed',error='ProtectedUserMaterial',source_guard=diagnostic)
        error=method_review.ReviewError('重新起草未保留已引用的用户原始代码或原话，本轮未提交回答。')
        error.source_guard=diagnostic
        raise error


async def review_parts(op,value,evidence,*,starter=False,context_instruction='',allow_unreviewed=False):
    value=validate(value);evidence=deepcopy(evidence)
    for index in range(2):
        extras=[dict(id='extension_'+str(i),text=text) for i,text in enumerate(value['optional_extensions'])]
        try:
            judgment=await asyncio.wait_for(method_review.judge_teaching(op,value['required_answer'],evidence,optional_extensions=extras,round_index=index,starter=starter,context_instruction=context_instruction),timeout=35)
        except (method_review.ReviewUnavailable, TimeoutError):
            # A missing verdict is not a negative verdict. Keep the authored body,
            # withhold optional claims, and distinguish it from a reviewed answer.
            if not allow_unreviewed:raise
            if index:raise method_review.ReviewError('此前发现的教学问题仍待复核，未交付修订内容。')
            return value['required_answer']+'\n\n（本次内容复核未完成。）', False, []
        issues=judgment['assessment']['issues'];too_long=starter and len(value['required_answer'])>FIRST_STEP_LIMIT
        if not issues and not too_long:
            return value['required_answer'],bool(index),judgment['approved_extensions']
        if index or not judgment['can_reauthor'] or any(item['resolution']=='needs_evidence' for item in issues):
            raise method_review.ReviewError('教学回答仍有未解决或缺少依据的问题，消息已保留，本轮未提交回答。')
        if too_long and not issues:
            method_review.audit(op,status='failed',error='StarterScope',policy='first_exercise_length')
        replacement=await reauthor(evidence,candidate=value,judgment=judgment['assessment'],starter=starter)
        if 'sqlite_visible_cards' in evidence:
            if replacement['optional_extensions']:
                raise method_review.ReviewError('SQL说明作者只能修订必答说明。')
            replacement['optional_extensions']=value['optional_extensions']
        preserve_user_material(value['required_answer'],replacement['required_answer'],evidence,op=op)
        value=replacement


async def review(op,value,evidence,*,starter=False,allow_unreviewed=False):
    with model_usage.context(review_scope='ordinary_teaching'):
        answer,changed,approved=await review_parts(op,value,evidence,starter=starter,allow_unreviewed=allow_unreviewed)
    return '\n\n'.join([answer,*['可选补充：'+text for text in approved]]),changed


async def reviewed_components(op,value,evidence):
    main=value['required_answer'];extras=[dict(id='extension_'+str(i),text=text) for i,text in enumerate(value['optional_extensions'])]
    public=dict(content=main,editable_component='required_answer',read_only_components=[],
        coverage_rule='仅以必答正文核对用户全部明确要求，不把optional_extensions计入覆盖。用户要求的原代码、逐步解释、原因、整题或具体建议若缺失仍阻断；不能为了省略附练而省略必问。证据包中的用户条件及程序事实仍不可修改；普通代码阅读不是执行验证。')
    revised,changed,approved=await method_review.review_components(op,main,evidence,optional_extensions=extras,public_answer=public,
        context_instruction='本次为普通教学答疑。required_answer承担全部必答，用户要讲代码或整题时不能只保留泛泛方法；用户只问入门练法时无须额外代码题。附带练习和外推不计入主干覆盖，仅逐段保留原文或omit，不修补其代码/数量。若主干确有错误且无法在原保护范围内修正，仍须阻断；不能挑几条安全修改后发布已知错误正文。不执行代码，不改原始事实或用户条件。')
    return '\n\n'.join([revised,*['可选补充：'+text for text in approved]]),changed
