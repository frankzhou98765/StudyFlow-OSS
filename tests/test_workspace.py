import asyncio
from copy import deepcopy
from datetime import timedelta
import json
import sqlite3
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend import db, storage, workflow, scheduling
from backend.planner import today, sample_state

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('PLANNER_DB',str(tmp_path/'workspace.db'))
    monkeypatch.setenv('PLANNER_MODE','demo')
    with TestClient(app) as client:
        boot=client.get('/api/v1/bootstrap').json()['data']
        client.headers['X-Session-Token']=boot['token']
        yield client

def write(client,path,body,method='POST',key=None,status=200):
    result=client.request(method,'/api/v1'+path,json=body,headers={'Idempotency-Key':key or uuid4().hex})
    assert result.status_code==status,result.text
    return result.json()['data'] if status<400 else result.json()

def get(client,path):
    result=client.get('/api/v1'+path)
    assert result.status_code==200,result.text
    return result.json()['data']

def run(client,op,success=True):
    asyncio.run(workflow.run_once())
    result=get(client,'/operations/'+op['id'])
    assert result['status']==('succeeded' if success else 'failed'),result
    return result

def session(client,**overrides):
    group=write(client,'/study-sets',{'name':'Python 学习集'},status=201)
    session=write(client,'/onboarding',{'set_id':group['id']},status=201)
    fields=dict(subject='Python 入门',outcome='完成练习网页的小爬虫',baseline='零基础',start_date=today().isoformat(),deadline=(today()+timedelta(days=59)).isoformat(),available_weekdays=[1,2,3,4,5,6,7],daily_budget=60,buffer_percent=0,preferred_method='练习')
    fields.update(overrides)
    session=write(client,'/onboarding/'+session['id']+'/summary',{'expected_revision':session['revision'],'fields':fields},'PATCH')
    op=write(client,'/onboarding/'+session['id']+'/outlines',{'expected_revision':session['revision']},status=202)
    run(client,op)
    return get(client,'/onboarding/'+session['id'])

def confirmation(client,s):
    outline=s['outline']
    return write(client,'/outlines/'+outline['id']+'/confirm',dict(expected_revision=s['revision'],outline_version=outline['version'],summary_revision=s['summary_revision'],content_hash=outline['content_hash'],acknowledge_period=True))

def generate(client,s,success=True):
    confirmed=confirmation(client,s)
    op=write(client,'/confirmations/'+confirmed['confirmation_id']+'/generate',{'expected_revision':confirmed['revision']},status=202)
    result=run(client,op,success)
    return get(client,'/goals/'+result['result']['goal_id']+'/state') if success else result

def test_empty_bootstrap_and_onboarding_requires_summary(client):
    assert get(client,'/bootstrap')['state'] is None
    group=write(client,'/study-sets',{'name':'开始'},status=201)
    s=write(client,'/onboarding',{'set_id':group['id']},status=201)
    write(client,'/onboarding/'+s['id']+'/outlines',{'expected_revision':1},status=422)
    key=uuid4().hex
    body=dict(expected_revision=1,content='两个月学 Python 做爬虫，零基础，每天 60 分钟，工作日学习',client_message_id='first')
    op=write(client,'/onboarding/'+s['id']+'/messages',body,key=key,status=202)
    assert write(client,'/onboarding/'+s['id']+'/messages',body,key=key,status=202)['id']==op['id']
    run(client,op)
    result=get(client,'/onboarding/'+s['id'])
    assert len(result['messages'])==3
    assert result['summary']['baseline']=='零基础'
    assert result['summary']['available_weekdays']==[1,2,3,4,5]
    assert not result['summary_confirmed']
    assert get(client,'/bootstrap')['state'] is None
    write(client,'/onboarding/'+s['id']+'/messages',{**body,'content':'不同内容'},key=key,status=409)

