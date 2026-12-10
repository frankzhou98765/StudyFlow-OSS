"""Carry unfinished dated work forward using the account's current calendar."""
from collections import defaultdict
from copy import deepcopy
import logging
import re
from datetime import date, timedelta
from uuid import NAMESPACE_URL, uuid5

from . import availability, calendar_times, db, scheduling, storage
from .planner import today
from .planning_ranges import rest_dates
from .shared_budgets import groups


POLICY = 'overdue-independent-tasks-2'


def requested(text):
    action=r'(?:重新安排|重排|顺延|调整)(?:一下)?'
    missed=r'(?:漏做|逾期|过期|错过)(?:的)?(?:学习)?(?:任务|安排)'
    return bool(re.fullmatch(r'(?:请|帮我|请帮我)?(?:'+action+'(?:我的)?'+missed+'|(?:把|将)?(?:我的)?'+missed+action+r')[。！! ]*',text.strip()))


def fixed(row):
    return bool(row.get('locked') or row.get('manual_time') or row.get('manual_date') or row.get('date_origin') in ('user','explicit','manual','selected')
                or row.get('start_time') and row.get('time_origin') != 'automatic')


def free_intervals(windows, occupied, gap, earliest, latest):
    for low, high in sorted(windows):
        free = [(max(low, earliest), min(high, latest))]
        for start, end in sorted(occupied):
            free = [(x, y) for a, b in free
                    for x, y in ((a, min(start-gap, b)), (max(a, end+gap), b)) if x < y]
        yield from ((a,b) for a,b in free if a<b)


def slots(windows, occupied, gap, earliest, latest, minutes, block):
    """Reserve the full amount within this day or leave all slots untouched."""
    parts = []
    remaining = minutes
    for start, end in free_intervals(windows, occupied, gap, earliest, latest):
        if parts:
            start = max(start, parts[-1][1]+gap)
        while start < end and remaining:
            length = min(remaining, end-start, block)
            parts.append((start, start+length))
            remaining -= length
            start += length+gap
        if not remaining:
            return parts
    return []


def remaining_allocations(task, rows):
    """Only original item budgets carry time credits. A feedback estimate already means future effort."""
    if task['status']!='partial' or not task.get('plan_item_id') or not task['minutes']:
        return {}
    spent=max(0,task['actual_minutes']-task.get('estimate_as_of_actual',0))
    remaining={}
    for row in sorted(rows,key=lambda a:(a.get('original_study_date',a['date']),a['order'])):
        credited=min(row['minutes'],spent)
        remaining[row['id']]=row['minutes']-credited
        spent-=credited
    return remaining


