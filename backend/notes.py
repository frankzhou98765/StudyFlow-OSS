"""Editable, scoped learning notes and exact references to immutable sources."""
from copy import deepcopy
import json
from pydantic import Field,field_validator
from fastapi import HTTPException
from . import db,storage,research,workflow
from .contracts import StrictModel,Revision
from .planner import uid


class SourceLink(StrictModel):
    source_id:str
    quote:str=Field(default='',max_length=5000)
    page:int|None=Field(default=None,ge=1,strict=True)
    second:int|None=Field(default=None,ge=0,le=604800,strict=True)
    offset:int|None=Field(default=None,ge=0,le=research.MAX_TEXT,strict=True)


class Passage(StrictModel):
    text:str=Field(min_length=1,max_length=200000)
    refs:list[int]=Field(default_factory=list)

def command_payload(value):
    # Keep the fingerprint of requests sent by clients opened before these fields existed.
    return value.model_dump(exclude={'supplement','passages'}-value.model_fields_set)


class Fields(StrictModel):
    title:str=Field(min_length=1,max_length=200)
    body:str=Field(default='',max_length=200000)
    goal_id:str|None=None
    task_id:str|None=None
    sources:list[SourceLink]=Field(default_factory=list)
    question:str=Field(default='',max_length=2000)
    in_review:bool=False
    supplement:str=Field(default='',max_length=20000)
    passages:list[Passage]=Field(default_factory=list)

    @field_validator('title',mode='before')
    @classmethod
    def trim(cls,value):return value.strip() if isinstance(value,str) else value


class Edit(Fields,Revision):pass


class Archive(Revision):
    archived:bool=Field(strict=True)


def owned(con,set_id,note_id):
    storage.get(con,'study_sets',set_id)
    note=storage.get(con,'learning_notes',note_id)
    if note['set_id']!=set_id:raise HTTPException(404,'笔记不属于当前学习集')
    return note


def view(note,full=True):
    result={k:deepcopy(v) for k,v in note.items() if k!='versions' and (full or k not in ('body','passages','supplement'))}
    result.update(version_count=len(note['versions']),excerpt=note['body'][:180])
    return result


def list_notes(con,set_id,query='',archived=False,offset=0,limit=30,goal_id=None,task_id=None,review_only=False,source_id=None):
    storage.get(con,'study_sets',set_id)
    records=[json.loads(r[0]) for r in con.execute("SELECT payload FROM learning_notes WHERE json_extract(payload,'$.set_id')=?",(set_id,))]
    text=query.strip().casefold()
    counts=dict(active=sum(not n['archived'] for n in records),archived=sum(n['archived'] for n in records),
                review=sum(not n['archived'] and bool(n.get('in_review')) for n in records))
    if review_only:records=[n for n in records if n.get('in_review')]
    if source_id:records=[n for n in records if any(s['source_id']==source_id for s in n['sources'])]
    records=[n for n in records if n['archived']==archived and (not goal_id or n.get('goal_id')==goal_id) and (not task_id or n.get('task_id')==task_id) and (not text or text in ('\n'.join((n['title'],n['body'],n.get('supplement','')))).casefold())]
    records.sort(key=lambda n:(n['updated_at'],n['id']),reverse=True)
    return dict(items=[view(n,False) for n in records[offset:offset+limit]],total=len(records),counts=counts,next_offset=offset+limit if offset+limit<len(records) else None)


def relink_passages(passages,old_sources,new_sources,body):
    """Keep a citation on its original paragraph and anchor when lists are merged or edited."""
    def anchor(link):return tuple(link.get(key) for key in ('source_id','page','second','offset','quote'))
    indexes={anchor(link):i for i,link in enumerate(new_sources)}
    lines=set(body.splitlines())
    result=[]
    for passage in passages:
        if passage['text'] not in lines:continue
        refs=[]
        for i in passage['refs']:
            if not 0<=i<len(old_sources):raise ValueError('段落出处不属于这份笔记')
            index=indexes.get(anchor(old_sources[i]))
            if index is not None and index not in refs:refs.append(index)
        if refs:result.append(dict(text=passage['text'],refs=refs))
    return result


