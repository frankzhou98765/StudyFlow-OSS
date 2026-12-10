"""Resumable course planning with at most three independent chapters per turn."""
import asyncio
import httpx
from copy import deepcopy
from datetime import date, timedelta
from pydantic import Field
from .contracts import StrictModel, Stage, CourseMaterial
from .long_plans import Progress, check_live
from . import course_catalog, planning_scope


class Branch(StrictModel):
    name: str = Field(min_length=1,max_length=200)
    outcome: str = Field(min_length=1,max_length=1000)

class Subject(StrictModel):
    name: str = Field(min_length=1,max_length=100)
    branches: list[Branch] = Field(min_length=1)

class Blueprint(StrictModel):
    subjects: list[Subject] = Field(min_length=1)

class Requirement(StrictModel):
    title: str = Field(min_length=1,max_length=500)
    source_id: str | None = None
    quote: str = Field(default='',max_length=1000)

class Chapter(StrictModel):
    name: str = Field(min_length=1,max_length=200)
    outcome: str = Field(min_length=1,max_length=1000)
    requirements: list[Requirement] = Field(min_length=1)

class Book(StrictModel):
    name: str = Field(min_length=1,max_length=200)
    edition: str = Field(default='',max_length=100)
    material_id: str | None = None
    chapters: list[Chapter] = Field(min_length=1)

class BranchCatalog(StrictModel):
    books: list[Book] = Field(min_length=1)

class ChapterTasks(StrictModel):
    stages: list[Stage] = Field(min_length=3)


def canonical(name):
    value=''.join(name.split()).replace('：',':')
    if '408' in value: return '408'
    for subject in ('数学一','英语一','政治'):
        if subject in value: return subject
    return value


async def request(op,model,prompt,data,validate):
    for attempt in range(2):
        check_live(op)
        try: candidate=await model(prompt,data)
        except (httpx.TimeoutException,httpx.NetworkError,httpx.HTTPStatusError) as exc:
            if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code not in (429,500,502,503,504): raise
            if attempt: raise ValueError('模型连接超时或服务暂时不可用；成功章节已保存，可重试剩余部分。') from exc
            continue
        try: return validate(candidate)
        except (ValueError,KeyError,TypeError) as exc:
            if attempt: raise ValueError('当前课程未通过覆盖或格式检查，之前进度已保存，可重试。'+str(exc)[:500]) from exc
            data={**data,'correction':dict(reason=str(exc)[:1500],candidate=candidate)}
            prompt+=' 上次结果未通过程序校验。请逐项按correction.reason修正并返回完整结果，尤其不能遗漏明确要求的kind种类或知识点ID；保留已有有效活动与预计投入。'


def validate_blueprint(raw,session):
    value=Blueprint.model_validate(raw).model_dump(mode='json')
    names=[canonical(s['name']) for s in value['subjects']]
    if len(set(names))!=len(names): raise ValueError('科目重复')
    expected=planning_scope.target_context(session)['exam_subjects']
    if any(canonical(name) not in names for name in expected): raise ValueError('课程目录遗漏了用户确认的科目')
    for subject in value['subjects']:
        if len({b['name'] for b in subject['branches']})!=len(subject['branches']): raise ValueError('科目内分支重复')
        # Some models return "course: chapter" as branches. Keep that knowledge
        # in the course objective while restoring the requested directory level.
        grouped={}
        for branch in subject['branches']:
            prefix=branch['name'].replace('：',':').split(':',1)[0].strip()
            grouped.setdefault(prefix,[]).append(branch)
        subject['branches']=[dict(name=name,outcome='系统掌握'+name+'；覆盖：'+'、'.join(b['name'] for b in branches)) if len(branches)>1 else branches[0] for name,branches in grouped.items()]
        if len({b['name'] for b in subject['branches']})!=len(subject['branches']): raise ValueError('科目内分支重复')
    return value


def catalogs(checkpoint):
    return [(s,b) for s in checkpoint['nodes'] if s['kind']=='subject' for b in checkpoint['nodes'] if b.get('parent_id')==s['id']]


