"""Read-only arithmetic and declared-cadence checks; no model or plan mutation."""
from collections import Counter, defaultdict
from datetime import date


def inspect_plan(summary, tasks, modules, allocations, capacity, *, as_of,
                 schedule_available, source='draft', blocking_reason=''):
    remaining = {t['id']: t for t in tasks if t.get('status') != 'done'}
    all_tasks = {t['id']: t for t in tasks}
    future_capacity = {day: n for day, n in capacity.items() if day >= as_of}
    by_task = defaultdict(list)
    for allocation in allocations:
        if allocation['task_id'] in all_tasks:
            by_task[allocation['task_id']].append(allocation)
    future = [a for key in remaining for a in by_task[key] if a['date'] >= as_of]
    past = [a for key in remaining for a in by_task[key] if a['date'] < as_of]
    daily = Counter()
    subjects_by_day = defaultdict(set)
    subject_days = defaultdict(Counter)
    names = {m['id']: m['name'] for m in modules}
    group_minutes, group_tasks = Counter(), Counter()
    for task in remaining.values():
        key = task.get('module_id') or '__unclassified__'
        names.setdefault(key, '未分类任务')
        group_minutes[key] += task['minutes']
        group_tasks[key] += 1
    for allocation in future:
        key = remaining[allocation['task_id']].get('module_id') or '__unclassified__'
        daily[allocation['date']] += allocation['minutes']
        subject_days[key][allocation['date']] += allocation['minutes']
        if key != '__unclassified__':
            subjects_by_day[allocation['date']].add(key)
    issues = []

    def issue(code, title, detail, suggestion, level='review', task_ids=None):
        issues.append(dict(id=f'{code}-{len(issues)}', code=code, level=level,
                           title=title, detail=detail, suggestion=suggestion,
                           task_ids=task_ids or []))

    required = sum(t['minutes'] for t in remaining.values())
    available = sum(future_capacity.values())
    shortage = max(0, required-available)
    if shortage:
        issue('time_shortage', '剩余任务超出建议时间容量',
              f'未完成任务预计 {required} 分钟；从 {max(as_of, summary["start_date"])} 起，扣除缓冲和已有安排后可用 {available} 分钟，缺口 {shortage} 分钟。',
              '可核对预计投入、学习时间或目标日期；固定考试日期不自动延后，任务不会被自动压缩。')
    if remaining and not schedule_available:
        issue('schedule_unavailable', '暂无可核对的日期安排', blocking_reason or '草案尚未得到可用排期。',
              '请先处理日期或排期冲突；当前不能据此判断每日负荷或学习间隔是否合理。')
    overdue = sum(a['minutes'] for a in past)
    if overdue:
        issue('overdue_work', '未完成任务仍占用过去的日期', f'过去日期中有 {overdue} 分钟属于未完成任务，未计入未来已排时间。',
              '请核对实际进度，再通过调整草案重排；检查不会自动移动原安排。')
    allocated = {key: sum(a['minutes'] for a in by_task[key]) for key in remaining}
    missing = sum(max(0, t['minutes']-allocated[key]) for key, t in remaining.items())
    excess = sum(max(0, allocated[key]-t['minutes']) for key, t in remaining.items())
    if schedule_available and (missing or excess):
        issue('allocation_mismatch', '任务与分配分钟数不一致', f'逐任务比较后，少分配 {missing} 分钟，多分配 {excess} 分钟；两者不相互抵消。',
              '请核对对应任务的排期，保留原记录后再调整。', 'error',
              [key for key, t in remaining.items() if allocated[key] != t['minutes']])
    over_capacity = [day for day, n in daily.items() if n > future_capacity.get(day, 0)]
    over_budget = [day for day, n in daily.items() if n > summary['daily_budget']]
    if over_capacity:
        issue('capacity_exceeded', '部分日期超出扣除缓冲后的容量',
              f'{len(over_capacity)} 天超出建议可用容量，其中 {len(over_budget)} 天也超出每日建议 {summary["daily_budget"]} 分钟；单日最高 {max(daily.values())} 分钟。',
              '可能占用缓冲、与已有安排竞争或落在不可用日期；请结合日历核对，不会自动修改每日时间。')
    if any(n > 1440 for n in daily.values()):
        issue('physical_day_exceeded', '单日预计投入超过 24 小时', '任务预计投入合计超过 1440 分钟，并非实际已用时间。',
              '任务仍可保存。可按优先级分日完成，或核对各任务的预计投入；原工作量不会自动缩减。')

    rows = []
    for key in group_minutes:
        days = sorted(subject_days[key])
        gaps = [(date.fromisoformat(b)-date.fromisoformat(a)).days-1 for a, b in zip(days, days[1:])]
        rows.append(dict(id=key, name=names[key], minutes=group_minutes[key], task_count=group_tasks[key],
                         scheduled_minutes=sum(subject_days[key].values()), scheduled_days=len(days),
                         first_date=days[0] if days else None, last_date=days[-1] if days else None,
                         longest_idle_days=max(gaps, default=0),
                         dates=[dict(date=day, minutes=subject_days[key][day]) for day in days]))
    parallel_days = sum(len(keys) > 1 for keys in subjects_by_day.values())
    named_scheduled = sum(bool(subject_days[key]) for key in names if key != '__unclassified__')
    if named_scheduled > 1 and not parallel_days:
        issue('separate_subject_days', '多科学习分日安排',
              f'{named_scheduled} 个科目已有未来安排，暂无同一天学习多科的日期。',
              '请核对是否符合你希望的并行节奏。顺序学习也可能合理，检查不强制各科每天同时学习。', 'info')

    for task in remaining.values():
        own = by_task[task['id']]
        first = min((a['date'] for a in own), default=None)
        last = max((a['date'] for a in own), default=None)
        if own and schedule_available:
            early = task.get('not_before') and first < task['not_before']
            late = task.get('due_date') and last > task['due_date']
            if early or late:
                issue('task_window_violated', '任务日期超出声明的范围',
                      f'「{task["title"]}」实际安排 {first} 至 {last}，声明范围 {task.get("not_before") or "未指定"} 至 {task.get("due_date") or "未指定"}。',
                      '请核对阶段日期和工作量，不会自动延长考试日期。', 'error', [task['id']])
    reviews = [t for t in remaining.values() if t.get('kind') == 'review']
    return dict(version=1, method='local_calculation', source=source, as_of=as_of,
                status='scheduled' if schedule_available else 'unavailable',
                period=dict(start_date=max(as_of, summary['start_date']), end_date=summary['deadline']),
                workload=dict(total_minutes=sum(t['minutes'] for t in tasks), remaining_minutes=required,
                              completed_tasks=len(tasks)-len(remaining), remaining_tasks=len(remaining),
                              available_minutes=available, shortage_minutes=shortage, spare_minutes=max(0, available-required),
                              scheduled_minutes=sum(daily.values()), overdue_minutes=overdue,
                              missing_minutes=missing if schedule_available else None,
                              excess_minutes=excess if schedule_available else None,
                              daily_budget=summary['daily_budget'], buffer_percent=summary.get('buffer_percent', 10),
                              peak_daily_minutes=max(daily.values(), default=0) if schedule_available else None,
                              over_capacity_days=len(over_capacity) if schedule_available else None,
                              over_budget_days=len(over_budget) if schedule_available else None),
                rhythm=dict(subjects=rows, parallel_days=parallel_days, cross_subject_dependencies=0,
                            review_tasks=len(reviews), review_minutes=sum(t['minutes'] for t in reviews),
                            declared_gaps=[], gap_violations=0, unassessed_gaps=0),
                counts={level: sum(i['level']==level for i in issues) for level in ('error', 'review', 'info')},
                issues=issues)