def test_confirm_generate_is_idempotent_and_preserves_estimated_work(client):
    s=session(client); c=confirmation(client,s)
    assert get(client,'/bootstrap')['state'] is None
    body={'expected_revision':c['revision']}; path='/confirmations/'+c['confirmation_id']+'/generate'
    op=write(client,path,body,status=202)
    assert write(client,path,body,status=202)['id']==op['id']
    result=run(client,op)
    state=get(client,'/goals/'+result['result']['goal_id']+'/state')
    assert state['planning_version']==2 and len(state['stages'])==5
    assert sum(t['minutes'] for t in state['tasks'])==1200
    for t in state['tasks']:
        assert sum(a['minutes'] for a in state['allocations'] if a['task_id']==t['id'])==t['minutes']
    again=write(client,path,body,status=202)
    assert again['result']['goal_id']==state['goal']['id']
    assert len(get(client,'/goals'))==1
    assert get(client,'/onboarding/'+s['id'])['status']=='completed'
    assert client.patch('/api/tasks/'+state['tasks'][0]['id'],json={'title':'测试','description':'完成标准','date':today().isoformat(),'minutes':30}).status_code==409

def test_reference_shortage_is_visible_without_preventing_goal_creation(client):
    monday=today()+timedelta(days=(7-today().weekday())%7)
    s=session(client,start_date=monday.isoformat(),deadline=(monday+timedelta(days=27)).isoformat(),available_weekdays=[1,2])
    preview=get(client,'/onboarding/'+s['id']+'/scope-preview')
    assert preview['period']['shortage_minutes']==720
    result=generate(client,s)
    assert sum(a['minutes'] for a in result['allocations'])==1200
    assert result['goal']['end_date']==s['summary']['deadline']
    assert get(client,'/onboarding/'+s['id'])['outline']['total_minutes']==1200

def test_outline_edit_invalidates_confirmation_and_dependency_cycles(client):
    s=session(client); c=confirmation(client,s); current=get(client,'/onboarding/'+s['id'])
    stages=deepcopy(current['outline']['stages']);stages[0]['minutes']=200
    edited=write(client,'/onboarding/'+s['id']+'/outline',{'expected_revision':current['revision'],'stages':stages},'PATCH')
    assert edited['outline']['version']==2 and edited['confirmation'] is None
    write(client,'/confirmations/'+c['confirmation_id']+'/generate',{'expected_revision':c['revision']},status=409)
    stages[0]['dependencies']=[stages[-1]['id']]
    write(client,'/onboarding/'+s['id']+'/outline',{'expected_revision':edited['revision'],'stages':stages},'PATCH',status=422)

def test_strict_summary_and_cancellation(client):
    s=session(client)
    for field,value in [('daily_budget',True),('available_weekdays',[]),('deadline',(today()-timedelta(days=1)).isoformat())]:
        write(client,'/onboarding/'+s['id']+'/summary',{'expected_revision':s['revision'],'fields':{**s['summary'],field:value}},'PATCH',status=422)
    write(client,'/onboarding/'+s['id']+'/cancel',{'expected_revision':s['revision']})
    assert get(client,'/bootstrap')['state'] is None
    write(client,'/onboarding/'+s['id']+'/outlines',{'expected_revision':s['revision']+1},status=409)

def test_goal_switch_and_calendar_share_capacity(client):
    first=generate(client,session(client))
    second=generate(client,session(client))
    assert first['goal']['id']!=second['goal']['id']
    assert min(a['date'] for a in second['allocations'])==min(a['date'] for a in first['allocations'])
    assert first['goal']['daily_minutes']==second['goal']['daily_minutes']==60
    assert sum(a['minutes'] for a in first['allocations'] if a['date']==today().isoformat())+sum(a['minutes'] for a in second['allocations'] if a['date']==today().isoformat())==120
    activated=write(client,'/goals/'+first['goal']['id']+'/activate',{'expected_revision':first['revision']})
    assert activated['tasks']==first['tasks']
    assert client.get('/api/state').json()['goal']['id']==first['goal']['id']
    write(client,'/goals/'+first['goal']['id']+'/checkins',dict(expected_revision=first['revision'],task_id=second['tasks'][0]['id'],status='done',actual_minutes=30,difficulty=2),status=404)

