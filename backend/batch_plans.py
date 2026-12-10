"""Adaptive multi-chapter transport with durable per-chapter results (protocol 3)."""
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import os
from typing import Any

from pydantic import Field, StrictInt
from .contracts import StrictModel
from . import db, model_plans as legacy, planning_scope, scheduling, storage
from .long_plans import Progress

VERSION = 'batch-1'


class Repeat(StrictModel):
    count: StrictInt = Field(ge=1)
    every_days: StrictInt = Field(ge=1)


class Activity(StrictModel):
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=100)
    acceptance: str = Field(min_length=1, max_length=1000)
    outcome: str = Field(default='', max_length=500)
    minutes: StrictInt = Field(ge=1)
    kind: str = Field(pattern='^(learn|practice|review)$')
    dependencies: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    release_day: StrictInt = Field(default=0, ge=0)
    due_day: StrictInt | None = Field(default=None, ge=0)
    dependency_gap_days: StrictInt = Field(default=0, ge=0)
    repeat: Repeat | None = None


class Chapter(StrictModel):
    chapter_id: str
    stages: list[Activity]
    prerequisite_chapter_ids: list[str] = Field(default_factory=list)
    exit_task_ids: list[str] = Field(default_factory=list)
    complete: bool
    continuation: str = ''


class Page(StrictModel):
    # Validate chapters separately so one malformed chapter never discards others.
    chapters: list[Any]


PROMPT = legacy.POLICY + '''
为本批chapters逐章生成完整的具体活动，返回 {"chapters":[...]}。chapter_id用chapter_index提供的短ID；requirement_ids用当前章的r0等短ID。
不同章节可在同一回复批量返回，小计划可一次完成全部章。每章完整承接全部要求，数量与真实工作量由你决定，不能为缩短回复删掉目标内容。
输出过长时先完整返回能容纳的章节；未返回章节会自动继续请求。单章也可complete=false、continuation说明续写，仅新增活动ID，结束时可stages=[]、complete=true。
日期由程序按确认的时间和工作量排期。release_day/due_day为距summary.start_date的可选天数偏移，只表达真正有必要的阶段限制，默认覆盖整个目标周期；不要逐项猜日历日期。
相同验收与工作量的周期练习可用repeat:{count:次数,every_days:间隔天数}，程序为每次建立独立任务与打卡记录，每项minutes为单次投入。不同知识内容不得用一条重复任务代替。
每项只写具体行动与验收，outcome可省略（程序复用acceptance作为摘要）；编号、科目和章节关联由程序补齐。只输出JSON。
'''


def setting(name, default):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        raise ValueError(name+' 必须为正整数') from None
    if value < 1:
        raise ValueError(name+' 必须为正整数')
    return value


def chapter_index(cp):
    by_id = {n['id']: n for n in cp['nodes']}
    chapters = [n for n in cp['nodes'] if n['kind']=='chapter']
    return [dict(id='c'+str(i), name=n['name'], subject=by_id[by_id[by_id[n['parent_id']]['parent_id']]['parent_id']]['name'])
            for i, n in enumerate(chapters)]


def aliases(cp):
    chapters = [n for n in cp['nodes'] if n['kind'] == 'chapter']
    return {'c'+str(i): n['id'] for i, n in enumerate(chapters)}


def groups(cp):
    completed = {b['node_id'] for b in cp['batches']}
    pending = [n for n in cp['nodes'] if n['kind'] == 'chapter' and n['id'] not in completed]
    by_id = {n['id']: n for n in cp['nodes']}
    budget = cp.get('target_chars', setting('PLANNER_BATCH_OUTPUT_CHARS', 20000))
    cost = cp.get('chars_per_requirement', 600)
    counts = Counter(r['node_id'] for r in cp['requirements'])
    result = []; batch = []; total = 0; previous = None
    for node in pending:
        subject = by_id[by_id[node['parent_id']]['parent_id']]['parent_id']
        weight = 600 + max(1, counts[node['id']])*cost
        if batch and (total+weight > budget or subject != previous):
            result.append(batch); batch = []; total = 0
        batch.append(node); total += weight; previous = subject
    if batch:
        result.append(batch)
    # A genuinely small complete plan can travel in one request across subjects.
    if sum(600+max(1,counts[n['id']])*cost for n in pending) <= budget:
        result = [pending] if pending else []
    return result