class Calendar:
    def __init__(self, con, state, as_of):
        self.as_of = as_of
        self.now = calendar_times.beijing_minute() if as_of == str(today()) else 0
        self.state = state
        self.goal = state['goal']
        self.prefs = calendar_times.Preferences.model_validate(calendar_times.preferences(con)['preferences'])
        self.windows = defaultdict(list)
        for w in self.prefs.windows:
            self.windows[w.weekday].append((calendar_times.minute(w.start), calendar_times.minute(w.end)))
        gid = self.goal['id']
        self.remaining = {}
        self.spans = defaultdict(list)
        self.untimed = defaultdict(list)
        self.shared = next((g for g in groups(con) if gid in g['goal_ids']), None)
        self.shared_use = defaultdict(int)
        proposal=state.get('learning_proposal') or {}
        self.blocked=rest_dates(proposal)|set(proposal.get('excluded_dates',[]))
        for w in state.get('planning_windows', []):
            self.blocked.update(w.get('rest_dates', []))
        self.rows = defaultdict(list)
        for r in state['allocations']:
            self.rows[r['task_id']].append(r)
        self.tasks = {t['id']: t for t in state['tasks']}
        for key,t in self.tasks.items():
            self.remaining.update(remaining_allocations(t,self.rows.get(key,[])))
        focus = {f.get('task_id') for f in storage.all_records(con, 'focus_sessions')
                 if f.get('goal_id') == gid and f['status'] in ('running', 'paused', 'review') and f.get('phase') == 'focus'}
        # Historical date-only allocations had no source flag. Only an original
        # saved proposal snapshot can attest who placed one. A later snapshot
        # at a different date or with a user marker invalidates that evidence.
        authored={}
        unattested={r['id'] for k,t in self.tasks.items() if t.get('proposal_block') and not t.get('plan_item_id')
                    for r in self.rows[k] if not r.get('date_origin') and not fixed(r)}
        for version in state.get('versions',[]) if unattested else []:
            generated=bool(version.get('proposal_origin')) and version.get('reason') in (
                '从聊天确认保存学习方案','确认后续学习方案')
            for r in version.get('allocations',[]):
                key=r['id']
                if key not in unattested:
                    continue
                if key not in authored:
                    authored[key]=(r['date'],r['task_id']) if generated and not fixed(r) else None
                elif authored[key]!=(r['date'],r['task_id']) or fixed(r):
                    authored[key]=None

        def source_known(row,task):
            if row.get('date_origin')=='rollover':
                return True
            origin=row.get('original_study_date') or (task.get('original_study_date') if task.get('plan_item_id') else None)
            if origin and origin!=row['date']:
                return False
            return bool(row.get('date_origin')=='planned' or task.get('plan_item_id') or
                        task.get('proposal_block') and authored.get(row['id'])==(row['date'],task['id']))

        self.immovable={k for k,t in self.tasks.items() if k in focus or t['status']=='done' or t.get('started_at')
                        or any(fixed(r) or not source_known(r,t) for r in self.rows[k])}
        self.deadline = min(self.goal['end_date'], (self.goal.get('summary') or {}).get('fixed_deadline') or self.goal['end_date'])
        self.conditions = {**self.goal, **(self.goal.get('summary') or {})}

    def read_occupancy(self,con, *, scope=None):
        gid=self.goal['id']
        self.external_use=defaultdict(int)
        self.event_blocks=set()
        if scope is not None and self.shared and len(scope.goal_ids.intersection(self.shared['goal_ids'])) < 2:
            self.shared=None
        external = ((s['goal']['id'],s['allocations']) for s in scheduling.calendar_states(con)) if scope is None else scope.reserved.items()
        for owner,rows in external:
            if owner == gid:
                continue
            for row in rows:
                amount=self.cost(row)
                self.external_use[row['date']] += amount or 0
                if self.shared and owner in self.shared['goal_ids']:
                    self.shared_use[row['date']] += amount or 0
                if row.get('start_time'):
                    self.spans[row['date']].append(self.span(row))
                elif amount:
                    self.untimed[row['date']].append(amount)
        for event in (storage.all_records(con, 'events') if scope is None else scope.events):
            if event.get('deleted'):
                continue
            stamp = event['date']
            if event.get('start_time'):
                self.spans[stamp].append(self.span(event))
            elif event['type'] in ('exam', 'unavailable'):
                self.blocked.add(stamp)
                self.event_blocks.add(stamp)
            elif event['minutes']:
                self.untimed[stamp].append(event['minutes'])

    @staticmethod
    def span(row):
        return calendar_times.minute(row['start_time']), calendar_times.minute(row['end_time'])

    def cost(self, row):
        if row.get('start_time'):
            start,end = self.span(row)
            return end-start
        if row.get('reserved_minutes') is not None:
            return row['reserved_minutes']
        return row['minutes'] or self.prefs.unknown_minutes

    def windows_on(self,day):
        return self.windows[day.isoweekday()] if self.prefs.windows else [(0,1440)]

    def fits_day(self, day, allocated):
        stamp=str(day)
        if stamp in self.blocked or availability.is_study(self.conditions,day) is False:
            return False
        total=sum(self.cost(r) or 0 for r in allocated)
        budget=scheduling.daily_budget(self.state,stamp)
        if budget is not None and total>budget:
            return False
        if self.shared and stamp>=self.shared['effective_from'] and total+self.shared_use[stamp]>self.shared['daily_minutes']:
            return False
        # Date-only reservations consume actual free space too. Simulate their
        # timeboxes here without writing clock times for a date-only account.
        occupied=self.spans[stamp]+[self.span(r) for r in allocated if r.get('start_time')]
        remaining=[self.cost(r) for r in allocated if not r.get('start_time')]
        earliest=self.now if stamp==self.as_of else 0
        for amount in self.untimed[stamp]+remaining:
            if amount:
                parts=slots(self.windows_on(day),occupied,self.prefs.break_minutes,earliest,1440,
                            amount,self.prefs.max_block_minutes if self.prefs.auto_schedule else 1440)
                if not parts:
                    return False
                occupied.extend(parts)
        return True

    def placements(self, row, task, day, rows):
        stamp = str(day)
        amount = self.remaining.get(row['id'], self.cost(row))
        if not amount:
            return []
        allocated = [r for items in rows.values() for r in items if r['date']==stamp]
        earliest = self.now if stamp == self.as_of else 0
        latest = 1440
        gap = self.prefs.break_minutes
        occupied = self.spans[stamp] + [self.span(r) for r in allocated if r.get('start_time')]
        parts = slots(self.windows_on(day), occupied, gap, earliest, latest, amount,
                      self.prefs.max_block_minutes if self.prefs.auto_schedule else 1440)
        if not parts:
            return []
        updated = {**row, 'date':stamp, 'date_origin':'rollover', 'original_study_date':row.get('original_study_date',row['date'])}
        updated.pop('time_pending_reason', None)
        for key in ('start_time','end_time','time_origin','reserved_minutes'):
            updated.pop(key, None)
        if not self.prefs.auto_schedule:
            if amount!=row['minutes']:
                updated['reserved_minutes']=amount
            return [updated] if self.fits_day(day,[*allocated,updated]) else []
        results=[]
        for i,(start,end) in enumerate(parts):
            part={**updated,'start_time':calendar_times.clock(start),'end_time':calendar_times.clock(end),
                  'time_origin':'automatic','source_allocation_id':row.get('source_allocation_id', row['id'])}
            if i:
                part['id']=uuid5(NAMESPACE_URL,f'rollover:{row["id"]}:{stamp}:{i}').hex
            # A reservation for an unestimated task never changes its task estimate.
            if not row['minutes']:
                part['reserved_minutes']=end-start
            elif amount!=row['minutes'] or len(parts)>1:
                part['reserved_minutes']=end-start
                # Keep the formal estimate intact even if less time is reserved.
                part['minutes']=end-start+(row['minutes']-amount if i==0 else 0)
            results.append(part)
        return results if self.fits_day(day,allocated+results) else []

    def move(self, key, selected, rows):
        task=self.tasks[key]
        last=date.fromisoformat(min(self.deadline, task.get('due_date') or self.deadline))
        for row in sorted(selected, key=lambda r:(r['date'], r['order'])):
            start=max(self.as_of, row['date'], self.goal['start_date'], task.get('not_before') or self.as_of)
            day=date.fromisoformat(start)
            while day<=last:
                parts=self.placements(row, task, day, rows)
                if parts:
                    rows[key]=rows.get(key,[])+parts
                    break
                day+=timedelta(days=1)
            else:
                return False
        return True

    def missed(self,key):
        return [r for r in self.rows[key] if r['date'] < self.as_of]

    def carry(self,key):
        current=self.rows
        missed=self.missed(key)
        overdue=[r for r in missed if self.remaining.get(r['id'])!=0]
        if missed and not overdue and all(self.remaining.get(r['id'])==0 for r in current[key]):
            return '原预留时长已用完，请确认剩余投入'
        if not overdue:
            return ''
        if key in self.immovable:
            return '已手动安排、锁定或正在专注，保留原排期'
        if any(not self.cost(r) for r in overdue):
            return '待估时，请指定日历预留时长后顺延'
        base={**current,key:[r for r in current[key] if r not in overdue]}
        trial=base.copy()
        if self.move(key,overdue,trial):
            self.rows=trial
            return ''
        return f'在期限 {self.deadline} 前没有足够的可用时间'


