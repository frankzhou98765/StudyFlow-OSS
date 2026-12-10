"""Real study-set CRUD, archive safety, read models and context boundaries."""
from copy import deepcopy
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend import db, storage, workflow
from tests.test_workspace import write, get, session, generate

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('PLANNER_DB',str(tmp_path/'sets.db'))
    monkeypatch.setenv('PLANNER_MODE','demo')
    with TestClient(app) as client:
        client.headers['X-Session-Token']=client.get('/api/v1/bootstrap').json()['data']['token']
        yield client


def test_set_crud_trim_search_sort_and_idempotency(client,monkeypatch):
    monkeypatch.setattr(storage,'now',lambda:'2026-10-18T00:00:00+00:00')
    key=uuid4().hex
    first=write(client,'/study-sets',dict(name='  Alpha  ',description='  database practice  ',subject='  数据库  '),key=key,status=201)
    repeated=write(client,'/study-sets',dict(name='  Alpha  ',description='  database practice  ',subject='  数据库  '),key=key,status=201)
    assert repeated==first and first['name']=='Alpha' and first['description']=='database practice'
    assert first['progress_percent'] is None and first['last_studied_at'] is None
    monkeypatch.setattr(storage,'now',lambda:'2026-10-18T01:00:00+00:00')
    second=write(client,'/study-sets',dict(name='Beta'),status=201)
    assert [s['id'] for s in get(client,'/study-sets?sort=created')]==[second['id'],first['id']]
    assert [s['id'] for s in get(client,'/study-sets?sort=name')]==[first['id'],second['id']]
    assert [s['id'] for s in get(client,'/study-sets?q=DATABASE')]==[first['id']]
    monkeypatch.setattr(storage,'now',lambda:'2026-10-18T02:00:00+00:00')
    visited=write(client,f'/study-sets/{first["id"]}/visit',{})
    assert visited['revision']==first['revision']
    assert get(client,'/study-sets?sort=recent')[0]['id']==first['id']
    edited=write(client,f'/study-sets/{first["id"]}',dict(name='Alpha updated',description='new description',subject='',expected_revision=first['revision']),'PATCH')
    assert edited['description']=='new description' and edited['subject']==''
    assert edited['last_visited_at']==visited['last_visited_at']
    assert get(client,f'/study-sets/{first["id"]}')==edited
    write(client,f'/study-sets/{first["id"]}',dict(name='stale',expected_revision=first['revision']),'PATCH',status=409)
    assert get(client,f'/study-sets/{first["id"]}')==edited
    assert client.post('/api/v1/study-sets',json={'name':'  '},headers={'Idempotency-Key':uuid4().hex}).status_code==422
    assert client.get('/api/v1/study-sets?sort=invalid').status_code==422


def test_real_counts_use_tasks_not_allocations_and_study_time_uses_checkin(client):
    state=generate(client,session(client))
    sid=state['goal']['study_set_id']; gid=state['goal']['id']
    group=get(client,f'/study-sets/{sid}')
    assert group['task_count']==len(state['tasks'])<len(state['allocations'])
    assert group['completed_count']==0 and group['progress_percent']==0
    assert group['last_studied_at'] is None
    updated=write(client,f'/goals/{gid}/checkins',dict(expected_revision=state['revision'],task_id=state['tasks'][0]['id'],status='done',actual_minutes=40,difficulty=2))
    group=get(client,f'/study-sets/{sid}')
    assert group['completed_count']==1 and group['last_studied_at']==updated['checkins'][-1]['date']


def test_directory_participation_receipt_keeps_the_saved_schedule_and_checks_revision(client):
    state=client.post('/api/demo').json()
    gid=state['goal']['id']
    route=f'/goals/{gid}/participation?compact=true'
    before=get(client,f'/goals/{gid}/state')
    paused=write(client,route,dict(expected_revision=before['revision'],participates=False),'PATCH')
    assert paused==dict(id=gid,participates=False,revision=before['revision']+1)
    write(client,route,dict(expected_revision=before['revision'],participates=True),'PATCH',status=409)
    restored=write(client,route,dict(expected_revision=paused['revision'],participates=True),'PATCH')
    assert restored==dict(id=gid,participates=True,revision=paused['revision']+1)
    after=get(client,f'/goals/{gid}/state')
    for key in ('tasks','allocations','checkins','versions'):
        assert after[key]==before[key]


