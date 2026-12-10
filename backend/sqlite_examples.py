"""Bounded synthetic SQLite examples; authoritative results, no host code or files."""
from copy import deepcopy
import hashlib
import json
import math
import re
import sqlite3
import time

MAX_TABLES=3
MAX_COLUMNS=12
MAX_INPUT_ROWS=50
MAX_STRING=512
MAX_INPUT_BYTES=60000
MAX_QUERY=8000
MAX_RESULT_ROWS=50
MAX_RESULT_BYTES=16000
MAX_STEPS=50000
MAX_SECONDS=.25
MAX_QUERIES=4
MAX_EXPLANATION=6000
FUNCTIONS={'abs','avg','coalesce','count','ifnull','length','lower','ltrim','max','min','nullif','round','rtrim','substr','substring','sum','total','trim','typeof','upper'}
IDENTIFIER=re.compile(r'[A-Za-z_][A-Za-z_0-9]{0,31}\Z')


def name(value):
    if not isinstance(value,str) or not IDENTIFIER.fullmatch(value) or value.lower().startswith('sqlite_'):
        raise ValueError('Use a bounded ordinary SQL identifier')
    return value


def cell(value):
    if value is None:return
    if type(value) is str:
        if len(value)>MAX_STRING or '\0' in value:raise ValueError('Input string exceeds limit')
    elif type(value) is int:
        if not -(2**63)<=value<2**63:raise ValueError('Integer exceeds SQLite range')
    elif type(value) is float:
        if not math.isfinite(value):raise ValueError('Only finite numbers are supported')
    else:raise ValueError('Only strings, finite numbers and null are supported')


def validate(value):
    if not isinstance(value,dict) or set(value)-{'dialect','tables','sql','expected_count'}:raise ValueError('Unknown example fields')
    if value.get('dialect')!='sqlite':raise ValueError('Only explicit SQLite examples are supported')
    tables=value.get('tables');sql=value.get('sql')
    if not isinstance(tables,list) or not 1<=len(tables)<=MAX_TABLES:raise ValueError('Table count exceeds limit')
    if not isinstance(sql,str) or not sql.strip() or len(sql)>MAX_QUERY:raise ValueError('Query exceeds limit')
    # The authorizer is the security boundary. This check only selects the
    # educational interface; commented, attached, PRAGMA and multi-statement
    # commands are never needed by this small final-display contract.
    head=sql.lstrip()
    while head.startswith(('--','/*')):
        if head.startswith('--'):
            at=head.find('\n');head='' if at<0 else head[at+1:].lstrip()
        else:
            at=head.find('*/',2)
            if at<0:raise ValueError('Unclosed query comment')
            head=head[at+2:].lstrip()
    if not re.match(r'(?:SELECT|WITH)\b',head,re.I):raise ValueError('Only SELECT queries are supported')
    seen=set()
    for table in tables:
        if not isinstance(table,dict) or set(table)!={'name','columns','rows'}:raise ValueError('Invalid table')
        table_name=name(table['name'])
        if table_name.casefold() in seen:raise ValueError('Duplicate table')
        seen.add(table_name.casefold())
        columns=table['columns'];rows=table['rows']
        if not isinstance(columns,list) or not 1<=len(columns)<=MAX_COLUMNS:raise ValueError('Column count exceeds limit')
        column_names=set()
        for column in columns:
            if not isinstance(column,dict) or set(column)!={'name','type'}:raise ValueError('Invalid column')
            column_name=name(column['name'])
            if column_name.casefold() in column_names or column['type'] not in ('INTEGER','REAL','TEXT'):raise ValueError('Invalid column type or duplicate')
            column_names.add(column_name.casefold())
        if not isinstance(rows,list) or len(rows)>MAX_INPUT_ROWS:raise ValueError('Input row count exceeds limit')
        for row in rows:
            if not isinstance(row,list) or len(row)!=len(columns):raise ValueError('Input row width mismatch')
            for v in row:cell(v)
    expected=value.get('expected_count')
    if expected is not None and (type(expected) is not int or not 0<=expected<=10000):raise ValueError('Expected count must be bounded integer')
    if len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8'))>MAX_INPUT_BYTES:raise ValueError('Example input exceeds size limit')
    return deepcopy(value)