def test_calendar_half_open_intervals_and_failed_move_preserve_state(client):
    boot=get(client,'/bootstrap')
    write(client,'/settings/budget',dict(daily_budget=240,calendar_revision=boot['calendar_revision']),'PATCH')
    state=generate(client,session(client)); gid=state['goal']['id']; a=state['allocations'][0]
    cal=get(client,f'/calendar?start={today()}&end={today()+timedelta(days=59)}')
    event=dict(title='阶段考试',type='exam',date=a['date'],goal_id=gid,start_time='09:00',end_time='10:00',minutes=0,expected_revision=cal['revision'])
    write(client,'/calendar/events',event,status=201)
    moved=write(client,'/allocations/'+a['id'],dict(goal_id=gid,expected_revision=state['revision'],date=a['date'],start_time='10:00',end_time='11:00'),'PATCH')
    write(client,'/allocations/'+a['id'],dict(goal_id=gid,expected_revision=moved['revision'],date=a['date'],start_time='09:30',end_time='10:30'),'PATCH',status=422)
    assert get(client,'/goals/'+gid+'/state')==moved


def test_calendar_events_only_keeps_filters_revisions_and_read_only_state(client):
    state=generate(client,session(client)); gid=state['goal']['id']; sid=state['goal']['study_set_id']
    day=(today()+timedelta(days=100)).isoformat()
    rev=get(client,'/bootstrap')['calendar_revision']
    linked=write(client,'/calendar/events',dict(title='已确认考试',type='exam',date=day,goal_id=gid,minutes=0,expected_revision=rev),status=201)
    write(client,'/calendar/events',dict(title='全局事件',type='study_block',date=day,minutes=0,expected_revision=rev+1),status=201)
    before=get(client,'/goals/'+gid+'/state')
    full=get(client,f'/calendar?start={today()}&end={day}')
    events=get(client,f'/calendar?start={today()}&end={day}&events_only=true')
    assert full['allocations'] and events['allocations']==[]
    assert events['events']==full['events']
    assert (events['revision'],events['daily_budget'])==(full['revision'],full['daily_budget'])
    filtered=get(client,f'/calendar?start={today()}&end={day}&events_only=true&set_id={sid}')
    assert [item['id'] for item in filtered['events']]==[linked['id']]
    assert get(client,'/goals/'+gid+'/state')==before

def test_stale_proposal_and_cancel_are_persisted(client):
    state=generate(client,session(client));gid=state['goal']['id']
    op=write(client,'/goals/'+gid+'/proposals',dict(expected_revision=state['revision'],message='太难了，每天只有 30 分钟'),status=202)
    result=run(client,op);draft=result['result']['draft']
    assert [t['minutes'] for t in draft['tasks'][:5]]==[t['minutes'] for t in state['tasks']]
    updated=write(client,'/goals/'+gid+'/checkins',dict(expected_revision=state['revision'],task_id=state['tasks'][0]['id'],status='partial',actual_minutes=35,difficulty=4))
    write(client,f'/goals/{gid}/proposals/{draft["id"]}/apply',dict(expected_revision=updated['revision']),status=409)
    write(client,f'/goals/{gid}/proposals/{draft["id"]}/cancel',dict(expected_revision=updated['revision']))
    assert get(client,'/goals/'+gid+'/proposals')[0]['status']=='cancelled'
    assert get(client,'/goals/'+gid+'/state')['tasks']==updated['tasks']

def test_proposal_apply_repeat_and_checkin_receipts(client):
    state=generate(client,session(client));gid=state['goal']['id']
    op=write(client,'/goals/'+gid+'/proposals',dict(expected_revision=state['revision'],message='每天只有 30 分钟'),status=202)
    draft=run(client,op)['result']['draft'];key=uuid4().hex;body=dict(expected_revision=state['revision'])
    applied=write(client,f'/goals/{gid}/proposals/{draft["id"]}/apply',body,key=key)
    assert len(applied['versions'])==2
    assert write(client,f'/goals/{gid}/proposals/{draft["id"]}/apply',body,key=key)==applied
    body=dict(expected_revision=applied['revision'],task_id=applied['tasks'][0]['id'],status='partial',actual_minutes=30,difficulty=3);key=uuid4().hex
    checked=write(client,f'/goals/{gid}/checkins',body,key=key)
    assert write(client,f'/goals/{gid}/checkins',body,key=key)==checked
    assert len(checked['checkins'])==1

