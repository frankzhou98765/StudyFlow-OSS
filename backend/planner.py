"""Deterministic demo planner and shared business constraints (no model calls)."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import re
from uuid import uuid4

def today():
    return datetime.now(timezone(timedelta(hours=8))).date()

def uid():
    return uuid4().hex

TOPICS = [
    ('认识 Python 与开发环境', '安装环境，运行第一个 Python 程序'),
    ('变量与基本数据类型', '使用字符串、整数和浮点数描述生活中的信息'),
    ('输入输出与类型转换', '编写一个可交互的温度转换器'),
    ('条件判断', '使用 if / elif / else 实现成绩等级判断'),
    ('for 循环与遍历', '遍历数字和字符串，理解循环的执行过程'),
    ('while 循环与流程控制', '编写猜数字小游戏，练习 break 和 continue'),
    ('第一周回顾', '复习变量、条件与循环，独立完成一个小练习'),
    ('列表的创建与访问', '创建学习清单，练习索引、切片和修改'),
    ('列表方法与遍历', '实现学习清单的添加、删除和遍历'),
    ('字典与键值对', '用字典记录课程名称、时长和完成状态'),
    ('元组与集合', '比较不同容器，练习数据去重'),
    ('字符串常用操作', '完成文本分词、查找和格式化练习'),
    ('列表推导式', '将常见循环改写为推导式并解释结果'),
    ('第二周回顾', '用容器整理一组模拟学习记录'),
    ('函数的定义与调用', '把重复的学习统计逻辑封装为函数'),
    ('参数与返回值', '为统计函数添加参数和返回值'),
    ('作用域与代码组织', '理解局部变量，并拆分一个小程序'),
    ('文件读取与写入', '将学习记录保存到文本文件'),
    ('异常处理', '处理输入错误与文件不存在的情况'),
    ('模块与标准库', '使用 datetime 和 random 完成练习'),
    ('第三周回顾', '编写支持文件保存的学习记录工具'),
    ('面向对象入门', '创建一个简单的学习任务类'),
    ('JSON 数据处理', '读写结构化的学习任务数据'),
    ('调试与基础测试', '定位一个错误，为统计函数编写断言'),
    ('小项目：需求与设计', '拆解命令行学习清单的功能'),
    ('小项目：实现功能', '实现任务添加、完成标记和进度统计'),
    ('小项目：完善与测试', '补齐输入校验并测试关键场景'),
    ('总结与下一步', '回顾知识点，整理项目说明和后续学习方向'),
]

def task(day, title, description, minutes, phase, kind='learn'):
    return dict(id=uid(), date=day.isoformat(), title=title, description=description,
                minutes=minutes, phase=phase, kind=kind, status='pending', actual_minutes=0)

def generate_demo(goal):
    start, end = date.fromisoformat(goal['start_date']), date.fromisoformat(goal['end_date'])
    days = (end - start).days + 1
    tasks = []
    for n in range(days):
        topic = TOPICS[min(len(TOPICS) - 1, n * len(TOPICS) // days)]
        day = start + timedelta(days=n)
        phase = min(4, n * 4 // days + 1)
        # The same demo activity keeps its illustrative effort at any reference budget.
        tasks.append(task(day, topic[0], topic[1] + '；能用自己的话解释核心概念。', 27, phase))
        tasks.append(task(day, f'动手练习 · {topic[0]}', f'{topic[1]}。完成一个可运行示例，并记录一个收获或疑问。', 33, phase, 'practice'))
    validate_tasks(tasks, goal['daily_minutes'])
    return tasks

def validate_tasks(tasks, budget):
    ids = set()
    for t in tasks:
        if t['id'] in ids:
            raise ValueError('计划包含重复任务')
        ids.add(t['id'])
        if t.get('date'): date.fromisoformat(t['date'])
        if not isinstance(t['minutes'], int) or isinstance(t['minutes'], bool) or t['minutes'] < (0 if t.get('estimate_known') is False else 1):
            raise ValueError('任务预计时长须为正整数分钟')
        if not t['title'].strip() or not t['description'].strip():
            raise ValueError('任务标题和完成标准不能为空')
    # Estimates describe work; exceeding a time reference is not invalid work.

def validate_proposal(state, tasks, budget):
    if not 1 <= budget <= 1440:
        raise ValueError('每日时间预算应为 1–1440 分钟')
    validate_tasks(tasks, 1440)
    old = {t['id']: t for t in state['tasks']}
    new = {t['id']: t for t in tasks}
    if not old.keys() <= new.keys():
        raise ValueError('调整方案不能丢弃原有任务')
    for tid, t in old.items():
        if t['status'] == 'done':
            if new[tid] != t:
                raise ValueError('已完成任务必须完整保留')
        elif new[tid]['status'] != t['status'] or new[tid]['actual_minutes'] != t['actual_minutes']:
            raise ValueError('调整方案不能修改打卡记录')
    for t in tasks:
        if not t.get('date') and (t['id'] not in old or old[t['id']].get('date')):
            raise ValueError('新增规划任务需要日期，不能自行将任务改为待办')
        if t['id'] in old and not old[t['id']].get('date') and t.get('date'):
            raise ValueError('旧待办的日期需单独明确安排')
        if t['id'] not in old and (t['status'] != 'pending' or t['actual_minutes'] != 0):
            raise ValueError('新增任务必须为未完成状态')
        if t['status'] != 'done' and t.get('date') and t['date'] < today().isoformat():
            raise ValueError('未完成任务应安排在今天或之后')
    # Completion and recorded time remain facts, independent of estimates.

def demo_adjust(state, message):
    match = re.search(r'(\d{1,3})\s*(?:分钟|分(?:钟)?/天)', message)
    budget = int(match.group(1)) if match else state['goal']['daily_minutes']
    if not 1 <= budget <= 1440:
        raise ValueError('可调整的每日时长范围是 1–1440 分钟')
    done = [deepcopy(t) for t in state['tasks'] if t['status'] == 'done']
    pending = sorted([deepcopy(t) for t in state['tasks'] if t['status'] != 'done'], key=lambda t: t.get('date') or '')
    if any(word in message for word in ('难', '不懂', '没理解', '复习')):
        pending.insert(0, task(today(), '巩固复习 · 最近的难点', '回顾最近学习记录中的困难，重做一个基础示例，写下思路后再继续。', 20, 1, 'review'))
    for t in pending:
        if t.get('date') and t['date'] < today().isoformat():
            t['date'] = today().isoformat()
    tasks = done + pending
    return tasks, budget, f'每日参考投入更新为 {budget} 分钟，保留任务量、未来日期和 {len(done)} 项已完成记录。' + ('加入难点巩固任务。' if len(tasks) > len(state['tasks']) else '')

def snapshot(state, reason):
    value = dict(id=uid(), number=len(state['versions']) + 1, created_at=datetime.now(timezone(timedelta(hours=8))).isoformat(),
                reason=reason, tasks=deepcopy(state['tasks']), daily_minutes=state['goal']['daily_minutes'], end_date=state['goal']['end_date'])
    # A subsequent explicit edit becomes the new head, with the selected version as its baseline.
    if parent := state.pop('active_version_id', None):
        value['parent_version_id'] = parent
    for key in ('allocations','learning_calendar','earlier_plan_items','stages','modules'):
        if key in state:
            value[key] = deepcopy(state[key])
    if 'summary' in state['goal']:
        value['goal_summary'] = deepcopy(state['goal']['summary'])
    reference=state.get('outline_ref') or {}
    if state.get('course_catalog'): value['course_catalog']=deepcopy(state['course_catalog'])
    if state.get('learning_proposal'):
        value.update(learning_proposal=deepcopy(state['learning_proposal']),proposal_origin=deepcopy(state.get('proposal_origin')))
    if state.get('daily_budget_history'):value['daily_budget_history']=deepcopy(state['daily_budget_history'])
    if state.get('planning_windows'):value['planning_windows']=deepcopy(state['planning_windows'])
    if reference.get('planning_scope'):
        value.update(planning_scope=deepcopy(reference['planning_scope']),target_context=deepcopy(reference['target_context']))
    return value

def new_state(goal, tasks):
    state = dict(goal={**goal, 'id': uid()}, tasks=tasks, checkins=[], versions=[], drafts=[], revision=1)
    state['versions'].append(snapshot(state, '创建初始学习计划'))
    return state

def sample_state():
    start = today() - timedelta(days=3)
    goal = dict(title='28 天，开启 Python 学习之旅', subject='Python 入门', level='零基础',
                start_date=start.isoformat(), end_date=(start + timedelta(days=27)).isoformat(), daily_minutes=60, is_sample=True)
    state = new_state(goal, generate_demo(goal))
    for i, t in enumerate(state['tasks'][:6]):
        t['status'] = 'done'
        t['actual_minutes'] = t['minutes'] + (5 if i % 2 else 0)
        state['checkins'].append(dict(id=uid(), task_id=t['id'], date=t['date'], actual_minutes=t['actual_minutes'], difficulty=2, note='已完成示例，继续加油。', status='done'))
    state['versions'][0]['tasks'] = deepcopy(state['tasks'])
    return state
