"""Check claimed SQL selection rules against small, contrasting synthetic inputs."""
import re
from copy import deepcopy

from . import sqlite_examples
from . import model_usage
from .planner import uid


def schema():
    tables = sqlite_examples.tool_definition()['function']['parameters']['properties']['tables']
    label_list = dict(type='array',minItems=1,maxItems=12,items=dict(type='string',minLength=1,maxLength=80))
    properties = dict(task_id=dict(type='string'),tables=tables,
                      sql=dict(type='string',description='原样写入任务正文的单条 SQLite SELECT，返回一列入选组名。'),
                      include=label_list,exclude=label_list)
    return dict(type='array',maxItems=8,items=dict(type='object',properties=properties,
                required=list(properties),additionalProperties=False))


AGGREGATE = re.compile(r'\b(?:COUNT|SUM|AVG|MIN|MAX)\s*\(\s*(?:DISTINCT\s+)?(?:\*|[\w.]+)\s*\)',re.I)
SELECTS = re.compile(r'哪些|哪组|区分|分辨|筛出|筛选出|找出|识别|挑出|只留|只保留')
COMPARE = re.compile(r'\s*(?:[<>=!]|是否|等于|不等于|不少于|不超过|小于|大于|至少|至多|超过|相等|恰好)')
HELP = ('练习若用聚合 SQL 判定哪些组应入选，把同一条可执行 SELECT 原样写入任务正文，并提交 exercise_checks。'
        '用少量合成数据列出应入选和应排除的组名，程序实际运行核对。也可让学习者逐行对照原例、描述观察，'
        '不把未经验证的判据当作完成标准。')


def validate(changes, checks):
    descriptions = {c.id:c.fields.description for c in changes if c.fields.description}
    if not isinstance(checks,list) or len(checks)>8:
        raise ValueError(HELP)
    covered=set();examples={}
    for item in checks:
        if not isinstance(item,dict) or set(item)!={'task_id','tables','sql','include','exclude'}:
            raise ValueError(HELP)
        task=item['task_id'];sql=item['sql']
        if task not in descriptions or task in covered or not isinstance(sql,str) or sql not in descriptions[task]:
            raise ValueError('对照查询须原样对应本次被修改任务的正文。')
        labels=item['include'],item['exclude']
        if any(not isinstance(group,list) or not 1<=len(group)<=12 or
               any(not isinstance(x,str) or not x.strip() or len(x)>80 for x in group) for group in labels):
            raise ValueError('对照须包含至少一个应入选组与一个应排除组。')
        include,exclude=map(set,labels)
        if include & exclude:raise ValueError('正反两组须有不同的预期。')
        result=sqlite_examples.execute(dict(dialect='sqlite',tables=item['tables'],sql=sql))
        names={cell for table in item['tables'] for row in table['rows'] for cell in row if isinstance(cell,str)}
        if not (include|exclude)<=names:
            raise ValueError('两种情况均须实际出现在样例数据中。')
        if not result['complete'] or len(result['columns'])!=1 or {r[0] for r in result['rows']}!=include:
            raise ValueError('样例实际入选结果与所述区分标准不符，请更正判据或改用直接观察。')
        # The rule must select according to the data, not by hard-coding the
        # example's group labels. Rename those labels and run the same query.
        renamed=deepcopy(item['tables'])
        aliases={}
        for label in sorted(include|exclude):
            alias='group_'+str(len(aliases))
            while alias in names or alias in aliases.values():alias+='_'
            aliases[label]=alias
        for table in renamed:
            table['rows']=[[aliases.get(cell,cell) for cell in row] for row in table['rows']]
        check=sqlite_examples.execute(dict(dialect='sqlite',tables=renamed,sql=sql))
        if not check['complete'] or {row[0] for row in check['rows']}!={aliases[label] for label in include}:
            raise ValueError('更换样例组名后判据失效，请按任务所说的特征筛选。')
        def aggregates(text):
            return {re.sub(r'\s+','',m.group()).casefold() for m in AGGREGATE.finditer(text)}
        if aggregates(descriptions[task])-aggregates(sql):
            raise ValueError('任务还引用了对照查询没有检验的聚合表达式，请保留实际核对的判据。')
        outside=descriptions[task].replace(sql,' ')
        if any(COMPARE.match(outside[m.end():]) for m in AGGREGATE.finditer(outside)):
            raise ValueError('请将聚合筛选条件完整写在已核对的查询中，正文不要另写未经执行的判据。')
        covered.add(task)
        result.update(receipt_id=uid(),operation_id=model_usage.current.get().get('operation_id') or 'local-exercise-check',
                      query_label='本任务的合成练习与核对查询',presentation=sqlite_examples.presentation(result))
        result['presentation']['detail']='本次对照预期：入选 '+ '、'.join(sorted(include))+'；排除 '+'、'.join(sorted(exclude))+'。仅核对这些表、列值和当前查询，不代表换用其他键约束、空值分布或数据后仍满足同一判据。'
        examples[task]=result
    if any(task not in covered and AGGREGATE.search(text) and SELECTS.search(text) for task,text in descriptions.items()):
        raise ValueError(HELP)
    return examples
