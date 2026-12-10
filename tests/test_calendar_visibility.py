"""Viewing a saved plan must not require activating or regenerating its schedule."""
from copy import deepcopy
import pytest
from backend import db, scheduling
from test_workspace import client, get, write, generate, session


@pytest.mark.parametrize('source', ['legacy', 'current'])
def test_paused_plan_calendar_matches_saved_allocations_without_changing_facts(client, source):
    state = client.post('/api/demo').json() if source == 'legacy' else generate(client, session(client))
    gid = state['goal']['id']
    write(client, f'/goals/{gid}/participation', dict(expected_revision=state['revision'], participates=False), 'PATCH')
    before = get(client, f'/goals/{gid}/state')
    with db.atomic() as con:
        capacity_before = deepcopy(scheduling.occupied(con))
    start = min(a['date'] for a in before['allocations'])
    end = max(a['date'] for a in before['allocations'])
    path = f'/calendar?start={start}&end={end}&set_id={state["goal"]["study_set_id"]}'
    assert get(client, path)['allocations'] == []
    result = get(client, path + '&include_paused=true')
    tasks = {t['id']: t for t in before['tasks']}
    assert len(result['allocations']) == len(before['allocations'])
    for item, allocation in zip(result['allocations'], before['allocations']):
        assert {key: item[key] for key in allocation} == allocation
        assert item['title'] == tasks[item['task_id']]['title']
        assert item['description'] == tasks[item['task_id']]['description']
        assert item['participates'] is False
    assert get(client, path + '&include_paused=true&events_only=true')['allocations'] == []
    assert get(client, f'/goals/{gid}/state') == before
    with db.atomic() as con:
        assert scheduling.occupied(con) == capacity_before


def test_include_paused_still_respects_study_set_archive_and_date_filters(client):
    first = client.post('/api/demo').json()
    second = client.post('/api/demo').json()
    sid = first['goal']['study_set_id']
    stamp = first['allocations'][0]['date']
    path = f'/calendar?start={stamp}&end={stamp}&include_paused=true'
    result = get(client, path + f'&set_id={sid}')
    expected = [a['id'] for a in first['allocations'] if a['date'] == stamp]
    assert [a['id'] for a in result['allocations']] == expected
    assert all(a['goal_id'] == first['goal']['id'] for a in result['allocations'])
    group = next(s for s in get(client, '/study-sets') if s['id'] == sid)
    write(client, f'/study-sets/{sid}', dict(name=group['name'], archived=True, expected_revision=group['revision']), 'PATCH')
    assert get(client, path + f'&set_id={sid}')['allocations'] == []
    assert all(a['goal_id'] != first['goal']['id'] for a in get(client, path)['allocations'])
    assert get(client, f'/goals/{second["goal"]["id"]}/state')['goal']['participates'] is True