def fields(con,set_id,value):
    data=value.model_dump(exclude={'expected_revision'})
    if data['task_id'] and not data['goal_id']:raise ValueError('关联任务时须指定所属学习目标')
    if data['goal_id']:
        state=db.goal_read(con,data['goal_id'])
        if state['goal']['study_set_id']!=set_id:raise HTTPException(404,'目标不属于当前学习集')
        if data['task_id'] and not any(t['id']==data['task_id'] for t in state['tasks']):raise HTTPException(404,'任务不属于当前目标')
    citations=[];seen=set()
    for link in data['sources']:
        for key in ('second','offset'):
            if link[key] is None:link.pop(key)
        signature=(link['source_id'],link['page'],link['quote'],link.get('second'),link.get('offset'))
        if signature in seen:raise ValueError('同一资料引用重复')
        seen.add(signature);source=research.owned(con,set_id,link['source_id']);content=source['content'];base=0;end=len(content)
        if link['page'] is not None:
            page=next((p for p in source.get('pages',[]) if p['page']==link['page']),None)
            if page is None:raise ValueError('所选资料没有该页的文字记录')
            base=page['start'];end=page['end']
        if 'second' in link:
            if source.get('kind') not in ('video','audio'):raise ValueError('该资料没有音视频时间轴')
            if source.get('cues'):
                cue=next((c for c in source['cues'] if c['second']==link['second']),None)
                if cue is None:raise ValueError('引用时间不属于所选字幕或转写')
                base,end=cue['start'],cue['end']
        quote=link['quote']
        if 'offset' in link:
            point=link['offset']
            if not base<=point<end or (quote and not content.startswith(quote,point,end)):raise ValueError('原文位置与引用不符')
            base=point
        start=content.find(quote,base,end) if quote else -1
        if quote and start<0:raise ValueError('引用文字须与所选资料及页码的原文一致')
        citations.append(dict(**link,title=source['title'],url=source['url'],start=start if quote else None,end=start+len(quote) if quote else None))
    return dict(**data,citations=citations)


def save(con,set_id,value,note_id=None):
    storage.require_active_set(con,set_id)
    note=owned(con,set_id,note_id) if note_id else dict(id=uid(),set_id=set_id,revision=0,created_at=storage.now(),archived=False,versions=[])
    if note_id:
        workflow.revision(note,value.expected_revision)
        if note['archived']:raise HTTPException(409,'请先恢复笔记，再编辑内容')
    data=fields(con,set_id,value)
    if note_id:
        for name in ('question','in_review','supplement'):
            if name not in value.model_fields_set:data[name]=note.get(name,data[name])
    if note_id and 'passages' not in value.model_fields_set:
        data['passages']=relink_passages(note.get('passages',[]),note['sources'],data['sources'],data['body'])
    else:
        data['passages']=relink_passages(data['passages'],data['sources'],data['sources'],data['body'])
    if note_id and all(note.get(k,{'question':'','in_review':False,'supplement':'','passages':[]}.get(k))==v for k,v in data.items()):return view(note)
    note.update(data,revision=note['revision']+1,updated_at=storage.now())
    note['versions'].append({k:deepcopy(v) for k,v in note.items() if k!='versions'})
    storage.put(con,'learning_notes',note);return view(note)


class Recall(Revision):
    answer:str=Field(default='',max_length=10000)
    mastered:bool


class Append(Revision):
    body:str=Field(max_length=200000)
    sources:list[SourceLink]=Field(default_factory=list)
    question:str=Field(default='',max_length=2000)
    in_review:bool=False
    supplement:str=Field(default='',max_length=20000)
    passages:list[Passage]=Field(default_factory=list)


def append(con,set_id,note_id,value):
    note=owned(con,set_id,note_id)
    workflow.revision(note,value.expected_revision)
    links=[SourceLink.model_validate(link) for link in note['sources']]
    for link in value.sources:
        if link not in links:links.append(link)
    body='\n\n'.join(t for t in (note['body'],value.body.strip()) if t)
    if len(body)>200000:raise ValueError('追加后正文将超过 20 万字，请缩小选段')
    supplement='\n\n'.join(t for t in (note.get('supplement',''),value.supplement.strip()) if t)
    if len(supplement)>20000:raise ValueError('追加后个人补充将超过 2 万字')
    passages=note.get('passages',[])+relink_passages([p.model_dump() for p in value.passages],
        [s.model_dump() for s in value.sources],[s.model_dump() for s in links],value.body)
    return save(con,set_id,Edit(title=note['title'],body=body,sources=links,goal_id=note.get('goal_id'),task_id=note.get('task_id'),
        question=note.get('question') or value.question,in_review=bool(note.get('in_review') or value.in_review),
        supplement=supplement,passages=passages,expected_revision=value.expected_revision),note_id)


def recall(con,set_id,note_id,value):
    storage.require_active_set(con,set_id)
    note=owned(con,set_id,note_id)
    workflow.revision(note,value.expected_revision)
    if note['archived']:raise HTTPException(409,'已归档笔记只读')
    note.update(last_review=dict(answer=value.answer,mastered=value.mastered,at=storage.now()),
                in_review=not value.mastered,updated_at=storage.now(),revision=note['revision']+1)
    note['versions'].append({k:deepcopy(v) for k,v in note.items() if k!='versions'})
    storage.put(con,'learning_notes',note)
    return view(note)


def archive(con,set_id,note_id,value):
    storage.require_active_set(con,set_id);note=owned(con,set_id,note_id);workflow.revision(note,value.expected_revision)
    if note['archived']!=value.archived:
        note.update(archived=value.archived,revision=note['revision']+1,updated_at=storage.now())
        note['versions'].append({k:deepcopy(v) for k,v in note.items() if k!='versions'})
        storage.put(con,'learning_notes',note)
    return view(note)
