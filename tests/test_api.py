from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
import asyncio
import json
import pytest
from fastapi.testclient import TestClient
import httpx
from backend.main import app
from backend import db, llm
from backend.planner import today, generate_demo, demo_adjust, validate_proposal

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('PLANNER_DB', str(tmp_path / 'test.db'))
    monkeypatch.setenv('PLANNER_MODE', 'demo')
    monkeypatch.delenv('LLM_API_KEY', raising=False)
    with TestClient(app) as client:
        yield client

def goal(**updates):
    return dict(title='测试 Python 学习', subject='Python 入门', level='零基础',
                start_date=today().isoformat(), end_date=(today() + timedelta(days=27)).isoformat(), daily_minutes=60, **updates)

def get(client):
    response = client.get('/api/state')
    assert response.status_code == 200
    return response.json()

def proposal(client, message='每天只有 30 分钟，内容太难，先复习'):
    response = client.post('/api/adjustments', json={'message': message})
    assert response.status_code == 201, response.text
    return response.json()

def checkin(client, tid, **extra):
    return client.post(f'/api/tasks/{tid}/checkins', json={'status': 'done', 'actual_minutes': 35, 'difficulty': 4, 'note': '循环没理解', **extra})

def test_seed_and_persistence(client):
    state = get(client)
    assert state['mode'] == 'demo'
    assert len(state['tasks']) == 56
    assert sum(t['status'] == 'done' for t in state['tasks']) == 6
    assert get(client)['goal']['id'] == state['goal']['id']
    assert 'drafts' not in state

@pytest.mark.parametrize('budget,days', [(1, 3), (15, 7), (30, 14), (60, 28), (240, 42)])
def test_create_goal_with_budget(client, budget, days):
    data = goal()
    data.update(daily_minutes=budget, end_date=(today() + timedelta(days=days-1)).isoformat())
    response = client.post('/api/goals', json=data)
    assert response.status_code == 201, response.text
    state = response.json()
    assert not state['goal']['is_sample']
    assert len(state['tasks']) == days * 2
    totals = defaultdict(int)
    for task in state['tasks']:
        totals[task['date']] += task['minutes']
    assert set(totals.values()) == {60}  # Same sample work, including at a one-minute reference.
    assert len(state['versions']) == 1

@pytest.mark.parametrize('field,value', [('daily_minutes', 0), ('daily_minutes', 1441), ('end_date', '2020-01-01'), ('start_date','bad-date'), ('title','')])
def test_invalid_goal_does_not_replace_state(client, field, value):
    before = get(client)
    data = goal()
    data[field] = value
    assert client.post('/api/goals', json=data).status_code == 422
    assert get(client) == before

def test_demo_subject_is_explicit(client):
    data = goal()
    data['subject'] = '高等数学'
    response = client.post('/api/goals', json=data)
    assert response.status_code == 422
    assert '仅支持 Python' in response.json()['detail']

def test_checkin_updates_instead_of_double_counting(client):
    state = get(client)
    tid = state['tasks'][6]['id']
    assert checkin(client, tid).status_code == 200
    assert checkin(client, tid, actual_minutes=50).status_code == 200
    state = get(client)
    task = next(t for t in state['tasks'] if t['id'] == tid)
    assert task['status'] == 'done' and task['actual_minutes'] == 50
    assert len([c for c in state['checkins'] if c['task_id'] == tid]) == 2
    assert client.post('/api/tasks/missing/checkins', json={'status':'done','actual_minutes':1,'difficulty':1}).status_code == 404

