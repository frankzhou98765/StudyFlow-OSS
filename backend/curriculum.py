"""Optional curriculum metadata; the existing task ledger owns all learning facts."""
from copy import deepcopy
from .contracts import OutlineInput, Summary
from . import scheduling, storage


def normalize(stages, modules):
    parsed = OutlineInput.model_validate(dict(stages=stages, modules=modules)).model_dump(mode="json", exclude_none=True)
    stages, modules = parsed['stages'], parsed['modules']
    by_id = {m['id']: m for m in modules}
    if len(by_id) != len(modules):
        raise ValueError('科目／模块 ID 重复')
    source_ids = [s['id'] for m in modules for s in m['sources']]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError('来源 ID 重复')
    for stage in stages:
        if modules and stage['module_id'] not in by_id or not modules and stage.get('module_id'):
            raise ValueError('每个阶段须关联当前大纲中的科目／模块')
    for module in modules:
        module['estimated_minutes'] = sum(s['minutes'] for s in stages if s['module_id'] == module['id'])
        if not module['estimated_minutes']:
            raise ValueError('每个科目／模块至少需要一个学习阶段')
    priorities = {'high': 0, 'normal': 1, 'low': 2}
    ordered = sorted(stages, key=lambda s: priorities[by_id[s['module_id']]['priority']]) if modules else stages
    # Priority breaks ties; prerequisite edges always take precedence.
    return scheduling.ordered(ordered), modules


def tasks_for(outline, summary):
    stages, _ = normalize(outline['stages'], outline.get('modules', []))
    tasks = []
    for i, stage in enumerate(stages):
        task = dict(id=stage['id'], title=stage['name'], description=stage['acceptance'],
                    minutes=stage['minutes'], phase=i+1, phase_id=stage['id'], kind=stage['kind'],
                    status='pending', actual_minutes=0, date=summary['start_date'], dependencies=[])
        if stage.get('module_id'):
            task['module_id'] = stage['module_id']
        for key in ('course_node_id','requirement_ids'):
            if stage.get(key): task[key]=deepcopy(stage[key])
        for key in ('not_before','due_date'):
            if stage.get(key): task[key]=stage[key]
        tasks.append(task)
    return tasks


def validate_state(state):
    if state.get('course_catalog'):
        from . import course_catalog
        course_catalog.normalize(state['course_catalog'],state['tasks'])
    modules = state.get('modules', [])
    if not modules:
        return
    stages = {s['id']: s for s in state['stages']}
    module_ids = {m['id'] for m in modules}
    for t in state['tasks']:
        phase = stages.get(t.get('phase_id'))
        if t.get('manual_task'):
            if t.get('module_id') and t['module_id'] not in module_ids or t.get('phase_id') and not phase:
                raise ValueError('任务与科目／阶段的关联无效')
            if phase and phase.get('module_id') and t.get('module_id')!=phase['module_id']:
                raise ValueError('任务与阶段的科目关联不一致')
            continue
        if state.get('learning_proposal'):
            daily_block = t.get('proposal_block') and state['learning_proposal'].get('granularity') == 'day'
            if not phase or t.get('module_id') not in module_ids and not (t.get('module_id') is None and (t['kind']=='review' or t.get('estimate_known') is False or daily_block)):
                raise ValueError('方案任务与路线或模块的关联无效')
            if t.get('module_id') is not None:
                stage_index=state['stages'].index(phase)
                module_index=next(i for i,m in enumerate(modules) if m['id']==t['module_id'])
                if state['learning_proposal'].get('schedule_authorship')!='model' and module_index not in state['learning_proposal']['stages'][stage_index]['modules']:
                    raise ValueError('方案任务的模块不属于对应阶段')
            continue
        if not phase or t.get('module_id') not in module_ids or t['module_id'] != phase.get('module_id'):
            raise ValueError('任务与科目／模块、阶段的关联无效')