def execute(value):
    value=validate(value)
    material={'dialect':'sqlite','tables':value['tables'],'sql':value['sql']}
    encoded=json.dumps(material,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
    result=dict(version='sqlite-example-1',input_sha256=hashlib.sha256(encoded).hexdigest(),sqlite_version=sqlite3.sqlite_version,
        input=material,synthetic_input=True,complete=False,status='error',columns=[],rows=[],row_count=None,
        expected_count=value.get('expected_count'),expectation_matches=None)
    con=sqlite3.connect(':memory:',timeout=.1)
    started=time.monotonic();steps=0;limited=[];denied=[]
    try:
        con.enable_load_extension(False)
        con.execute('PRAGMA temp_store=MEMORY')
        con.execute('PRAGMA max_page_count=64')
        for table in value['tables']:
            definitions=','.join('"'+c['name']+'" '+c['type'] for c in table['columns'])
            con.execute('CREATE TABLE "'+table['name']+'" ('+definitions+')')
            con.executemany('INSERT INTO "'+table['name']+'" VALUES ('+','.join('?' for _ in table['columns'])+')',table['rows'])
        con.commit();con.execute('PRAGMA query_only=ON')
        for kind,limit in ((sqlite3.SQLITE_LIMIT_ATTACHED,0),(sqlite3.SQLITE_LIMIT_SQL_LENGTH,MAX_QUERY),
            (sqlite3.SQLITE_LIMIT_LENGTH,32768),(sqlite3.SQLITE_LIMIT_COLUMN,MAX_COLUMNS),
            (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT,8),(sqlite3.SQLITE_LIMIT_EXPR_DEPTH,40),
            (sqlite3.SQLITE_LIMIT_FUNCTION_ARG,16),(sqlite3.SQLITE_LIMIT_VDBE_OP,5000)):
            con.setlimit(kind,limit)
        tables={t['name'].casefold() for t in value['tables']}
        def authorize(action,arg1,arg2,database,trigger):
            # SQLite reports database=None for a table whose rows are counted
            # without reading a column (COUNT(*) and some cross joins).
            allowed=(action==sqlite3.SQLITE_SELECT or action==sqlite3.SQLITE_READ and (arg1 or '').casefold() in tables and (database=='main' or database is None and arg2=='')
                or action==sqlite3.SQLITE_FUNCTION and (arg2 or '').casefold() in FUNCTIONS)
            if not allowed:denied.append(action)
            return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY
        con.set_authorizer(authorize)
        def progress():
            nonlocal steps
            steps+=100
            if steps>MAX_STEPS or time.monotonic()-started>MAX_SECONDS:
                limited.append('execution_limit');return 1
            return 0
        con.set_progress_handler(progress,100)
        try:
            cursor=con.execute(value['sql']);result['columns']=[c[0] for c in cursor.description]
            rows=cursor.fetchmany(MAX_RESULT_ROWS+1)
            # SQL literals can yield blobs or non-finite numbers even when all
            # supplied cells are JSON scalars. Never serialize these as success.
            if any(type(v) not in (str,int,float,type(None)) or type(v) is float and not math.isfinite(v) for row in rows for v in row):
                raise ValueError('查询结果含不支持的二进制值或非有限数值')
            if len(json.dumps([result['columns'],rows],ensure_ascii=False,allow_nan=False).encode('utf-8'))>MAX_RESULT_BYTES:
                result.update(status='limited',rows=[],observed_at_least=len(rows),limit='result_bytes')
            elif len(rows)>MAX_RESULT_ROWS:
                result.update(status='limited',rows=[list(r) for r in rows[:MAX_RESULT_ROWS]],observed_at_least=len(rows),limit='result_rows')
            else:
                result.update(status='completed',complete=True,rows=[list(r) for r in rows],row_count=len(rows))
                if result['expected_count'] is not None:result['expectation_matches']=result['expected_count']==len(rows)
        except (sqlite3.Error,MemoryError,ValueError) as exc:
            result.update(status='limited' if limited or isinstance(exc,MemoryError) else 'error',error=str(exc)[:240] or 'Query resource limit reached')
            if limited:result['limit']=limited[0]
            elif denied:result['limit']='read_only_boundary'
    except (sqlite3.Error,MemoryError) as exc:
        result.update(status='error',error=str(exc)[:240] or '示例准备未完成')
    finally:con.close()
    result['elapsed_ms']=round((time.monotonic()-started)*1000,3)
    result['vm_steps_observed']=steps
    return result


def tool_definition():
    from . import llm
    scalar={'type':['string','integer','number','null']}
    column=dict(type='object',properties=dict(name={'type':'string'},type={'type':'string','enum':['INTEGER','REAL','TEXT']}),required=['name','type'],additionalProperties=False)
    table=dict(type='object',properties=dict(name={'type':'string'},columns=dict(type='array',items=column,minItems=1,maxItems=MAX_COLUMNS),rows=dict(type='array',items=dict(type='array',items=scalar),maxItems=MAX_INPUT_ROWS)),required=['name','columns','rows'],additionalProperties=False)
    query=dict(type='object',properties=dict(label=dict(type='string',minLength=1,maxLength=100),sql=dict(type='string',maxLength=MAX_QUERY),expected_count=dict(type='integer',minimum=0,maximum=10000)),required=['label','sql'],additionalProperties=False)
    return llm.tool_definition('present_sqlite_example',
        '终态展示自包含 SQLite 教学答复。提交共享合成表、用户要求的所有查询（queries最多4个，label区分对照），以及teaching_explanation解释用户明确要求的概念、条件与练法。每个查询由隔离内存执行并各自展示权威结果，不用讲解代替未执行查询，不在自由前缀另编结果。单个查询也可用sql；sql与queries二选一。讲解须基于给出的具体数据和查询，不肯定尚未执行的行数；一次复核会取得真实收据核对解释与请求覆盖，但复核不是专业正确性保证。结果、输入、查询和标识由程序保留，expected_count只是可选预测。按用户基础选择合适的小表；普通方法讨论不必强制例子。独立调用，记录条件先完成remember_goal，不与其他动作并发，不创建或保存计划。仅SQLite，不验证Python或其他方言。',
        dict(dialect={'type':'string','enum':['sqlite']},tables=dict(type='array',items=table,minItems=1,maxItems=MAX_TABLES),sql=dict(type='string',maxLength=MAX_QUERY),expected_count=dict(type='integer',minimum=0,maximum=10000),queries=dict(type='array',items=query,minItems=1,maxItems=MAX_QUERIES),teaching_explanation=dict(type='string',minLength=1,maxLength=MAX_EXPLANATION,description='必答主干：完整解释用户明确所问的概念、原因和变式；不依赖optional_extensions补齐。'),optional_extensions=dict(type='array',maxItems=2,items=dict(type='string',minLength=1,maxLength=1200),description='仅未被用户要求的额外延伸，默认不需要。用户要求更多解释时属于必答主干；不得把必问题目移到这里。每段单独核对，不可靠段落可以整段不展示，不改权威结果。')),['dialect','tables','teaching_explanation'])


def execute_lesson(value):
    """Validate the entire finite request before executing any of its queries."""
    allowed={'dialect','tables','sql','expected_count','queries','teaching_explanation','optional_extensions'}
    if not isinstance(value,dict) or set(value)-allowed:raise ValueError('Unknown lesson fields')
    explanation=value.get('teaching_explanation')
    if not isinstance(explanation,str) or not explanation.strip() or len(explanation)>MAX_EXPLANATION:raise ValueError('SQLite教学答复须包含有界的解释')
    extensions=value.get('optional_extensions',[])
    if not isinstance(extensions,list) or len(extensions)>2 or any(not isinstance(text,str) or not text.strip() or len(text)>1200 for text in extensions):raise ValueError('可选讲解须为最多两段有界文字')
    if ('sql' in value)==('queries' in value):raise ValueError('sql与queries须二选一')
    queries=value.get('queries')
    if queries is None:queries=[{k:value[k] for k in ('sql','expected_count') if k in value}]
    elif 'expected_count' in value:raise ValueError('多查询的预测须放在对应查询内')
    if not isinstance(queries,list) or not 1<=len(queries)<=MAX_QUERIES:raise ValueError('查询数量超出限制')
    if len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8'))>MAX_INPUT_BYTES:raise ValueError('教学输入超出总大小限制')
    prepared=[];labels=set()
    for i,query in enumerate(queries):
        if not isinstance(query,dict) or set(query)-{'label','sql','expected_count'}:raise ValueError('Invalid lesson query')
        label=query.get('label','查询 '+str(i+1))
        if not isinstance(label,str) or not label.strip() or len(label)>100 or label in labels:raise ValueError('查询名称须简短且不重复')
        labels.add(label)
        raw={k:value[k] for k in ('dialect','tables') if k in value}
        raw.update({k:query[k] for k in ('sql','expected_count') if k in query})
        prepared.append((label,validate(raw)))
    receipts=[]
    for index,(_,raw) in enumerate(prepared):
        receipt=execute(raw);receipt['query_label']='查询 '+str(index+1);receipt['presentation']=presentation(receipt);receipts.append(receipt)
    first=receipts[0]
    first.update(additional_examples=receipts[1:],teaching_explanation=explanation,candidate_query_labels=[label for label,_ in prepared])
    if extensions:first['optional_extension_candidates']=[dict(id='extension_'+str(i),text=text) for i,text in enumerate(extensions)]
    return first


def receipts(lesson):
    return [lesson,*lesson.get('additional_examples',[])]


def review_evidence(lesson):
    result={'sqlite_input':dict(kind='synthetic_sqlite_input',value=deepcopy(lesson['input']['tables']))}
    result['sqlite_query_correspondence']=dict(kind='model_candidate_not_execution',
        candidate_labels=deepcopy(lesson.get('candidate_query_labels',[])),program_labels=[item['query_label'] for item in receipts(lesson)])
    for index,item in enumerate(receipts(lesson)):
        value={k:deepcopy(item[k]) for k in ('receipt_id','input_sha256','sqlite_version','status','complete','columns','rows','row_count','query_label')}
        value['sql']=item['input']['sql']
        result['sqlite_result_'+str(index)]=dict(kind='sqlite_execution_receipt',value=value)
    return result


SQL_REVIEW_CONTEXT=(
    '本题按必答说明和 sqlite_visible_cards 中依次展示的实际查询卡联合检查覆盖；附练不能补必答。'
    '卡片负责实际输入、查询与结果，说明负责概念、原因和各查询的对应，无须重抄卡片中的数字。'
    '用 sqlite_input 与 sqlite_result_N 核对说明，候选的 A/B 名称不是执行事实。'
    '区分实际运行与假设改写。complete=false 不能证明完整行数或空集。'
    '已执行的表、查询、列和结果完全只读。缺用户要求的实际查询或结果须 needs_evidence，'
    '作者只能修订解释文字，不能用文字冒充执行或补齐缺少的卡。'
)


def visible_cards(lesson):
    """Only immutable display components. Exclude the explanation under review."""
    return [dict(receipt_id=item.get('receipt_id'),content='\n\n'.join(filter(None,[item.get('query_label'),render(item)])))
            for item in receipts(lesson)]


def render_lesson(lesson):
    parts=[display_explanation(lesson),*[card['content'] for card in visible_cards(lesson)]]
    return '\n\n'.join(part for part in parts if part)


def display_explanation(lesson):
    return '\n\n'.join([lesson.get('teaching_explanation',''),*['可选拓展：'+text for text in lesson.get('approved_extensions',[])]])


def review_answer(lesson):
    """Review the prospective full display; only its explanation is editable."""
    return dict(content=render_lesson(lesson),editable_component='teaching_explanation',
        read_only_components=[dict(kind='sqlite_result_card',receipt_id=item['receipt_id'],query_label=item['query_label'],
            owns=['actual_input','actual_query','execution_status','displayed_columns_and_rows','actual_row_count','prediction_comparison','scope_and_hash']) for item in receipts(lesson)],
        coverage_rule='按完整content联合检查请求覆盖。卡片仅覆盖自己实际展示的输入、查询、列、行和行数，不能证明未提供的查询或缺列已满足；解释承担概念、原因和查询对应关系。不得要求解释重复卡片已实际展示的数字或结果，不得因此补写数字。真正缺少查询、列或用户所需解释仍应阻断，不以卡片存在当作整题已答。只编辑candidate所指的teaching_explanation；不改只读卡片。')


PRACTICE=[
    '先读表名、列名和每行数据；把 SELECT 后的列看作要展示的内容，把 WHERE（如果有）看作筛选条件。',
    '先按自己的理解预测结果，把每个判断写下来；遇到组合条件，可逐行分别判断各条件，再合并判断。',
    '在一个空白 SQLite 练习库中先运行建表与数据，再运行查询；对照下方结果逐行核对，记录差异来自哪一个条件。',
    '核对后可以只改一个条件或一行数据，再预测、运行和比较；修改后的查询需要重新执行，不能沿用这里的结果。',
]
INTRO='可以用下面的合成小表做一次“先预测、再运行、逐行核对”的练习。这里展示的是同一份输入与查询的 SQLite 执行结果。'


def setup_sql(receipt):
    def literal(v):
        if v is None:return 'NULL'
        if isinstance(v,str):return "'"+v.replace("'","''")+"'"
        return repr(v)
    statements=[]
    for table in receipt['input']['tables']:
        columns=', '.join('"'+c['name']+'" '+c['type'] for c in table['columns'])
        statements.append('CREATE TABLE "'+table['name']+'" ('+columns+');')
        if table['rows']:
            values=',\n'.join('('+', '.join(literal(v) for v in row)+')' for row in table['rows'])
            statements.append('INSERT INTO "'+table['name']+'" VALUES\n'+values+';')
    return '\n\n'.join(statements)


def presentation(receipt):
    """Both stored prose and UI use only this program-owned receipt projection."""
    if receipt['complete']:
        status=f'完整执行结果：{receipt["row_count"]} 行。'
    elif receipt['status']=='limited':status='执行达到示例限制，结果不完整；尚不能确认完整行数。'
    else:status='示例未完成执行，不能把它当作已验证的结果。'
    prediction=None
    if receipt['expected_count'] is not None:
        prediction=f'生成时的待核对预测为 {receipt["expected_count"]} 行。'
        if receipt['complete']:prediction+='与实际执行结果'+('一致。' if receipt['expectation_matches'] else '不一致，请以上面的实际结果为准。')
    detail=None
    if not receipt['complete']:
        detail={'result_rows':'输出行数超过这个小型练习的展示上限，请缩小合成数据或查询范围后重新核对。',
            'result_bytes':'输出内容超过展示上限，请减少查询列或文本长度后重新核对。',
            'execution_limit':'查询达到本次执行资源上限，请缩小合成数据或简化查询后重新核对。',
            'read_only_boundary':'查询超出本例的只读 SQLite 范围，只支持提供的合成表和受限查询函数。'}.get(receipt.get('limit'))
        if detail is None:detail='SQLite 提示：'+str(receipt.get('error') or '未得到完整结果')[:240]
    return dict(intro=INTRO if receipt['complete'] else '下面保留本次合成示例的输入与查询，供检查。',status=status,detail=detail,
        practice=PRACTICE if receipt['complete'] else [],prediction=prediction,setup_sql=setup_sql(receipt),
        scope='仅核对这份合成数据在 SQLite '+receipt['sqlite_version']+' 下的执行结果。结果顺序以本次执行为准；需要指定顺序时请使用 ORDER BY。')


def render(receipt):
    view=presentation(receipt)
    def table(columns,rows):
        def display(v):
            text='NULL' if v is None else str(v)
            return text.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('|','&#124;').replace('`','&#96;').replace('\r','&#13;').replace('\n','&#10;')
        return '\n'.join(['| '+' | '.join(display(c) for c in columns)+' |','| '+' | '.join('---' for _ in columns)+' |',*['| '+' | '.join(display(v) for v in row)+' |' for row in rows]])
    def code(sql,language='sql'):
        fence='`'*max(3,max((len(m.group())+1 for m in re.finditer(r'`+',sql)),default=3))
        return fence+language+'\n'+sql+'\n'+fence
    parts=[view['intro'],'\n'.join(f'{i+1}. {step}' for i,step in enumerate(view['practice']))]
    for item in receipt['input']['tables']:
        parts.extend(['合成表 '+item['name'],table([c['name'] for c in item['columns']],item['rows'])])
    parts.extend(['在空白练习库准备数据：',code(view['setup_sql']),'查询：',code(receipt['input']['sql']),view['status']])
    if view['detail']:parts.append(code(view['detail'],'text'))
    if receipt['columns'] and receipt['rows']:parts.append(table(receipt['columns'],receipt['rows']))
    if view['prediction']:parts.append(view['prediction'])
    parts.extend([view['scope'],'输入与查询核对标识：'+receipt['input_sha256']])
    return '\n\n'.join(p for p in parts if p)