def chapter_window(chapter,checkpoint,summary):
    by_id={n['id']:n for n in checkpoint['nodes']}
    branch=by_id[by_id[chapter['parent_id']]['parent_id']];subject=by_id[branch['parent_id']]
    chapters=[n for n in checkpoint['nodes'] if n['kind']=='chapter' and by_id[by_id[by_id[n['parent_id']]['parent_id']]['parent_id']]['id']==subject['id']]
    index=chapters.index(chapter);start=date.fromisoformat(summary['start_date'])
    days=(date.fromisoformat(summary['deadline'])-start).days+1
    first=index*days//len(chapters);last=max(first,(index+1)*days//len(chapters)-1)
    return dict(start_date=str(start+timedelta(days=first)),end_date=str(start+timedelta(days=last))),subject,branch


def add_catalog(raw,checkpoint,subject,branch):
    value=BranchCatalog.model_validate(raw).model_dump(mode='json')
    nodes=[];requirements=[];sources={s['id']:s for s in checkpoint['sources']}
    for i,book in enumerate(value['books']):
        bid=branch['id']+'-b'+str(i);source=sources.get(book['material_id'])
        if book['material_id'] and source is None: raise ValueError('教材必须引用用户提供的资料ID；推荐书不填写material_id')
        if source and source.get('kind','book')!='book': raise ValueError('考纲或笔记应通过知识点引用，不能当作已指定教材')
        nodes.append(dict(id=bid,parent_id=branch['id'],kind='book',name=source['title'] if source else book['name'],edition=source['edition'] if source else book['edition'],source_id=book['material_id'],outcome=''))
        for j,chapter in enumerate(book['chapters']):
            cid=bid+'-c'+str(j)
            nodes.append(dict(id=cid,parent_id=bid,kind='chapter',name=chapter['name'],outcome=chapter['outcome']))
            for k,r in enumerate(chapter['requirements']):
                source=sources.get(r['source_id'])
                if r['source_id'] and (source is None or not r['quote'] or r['quote'] not in source['content']):
                    raise ValueError('考点引用须逐字来自已提供的资料原文；模型建议不能冒充官方考纲')
                if not r['source_id'] and r['quote']: raise ValueError('考点引用缺少来源')
                requirements.append(dict(id=cid+'-r'+str(k),node_id=cid,**r))
    if len({(n['parent_id'],n['name']) for n in nodes})!=len(nodes): raise ValueError('同级教材或章节重复')
    return nodes,requirements


def normalize_tasks(raw,chapter,checkpoint,summary):
    stages=ChapterTasks.model_validate(raw).model_dump(mode='json',exclude_none=True)['stages']
    mapping={s['id']:chapter['id']+'-t'+str(i) for i,s in enumerate(stages)}
    if len(mapping)!=len(stages): raise ValueError('章节任务ID重复')
    window,subject,_=chapter_window(chapter,checkpoint,summary)
    required={r['id'] for r in checkpoint['requirements'] if r['node_id']==chapter['id']}
    linked=set()
    for s in stages:
        if any(d not in mapping for d in s['dependencies']): raise ValueError('章节任务先修关系只能引用当前章内的任务ID')
        if not set(s['requirement_ids'])<=required: raise ValueError('章节任务引用了不存在的考点')
        linked.update(s['requirement_ids'])
        s.update(id=mapping[s['id']],dependencies=[mapping[d] for d in s['dependencies']],course_node_id=chapter['id'],module_id=subject['id'],not_before=window['start_date'],due_date=window['end_date'])
    if linked!=required: raise ValueError('本章有尚未安排学习任务的考点')
    missing={'learn','practice','review'}-{s['kind'] for s in stages}
    if missing: raise ValueError('本章缺少kind='+','.join(sorted(missing))+'的活动。必须补齐至少一项learn（学习概念/方法）、一项practice（练习）、一项review（复测/复盘），保留原有有效任务。')
    from .scheduling import ordered
    return ordered(stages)


async def step(op,session,model):
    # Existing checkpoints retain their protocol. New real plans are model-owned.
    if op.get('planner_protocol')==2:
        from . import model_plans
        return await model_plans.step(op,session,model)
    return await legacy_step(op,session,model)