def normalize_chapter(raw, cp, chapter, summary):
    value = Chapter.model_validate(raw).model_dump(exclude_none=True)
    mapping = aliases(cp)
    if mapping.get(value.pop('chapter_id')) != chapter['id']:
        raise ValueError('章节短ID与当前请求不一致')
    requirements = [r for r in cp['requirements'] if r['node_id'] == chapter['id']]
    refs = {'r'+str(i): r['id'] for i, r in enumerate(requirements)}
    value['prerequisite_chapter_ids'] = [mapping[i] if i in mapping else i for i in value['prerequisite_chapter_ids']]
    start = date.fromisoformat(summary['start_date']); horizon = (date.fromisoformat(summary['deadline'])-start).days
    originals = value['stages']; recurring = {t['id'] for t in originals if t.get('repeat',{}).get('count',1)>1}
    local_ids={t['id'] for t in originals}|set(cp.get('task_pages',{}).get(chapter['id'],{}).get('mapping',{}))
    foreign_refs={}
    for record in cp['batches']:
        for raw_id,canonical in record['mapping'].items():
            foreign_refs.setdefault(raw_id,set()).add(canonical)
    # Resolve only an exact, unambiguous reference to a validated activity.
    # This is lossless ID normalization, never a guessed or dropped dependency.
    for task in originals:
        task['dependencies']=[next(iter(foreign_refs[d])) if d not in local_ids and len(foreign_refs.get(d,set()))==1 else d for d in task['dependencies']]
    expanded = []; recurring_ids = set(); last_repeats = []
    for task in originals:
        if any(d in recurring for d in task['dependencies']):
            raise ValueError('周期活动不能作为其他活动的直接先修，请指定具体能力验收节点')
        repeat = task.pop('repeat', None) or dict(count=1,every_days=1)
        release = task.pop('release_day'); due = task.pop('due_day', horizon)
        gap = task['dependency_gap_days']
        if not 0 <= release <= due <= horizon or gap+(repeat['count']-1)*repeat['every_days'] > horizon:
            raise ValueError('活动偏移或复习间隔超出用户确认的目标周期')
        if any(r not in refs for r in task['requirement_ids']):
            raise ValueError('活动引用了本章以外的知识点短ID')
        task['requirement_ids'] = [refs[r] for r in task['requirement_ids']]
        task['outcome'] = task['outcome'] or task['acceptance'][:500]
        task.update(not_before=(start+timedelta(days=release)).isoformat(), due_date=(start+timedelta(days=due)).isoformat())
        for i in range(repeat['count']):
            item = deepcopy(task)
            if i:
                item['id'] += '~'+str(i+1)
                item['name'] = (item['name'][:85]+' · 第'+str(i+1)+'次')[:100]
                if not item['dependencies']:
                    item['dependencies'] = [task['id']]
                item['dependency_gap_days'] = gap+i*repeat['every_days']
            if repeat['count']>1:
                day=release+gap+i*repeat['every_days']
                if day>due:raise ValueError('周期练习的日期超出本章结束日')
                item['not_before']=(start+timedelta(days=day)).isoformat()
                recurring_ids.add(item['id'])
            if item['dependency_gap_days'] == 0:
                item.pop('dependency_gap_days')
            expanded.append(item)
        if repeat['count']>1:
            last_repeats.append(expanded[-1]['id'])
    if not value['exit_task_ids'] and recurring_ids:
        core = [t for t in expanded if t['id'] not in recurring_ids]
        used = {d for t in core for d in t['dependencies']}
        value['exit_task_ids'] = [t['id'] for t in core if t['id'] not in used] or last_repeats
    value['stages'] = expanded
    result=legacy.activities(value, chapter, cp, summary)
    records=cp['batches']+[result]
    owners={t['id']:b['node_id'] for b in records for t in b['stages']}
    graph={b['node_id']:set(b['prerequisites'])|{owners[d] for t in b['stages'] for d in t['dependencies'] if d in owners and owners[d]!=b['node_id']} for b in records}
    scheduling.ordered([dict(id=n['id'],dependencies=list(graph.get(n['id'],set()))) for n in cp['nodes'] if n['kind']=='chapter'])
    return result


