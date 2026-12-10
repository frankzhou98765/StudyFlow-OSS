"""Resolve only explicit ownership and saved IDs; never infer from task wording."""
from fastapi import HTTPException
from . import db, storage


def chapter(state, node_id):
    nodes={n['id']:n for n in (state.get('course_catalog') or {}).get('nodes',[])}
    node=nodes.get(node_id)
    if not node or node['kind']!='chapter':raise HTTPException(422,'章节不属于当前目标')
    current=node;seen=set()
    while current.get('parent_id') and current['id'] not in seen:
        seen.add(current['id']);current=nodes.get(current['parent_id'],{})
    if current.get('kind')!='subject':raise HTTPException(422,'章节科目关联无效')
    return node,current['id']


def resolve(con, goal_id, *, set_id=None, task_id=None, module_id=None, course_node_id=None, compact=False):
    if compact:
        from . import plan_queries
        header=plan_queries.overview(con,goal_id)
        detail=plan_queries.task_detail(con,goal_id,task_id) if task_id else None
        state={**header,'tasks':[detail['task']] if detail else [],'allocations':detail['allocations'] if detail else [],
               'course_catalog':{'nodes':header['course_nodes']}}
    else:
        state=db.goal_read(con,goal_id)
    sid=state['goal']['study_set_id']
    if set_id and set_id!=sid:raise HTTPException(404,'目标不属于当前学习集')
    storage.require_active_set(con,sid)
    task=next((t for t in state['tasks'] if t['id']==task_id),None) if task_id else None
    if task_id and not task:raise HTTPException(404,'任务不属于该学习目标')
    if task:
        expected=task.get('module_id') or ('goal:'+goal_id if not state.get('modules') else None)
        if module_id and module_id!=expected:
            raise HTTPException(422,'任务与所选科目不一致')
        if course_node_id and course_node_id!=task.get('course_node_id'):
            raise HTTPException(422,'任务与所选章节不一致')
        module_id=task.get('module_id') or module_id
        course_node_id=task.get('course_node_id') or course_node_id
    modules={m['id']:m for m in state.get('modules',[])}
    if not modules and module_id in (None,'goal:'+goal_id):
        module_id='goal:'+goal_id
        module_name=state['goal'].get('subject') or state['goal']['title']
    elif module_id in modules:module_name=modules[module_id]['name']
    elif module_id:raise HTTPException(422,'科目不属于当前目标')
    elif not task:raise HTTPException(422,'请明确选择本轮学习科目')
    else:module_name='未归属'
    chapter_name=None
    if course_node_id:
        node,owner=chapter(state,course_node_id)
        if module_id!=owner:raise HTTPException(422,'章节与所选科目不一致')
        chapter_name=node['name']
    return state,task,dict(association_version=1,module_id=module_id,module_name=module_name,
        course_node_id=course_node_id,chapter_name=chapter_name,
        association_source='task' if task else 'subject')


def historical(row,state):
    """Read-only compatibility: keep unknown totals without guessing or migration."""
    if row.get('set_id') not in (None,state['goal']['study_set_id']):return None,'未归属'
    if row.get('association_version')==1:
        return row.get('module_id'),row.get('module_name') or '未归属'
    task=next((t for t in state['tasks'] if t['id']==row.get('task_id')),None)
    module=next((m for m in state.get('modules',[]) if task and m['id']==task.get('module_id')),None)
    return (module['id'],module['name']) if module else (None,'未归属')
