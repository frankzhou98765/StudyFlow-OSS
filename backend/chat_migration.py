"""Rebuild reliable legacy chat links without rewriting messages or facts."""
from copy import deepcopy
import hashlib
import json
from . import storage,chat_context

KEY='chat.migration.v1'


def digest(value):return hashlib.sha256(storage.dumps(value).encode()).hexdigest()


def preview(con):
    sessions=storage.all_records(con,'sessions');changes=[];skipped=[]
    for row in con.execute('SELECT payload FROM goals'):
        state=json.loads(row[0]);gid=state['goal']['id'];set_id=state['goal']['study_set_id']
        if chat_context.memory(con,gid):continue
        origin=(state.get('proposal_origin') or {}).get('session_id')
        candidates=[]
        for s in sessions:
            if s['set_id']!=set_id or s['status']=='cancelled':continue
            if chat_context.ambiguous_legacy(s):
                skipped.append(dict(session_id=s['id'],reason='旧目标关联不唯一，保留独立'))
                continue
            if s['id']==origin or chat_context.goal_id(s)==gid:candidates.append(s)
        if not candidates:continue
        source=next((s for s in candidates if s['id']==origin),candidates[-1])
        scoped=next((s for s in reversed(candidates) if chat_context.goal_id(s)==gid),None)
        facts=deepcopy((scoped.get('assistant_facts') or scoped.get('memory',{}).get('facts',{})) if scoped else {})
        facts={k:v for k,v in facts.items() if isinstance(v,dict) and v.get('source')=='user' and v.get('evidence') and v.get('goal_id',gid)==gid}
        for fact in facts.values():
            fact.update(goal_id=gid)
            fact.setdefault('source_session_id',scoped['id'])
        primary=chat_context.root_session(con,source)
        profile=deepcopy(state['goal'].get('summary',{}))
        for k,v in facts.items():
            if k in profile:profile[k]=deepcopy(v['value'])
        value=dict(version=1,goal_id=gid,set_id=set_id,facts=facts,profile=profile,base_profile=deepcopy(state['goal'].get('summary',{})),revision=1,
                   source_ids=scoped.get('research_source_ids',[]) if scoped else [],question_answers=scoped.get('question_answers',{}) if scoped else {},primary_session_id=primary['id'],session_ids=[s['id'] for s in candidates])
        changes.append(dict(key='chat.goal.'+gid,before=None,after=value))
    return dict(version=1,changes=changes,skipped=skipped,source_digest=digest([(s['id'],s['revision']) for s in sessions]))


def apply(con):
    previous=storage.setting(con,KEY,None)
    plan=preview(con)
    if previous and not plan['changes']:return dict(applied=False,already_applied=True,changed=0)
    for change in plan['changes']:storage.set_setting(con,change['key'],change['after'])
    journal=deepcopy(plan)
    journal['changes']=list({c['key']:c for c in [*(previous or {}).get('changes',[]),*plan['changes']]}.values())
    storage.set_setting(con,KEY,journal)
    return dict(applied=True,changed=len(plan['changes']),skipped=plan['skipped'])


def ensure_goal(con,gid):
    if chat_context.memory(con,gid):return
    plan=preview(con);changes=[c for c in plan['changes'] if c['after']['goal_id']==gid]
    if not changes:return
    journal=storage.setting(con,KEY,None) or dict(version=1,changes=[],skipped=plan['skipped'])
    for change in changes:
        storage.set_setting(con,change['key'],change['after'])
    journal['changes']=list({c['key']:c for c in [*journal['changes'],*changes]}.values())
    storage.set_setting(con,KEY,journal)


def rollback(con):
    plan=storage.setting(con,KEY,None)
    if not plan:return dict(restored=0,conflicts=[])
    restored=0;conflicts=[]
    for change in plan['changes']:
        current=storage.setting(con,change['key'],None)
        if current is None:continue
        if digest(current)!=digest(change['after']):conflicts.append(change['key']);continue
        con.execute('DELETE FROM app_settings WHERE key=?',(change['key'],));restored+=1
    if not conflicts:con.execute('DELETE FROM app_settings WHERE key=?',(KEY,))
    return dict(restored=restored,conflicts=conflicts)
