"""Import one published plan without replacing the workspace or running a model.

Administrative CLI: python -m backend.plan_transfer SOURCE TARGET GOAL_ID
Credentials, sessions, queued operations and calendar preferences are not copied.
"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import curriculum, storage


def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)


def validate_plan(state):
    curriculum.validate_state(state)
    tasks = state['tasks']
    if not tasks:
        raise ValueError('只能导入已经生成具体任务的计划')
    by_id = {t['id']: t for t in tasks}
    if len(by_id) != len(tasks):
        raise ValueError('任务 ID 重复')
    minutes, allocation_ids = Counter(), set()
    for allocation in state['allocations']:
        tid = allocation['task_id']
        if tid not in by_id or allocation['id'] in allocation_ids:
            raise ValueError('任务日期关联无效或安排 ID 重复')
        allocation_ids.add(allocation['id'])
        if type(allocation['minutes']) is not int or allocation['minutes'] <= 0:
            raise ValueError('任务安排必须包含有效的预计分钟数')
        day = allocation['date']
        task = by_id[tid]
        floor = max(state['goal']['start_date'], task.get('not_before') or state['goal']['start_date'])
        ceiling = min(state['goal']['end_date'], task.get('due_date') or state['goal']['end_date'])
        if not floor <= day <= ceiling:
            raise ValueError('任务安排超出计划或任务日期范围')
        minutes[tid] += allocation['minutes']
    for task in tasks:
        if type(task['minutes']) is not int or task['minutes'] <= 0 or minutes[task['id']] != task['minutes']:
            raise ValueError('任务安排总量必须等于预计投入，不能缺失或压缩')


def import_plan(source, target, goal_id, *, name=None):
    source, target = Path(source).resolve(), Path(target).resolve()
    if not source.is_file() or not target.is_file():
        raise ValueError('源数据库与目标数据库都必须已经存在')
    if source.samefile(target):
        raise ValueError('源数据库不能是目标数据库')
    with closing(readonly(source)) as con:
        con.execute('BEGIN')
        version = con.execute('PRAGMA user_version').fetchone()[0]
        if version != storage.SCHEMA_VERSION:
            raise ValueError('源数据库版本与当前程序不一致，请先单独完成迁移')
        row = con.execute('SELECT payload FROM goals WHERE public_id=?', (goal_id,)).fetchone()
        if row is None:
            raise ValueError('源数据库中没有指定的已生成计划')
        state = json.loads(row[0])
        if state['goal']['id'] != goal_id:
            raise ValueError('源计划 ID 与记录不一致')
        group = storage.get(con, 'study_sets', state['goal']['study_set_id'])
    validate_plan(state)
    sid = group['id']
    # A test publication can have accepted overload. Importing its content does
    # not give consent to merge that schedule into the user's shared calendar.
    state['goal']['participates'] = False
    group.update(name=name or group['name'], primary_goal_id=goal_id, archived=False,
                 archived_at=None, last_visited_at=None, updated_at=storage.now(), revision=1)
    group['description'] = '从已有完整结果导入；课程、任务和历史版本已保留，暂不参与统一日历排期。'
    with closing(sqlite3.connect(target, timeout=10)) as con:
        con.execute('BEGIN IMMEDIATE')
        try:
            if con.execute('PRAGMA user_version').fetchone()[0] != version:
                raise ValueError('目标数据库版本不一致，导入已取消')
            if con.execute('SELECT 1 FROM goals WHERE public_id=?', (goal_id,)).fetchone():
                raise ValueError('目标数据库已有此计划，不能覆盖或重复导入')
            if con.execute('SELECT 1 FROM study_sets WHERE id=?', (sid,)).fetchone():
                raise ValueError('目标数据库已有此学习集，不能覆盖已有内容')
            backup_dir = target.parent / 'backups'
            backup_dir.mkdir(exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            backup_path = backup_dir / f'{target.name}.before-import-{stamp}-{uuid4().hex}.db'
            # The reserved write lock prevents another writer between this
            # committed-data snapshot and our insert. Use a separate reader;
            # backing up a connection with a write transaction would wait.
            with closing(readonly(target)) as reader, closing(sqlite3.connect(backup_path)) as backup:
                reader.backup(backup)
            storage.put(con, 'study_sets', group)
            con.execute('INSERT INTO goals(payload,public_id,study_set_id) VALUES (?,?,?)',
                        (storage.dumps(state), goal_id, sid))
            con.commit()
        except Exception:
            con.rollback()
            raise
    return dict(goal_id=goal_id, set_id=sid, tasks=len(state['tasks']),
                chapters=sum(n['kind'] == 'chapter' for n in state.get('course_catalog', {}).get('nodes', [])),
                minutes=sum(t['minutes'] for t in state['tasks']), participates=False,
                backup=str(backup_path), path=f'/sets/{sid}/plan?goal={goal_id}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('goal_id')
    parser.add_argument('--name')
    args = parser.parse_args()
    print(json.dumps(import_plan(args.source, args.target, args.goal_id, name=args.name), ensure_ascii=False))


if __name__ == '__main__':
    main()