async def legacy_step(op,session,model):
    summary=session['summary'];checkpoint=deepcopy(op.get('checkpoint') or {})
    demo=op['mode']=='demo'
    if demo and 'python' not in summary['subject'].lower(): raise ValueError('演示课程仅支持Python；其他方向需真实模型。')
    if not checkpoint:
        prompt='建立覆盖用户最终目标的完整科目与分支目录，返回subjects，符合schema。只生成科目和分支，不生成章节或任务。必须包含target.exam_subjects全部科目；分支必须是课程级领域，例如数学一下面的高等数学、线性代数、概率论与数理统计，不能把极限、导数等章节列成分支。章节在下一步展开。也不按本周摸底、基础强化等时间阶段拆分。数学按具体考试科目与用户要求细分，不擅自替换数学一/二或英语一/二。不编造官方考纲或考试日期。'
        data=dict(summary=summary,target=planning_scope.target_context(session),details=session.get('details',{}),instruction=op['inputs'].get('instruction',''),schema=Blueprint.model_json_schema())
        raw=dict(subjects=[dict(name='Python',branches=[dict(name='基础与项目',outcome='完成基础、项目和复盘')])]) if demo else None
        blueprint=validate_blueprint(raw,session) if demo else await request(op,model,prompt,data,lambda x:validate_blueprint(x,session))
        nodes=[]
        for i,subject in enumerate(blueprint['subjects']):
            sid='course-s'+str(i);nodes.append(dict(id=sid,kind='subject',name=subject['name']))
            for j,branch in enumerate(subject['branches']): nodes.append(dict(id=sid+'-d'+str(j),parent_id=sid,kind='branch',**branch))
        sources=[dict(id='material-'+str(i),**CourseMaterial.model_validate(m).model_dump()) for i,m in enumerate(op['inputs'].get('materials',[]))]
        checkpoint=dict(generator='courses',nodes=nodes,sources=sources,requirements=[],catalogs_done=0,batches=[])
        return Progress(checkpoint,dict(done=0,total=len(catalogs(checkpoint))+1,label='科目与分支已建立，正在逐科整理教材章节'))
    branches=catalogs(checkpoint);index=checkpoint['catalogs_done']
    if index<len(branches):
        subject,branch=branches[index]
        prompt='为subject下的branch建立完整教材/章节目录，返回books，符合schema。必须系统覆盖该分支所需知识，不能只列入门一两章，也不要按日期删减内容。每章列学习成果outcome与应掌握的requirements。优先使用materials提供的教材目录和考纲原文；有来源时填写真实source_id和逐字quote，没有原文时source_id为null、quote为空，明确作为模型知识建议。books.material_id只能引用materials.id，引用的书名与版本由程序取原值。没有指定教材时可给建议书名或“教材待选择”，不得虚构版本、页码、题号、网络来源。只列一个分支，不重复其他分支。'
        data=dict(summary=summary,subject=subject,branch=branch,materials=checkpoint['sources'],instruction=op['inputs'].get('instruction',''),schema=BranchCatalog.model_json_schema())
        raw=dict(books=[dict(name='Python练习资料（教材待选择）',chapters=[dict(name=name,outcome=outcome,requirements=[dict(title=outcome)]) for name,outcome in [('语法与数据结构','解释变量、条件、循环和列表字典'),('函数与文件','封装函数并读写文件'),('项目与测试','完成项目并测试异常输入')]])]) if demo else None
        nodes,requirements=add_catalog(raw,checkpoint,subject,branch) if demo else await request(op,model,prompt,data,lambda x:add_catalog(x,checkpoint,subject,branch))
        checkpoint['nodes'].extend(nodes);checkpoint['requirements'].extend(requirements);checkpoint['catalogs_done']+=1
        chapters=[n for n in checkpoint['nodes'] if n['kind']=='chapter']
        return Progress(checkpoint,dict(done=index+1,total=len(branches)+len(chapters),label=f"已整理 {subject['name']} · {branch['name']}，继续生成课程目录"))
    chapters=[n for n in checkpoint['nodes'] if n['kind']=='chapter']
    completed={b['node_id'] for b in checkpoint['batches']}
    pending=[n for n in chapters if n['id'] not in completed]
    async def generate_chapter(chapter):
        window,subject,branch=chapter_window(chapter,checkpoint,summary)
        requirements=[r for r in checkpoint['requirements'] if r['node_id']==chapter['id']]
        book=next(n for n in checkpoint['nodes'] if n['id']==chapter['parent_id'])
        prompt='细化这一章的实际学习任务，返回stages，符合schema；至少包括learn、practice、review三种任务。分别写清学习内容、练习方式、复测标准、真实预计分钟数。每个requirement.id至少关联一个任务的requirement_ids。不要把整章学习、练习压成几十分钟；根据基础、内容和实际活动估算，超出时间如实保留，由系统提示。不要机械填满日期、重复抄同一任务。不知道页码和题号时按章节/题型描述，不编造。任务数量按实际内容决定；优先清晰的活动安排，避免重复和空泛标题。科目、章节ID与日期由程序设置。'
        relevant={book.get('source_id')}|{r.get('source_id') for r in requirements}
        data=dict(summary=summary,subject=subject,branch=branch,book=book,chapter=chapter,requirements=requirements,window=window,
                  subject_chapter_order=[n['name'] for n in chapters],materials=[s for s in checkpoint['sources'] if s['id'] in relevant],instruction=op['inputs'].get('instruction',''),schema=ChapterTasks.model_json_schema())
        raw=dict(stages=[dict(id=kind,name=chapter['name']+' · '+label,outcome=chapter['outcome'],acceptance=acceptance,minutes=minutes,dependencies=[] if i==0 else [(['learn','practice','review'][i-1])],kind=kind,requirement_ids=[r['id'] for r in requirements]) for i,(kind,label,acceptance,minutes) in enumerate([('learn','学习','独立解释概念并运行三个示例',180),('practice','练习','完成章节练习并测试正常和异常输入',240),('review','复习','重做错题并记录复测结果',60)])]) if demo else None
        stages=normalize_tasks(raw,chapter,checkpoint,summary) if demo else await request(op,model,prompt,data,lambda x:normalize_tasks(x,chapter,checkpoint,summary))
        return dict(node_id=chapter['id'],stages=stages)
    if pending:
        results=await asyncio.gather(*(generate_chapter(chapter) for chapter in pending[:3]),return_exceptions=True)
        errors=[r for r in results if isinstance(r,Exception)]
        checkpoint['batches'].extend(r for r in results if isinstance(r,dict))
        positions={n['id']:i for i,n in enumerate(chapters)}
        checkpoint['batches'].sort(key=lambda b:positions[b['node_id']])
        done=len(checkpoint['batches'])
        progress=dict(done=len(branches)+done,total=len(branches)+len(chapters),label=f'已细化 {done} / {len(chapters)} 章；各章进度已保存')
        if errors: return Progress(checkpoint,progress,str(errors[0])[:1000] or '部分章节生成失败，已保存其他章节，可重试未完成部分。')
        if done<len(chapters): return Progress(checkpoint,progress)
    # Round-robin subjects within chapter position: parallel courses, local prerequisites.
    subjects=[n for n in checkpoint['nodes'] if n['kind']=='subject']
    queues=[[b for b in checkpoint['batches'] if any(s['module_id']==subject['id'] for s in b['stages'])] for subject in subjects]
    stages=[s for i in range(max(map(len,queues))) for queue in queues if i<len(queue) for s in queue[i]['stages']]
    catalog=course_catalog.normalize({k:checkpoint[k] for k in ('nodes','sources','requirements')},stages)
    modules=[dict(id=s['id'],name=s['name'],kind='subject',requirements='按课程目录完成各章学习、练习与复习；来源和考试要求仍需核对',baseline=summary['baseline'],priority='normal',estimated_minutes=sum(t['minutes'] for t in stages if t['module_id']==s['id']),sources=[]) for s in subjects]
    scope=dict(full_plan=True,period_focus=summary['subject']+'分科课程计划',period_acceptance=summary['outcome'],remaining_work=['根据学习反馈更新章节难度、估时与远期安排；核对教材版本和官方考纲。'],milestones=[dict(id=s['id'],name=s['name'],outcome='完成目录中各章的学习、练习与复测',topics=[b['name'] for b in checkpoint['nodes'] if b.get('parent_id')==s['id']],estimated_minutes=sum(t['minutes'] for t in stages if t['module_id']==s['id']),current_stage_ids=[t['id'] for t in stages if t['module_id']==s['id']],start_date=summary['start_date'],end_date=summary['deadline']) for s in subjects])
    return dict(stages=stages,modules=modules,planning_scope=scope,course_catalog=catalog)
