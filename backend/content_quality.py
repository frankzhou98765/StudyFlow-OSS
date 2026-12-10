"""Read-only, evidence-bound checks. No model calls or domain curriculum templates."""
from collections import defaultdict
import re
import unicodedata


def key(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text or '').casefold() if c.isalnum() or c in '+#')


def checklist(content):
    """Only explicit headings/list items; ordinary prose is not a requirements list."""
    pattern = re.compile(r'^\s*(?:#{1,6}\s+|[-*+]\s+|\d+(?:\.\d+)+\s+|(?:\d+(?:\.\d+)*[.、)）]|[一二三四五六七八九十百]+[、.)）])\s*|第[一二三四五六七八九十百\d]+[章节]\s*)(.+?)\s*$')
    seen = set()
    for line_number, line in enumerate(content.splitlines(), 1):
        match = pattern.match(line)
        if not match:
            continue
        title = re.sub(r'\s+#+$', '', match[1].strip())
        normalized = key(title)
        # Long list paragraphs need semantic review, not an apparent title match.
        if not normalized or normalized.isdecimal() or len(title) > 200 or normalized in seen:
            continue
        seen.add(normalized)
        yield dict(title=title, line=line_number, quote=line.strip(), normalized=normalized)


def inspect_outline(session, target):
    outline = session.get('outline')
    if not outline:
        return None
    catalog = outline.get('course_catalog') or {}
    nodes = catalog.get('nodes', [])
    by_id = {n['id']: n for n in nodes}
    stages = outline.get('stages', [])
    requirements = catalog.get('requirements', [])
    sources = {s['id']: s for s in catalog.get('sources', [])}
    linked = {r for s in stages for r in s.get('requirement_ids', [])}
    occupied = {s.get('course_node_id') for s in stages}
    issues = []

    def path(node_id):
        labels = []; visited = set()
        while node_id in by_id and node_id not in visited:
            visited.add(node_id); node = by_id[node_id]
            labels.append(node['name']); node_id = node.get('parent_id')
        return ' / '.join(reversed(labels))

    def subject_id(node_id):
        visited = set()
        while node_id in by_id and node_id not in visited:
            visited.add(node_id); node = by_id[node_id]
            if node['kind'] == 'subject':
                return node_id
            node_id = node.get('parent_id')
        return None

    def add(code, level, title, detail, suggestion, **evidence):
        issues.append(dict(id='check-'+str(len(issues)), code=code, level=level,
                           title=title, detail=detail, suggestion=suggestion, **evidence))

    # Associations refer to declared items only; this is not a semantic completeness score.
    for r in requirements:
        if r['id'] not in linked:
            add('unlinked_requirement', 'error', '已列出的要求没有对应任务', r['title'],
                '补充具体活动或修正要求与任务的关联；现有发布校验仍会保护这些关联。',
                location=path(r['node_id']), requirement_ids=[r['id']])
    for n in nodes:
        if n['kind'] == 'chapter' and n['id'] not in occupied:
            add('empty_chapter', 'error', '章节没有具体活动', n['name'],
                '核对章节是否需要保留，并补充可执行的活动。', location=path(n['id']), node_ids=[n['id']])

    subjects = [n for n in nodes if n['kind'] == 'subject']
    subject_names = {key(n['name']) for n in subjects}
    subject_names.update(key(m['name']) for m in outline.get('modules', []))
    for name in target.get('exam_subjects') or []:
        if key(name) not in subject_names:
            add('subject_not_explicit', 'review', '已确认科目尚无同名目录分组', name,
                '请核对是否使用了别名或确实遗漏；名称差异不能直接判定内容缺失。')

    chapter_groups = defaultdict(list); task_groups = defaultdict(list)
    for n in nodes:
        if n['kind'] == 'chapter' and key(n.get('outcome')):
            chapter_groups[(subject_id(n['id']), key(n['name']), key(n['outcome']))].append(n)
    for group in chapter_groups.values():
        if len(group) > 1:
            add('possible_duplicate_chapter', 'review', '同科目存在同名且成果相同的章节',
                '；'.join(path(n['id']) for n in group),
                '核对是否属于不同教材的必要学习；不会自动合并或删除。', node_ids=[n['id'] for n in group])
    for s in stages:
        # Different prerequisites or review windows are not duplicate activities.
        identity = (subject_id(s.get('course_node_id')) or s.get('module_id'), key(s['name']),
                    key(s.get('acceptance')), s.get('kind'), tuple(sorted(s.get('dependencies', []))),
                    s.get('not_before'), s.get('due_date'), s.get('dependency_gap_days', 0))
        task_groups[identity].append(s)
    for group in task_groups.values():
        if len(group) > 1:
            add('possible_duplicate_task', 'review', '存在名称、验收和安排条件相同的活动',
                group[0]['name'], '核对是否为必要的重复练习；不会自动删减工作量。',
                location=path(group[0].get('course_node_id')), stage_ids=[s['id'] for s in group])

    sourced = 0
    for r in requirements:
        source = sources.get(r.get('source_id'))
        if r.get('source_id'):
            if source and r.get('quote') and r['quote'] in source.get('content', ''):
                sourced += 1
            else:
                add('invalid_source_quote', 'error', '要求的原文引用无法在资料中定位', r['title'],
                    '核对资料ID与原文，不能将模型建议标记为资料事实。', requirement_ids=[r['id']])
    if not sources:
        add('no_material_basis', 'info', '尚未提供资料依据', '当前课程与活动可作为规划建议，尚无法对照教材或考纲逐项检查。',
            '可以补充目标要求、教材目录或其他相关原文；没有资料也可以继续讨论计划。')
    elif sourced < len(requirements):
        add('requirements_without_quotes', 'info', '部分要求没有提供原文引用',
            f'{len(requirements)-sourced} / {len(requirements)} 项要求没有可定位的原文依据。',
            '这些内容仍属于待核对建议；有引用也不等于来源年份和适用性已经核验。')

    active_nodes = set()
    for chapter in occupied:
        current = chapter; visited = set()
        while current in by_id and current not in visited:
            visited.add(current); active_nodes.add(current); current = by_id[current].get('parent_id')
    labels = {key(by_id[i]['name']) for i in active_nodes}
    labels.update(key(r['title']) for r in requirements if r['id'] in linked and r['node_id'] in occupied)
    source_rows = []
    for source in sources.values():
        items = list(checklist(source.get('content', '')))
        matched = 0
        for item in items:
            if item['normalized'] in labels:
                matched += 1
            else:
                add('source_item_unmatched', 'review', '资料条目暂未找到直接对应', item['title'],
                    '核对是否被其他名称或活动覆盖；确有遗漏时再补充，文字未匹配不等于确定遗漏。',
                    source_id=source['id'], source_title=source['title'], source_line=item['line'], quote=item['quote'])
        source_rows.append(dict(id=source['id'], title=source['title'], items=len(items), matched=matched))
        if not items:
            add('material_needs_semantic_review', 'info', '这份资料需要进一步理解后核对', source['title'],
                '没有提取到明确的标题或列表条目，尚未检查这份资料的内容覆盖。', source_id=source['id'], source_title=source['title'])
    if not catalog:
        add('no_course_directory', 'info', '尚无完整课程目录', '当前草案可以查看已有活动，暂无法按教材、章节检查完整内容。',
            '需要时可在对话中要求按整个目标生成课程目录。')
    return dict(version=1, method='local_checks', semantic_review='not_run',
                outline_id=outline['id'], content_hash=outline.get('content_hash'), session_revision=session['revision'],
                stats=dict(subjects=len(subjects), chapters=sum(n['kind']=='chapter' for n in nodes),
                           requirements=len(requirements), linked_requirements=sum(r['id'] in linked for r in requirements),
                           sourced_requirements=sourced, source_items=sum(s['items'] for s in source_rows),
                           matched_source_items=sum(s['matched'] for s in source_rows)),
                counts={level:sum(i['level']==level for i in issues) for level in ('error', 'review', 'info')},
                sources=source_rows, issues=issues)
