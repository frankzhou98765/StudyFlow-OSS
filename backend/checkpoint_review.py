"""Apply an explicit editorial review to saved courses, without model requests.

This builds a new outline for the existing edit/preview/confirm/publish flow.
The original failed operation and every successful checkpoint stay unchanged.
"""
from copy import deepcopy
from pydantic import Field

from . import model_plans, scheduling, workflow
from .contracts import StrictModel, Summary


class Replacement(StrictModel):
    chapter_id: str
    covered_by: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)


class Review(StrictModel):
    replacements: list[Replacement] = Field(default_factory=list)
    approach: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)


def reviewed_outline(operation, session, review):
    """Only a reviewer may declare overlap; never guess from domain or titles."""
    review = Review.model_validate(review).model_dump()
    if operation.get('kind') != 'outline' or operation.get('entity') != session['id']:
        raise ValueError('检查点必须来自当前会话的大纲操作')
    if operation.get('status') not in ('failed', 'cancelled'):
        raise ValueError('请先停止生成，再整理已保存的内容')
    if session.get('goal_id') or session['status'] in ('completed', 'cancelled'):
        raise ValueError('已发布或取消的会话不能通过检查点整理覆盖')
    Summary.model_validate(session['summary'])
    cp = deepcopy(operation.get('checkpoint') or {})
    if cp.get('generator') not in ('model-courses','batch-courses') or cp.get('protocol') not in (2,3):
        raise ValueError('此检查点不是可整理的模型课程记录')
    nodes = {n['id']: n for n in cp['nodes']}
    chapters = {cid for cid, n in nodes.items() if n['kind'] == 'chapter'}
    records = {b['node_id']: b for b in cp['batches']}
    if (set(records) != chapters or len(records) != len(cp['batches']) or cp.get('task_pages')
            or any(not b.get('complete', True) for b in cp['batches'])):
        raise ValueError('尚有章节活动未完整保存，不能把部分内容发布为完整计划')

    def subject(cid):
        return nodes[nodes[nodes[cid]['parent_id']]['parent_id']]['parent_id']

    replacements = {r['chapter_id']: r['covered_by'] for r in review['replacements']}
    if len(replacements) != len(review['replacements']):
        raise ValueError('同一章节不能重复合并')
    for cid, covered in replacements.items():
        if cid not in chapters or len(set(covered)) != len(covered):
            raise ValueError('合并方案引用了无效或重复的章节')
        if any(target not in chapters or target in replacements for target in covered):
            raise ValueError('合并后的承接章节必须存在且保留，不能循环合并')
        if any(subject(target) != subject(cid) for target in covered):
            raise ValueError('合并章节必须在同一科目中保留具体承接内容')

    def exits(cid):
        record = records[cid]
        used = {d for t in record['stages'] for d in t['dependencies']}
        return record['exits'] or [t['id'] for t in record['stages'] if t['id'] not in used]

    removed_tasks = {t['id']: cid for cid in replacements for t in records[cid]['stages']}
    for record in cp['batches']:
        record['prerequisites'] = list(dict.fromkeys(
            target for prior in record['prerequisites'] for target in replacements.get(prior, [prior])))
        for stage in record['stages']:
            dependencies = []
            for dependency in stage['dependencies']:
                removed = removed_tasks.get(dependency)
                if removed:
                    dependencies.extend(tid for target in replacements[removed] for tid in exits(target))
                else:
                    dependencies.append(dependency)
            stage['dependencies'] = list(dict.fromkeys(dependencies))
    cp['batches'] = [b for b in cp['batches'] if b['node_id'] not in replacements]
    cp['nodes'] = [n for n in cp['nodes'] if n['id'] not in replacements]
    # Remove now-empty directory containers, without creating an empty subject.
    for kind in ('book', 'branch', 'subject'):
        parents = {n.get('parent_id') for n in cp['nodes']}
        cp['nodes'] = [n for n in cp['nodes'] if n['kind'] != kind or n['id'] in parents]
    cp['requirements'] = [r for r in cp['requirements'] if r['node_id'] not in replacements]
    cp['blueprint'].update(approach=review['approach'], assumptions=review['assumptions'])
    summary = session['summary']
    # Old model dates are proposals, not committed learning facts. Release them
    # across the newly confirmed horizon; the ordinary scheduler computes dates.
    cp['timeline'] = {cid: dict(not_before=summary['start_date'], due_date=summary['deadline'])
                      for cid in chapters - replacements.keys()}
    candidate = model_plans.assemble(cp, summary)
    scheduling.ordered(candidate['stages'])
    outline = workflow.outline_for(session, candidate['stages'], candidate['modules'],
                                   candidate['planning_scope'], candidate['course_catalog'])
    return outline, dict(source_operation_id=operation['id'], replacements=review['replacements'],
                         original_chapters=len(chapters), chapters=len(cp['batches']),
                         original_tasks=sum(len(b['stages']) for b in operation['checkpoint']['batches']),
                         tasks=len(outline['stages']), minutes=outline['total_minutes'])
