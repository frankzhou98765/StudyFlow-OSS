"""A course directory references the existing task ledger; it owns no check-ins."""
from .contracts import CourseCatalog


def normalize(value, stages):
    if value is None:
        if any(s.get('course_node_id') or s.get('requirement_ids') for s in stages):
            raise ValueError('章节任务缺少课程目录')
        return None
    catalog=CourseCatalog.model_validate(value).model_dump(mode='json',exclude_none=True)
    nodes=catalog['nodes'];by_id={n['id']:n for n in nodes}
    sources={s['id']:s for s in catalog['sources']}
    requirements={r['id']:r for r in catalog['requirements']}
    if len(by_id)!=len(nodes) or len(sources)!=len(catalog['sources']) or len(requirements)!=len(catalog['requirements']):
        raise ValueError('课程目录、资料或考点ID重复')
    parents={'subject':None,'branch':'subject','book':'branch','chapter':'book'}
    for n in nodes:
        parent=by_id.get(n.get('parent_id'))
        if n['kind']=='subject':
            if n.get('parent_id'): raise ValueError('科目必须是课程目录的根节点')
        elif parent is None or parent['kind']!=parents[n['kind']]:
            raise ValueError('课程目录必须按科目、分支、教材、章节组织，不能循环或跨层关联')
        if n.get('source_id') and n['source_id'] not in sources: raise ValueError('教材引用了不存在的资料')
    for n in nodes:
        if n['kind']!='chapter' and not any(c.get('parent_id')==n['id'] for c in nodes):
            raise ValueError('每个课程目录分组必须包含下级内容')
    for r in requirements.values():
        if by_id.get(r['node_id'],{}).get('kind')!='chapter': raise ValueError('考点须关联具体章节')
        if r.get('source_id'):
            source=sources.get(r['source_id'])
            if source is None or not r['quote'] or r['quote'] not in source['content']:
                raise ValueError('考点引用必须来自提供的资料原文，不能伪造来源')
        elif r['quote']: raise ValueError('原文引用缺少资料来源')
    linked=set();kinds={n['id']:set() for n in nodes if n['kind']=='chapter'}
    for s in stages:
        if s.get('manual_task') and not s.get('course_node_id'):continue
        node=by_id.get(s.get('course_node_id'))
        if not node or node['kind']!='chapter': raise ValueError('每个课程任务必须关联一个具体章节')
        subject=by_id[by_id[by_id[node['parent_id']]['parent_id']]['parent_id']]
        if s.get('module_id')!=subject['id']: raise ValueError('章节与任务的科目关联不一致')
        kinds[node['id']].add(s['kind'])
        for rid in s.get('requirement_ids',[]):
            if rid not in requirements or requirements[rid]['node_id']!=node['id']:
                raise ValueError('任务引用了其他章节或不存在的考点')
            linked.add(rid)
    if catalog.get('planning_method')=='model' and any(not items for items in kinds.values()):
        raise ValueError('每个章节必须有实际学习任务，不能只发布空目录')
    if catalog.get('planning_method')!='model' and any(not {'learn','practice','review'}<=items for items in kinds.values()):
        raise ValueError('每章都需要学习、练习与复习任务，不能用少量摸底任务代替完整课程')
    if set(requirements)-linked: raise ValueError('存在尚未关联学习任务的考点')
    return catalog


def coverage(catalog, stages):
    if not catalog: return None
    chapters=[n for n in catalog['nodes'] if n['kind']=='chapter']
    linked={rid for s in stages for rid in s.get('requirement_ids',[])}
    return dict(chapters=len(chapters),scheduled_chapters=len({s.get('course_node_id') for s in stages if s.get('course_node_id')}),
                requirements=len(catalog['requirements']),linked_requirements=sum(r['id'] in linked for r in catalog['requirements']),
                sourced_requirements=sum(bool(r.get('source_id')) for r in catalog['requirements']),
                sources=len(catalog['sources']),officially_verified=False)