def test_archive_pauses_scheduling_cancels_operations_and_preserves_facts(client):
    s=session(client);state=generate(client,s);gid=state['goal']['id'];sid=s['set_id']
    before=deepcopy(state)
    op=write(client,f'/goals/{gid}/proposals',dict(expected_revision=state['revision'],message='每天只有30分钟'),status=202)
    group=get(client,f'/study-sets/{sid}')
    archived=write(client,f'/study-sets/{sid}',dict(archived=True,expected_revision=group['revision']),'PATCH')
    assert archived['archived'] and archived['archived_at']
    assert get(client,f'/operations/{op["id"]}')['status']=='cancelled'
    after=get(client,f'/goals/{gid}/state')
    for key in ('tasks','checkins','versions','allocations','stages'): assert after[key]==before[key]
    assert not after['goal']['participates']
    calendar=get(client,f'/calendar?start={state["goal"]["start_date"]}&end={state["goal"]["end_date"]}')
    assert not any(a['goal_id']==gid for a in calendar['allocations'])
    assert get(client,'/study-sets?archived=false')==[]
    assert get(client,'/study-sets?archived=true')[0]['id']==sid
    write(client,f'/study-sets/{sid}/visit',{},status=409)
    write(client,f'/goals/{gid}/participation',dict(expected_revision=after['revision'],participates=True),'PATCH',status=409)
    restored=write(client,f'/study-sets/{sid}',dict(archived=False,expected_revision=archived['revision']),'PATCH')
    assert not restored['archived'] and restored['archived_at'] is None
    after=get(client,f'/goals/{gid}/state')
    assert not after['goal']['participates']
    enabled=write(client,f'/goals/{gid}/participation',dict(expected_revision=after['revision'],participates=True),'PATCH')
    assert enabled['goal']['participates'] and enabled['tasks']==before['tasks']


def test_primary_goal_belongs_to_set_and_legacy_multiple_goals_survive(client):
    first=client.post('/api/demo').json();second=client.post('/api/demo').json()
    sid=first['goal']['study_set_id'];group=get(client,f'/study-sets/{sid}')
    write(client,f'/study-sets/{sid}',dict(primary_goal_id=second['goal']['id'],expected_revision=group['revision']),'PATCH',status=422)
    assert get(client,f'/study-sets/{sid}')==group
    with db.atomic() as con:
        # Simulate retained legacy data with two goals under one study set.
        other=db.goal_read(con,second['goal']['id']);other['goal']['study_set_id']=sid
        con.execute('UPDATE goals SET payload=?,study_set_id=? WHERE public_id=?',(storage.dumps(other),sid,other['goal']['id']))
        db.goal_save(con,other)
    write(client,f'/study-sets/{sid}',dict(primary_goal_id=second['goal']['id'],expected_revision=group['revision']),'PATCH',status=422)
    changed=get(client,f'/study-sets/{sid}')
    assert changed['official_goal_id']==first['goal']['id'] and changed['goal_count']==1
    assert changed['task_count']==len(first['tasks'])
    assert get(client,f'/goals/{second["goal"]["id"]}/state')['tasks']==second['tasks']
    assert get(client,f'/goals/{first["goal"]["id"]}/state')['tasks']==first['tasks']


def test_scoped_session_list_filters_before_limit_and_legacy_fields_need_no_migration(client):
    group=write(client,'/study-sets',dict(name='older group'),status=201)
    other=write(client,'/study-sets',dict(name='other group'),status=201)
    with db.atomic() as con:
        old=storage.get(con,'study_sets',group['id'])
        for key in ('updated_at','last_visited_at','primary_goal_id','archived_at'):old.pop(key,None)
        storage.put(con,'study_sets',old)
        first=workflow.new_session(group['id']);storage.put(con,'sessions',first)
        for _ in range(101):storage.put(con,'sessions',workflow.new_session(other['id']))
    scoped=get(client,'/onboarding?set_id='+group['id'])
    assert [s['id'] for s in scoped]==[first['id']]
    result=get(client,'/study-sets/'+group['id'])
    assert result['last_visited_at'] is None and result['primary_goal_id'] is None
    with db.atomic() as con:
        assert 'last_visited_at' not in storage.get(con,'study_sets',group['id'])
        assert con.execute('PRAGMA user_version').fetchone()[0]==8


def test_archived_legacy_goal_rejects_old_mutation_routes(client):
    state=client.post('/api/demo').json();sid=state['goal']['study_set_id'];gid=state['goal']['id']
    group=get(client,f'/study-sets/{sid}')
    write(client,f'/study-sets/{sid}',dict(archived=True,expected_revision=group['revision']),'PATCH')
    before=get(client,f'/goals/{gid}/state');task=state['tasks'][-1]
    assert client.post('/api/adjustments',json={'message':'每天只有30分钟'}).status_code==409
    assert client.patch(f'/api/tasks/{task["id"]}?goal_id={gid}',json={k:task[k] for k in ('title','description','date','minutes')}).status_code==409
    assert client.post(f'/api/tasks/{task["id"]}/checkins',json=dict(status='done',actual_minutes=30,difficulty=2,note='')).status_code==409
    assert get(client,f'/goals/{gid}/state')==before