def calculate(con,state,as_of):
    """Return a preview derived exclusively from current formal records."""
    if not state['goal'].get('participates',True):
        return state['tasks'],state['allocations'],[]
    cal=Calendar(con,state,as_of)
    candidates=[k for k in cal.tasks if k not in cal.immovable and cal.missed(k)]
    if candidates:cal.read_occupancy(con)
    conflicts={}
    for key in sorted(candidates,key=lambda k:min(r['date'] for r in cal.missed(k))):
        if problem:=cal.carry(key):conflicts[key]=problem
    tasks=deepcopy(state['tasks'])
    old={r['id']:r for r in state['allocations']}
    for t in tasks:
        key=t['id']
        if key in conflicts:
            t['rollover_conflict']=conflicts[key]
        else:
            t.pop('rollover_conflict',None)
        rows=cal.rows.get(key,[])
        if any(r!=old.get(r['id']) for r in rows):
            t.setdefault('original_study_date',t.get('date') or min(r['date'] for r in rows))
            t['date']=min(r['date'] for r in rows)
    original_order={r['id']:i for i,r in enumerate(state['allocations'])}
    out=[r for items in cal.rows.values() for r in items]
    out.sort(key=lambda r:original_order.get(r['id'],len(original_order)))
    return tasks,out,[dict(task_id=k,title=cal.tasks[k]['title'],reason=reason) for k,reason in conflicts.items()]


