"""Reconcile a confirmed estimate correction and its independently saved continuation in one tenant transaction."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json

from . import db, scheduling, storage
from .planner import snapshot
from .planning_ranges import moved_allocation_origins, rest_dates


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(rows):
    result = {row['id']: row for row in rows}
    require(len(result) == len(rows), 'Duplicate record ID')
    return result


def original_dates(state):
    moved = moved_allocation_origins(state)
    result = {t['id']: t.get('original_study_date') or t['date'] for t in state['tasks']}
    for a in state['allocations']:
        if a['id'] in moved:
            result[a['task_id']] = moved[a['id']]
    return result


def linked_catalog(source, target, field):
    def key(item):
        if field == 'stages':
            return (item['name'], item['start_date'], item['end_date'])
        return item['name']
    by_key = {key(item): item['id'] for item in target[field]}
    require(len(by_key) == len(target[field]), 'Ambiguous stage or subject')
    return {item['id']: by_key[key(item)] for item in source[field]}


def saved_proposal(con, state):
    origin = state['proposal_origin']
    session = storage.get(con, 'sessions', origin['session_id'])
    proposal = next(p for p in session['learning_proposals'] if p['id'] == origin['proposal_id'])
    require(session['set_id'] == state['goal']['study_set_id'] and proposal['status'] == 'saved'
            and proposal['goal_id'] == state['goal']['id'], 'Missing confirmed publication provenance')
    return proposal


def create_tables(con):
    con.execute('CREATE TABLE IF NOT EXISTS plan_consolidation_sources (study_set_id TEXT NOT NULL,source_goal_id TEXT PRIMARY KEY,official_goal_id TEXT NOT NULL,payload TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS plan_consolidation_tasks (source_goal_id TEXT,source_task_id TEXT,official_task_id TEXT NOT NULL,PRIMARY KEY(source_goal_id,source_task_id))')
    con.execute('CREATE TABLE IF NOT EXISTS plan_consolidation_journal (study_set_id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
    # Old processes do not know the one-plan contract. Fence writes at the ledger as well.
    for event, name in [('INSERT','insert'),('UPDATE OF study_set_id,public_id','move')]:
        con.execute(f'''CREATE TRIGGER IF NOT EXISTS consolidated_goal_{name} BEFORE {event} ON goals
            WHEN EXISTS (SELECT 1 FROM plan_consolidation_journal j WHERE j.study_set_id=NEW.study_set_id
                         AND json_extract(j.payload,'$.goals[0]')!=NEW.public_id)
            BEGIN SELECT RAISE(ABORT,'This learning set already has a formal plan'); END''')


def relink(value, retired, official, item_map, owner=None):
    if isinstance(value, list):
        return [relink(v, retired, official, item_map, owner) for v in value]
    if not isinstance(value, dict):
        return value
    owner = value.get('goal_id') or owner
    result = {}
    for key, v in value.items():
        if key in ('goal_id', 'active_goal_id', 'context_goal_id', 'target_goal_id', 'primary_goal_id', 'replacement_goal_id') and isinstance(v, str) and v in retired:
            result[key] = official
        elif key == 'task_id' and owner in retired and isinstance(v, str):
            result[key] = item_map.get((owner, v), v)
        else:
            result[key] = relink(v, retired, official, item_map, owner)
    return result


def rebuild_references(con, sid, official, retired, item_map, records):
    # Historical receipts and operation results are immutable. The old deep links resolve through the ID map.
    sessions=[s for s in storage.all_records(con,'sessions') if s.get('set_id')==sid]
    entities={sid,official,*retired,*(s['id'] for s in sessions)}
    entities.update(p['id'] for s in sessions for p in s.get('learning_proposals',[]))
    for table in ('sessions','learning_notes','focus_sessions','reminders','reminder_deliveries','events','route_drafts','operations'):
        for record in storage.all_records(con, table):
            if table == 'operations':
                if record.get('status') not in ('queued','running','retrying'):
                    continue
                inputs=record.get('inputs',{})
                if record.get('entity') not in entities and not any(inputs.get(k) in entities for k in (
                        'set_id','session_id','conversation_id','goal_id','target_goal_id','proposal_id')):
                    continue
                change = dict(record, status='cancelled', error='学习计划已归并，请从当前计划重新预览。',
                              finished_at=storage.now(), lease_until=None)
            else:
                if record.get('set_id') not in (sid, None) or (record.get('set_id') is None and record.get('goal_id') not in retired):
                    continue
                change = relink(record, retired, official, item_map)
                if table == 'sessions':
                    change['consolidated_goal_id']=official
                    for p in change.get('learning_proposals', []):
                        if p['status']=='draft':
                            p.update(superseded_by='consolidated:'+official,status='superseded',revision=p['revision']+1)
            if change != record:
                if 'revision' in record:
                    change['revision'] = record['revision']+1
                records.append([table,record,change])
                storage.put(con,table,change)


def consolidate(con, sid, official, correction, continuation):
    require(con.in_transaction, 'Consolidation requires one caller-owned write transaction')
    create_tables(con)
    prior = con.execute('SELECT payload FROM plan_consolidation_journal WHERE study_set_id=?',(sid,)).fetchone()
    keys = (official, correction, continuation)
    if prior:
        journal = json.loads(prior[0])
        require(tuple(journal['goals'])==keys, 'Prior consolidation refers to other goal IDs')
        return dict(new_tasks=0,new_allocations=0,already_applied=True,official_goal_id=official)
    group = storage.require_active_set(con,sid)
    owned = {g for g, in con.execute('SELECT public_id FROM goals WHERE study_set_id=?',(sid,))}
    require(owned == set(keys) and len(owned)==3, 'The three source plans no longer match this learning set')
    # Exact source ownership. Read raw goal IDs, independently of navigation/legacy alias selection.
    raw = {gid:json.loads(con.execute('SELECT payload FROM goals WHERE public_id=?',(gid,)).fetchone()[0]) for gid in keys}
    out = deepcopy(raw[official]); patch, extra = raw[correction], raw[continuation]
    require(all(s['goal']['study_set_id']==sid for s in raw.values()), 'Mismatched owner')
    base_prop, correction_prop, _ = [saved_proposal(con,s) for s in (raw[official],patch,extra)]
    require(raw[official]['proposal_origin']['session_id']==patch['proposal_origin']['session_id']
            and base_prop['data']['window_start']==correction_prop['data']['window_start']
            and correction_prop['data']['goal']['daily_minutes']==500, 'Missing confirmed 500-minute correction in the original chat')
    def published_blocks(p):
        data=p['data']; start=date.fromisoformat(data['window_start'])
        return {(str(start+timedelta(days=d['day'])),b['content'],b['module']):b['minutes']
                for d in data['days'] for b in d.get('blocks',[])}
    approved,previous=published_blocks(correction_prop),published_blocks(base_prop)
    ids = indexed(out['tasks']); slots = defaultdict(list)
    for a in out['allocations']:
        slots[a['task_id']].append(a)
    basis = original_dates(out)
    by_content=defaultdict(list)
    for t in ids.values():
        by_content[(basis[t['id']],t['description'],t.get('module_id'))].append(t)
    patch_modules=linked_catalog(patch,out,'modules')
    changes=[]; item_map={(official,t):t for t in ids}; matched=set(); copied_clocks=[]
    patch_dates=original_dates(patch)
    for t in patch['tasks']:
        key=(patch_dates[t['id']],t['description'],patch_modules[t['module_id']])
        matches=by_content[key]
        require(len(matches)==1 and matches[0]['id'] not in matched, 'Ambiguous original for correction: '+str(key))
        current=matches[0]; tid=current['id']; matched.add(tid);item_map[correction,t['id']]=tid
        module_index=next(i for i,m in enumerate(patch['modules']) if m['id']==t['module_id'])
        official_module_index=next(i for i,m in enumerate(out['modules']) if m['id']==current['module_id'])
        approved_key=(*key[:2],module_index);base_key=(*key[:2],official_module_index)
        require(approved.get(approved_key)==t['minutes'] and current['minutes'] in (previous.get(base_key),t['minutes']),
                'Estimate differs from confirmed source: '+tid)
        changed_slots=[a for a in patch['allocations'] if a['task_id']==t['id'] and (
            a.get('start_time') or a.get('locked') or a.get('manual_time') or a.get('manual_date') or a['date']!=key[0])]
        if changed_slots:
            originals=slots[tid]
            require(not any(a.get('start_time') or a.get('locked') or a.get('manual_time') or a.get('manual_date')
                            or a['date']!=key[0] for a in originals), 'Both plans have a saved arrangement: '+tid)
            transferred=[dict(a,task_id=tid) for a in patch['allocations'] if a['task_id']==t['id']]
            original_ids={a['id'] for a in originals}
            out['allocations']=[a for a in out['allocations'] if a['id'] not in original_ids]+transferred
            slots[tid]=transferred
            current['date']=t['date'];copied_clocks.append(tid)
            if t.get('original_study_date'):
                current['original_study_date']=t['original_study_date']
        if current['minutes']!=t['minutes']:
            changes.append(dict(task=tid,source_task=t['id'],date=current['date'],before=current['minutes'],after=t['minutes']))
            current['minutes']=t['minutes']
            scheduling.assign_estimate(slots[tid],t['minutes'])
        if t.get('actual_minutes') or t.get('status') not in ('pending',None):
            require(current['status']=='pending' and not current['actual_minutes'],
                    'Both plans have progress on '+tid)
            current.update(status=t['status'],actual_minutes=t['actual_minutes'])
    module_map=linked_catalog(extra,out,'modules');stage_map=linked_catalog(extra,out,'stages')
    extra_dates=original_dates(extra);by_current=defaultdict(list);overlap=[]
    for t in ids.values():by_current[t['date']].append(t)
    original_days=set(basis.values())
    for t in extra['tasks']:
        # These confirmed windows continue after the base's ORIGINAL learning days.
        # A later calendar date after rollover does not duplicate a new lesson.
        day=extra_dates[t['id']]
        require(day not in original_days, 'Original learning day overlaps continuation; review task '+t['id']+' on '+day)
        require(t['id'] not in ids, 'Task ID collision '+t['id'])
        updated=deepcopy(t)
        if t.get('module_id'):updated['module_id']=module_map[t['module_id']]
        if t.get('phase_id'):updated['phase_id']=stage_map[t['phase_id']]
        out['tasks'].append(updated);item_map[continuation,t['id']]=t['id']
        if t['date'] in by_current:
            overlap.append(dict(date=t['date'],source_task=t['id'],source_day=day,content=t['description'],
                      simultaneous=[dict(id=x['id'],original_day=basis[x['id']],content=x['description']) for x in by_current[t['date']]],
                      decision='独立练习，原始学习日属于不同的已确认窗口'))
    out['allocations']+=deepcopy(extra['allocations'])
    indexed(out['allocations'])
    indexed(out['tasks'])
    for gid in [correction,continuation]:
        out['checkins'] += [dict(c,task_id=item_map[gid,c['task_id']]) for c in raw[gid]['checkins']]
    indexed(out['checkins'])
    confirmed_on=datetime.fromisoformat(correction_prop['saved_at']).astimezone(timezone(timedelta(hours=8))).date()
    scheduling.set_daily_budget(out,500,max(out['goal']['start_date'],str(confirmed_on)))
    out['goal']['summary']['daily_budget']=500
    out['goal']['level']=patch['goal']['level'];out['goal']['summary']['baseline']=patch['goal']['summary']['baseline']
    out['learning_proposal']=deepcopy(correction_prop['data'])
    out['planning_windows']=deepcopy(out.get('planning_windows',[]))+deepcopy(extra.get('planning_windows',[]))
    known_windows={w['proposal_id'] for w in out['planning_windows']}
    for s in storage.all_records(con,'sessions'):
        if s.get('set_id')!=sid:continue
        for p in s.get('learning_proposals',[]):
            if p.get('status')!='saved' or p.get('goal_id') not in owned or p['id'] in known_windows:continue
            d=p['data'];start=date.fromisoformat(d['window_start'])
            out['planning_windows'].append(dict(proposal_id=p['id'],start_date=str(start),end_date=str(start+timedelta(days=d['window_days']-1)),
                             scope='window',days=d['window_days'],rest_dates=sorted(rest_dates(d))))
            known_windows.add(p['id'])
    if extra.get('learning_calendar'):
        out['learning_calendar']=deepcopy(extra['learning_calendar'])
        out['learning_calendar']['start']=min(out['goal']['start_date'],out['learning_calendar']['start'])
    out['versions'].append(snapshot(out,'归并本学习集已确认的安排与学习记录'))
    out['consolidation_version_id']=out['versions'][-1]['id']
    out['revision']+=1
    records=[]
    rebuild_references(con,sid,official,{correction,continuation},item_map,records)
    for gid in (correction,continuation):
        con.execute('INSERT INTO plan_consolidation_sources VALUES(?,?,?,?)',(sid,gid,official,storage.dumps(raw[gid])))
        con.execute('DELETE FROM goals WHERE public_id=? AND study_set_id=?',(gid,sid))
    con.executemany('INSERT INTO plan_consolidation_tasks VALUES(?,?,?)',[(gid,tid,new) for (gid,tid),new in item_map.items()])
    db.store_goal(con,out)
    after_group=dict(group,official_goal_id=official,primary_goal_id=official,revision=group['revision']+1)
    storage.put(con,'study_sets',after_group)
    records.append(['study_sets',group,after_group])
    if storage.setting(con,'active_goal_id') in (correction,continuation):storage.set_setting(con,'active_goal_id',official)
    queue=storage.setting(con,'pending_clock_allocations',{})
    if set(queue)&{correction,continuation}:
        pending=set(queue.get(official,[])) | set(queue.pop(continuation,[])) | set(queue.pop(correction,[]))
        valid=set(indexed(out['allocations']))
        if pending & valid:queue[official]=sorted(pending&valid)
        storage.set_setting(con,'pending_clock_allocations',queue)
    storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
    con.execute('INSERT INTO plan_consolidation_journal VALUES(?,?)',(sid,storage.dumps(dict(goals=keys,before=raw[official],after=out,records=records))))
    audit=verify(con,raw,official,correction,continuation,item_map)
    return dict(official_goal_id=official,new_tasks=len(extra['tasks']),new_allocations=len(out['allocations'])-len(raw[official]['allocations']),
                original_counts=[len(raw[k]['tasks']) for k in keys],task_count=len(out['tasks']),allocation_count=len(out['allocations']),
                revised=changes,deduplicated=len(matched),overlap=overlap,checkins=len(out['checkins']),done=sum(t['status']=='done' for t in out['tasks']),
                copied_clock_tasks=copied_clocks,revision=out['revision'],audit=audit)


def verify(con,raw,official,correction,continuation,item_map):
    final=db.goal_read(con,official)
    tasks=indexed(final['tasks']);slots=indexed(final['allocations']);seen=indexed(final['checkins'])
    facts=[];calendar=[];actions=[]
    corrected_targets={item_map[correction,t['id']] for t in raw[correction]['tasks']}
    for gid,state in raw.items():
        for row in state['checkins']:
            tid=item_map[gid,row['task_id']]
            require(seen[row['id']]==dict(row,task_id=tid),'Check-in changed: '+row['id'])
            facts.append(dict(source_goal=gid,original=row,official_task_id=tid))
        for t in state['tasks']:
            tid=item_map[gid,t['id']]
            saved=tasks[tid]
            if gid!=correction:
                for k in ('status','actual_minutes','description','original_study_date'):
                    # A positive progress fact on the correction is accounted for separately.
                    if gid==official and k in ('status','actual_minutes') and any(
                        item_map[correction,r['id']]==tid and (r['actual_minutes'] or r['status']!='pending') for r in raw[correction]['tasks']):continue
                    require(t.get(k)==saved.get(k),'Task field changed: '+tid+' '+k)
            actions.append(dict(source_goal_id=gid,source_task_id=t['id'],official_task_id=tid,source_minutes=t['minutes'],official_minutes=saved['minutes'],
                       decision='extension' if gid==continuation else 'estimate confirmation' if gid==correction else 'retained'))
        for a in state['allocations']:
            tid=item_map[gid,a['task_id']]
            after=slots.get(a['id'])
            if after:
                require(after=={**a,'task_id':tid,'minutes':after['minutes']},'Schedule changed: '+a['id'])
                if tid not in corrected_targets:require(after['minutes']==a['minutes'],'Workload changed unexpectedly')
            elif gid==correction:
                require(not any(a.get(k) for k in ('start_time','end_time','locked','manual_time','manual_date')),
                        'Unaccounted protected time: '+a['id'])
            else:
                require(gid==official and tid in corrected_targets and not any(a.get(k) for k in ('start_time','end_time','locked','manual_time','manual_date')),
                        'Original schedule disappeared: '+a['id'])
            calendar.append(dict(source_goal=gid,source=a,official_task_id=tid,
                                 official_allocation_ids=[after['id']] if after else [s['id'] for s in slots.values() if s['task_id']==tid]))
    require(len(facts)==len(seen),'Unexpected extra check-in')
    require(not (set(slots)-{a['source']['id'] for a in calendar}),'Unexpected calendar allocation')
    per_day=defaultdict(int)
    for a in slots.values():per_day[a['date']]+=a['minutes']
    joint={a['date'] for a in raw[official]['allocations']} & {a['date'] for a in raw[continuation]['allocations']}
    over=[dict(date=d,scheduled=m,budget=scheduling.daily_budget(final,d),joint=d in joint)
          for d,m in sorted(per_day.items()) if m>scheduling.daily_budget(final,d)]
    return dict(tasks=actions,checkins=facts,allocations=calendar,over_budget=over)



def undo_fields(before, applied, current):
    """Three-way inverse: restore only fields still equal to the migration's written value."""
    if current==applied:
        return deepcopy(before)
    if isinstance(current,dict) and isinstance(applied,dict) and isinstance(before,dict):
        result=deepcopy(current)
        for k in set(before)|set(applied):
            if k not in before:
                if k in current and current[k]==applied.get(k):result.pop(k)
            elif k not in applied:
                if k not in current:result[k]=deepcopy(before[k])
            elif k in current:
                result[k]=undo_fields(before[k],applied[k],current[k])
        return result
    return deepcopy(current)