def test_draft_requires_confirmation_and_preserves_history(client):
    before = get(client)
    draft = proposal(client)
    assert get(client) == before
    assert draft['daily_minutes'] == 30 and draft['changes']
    response = client.post(f"/api/adjustments/{draft['id']}/apply")
    assert response.status_code == 200, response.text
    after = response.json()
    assert after['goal']['daily_minutes'] == 30
    assert len(after['versions']) == 2
    old_done = [t for t in before['tasks'] if t['status'] == 'done']
    assert [t for t in after['tasks'] if t['status'] == 'done'] == old_done
    assert set(t['id'] for t in before['tasks']) <= set(t['id'] for t in after['tasks'])
    assert any(t['kind'] == 'review' for t in after['tasks'])
    totals = defaultdict(int)
    for t in after['tasks']:
        if t['date'] >= today().isoformat():
            totals[t['date']] += t['minutes']
    assert max(totals.values()) > 30
    assert {t['id']:t['minutes'] for t in before['tasks']}=={t['id']:t['minutes'] for t in after['tasks'] if t['id'] in {old['id'] for old in before['tasks']}}
    assert client.post(f"/api/adjustments/{draft['id']}/apply").status_code == 409

def test_stale_draft_rejected_after_checkin(client):
    state = get(client)
    draft = proposal(client)
    assert checkin(client, state['tasks'][6]['id']).status_code == 200
    assert client.post(f"/api/adjustments/{draft['id']}/apply").status_code == 409

def test_draft_for_previous_goal_cannot_be_applied(client):
    draft = proposal(client)
    assert client.post('/api/goals', json=goal()).status_code == 201
    assert client.post(f"/api/adjustments/{draft['id']}/apply").status_code == 404

def test_edit_accepts_over_reference_and_keeps_versions(client):
    state = get(client)
    done, pending = state['tasks'][0], state['tasks'][6]
    payload = {k: pending[k] for k in ('title', 'description', 'date', 'minutes')}
    payload['minutes'] = 60
    changed=client.patch(f"/api/tasks/{pending['id']}", json=payload)
    assert changed.status_code==200 and next(t for t in changed.json()['tasks'] if t['id']==pending['id'])['minutes']==60
    payload['minutes'] = pending['minutes']
    payload['title'] = '更新后的任务标题'
    assert client.patch(f"/api/tasks/{done['id']}", json=payload).status_code == 409
    result = client.patch(f"/api/tasks/{pending['id']}", json=payload)
    assert result.status_code == 200
    assert len(result.json()['versions']) == 3

def test_invalid_adjustment_and_export(client, monkeypatch):
    monkeypatch.setenv('LLM_API_KEY','secret-for-test-only')
    assert client.post('/api/adjustments', json={'message':'每天 0 分钟'}).status_code == 422
    exported = client.get('/api/export')
    assert exported.status_code == 200
    assert 'attachment' in exported.headers['content-disposition']
    assert 'secret-for-test-only' not in exported.text
    assert 'drafts' not in exported.json()

def test_llm_form_shares_content_protocol_and_changing_dates_cannot_reuse_a_receipt(client, monkeypatch):
    from content_model import Model
    monkeypatch.setenv('PLANNER_MODE','llm');monkeypatch.setenv('LLM_API_KEY','offline')
    m=Model();monkeypatch.setattr(llm,'stream_chat',m)
    before=get(client);headers={'Idempotency-Key':'form-retry'};value=goal()
    response=client.post('/api/goals',json=value,headers=headers);assert response.status_code==201,response.text
    state=response.json();calls=len(m.calls)
    assert all(state['goal'][k]==value[k] for k in ('title','subject','level','start_date','end_date','daily_minutes')) and len(state['tasks'])==28
    assert all(t['minutes']==value['daily_minutes'] and t.get('estimate_known',True) and t['completion_standard'] for t in state['tasks']) and state['learning_proposal']['granularity']=='day'
    assert m.calls[0][1][0]['function']['name']=='submit_learning_content'
    assert all(not tools and '完成标准' in messages[0]['content'] for messages,tools in m.calls[1:])
    assert client.post('/api/goals',json=value,headers=headers).json()['goal']['id']==state['goal']['id'] and calls==len(m.calls)
    assert client.post('/api/goals',json={**value,'title':'另一份计划'},headers=headers).status_code==409
    with db.atomic() as con:assert db.goal_read(con,before['goal']['id'])['tasks']==before['tasks']