def update_existing(con,session,summary):
    """Older course outlines use the stage ID as the formal task ID."""
    from fastapi import HTTPException
    from . import db, plan_directory
    gid=session['replacement_goal_id']
    if plan_directory.official(con,session['set_id'])!=gid:
        raise HTTPException(409,'这份课程草案的原计划已改变，请从正式计划重新预览。')
    state=db.goal_read(con,gid)
    if state['revision']!=session['replacement_goal_revision']:
        raise HTTPException(409,'原计划已有更新，请重新核对课程草案。')
    outline=session['outline']
    tasks={t['id']:t for t in tasks_for(outline,summary)}
    original={t['id']:t for t in state['tasks'] if not t.get('manual_task')}
    if set(tasks)!=set(original):
        missing=next(iter(sorted(set(original)-set(tasks))),None)
        extra=next(iter(sorted(set(tasks)-set(original))),None)
        details=[]
        if missing:details.append('原计划任务「'+original[missing]['title']+'」未匹配')
        if extra:details.append('草案任务「'+tasks[extra]['title']+'」没有原任务编号')
        raise HTTPException(409,'课程模板缺少可对应的稳定任务编号：'+'；'.join(details)+'。请从现有任务编辑或在聊天中补齐。')
    changes=[]
    for tid,new in tasks.items():
        old=original[tid]
        if any(new.get(k)!=old.get(k) for k in ('phase_id','module_id','course_node_id')):
            raise HTTPException(409,'任务「'+old['title']+'」的原章节、科目或阶段关联已改变，请在原任务中核对。')
        if new['minutes']!=old['minutes']:
            slots=[a for a in state['allocations'] if a['task_id']==tid]
            try:scheduling.assign_estimate(slots,new['minutes'])
            except ValueError as exc:raise HTTPException(409,'任务「'+old['title']+'」：'+str(exc)) from exc
        before=deepcopy(old)
        for k in ('title','description','minutes','dependencies','kind','phase','requirement_ids','dependency_gap_days','not_before','due_date'):
            if k in new:old[k]=deepcopy(new[k])
        if before!=old:changes.append(dict(task_id=tid,before=before,after=deepcopy(old)))
    state.update(stages=deepcopy(outline['stages']),outline_ref=deepcopy(outline))
    if outline.get('modules'):state['modules']=deepcopy(outline['modules'])
    if outline.get('course_catalog'):state['course_catalog']=deepcopy(outline['course_catalog'])
    state['goal'].update(subject=summary['subject'],level=summary['baseline'],end_date=summary['deadline'],summary=deepcopy(summary))
    scheduling.set_daily_budget(state,summary['daily_budget'],summary['start_date'])
    return state,changes


def preview(con, session):
    if not session['summary_confirmed'] or not session['outline']:
        raise ValueError('请先保存目标摘要与大纲')
    summary, outline = Summary.model_validate(session['summary']).model_dump(mode='json'), session['outline']
    tasks = tasks_for(outline, summary)
    from fastapi import HTTPException
    requires_overload=False
    impact=None
    if session.get('replacement_goal_id'):
        state,impact=update_existing(con,session,summary)
        scheduling.validate(con,state,allow_overdue=True,validate_dates=set())
        allocations=state['allocations'];tasks=state['tasks']
    else:
        try: allocations=scheduling.schedule(con,tasks,summary)
        except HTTPException:
            allocations=scheduling.schedule(con,tasks,summary,allow_overload=True)
            requires_overload=True
    from collections import Counter
    daily=Counter()
    for allocation in allocations:daily[allocation['date']]+=allocation['minutes']
    requires_overload=any(n>summary['daily_budget'] for n in daily.values())
    recommended=sum(scheduling.capacity_for(con,summary,session.get('replacement_goal_id')).values())
    return dict(session_revision=session['revision'], calendar_revision=storage.setting(con, 'calendar_revision'),
                total_minutes=sum(t['minutes'] for t in tasks), task_count=len(tasks),
                allocations=allocations, start_date=summary['start_date'], end_date=summary['deadline'],
                **({'changed_tasks':impact,'goal_id':session['replacement_goal_id']} if impact is not None else {}),
                fixed_deadline=summary.get('fixed_deadline'), modules=outline.get('modules', []),
                requires_overload=requires_overload,peak_daily_minutes=max(daily.values(),default=0),
                shortage_minutes=max(0,sum(t['minutes'] for t in tasks)-recommended))
