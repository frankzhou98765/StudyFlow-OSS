"""Calendar reads exclude historical snapshot bodies while preserving facts."""
import json
import pytest
from backend import db, storage
from test_workspace import client, get, generate, session


def test_calendar_does_not_decode_old_snapshots_or_change_the_canonical_ledger(client,monkeypatch):
    state=generate(client,session(client));gid=state['goal']['id'];marker='ARCHIVED_MATERIAL_NOT_NEEDED_FOR_CALENDAR'
    with db.atomic() as con:
        state=db.goal_read(con,gid);state['versions'][0]['historical_material']=marker*20000;db.goal_save(con,state)
        before=con.execute('SELECT payload FROM goals WHERE public_id=?',(gid,)).fetchone()[0]
    original=json.loads
    def guarded(value,*args,**kwargs):
        assert marker not in (value.decode() if isinstance(value,bytes) else value),'日历不应解析历史快照'
        return original(value,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(json,'loads',guarded)
        result=get(client,'/calendar?start='+state['goal']['start_date']+'&end='+state['goal']['end_date']+'&set_id='+state['goal']['study_set_id'])
    assert [a['id'] for a in result['allocations']]==[a['id'] for a in state['allocations']]
    assert all(a['title']==next(t['title'] for t in state['tasks'] if t['id']==a['task_id']) for a in result['allocations'])
    with db.atomic() as con:assert con.execute('SELECT payload FROM goals WHERE public_id=?',(gid,)).fetchone()[0]==before


def test_revision_detects_first_task_in_an_empty_range_without_loading_task_bodies(client, monkeypatch):
    state = generate(client, session(client))
    gid, sid = state['goal']['id'], state['goal']['study_set_id']
    day = '2040-06-02'
    path = f'/calendar?start={day}&end={day}&set_id={sid}'
    probe = f'/calendar/revision?set_id={sid}'
    empty = get(client, path)
    assert empty['allocations'] == []
    with monkeypatch.context() as patch:
        patch.setattr('backend.scheduling.calendar_states', lambda *a, **kw: pytest.fail('revision read task bodies'))
        first = get(client, probe)
    keys = ('revision', 'directory_revision', 'plan_revision')
    assert all(empty[k] == first[k] for k in keys)
    with db.atomic() as con:
        updated = db.goal_read(con, gid)
        updated['allocations'][0]['date'] = day
        updated['revision'] += 1
        db.goal_save(con, updated)
    second = get(client, probe)
    assert second['revision'] == first['revision'] and second['plan_revision'] != first['plan_revision']
    actual = get(client, path)
    assert actual['allocations'][0]['id'] == updated['allocations'][0]['id']
    assert all(actual[k] == second[k] for k in keys)
