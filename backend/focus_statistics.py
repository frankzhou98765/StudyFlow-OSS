"""Read confirmed focus in Beijing civil days, keeping pauses out of the clock view."""
import json
from datetime import date, datetime, time, timedelta
from . import db, focus, focus_associations, storage
from .contracts import StrictModel


class StartDate(StrictModel):
    start_date: date


SETTING = 'focus.statistics.start:'


def save_start(con, gid, value):
    goal = db.goal_read(con, gid)['goal']
    storage.require_active_set(con, goal['study_set_id'])
    start = value.start_date.isoformat()
    storage.set_setting(con, SETTING + gid, start)
    return {'goal_id': gid, 'start_date': start}


def local_time(value):
    try:
        at = datetime.fromisoformat(value)
        return at.astimezone(focus.BEIJING) if at.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def verified_segments(row, seconds):
    segments = []
    for item in row.get('segments') or []:
        if not isinstance(item, dict):
            return []
        start, end = local_time(item.get('start')), local_time(item.get('end'))
        if not start or not end or end < start or (segments and start < segments[-1][1]):
            return []
        if start != end:
            segments.append((start, end))
    elapsed = sum((end-start).total_seconds() for start, end in segments)
    # The timer floors total elapsed seconds once, after all pauses.
    return segments if -0.000001 <= elapsed - seconds < 1.000001 else []


def read(con, gid):
    state = db.goal_read(con, gid)
    goal = state['goal']
    subjects = {m['id']: m['name'] for m in state.get('modules', [])}
    if not subjects:
        subjects['goal:' + gid] = goal.get('subject') or goal['title']
    days = {}

    def day(at):
        return days.setdefault(at.date().isoformat(), dict(subjects={}, spans=[], rounds=0, longest=0))

    rows = con.execute("""SELECT payload FROM focus_sessions WHERE json_extract(payload,'$.goal_id')=?
        AND json_extract(payload,'$.outcome')='accepted' AND json_extract(payload,'$.focus_seconds')>0
        ORDER BY rowid""", (gid,))
    for (payload,) in rows:
        row = json.loads(payload)
        if row.get('set_id') not in (None, goal['study_set_id']):
            continue
        module, name = focus_associations.historical(row, state)
        subject = module or 'unassigned'
        subjects.setdefault(subject, name)
        seconds = int(row['focus_seconds'])
        segments = verified_segments(row, seconds)
        finished = segments[-1][1] if segments else local_time(row.get('reviewed_at'))
        if not finished:
            continue
        last = day(finished)
        last['rounds'] += 1
        last['longest'] = max(last['longest'], seconds)
        if not segments:
            # Older confirmations can establish the date and duration without a clock interval.
            last['subjects'][subject] = last['subjects'].get(subject, 0) + seconds
            continue
        elapsed = 0.
        credited = 0
        for start, end in segments:
            while start < end:
                midnight = datetime.combine(start.date(), time.min, focus.BEIJING)
                stop = min(end, midnight + timedelta(days=1))
                elapsed += (stop - start).total_seconds()
                settled = seconds if stop == finished else min(seconds, int(elapsed))
                bucket = day(start)
                bucket['subjects'][subject] = bucket['subjects'].get(subject, 0) + settled - credited
                bucket['spans'].append(dict(subject=subject, start=(start-midnight).total_seconds(),
                                            end=(stop-midnight).total_seconds()))
                credited, start = settled, stop
    today = focus.clock().astimezone(focus.BEIJING).date().isoformat()
    default_start = min(goal['start_date'], min(days, default=today), today)
    return dict(today=today, start_date=storage.setting(con, SETTING + gid, default_start),
                subjects=[dict(id=k, name=v) for k, v in subjects.items()], days=days)