def tick(con):
    """Idle worker sweep. Watermark and results commit in the same tenant transaction."""
    as_of=str(today())
    def watermark():
        return [POLICY, as_of, storage.setting(con,'calendar_revision',1),calendar_times.preferences(con)['revision'],
                list(con.execute("SELECT id,json_extract(payload,'$.revision') FROM focus_sessions WHERE id=(SELECT json_extract(value,'$') FROM app_settings WHERE key='active_focus_id')").fetchone() or ())]
    stamp=watermark()
    progress=storage.setting(con,'rollover_sweep') or {}
    if progress.get('stamp')==stamp and progress.get('complete'):
        return False
    cursor=progress.get('cursor',0) if progress.get('stamp')==stamp else 0
    # Bound write-lock time and rotate fairly through large workspaces. Cheap
    # navigation rows exclude finished/paused goals before opening a goal ledger.
    eligible=con.execute('''SELECT n.ordinal,n.goal_id FROM navigation_goals n JOIN study_sets s ON n.set_id=s.id
        WHERE n.ordinal>? AND (n.done IS NULL OR n.done<n.task_count)
        AND COALESCE(json_extract(n.goal,'$.participates'),1)=1 AND json_extract(s.payload,'$.archived')=0
        ORDER BY n.ordinal LIMIT 9''',(cursor,)).fetchall()
    worked=False
    for index,gid in eligible[:8]:
        cursor=index
        state=db.goal_read(con,gid)
        if state.get('active_version_id'):
            continue
        try:
            unfinished={t['id'] for t in state['tasks'] if t['status']!='done'}
            if not any(r['date']<as_of and r['task_id'] in unfinished for r in state['allocations']) and not any(t.get('rollover_conflict') for t in state['tasks']):
                continue
            tasks,rows,_=calculate(con,state,as_of)
            if rows!=state['allocations']:
                # placements checked each new slot against the latest calendar.
                # Check ledger IDs, totals and graph without re-validating
                # unrelated old clock collisions that may share a study date.
                scheduling.validate(con,{**state,'tasks':tasks,'allocations':rows},allow_overdue=True,validate_dates=set())
        except (KeyError,ValueError,TypeError,scheduling.HTTPException) as exc:
            # A malformed historical plan cannot stop other goals or tenants.
            logging.getLogger(__name__).warning('Skipped overdue schedule for goal %s: %s',gid,type(exc).__name__)
            continue
        if tasks==state['tasks'] and rows==state['allocations']:
            continue
        state.update(tasks=tasks,allocations=rows,revision=state['revision']+1)
        db.goal_save(con,state)
        storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision',1)+1)
        worked=True
    storage.set_setting(con,'rollover_sweep',dict(stamp=watermark(),cursor=cursor,complete=len(eligible)<=8))
    return worked or len(eligible)>8


def maintain():
    with db.atomic() as con:
        return tick(con)