def test_real_agent_reads_context_and_proposes(client, monkeypatch):
    state = db.read()
    tasks, budget, summary = demo_adjust(state, '每天 30 分钟')
    pending = [t for t in tasks if t['status'] != 'done']
    responses = [
        {'role':'assistant','content':None,'tool_calls':[{'id':str(i),'type':'function','function':{'name':name,'arguments':'{}'}} for i,name in enumerate(['read_goal','read_progress','read_remaining_tasks'])]},
        {'role':'assistant','content':None,'tool_calls':[{'id':'proposal','type':'function','function':{'name':'propose_adjustment','arguments':json.dumps({'tasks':pending,'daily_minutes':budget,'summary':summary})}}]}
    ]
    async def fake(messages, tools=None, **kwargs):
        assert len(tools) == 4
        return responses.pop(0)
    monkeypatch.setenv('PLANNER_MODE','llm')
    monkeypatch.setattr(llm, 'chat', fake)
    draft = proposal(client, '每天 30 分钟')
    assert len(draft['trace']) == 4
    assert client.post(f"/api/adjustments/{draft['id']}/apply").status_code == 200

def test_agent_loop_is_bounded(client, monkeypatch):
    calls = []
    async def fake(messages, tools=None, **kwargs):
        calls.append(1)
        return {'role':'assistant','content':None,'tool_calls':[{'id':'x','type':'function','function':{'name':'read_goal','arguments':'{}'}}]}
    monkeypatch.setenv('PLANNER_MODE','llm')
    monkeypatch.setattr(llm, 'chat', fake)
    assert client.post('/api/adjustments',json={'message':'请调整'}).status_code == 422
    assert len(calls) == 6

def test_upstream_failure_does_not_modify_plan(client, monkeypatch):
    monkeypatch.setenv('PLANNER_MODE','llm')
    before = get(client)
    async def fake(messages, tools=None, **kwargs):
        raise httpx.ConnectError('test')
    monkeypatch.setattr(llm, 'chat', fake)
    assert client.post('/api/adjustments',json={'message':'请调整'}).status_code == 502
    assert get(client) == before

def test_missing_real_key_is_actionable(client, monkeypatch):
    monkeypatch.setenv('PLANNER_MODE','llm')
    response = client.post('/api/goals',json=goal())
    assert response.status_code == 422
    assert 'LLM_API_KEY' in response.json()['detail']

def test_completed_future_work_does_not_overbook_adjustment(client):
    state = db.read()
    state['tasks'][10]['status'] = 'done'
    tasks, budget, _ = demo_adjust(state, '每天 30 分钟')
    validate_proposal(state, tasks, budget)

def test_proposal_cannot_drop_tasks_or_change_completed_records(client):
    state = db.read()
    tasks, budget, _ = demo_adjust(state, '每天 60 分钟')
    broken = deepcopy(tasks)
    broken[0]['title'] = '覆盖历史'
    with pytest.raises(ValueError, match='已完成'):
        validate_proposal(state, broken, budget)
    with pytest.raises(ValueError, match='丢弃'):
        validate_proposal(state, tasks[:-1], budget)

def test_http_adapter_protocol(client, monkeypatch):
    monkeypatch.setenv('LLM_API_KEY', 'mock-key')
    monkeypatch.setenv('LLM_BASE_URL', 'https://model.example.test/v1/')
    monkeypatch.setenv('LLM_MODEL', 'test-model')
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={'choices':[{'message':{'role':'assistant','content':'{}'}}]})
    original_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    assert asyncio.run(llm.chat([{'role':'user','content':'test'}]))['content'] == '{}'
    request = requests[0]
    assert str(request.url) == 'https://model.example.test/v1/chat/completions'
    assert request.headers['Authorization'] == 'Bearer mock-key'
    assert 'response_format' not in json.loads(request.content)
    assert json.loads(request.content)['model'] == 'test-model'