async def step(op, session, model):
    cp = deepcopy(op.get('checkpoint') or {})
    # Reuse material indexing and model-designed course structure. Existing v2
    # operations keep their original generator, schemas and timeline recovery.
    if not cp or len(cp['source_indexes']) < len(cp['sources']) or not cp.get('blueprint') or cp['catalogs_done'] < len(legacy.branches(cp)):
        result = await legacy.step(op, session, model)
        result.checkpoint.update(generator='batch-courses', protocol=3, batch_version=VERSION)
        return result
    summary = {**session['summary'], 'start_date': max(session['summary']['start_date'], str(legacy.today()))}
    # Another parallel page may have supplied an exact referenced activity.
    # Retry saved validation locally before paying for a replacement response.
    for cid,raw in list(cp.get('failed_pages',{}).items()):
        chapter=next(n for n in cp['nodes'] if n['id']==cid)
        try:
            record=normalize_chapter(raw,cp,chapter,summary)
        except (ValueError,KeyError,TypeError):continue
        if record['complete']:cp['batches'].append(record);cp['task_pages'].pop(cid,None)
        else:cp['task_pages'][cid]=record
        for field in ('failed_pages','chapter_errors','failures'):cp.get(field,{}).pop(cid,None)
    pending = groups(cp)
    if not pending:
        result = legacy.assemble(cp, summary)
        result['course_catalog']['design']['material_notes'].append('任务日期由程序依据确认的时间和工作量计算；未调用模型反复试排。')
        return result
    concurrency = setting('PLANNER_BATCH_CONCURRENCY', 3)
    mapping = aliases(cp); reverse = {cid: alias for alias,cid in mapping.items()}
    by_id = {n['id']:n for n in cp['nodes']}
    async def generate(batch):
        requested = []
        material_ids = set()
        for chapter in batch:
            required = [r for r in cp['requirements'] if r['node_id'] == chapter['id']]
            previous = cp['task_pages'].get(chapter['id'])
            material_ids.add(by_id[chapter['parent_id']].get('source_id'))
            material_ids.update(r.get('source_id') for r in required)
            requested.append(dict(chapter_id=reverse[chapter['id']], name=chapter['name'], outcome=chapter.get('outcome',''),
                book=dict(name=by_id[chapter['parent_id']]['name'],edition=by_id[chapter['parent_id']].get('edition','')),
                branch=by_id[by_id[chapter['parent_id']]['parent_id']]['name'],
                requirements=[dict(id='r'+str(i),title=r['title'],quote=r.get('quote','')) for i,r in enumerate(required)],
                previous=None if not previous else dict(continuation=previous.get('continuation',''),
                    tasks=[dict(id=k,name=next(t['name'] for t in previous['stages'] if t['id']==v)) for k,v in previous['mapping'].items()]),
                last_error=cp.get('chapter_errors',{}).get(chapter['id'],'')))
        data = dict(summary=summary,target=planning_scope.target_context(session),details=session.get('details',{}),
            instruction=op['inputs'].get('instruction',''),approach=cp['blueprint']['approach'],
            chapter_index=chapter_index(cp),chapters=requested,
            materials=[s for s in cp['sources'] if s['id'] in material_ids],schema=Page.model_json_schema())
        # Page uses separate chapter validation, but the model still needs the
        # compact chapter/activity contract to produce meaningful content.
        contract=Chapter.model_json_schema();definitions=contract.pop('$defs',{})
        data['schema']['$defs']={**definitions,'Chapter':contract}
        data['schema']['properties']['chapters']['items']={'$ref':'#/$defs/Chapter'}
        return await legacy.request(op,model,PROMPT,data,lambda raw:Page.model_validate(raw).model_dump())
    errors = []; transport_error=False; cp.setdefault('chapter_errors',{}); cp.setdefault('failures',{});cp.setdefault('failed_pages',{})
    def accept(batch,result):
        nonlocal transport_error
        if isinstance(result, Exception):
            transport_error=True
            cp['target_chars'] = max(1000, cp.get('target_chars',20000)//2)
            errors.append(str(result)); return
        values=[v for v in result['chapters'] if isinstance(v,dict) and isinstance(v.get('chapter_id'),str)]
        if len(values)!=len(result['chapters']):
            errors.append('部分章节记录缺少有效的字符串章节ID；有效内容已保存')
            cp['unexpected_response']=True
        counts = Counter(v.get('chapter_id') for v in values)
        requested = {reverse[n['id']]: n for n in batch}
        foreign = set(counts)-requested.keys()
        if foreign:
            errors.append('模型返回未请求的章节ID：'+repr(sorted(foreign,key=str)))
            cp['unexpected_response'] = True
        for alias, chapter in requested.items():
            value = next((v for v in values if v.get('chapter_id') == alias), None)
            # Omitted chapters are simply continued on the next page, provided
            # at least one requested chapter made valid progress.
            if value is None and values:
                continue
            try:
                if value is None or counts[alias] != 1:
                    raise ValueError('本批未返回有效章节或重复了章节ID')
                record = normalize_chapter(value,cp,chapter,summary)
                if record['complete']:
                    legacy.chapter_graph(cp,record);cp['batches'].append(record);cp['task_pages'].pop(chapter['id'],None)
                else:
                    cp['task_pages'][chapter['id']] = record
                cp['chapter_errors'].pop(chapter['id'],None);cp['failures'].pop(chapter['id'],None)
                cp['failed_pages'].pop(chapter['id'],None)
            except (ValueError,KeyError,TypeError) as exc:
                cp['chapter_errors'][chapter['id']] = str(exc)[:1200]
                cp['failures'][chapter['id']] = cp['failures'].get(chapter['id'],0)+1
                if value is not None:cp['failed_pages'][chapter['id']]=deepcopy(value)
                errors.append(str(exc))
        # Adapt future pages to actual verbosity rather than imposing a task cap.
        units = sum(max(1,len([r for r in cp['requirements'] if r['node_id']==n['id']])) for n in batch if reverse[n['id']] in counts)
        if any(v.get('stages') for v in values):
            sample=round(len(storage.dumps(result))/max(1,units))
            cp['chars_per_requirement'] = max(400,round(cp.get('chars_per_requirement',600)*.5+sample*.5))
    async def run(batch):
        try:return batch,await generate(batch)
        except Exception as exc:return batch,exc
    tasks=[asyncio.create_task(run(batch)) for batch in pending[:concurrency]]
    try:
        for completed in asyncio.as_completed(tasks):
            batch,result=await completed
            accept(batch,result)
            # A completed page survives while other parallel requests are still
            # running, including a stop or process restart during their streams.
            with db.atomic() as con:
                current=storage.get(con,'operations',op['id'])
                if current['status']!='running' or current.get('owner')!=op.get('owner'):
                    raise ValueError('任务已停止，已经保存的章节保留')
                current.update(checkpoint=cp,progress=legacy.progress(cp,f"已保存 {len(cp['batches'])} / {len(mapping)} 章，正在接收其他批次"))
                storage.put(con,'operations',current)
    finally:
        for task in tasks:
            if not task.done():task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
    cp['transport_failures']=cp.get('transport_failures',0)+1 if transport_error else 0
    if not errors:
        cp.pop('unexpected_response',None)
    message = f"已保存 {len(cp['batches'])} / {len(mapping)} 章；按模块批量生成，日期由程序计算"
    fatal = cp.get('transport_failures',0)>=2 or any(n>=2 for n in cp['failures'].values()) or cp.get('unexpected_response')
    return Progress(cp,legacy.progress(cp,message),errors[0] if fatal and errors else None)