def test_cancelled_operation_cannot_commit_and_lease_recovers(client):
    s=session(client)
    op=write(client,'/onboarding/'+s['id']+'/outlines',dict(expected_revision=s['revision'],instruction='增加练习'),status=202)
    write(client,'/operations/'+op['id']+'/cancel',dict(expected_revision=op['revision']))
    assert not asyncio.run(workflow.run_once())
    assert get(client,'/onboarding/'+s['id'])['outline']['version']==1
    op=write(client,'/onboarding/'+s['id']+'/outlines',dict(expected_revision=s['revision'],instruction='增加练习'),status=202)
    with db.atomic() as con:
        pending=storage.get(con,'operations',op['id']);pending.update(status='running',lease_until=0,owner='crashed-worker');storage.put(con,'operations',pending)
    result=run(client,op)
    assert result['attempt']==1
    assert get(client,'/onboarding/'+s['id'])['outline']['total_minutes']==1320

def test_migration_keeps_legacy_facts_and_is_repeatable(tmp_path,monkeypatch):
    path=tmp_path/'old.db'; old=[sample_state(),sample_state()]
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE goals(id INTEGER PRIMARY KEY AUTOINCREMENT,payload TEXT NOT NULL)')
        for state in old:con.execute('INSERT INTO goals(payload) VALUES (?)',(json.dumps(state),))
    monkeypatch.setenv('PLANNER_DB',str(path))
    for _ in range(2):
        with db.atomic() as con:
            assert len(storage.all_records(con,'study_sets'))==2
            for before in old:
                after=db.goal_read(con,before['goal']['id'])
                for key in ('tasks','checkins','versions','drafts','revision'): assert after[key]==before[key]
                assert len(after['allocations'])==len(before['tasks'])
    assert path.with_name('old.db.before-v2.bak').exists()

def test_local_origin_token_and_spa_guards(client):
    assert client.post('/api/v1/study-sets',json={'name':'x'},headers={'Origin':'https://attacker.example','Idempotency-Key':'key'}).status_code==403
    assert client.post('/api/v1/study-sets',json={'name':'x'},headers={'X-Session-Token':'wrong','Idempotency-Key':'key'}).status_code==403
    assert client.get('/api/v1/not-real').status_code==404
    assert client.get('/sets').status_code==200


def test_archive_and_restore_preserve_goal_facts_versions_and_explicit_reads(client):
    """V2 UI refactoring must not delete facts or let reading A select it over B."""
    first = client.post('/api/demo').json()
    second = client.post('/api/demo').json()
    gid = first['goal']['id']
    before = get(client, f'/goals/{gid}/state')
    group = next(s for s in get(client, '/study-sets') if s['id'] == before['goal']['study_set_id'])
    before_versions = [get(client, f'/goals/{gid}/versions/{v["id"]}') for v in before['versions']]
    for archived in (True, False):
        group = write(client, f'/study-sets/{group["id"]}', dict(
            name=group['name'], archived=archived, expected_revision=group['revision'],
        ), 'PATCH')
        assert group['archived'] is archived
        after=get(client, f'/goals/{gid}/state')
        for field in ('tasks','checkins','versions','allocations','stages'): assert after[field]==before[field]
        assert after['goal']==dict(before['goal'],participates=False)
        assert get(client, '/bootstrap')['state']['goal']['id'] == second['goal']['id']
        assert [get(client, f'/goals/{gid}/versions/{v["id"]}') for v in before['versions']] == before_versions


def test_workspace_deep_links_are_bounded_and_leave_empty_database_empty(client):
    for suffix in ('plan', 'stats', 'notes'):
        response = client.get(f'/sets/example-set_1/{suffix}')
        assert response.status_code == 200
        assert 'text/html' in response.headers['content-type']
    for path in ('/sets/x/delete', '/sets/x/plan/extra', '/api/missing', '/data/planner.db'):
        assert client.get(path).status_code == 404
    not_found = client.get('/unknown-page', headers={'Accept':'text/html'})
    assert not_found.status_code == 404 and 'text/html' in not_found.headers['content-type']
    assert 'application/json' in client.get('/api/missing', headers={'Accept':'text/html'}).headers['content-type']
    assert get(client, '/bootstrap')['state'] is None
    assert get(client, '/study-sets') == []