def rollback(con,sid,official,correction,continuation):
    require(con.in_transaction,'Rollback needs an exclusive write transaction')
    row=con.execute('SELECT payload FROM plan_consolidation_journal WHERE study_set_id=?',(sid,)).fetchone()
    require(row,'No consolidation to reverse')
    journal=json.loads(row[0]);require(journal['goals']==[official,correction,continuation],'Different consolidation')
    archived={k:json.loads(v) for k,v in con.execute('SELECT source_goal_id,payload FROM plan_consolidation_sources WHERE study_set_id=?',(sid,))}
    cur=db.goal_read(con,official); prior=journal['before']; applied=journal['after']
    ext=archived[continuation]; old_patch=archived[correction]
    extension_ids=set(indexed(ext['tasks']))
    def partition(key):
        idfield='id' if key=='tasks' else 'task_id'
        return ([t for t in cur[key] if t[idfield] not in extension_ids],
                [t for t in cur[key] if t[idfield] in extension_ids])
    official_rows,imported_rows=partition('tasks')
    change_modules=linked_catalog(applied,ext,'modules');change_stages=linked_catalog(applied,ext,'stages')
    for t in imported_rows:
        if t.get('module_id'):t['module_id']=change_modules[t['module_id']]
        if t.get('phase_id'):t['phase_id']=change_stages[t['phase_id']]
    official_tasks=set(indexed(official_rows)); imported_tasks=set(indexed(imported_rows))
    for tasks,allowed in ((official_rows,official_tasks),(imported_rows,imported_tasks)):
        for t in tasks:require(set(t.get('dependencies',[]))<=allowed,'New cross-plan prerequisites require manual rollback: '+t['id'])
    result=undo_fields(prior,applied,cur)
    # Rollback preserves newly written tasks/times/checkins. Imported tasks return to their original owner.
    for key in ('tasks','allocations','checkins'):
        originals=indexed(prior[key]); imported=indexed(applied[key])
        local,from_ext=partition(key)
        restored=[undo_fields(originals[t['id']],imported[t['id']],t) if t['id'] in originals and t['id'] in imported else t for t in local]
        result[key]=restored
        ext[key]=from_ext
    result['revision']=cur['revision']+1;ext['revision']+=1
    # Release this set's insert fence only within the inverse transaction.
    con.execute('DELETE FROM plan_consolidation_journal WHERE study_set_id=?',(sid,))
    for state in (old_patch,ext):
        con.execute('INSERT INTO goals(public_id,study_set_id,payload) VALUES(?,?,?)',
                    (state['goal']['id'],sid,storage.dumps(state)))
    result['versions'].append(snapshot(result,'回退归并，保留归并后的学习记录'))
    db.store_goal(con,result)
    for table,before,after in journal['records']:
        current=storage.get(con,table,before['id'])
        # Never restart a cancelled/running operation by rolling back data.
        if table=='operations':continue
        reverted=undo_fields(before,after,current)
        if 'revision' in current:reverted['revision']=current['revision']+1
        storage.put(con,table,reverted)
    for table in ('learning_notes','focus_sessions','reminders','reminder_deliveries','events'):
        for r in storage.all_records(con,table):
            if r.get('goal_id')==official and r.get('task_id') in imported_tasks:
                storage.put(con,table,dict(r,goal_id=continuation))
    con.execute('DELETE FROM plan_consolidation_tasks WHERE source_goal_id IN (?,?,?)',(official,correction,continuation))
    con.execute('DELETE FROM plan_consolidation_sources WHERE study_set_id=?',(sid,))
    storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
    return dict(restored_sources=2,task_count=len(result['tasks'])+len(ext['tasks'])+len(old_patch['tasks']))