def test_scoped_legacy_edit_does_not_modify_another_active_goal(client):
    first = client.post('/api/demo').json()
    second = client.post('/api/demo').json()
    gid = first['goal']['id']
    task = next(t for t in first['tasks'] if t['status'] != 'done' and t['date'] >= today().isoformat())
    body = {key: task[key] for key in ('title', 'description', 'date', 'minutes')}
    body['title'] = '在指定学习集内修改任务'
    response = client.patch(f'/api/tasks/{task["id"]}?goal_id={gid}', json=body)
    assert response.status_code == 200
    assert response.json()['goal']['id'] == gid
    assert get(client, f'/goals/{second["goal"]["id"]}/state') == second
    assert get(client, '/bootstrap')['state']['goal']['id'] == second['goal']['id']
    assert len(response.json()['versions']) == len(first['versions']) + 1
    assert client.patch(f'/api/tasks/{task["id"]}?goal_id=missing', json=body).status_code == 404
    assert get(client, f'/goals/{second["goal"]["id"]}/state') == second

def test_adjustment_preserves_completed_history_and_calendar_changes_invalidate(client):
    state=generate(client,session(client));gid=state['goal']['id'];t=state['tasks'][0]
    state=write(client,f'/goals/{gid}/checkins',dict(expected_revision=state['revision'],task_id=t['id'],status='done',actual_minutes=180,difficulty=2))
    before=deepcopy(state['tasks'][0]);fixed=[a for a in state['allocations'] if a['task_id']==t['id']]
    op=write(client,f'/goals/{gid}/proposals',dict(expected_revision=state['revision'],message='每天只有30分钟'),status=202)
    # Completed work today exceeds the new daily budget, so future work moves on.
    result=run(client,op);draft=result['result']['draft']
    assert draft['tasks'][0]==before
    assert [a for a in draft['allocations'] if a['task_id']==t['id']]==fixed
    state=write(client,f'/goals/{gid}/proposals/{draft["id"]}/apply',dict(expected_revision=state['revision']))
    assert state['tasks'][0]==before
    op=write(client,f'/goals/{gid}/proposals',dict(expected_revision=state['revision'],message='继续按30分钟安排'),status=202)
    draft=run(client,op)['result']['draft']
    rev=get(client,'/bootstrap')['calendar_revision']
    write(client,'/calendar/events',dict(title='未来考试',type='exam',date=(today()+timedelta(days=170)).isoformat(),minutes=10,expected_revision=rev),status=201)
    write(client,f'/goals/{gid}/proposals/{draft["id"]}/apply',dict(expected_revision=state['revision']),status=409)

def test_model_tools_for_dynamic_stages_are_read_only_and_bounded(client,monkeypatch):
    from backend import llm
    state=generate(client,session(client));read_names=['read_goal','read_progress','read_remaining_tasks','read_outline','read_calendar']
    candidates=[{k:t[k] for k in ('id','title','description','minutes','phase_id','dependencies','kind')} for t in state['tasks']]
    def call(name,args,n):return {'id':str(n),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}
    replies=iter([{'role':'assistant','tool_calls':[call(name,{},i) for i,name in enumerate(read_names)]},{'role':'assistant','tool_calls':[call('propose_adjustment',dict(tasks=candidates,daily_minutes=30,summary='拆分长任务以适应预算'),6)]}])
    async def chat(*args):return next(replies)
    monkeypatch.setattr(llm,'chat',chat)
    tasks,budget,reason,trace=asyncio.run(llm.adjust_workspace(state,'每天30分钟',[]))
    assert len(tasks)==5 and budget==30 and reason and len(trace)==5
    assert get(client,'/goals/'+state['goal']['id']+'/state')==state
    async def unknown(*args):return {'role':'assistant','tool_calls':[call('apply_plan',{},1)]}
    monkeypatch.setattr(llm,'chat',unknown)
    with pytest.raises(ValueError,match='未知工具'):asyncio.run(llm.adjust_workspace(state,'直接保存',[]))
