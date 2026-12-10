"""Explicit goal API; mutation receipts and business state share a transaction."""
from copy import deepcopy
import json
import re
import secrets
from typing import Literal
from fastapi import APIRouter, Request, HTTPException, Query, WebSocket
from fastapi.responses import Response,JSONResponse
from datetime import date,timedelta
from . import db, storage, workflow as flow, scheduling, study_sets as sets_service, focus, rhythm, reminders, calendar_export, requirements, routes, llm, dialogue, planning_scope
from .contracts import ReminderInput, ReminderEdit, ReminderSettings, ReminderClaim, ReminderAction, ChatMessage, ChatRetry, ConversationInput
from .contracts import (SetInput, SetEdit, SessionInput, Message, SummaryUpdate, OutlineRequest, OutlineEdit, Confirmation, Revision, EventInput, AllocationEdit, ProposalInput, Checkin, TaskEdit, Budget, Participation, FocusStart, FocusAction, FocusReview)
from .planner import today, uid, snapshot
from .llm import mode
from . import chat_images,research,voice
from . import focus_statistics
from .contracts import TimerPreference, TimerPreset
from . import semantic_review
from . import local_revisions
from . import feedback_adjustments
from . import version_restore, version_switch
from . import notes, note_materials, note_organize, note_video
from . import source_imports, source_uploads, study_set_deletion
from . import learning_proposals
from . import calendar_times
from . import plan_directory
from . import plan_queries,planning_ranges,mutation_receipts
from . import shared_budgets
from . import conversation_history, question_options
from .contracts import ConversationGoal

router=APIRouter(prefix='/api/v1')
TOKEN=secrets.token_urlsafe(32)
from .accounts import verify_write

@router.get('/calendar/time-preferences')
def calendar_time_preferences(request:Request):
    with db.atomic() as con:return response(calendar_times.preference_form(con),request)

@router.patch('/calendar/time-preferences')
def save_calendar_time_preferences(value:calendar_times.PreferenceEdit,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:calendar_times.save_preferences(con,value))

@router.post('/calendar/times/preview')
def preview_calendar_times(value:calendar_times.Request,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:calendar_times.preview(con,value))

@router.get('/calendar/times/preview')
def read_calendar_time_preview(start:date,end:date,request:Request,set_id:str|None=None):
    if start<today() or end<start:raise ValueError('请选择今天起的有效日期范围')
    with db.atomic(read_only=True) as con:
        current=calendar_times.preferences(con)
        result=None
        if current['preferences']['windows']:
            value=calendar_times.Request(start=start,end=end,set_id=set_id,preferences=current['preferences'])
            result=calendar_times.preview(con,value)
        return response({**current,'preview':result},request)

@router.post('/goals/{gid}/allocations/{aid}/schedule')
def schedule_allocation(gid:str,aid:str,value:Revision,request:Request):
    return write(request,value.model_dump(),lambda con:calendar_times.retry_allocation(con,gid,aid,value.expected_revision))

@router.post('/calendar/times/apply')
def apply_calendar_times(value:calendar_times.Apply,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:calendar_times.apply(con,value))

@router.get('/onboarding/{sid}/learning-proposals/{pid}/preview')
def preview_learning_proposal(sid:str,pid:str,request:Request):
    with db.atomic() as con:return response(learning_proposals.preview(con,sid,pid),request)

@router.post('/onboarding/{sid}/learning-proposals/{pid}/review')
def review_learning_proposal(sid:str,pid:str,value:Revision,request:Request):
    from . import draft_review
    return write(request,value.model_dump(),lambda con:operation_view(draft_review.start(con,sid,pid,value)))

@router.post('/onboarding/{sid}/learning-proposals/{pid}/continue')
def continue_partial_plan(sid:str,pid:str,value:Revision,request:Request):
    from . import partial_plans
    return write(request,value.model_dump(),lambda con:partial_plans.continue_saved(con,sid,pid,value))

@router.patch('/onboarding/{sid}/learning-proposals/{pid}')
def edit_learning_proposal(sid:str,pid:str,value:learning_proposals.Edit,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:learning_proposals.edit(con,sid,pid,value))

@router.post('/onboarding/{sid}/learning-proposals/{pid}/publish')
def publish_learning_proposal(sid:str,pid:str,value:learning_proposals.Publish,request:Request):
    return write(request,value.model_dump(),lambda con:learning_proposals.publish(con,sid,pid,value))

@router.post('/goals/{gid}/schedule-preview')
def schedule_preview(gid:str,value:planning_ranges.Request,request:Request):
    with db.atomic() as con:
        state=db.goal_read(con,gid);flow.revision(state,value.expected_revision);storage.require_active_set(con,state['goal']['study_set_id'])
        _,scope=planning_ranges.resolve(state,value)
        return response(scope,request)

@router.post('/goals/{gid}/schedule')
def schedule_goal(gid:str,value:planning_ranges.Request,request:Request):
    return write(request,value.model_dump(mode='json',exclude={'model_selection'} if value.model_selection is None else set()),lambda con:planning_ranges.prepare(con,gid,value))

@router.post('/goals/{gid}/next-week')
def next_learning_week(gid:str,value:learning_proposals.Next,request:Request):
    return write(request,value.model_dump(mode='json',exclude={'model_selection'} if value.model_selection is None else set()),lambda con:learning_proposals.next_window(con,gid,value))


@router.get('/study-sets/{sid}/notes')
def read_notes(sid:str,request:Request,q:str=Query(default='',max_length=200),archived:bool=False,offset:int=Query(default=0,ge=0),limit:int=Query(default=30,ge=1,le=100),goal_id:str|None=None,task_id:str|None=None,review_only:bool=False,source_id:str|None=None):
    with db.atomic() as con:return response(notes.list_notes(con,sid,q,archived,offset,limit,goal_id,task_id,review_only,source_id),request)


@router.get('/study-sets/{sid}/notes/{nid}')
def read_note(sid:str,nid:str,request:Request):
    with db.atomic() as con:return response(notes.view(notes.owned(con,sid,nid)),request)


@router.get('/study-sets/{sid}/notes/{nid}/history')
def note_history(sid:str,nid:str,request:Request):
    with db.atomic() as con:return response(notes.owned(con,sid,nid)['versions'],request)


@router.post('/study-sets/{sid}/notes/{nid}/review')
def review_note(sid:str,nid:str,value:notes.Recall,request:Request):
    return write(request,value.model_dump(),lambda con:notes.recall(con,sid,nid,value))


@router.post('/study-sets/{sid}/notes/{nid}/append')
def append_note(sid:str,nid:str,value:notes.Append,request:Request):
    return write(request,notes.command_payload(value),lambda con:notes.append(con,sid,nid,value))


@router.post('/study-sets/{sid}/note-organization',status_code=202)
def organize_note(sid:str,value:note_organize.Draft,request:Request):
    return write(request,value.model_dump(),lambda con:operation_view(note_organize.enqueue(con,sid,value)))


@router.post('/study-sets/{sid}/note-materials/chat',status_code=201)
def note_from_chat(sid:str,value:note_materials.Messages,request:Request):
    return write(request,value.model_dump(),lambda con:note_materials.from_chat(con,sid,value))


@router.post('/study-sets/{sid}/note-materials/media',status_code=201)
def note_from_media(sid:str,value:note_materials.Media,request:Request):
    return write(request,value.model_dump(),lambda con:note_materials.from_media(con,sid,value))


@router.post('/study-sets/{sid}/note-transcription')
async def transcribe_note(sid:str,value:note_materials.SpeechChunk,request:Request):
    verify_write(request,TOKEN)
    with db.atomic(read_only=True) as con:storage.require_active_set(con,sid)
    return response(await note_materials.transcribe_chunk(value),request)


@router.post('/study-sets/{sid}/note-video-lookup')
async def note_video_lookup(sid:str,value:note_video.VideoLink,request:Request):
    verify_write(request,TOKEN)
    with db.atomic(read_only=True) as con:storage.require_active_set(con,sid)
    from . import account_management
    if account_management.is_guest():return response(dict(url=note_materials.bili_url(value.url,value.part),title='',parts=[],cues=[],notice='游客可粘贴字幕或上传本地片段。'),request)
    return response(await note_video.lookup(value),request)


@router.get('/study-sets/{sid}/note-materials/{mid}')
def read_note_material(sid:str,mid:str,request:Request):
    with db.atomic(read_only=True) as con:return response(note_materials.excerpt(con,sid,mid),request)


@router.get('/study-sets/{sid}/note-materials/{mid}/original')
def note_original(sid:str,mid:str,request:Request):
    with db.atomic(read_only=True) as con:return note_materials.original(con,sid,mid,request.headers.get('range'))


@router.post('/study-sets/{sid}/notes',status_code=201)
def create_note(sid:str,value:notes.Fields,request:Request):
    return write(request,notes.command_payload(value),lambda con:notes.save(con,sid,value))


@router.patch('/study-sets/{sid}/notes/{nid}')
def edit_note(sid:str,nid:str,value:notes.Edit,request:Request):
    return write(request,notes.command_payload(value),lambda con:notes.save(con,sid,value,nid))


@router.post('/study-sets/{sid}/notes/{nid}/archive')
def archive_note(sid:str,nid:str,value:notes.Archive,request:Request):
    return write(request,value.model_dump(),lambda con:notes.archive(con,sid,nid,value))

@router.get('/research-status')
def research_status(request:Request):return response(research.configuration(),request)

@router.get('/runtime')
def runtime_status(request:Request):
    from .observability import report
    return response(report(),request)

@router.get('/workspace/export')
def export_workspace():
    from .workspace_export import export
    return Response(export(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="zhixu-learning-data.zip"','Cache-Control':'no-store'})

@router.get('/diagnostics/export')
def export_diagnostics():
    from .observability import report
    return JSONResponse(dict(format='zhixu-diagnostics',version=1,schema_version=storage.SCHEMA_VERSION,mode=mode(),runtime=report()),headers={'Content-Disposition':'attachment; filename="zhixu-diagnostics.json"','Cache-Control':'no-store'})


@router.post('/study-sets/{sid}/source-imports',status_code=202)
def import_source(sid:str,value:research.SourceInput,request:Request):
    return write(request,value.model_dump(),lambda con:operation_view(source_imports.create(con,sid,value)))


@router.post('/study-sets/{sid}/source-imports/upload',status_code=202)
async def upload_source(sid:str,request:Request):
    write_key(request)
    with db.atomic(read_only=True) as con:
        storage.require_active_set(con,sid)
    async with source_uploads.receive(request) as upload:
        created = False

        def enqueue(con):
            nonlocal created
            job = source_imports.create(con,sid,upload.fields,upload.record)
            created = True
            return operation_view(job)

        fingerprint = dict(fields=upload.fields.model_dump(),sha256=upload.record['sha256'])
        result = write(request,fingerprint,enqueue)
        upload.registered = created
        return result


@router.get('/study-sets/{sid}/source-imports')
def imports_for_set(sid:str,request:Request,offset:int=Query(default=0,ge=0),limit:int=Query(default=30,ge=1,le=100)):
    import json
    with db.atomic() as con:
        storage.get(con,'study_sets',sid)
        where="json_extract(payload,'$.kind')='source_import' AND json_extract(payload,'$.entity')=?"
        total=con.execute('SELECT COUNT(*) FROM operations WHERE '+where,(sid,)).fetchone()[0]
        # Never load previous uploaded files into memory just to list their status.
        records=[json.loads(r[0]) for r in con.execute("SELECT json_remove(payload,'$.checkpoint','$.model_trace') FROM operations WHERE "+where+" ORDER BY CASE WHEN json_extract(payload,'$.status') IN ('queued','running') THEN 0 ELSE 1 END,rowid DESC LIMIT ? OFFSET ?",(sid,limit,offset))]
        return response(dict(items=[operation_view(o) for o in records],total=total,next_offset=offset+limit if offset+limit<total else None),request)


@router.post('/study-sets/{sid}/source-imports/{oid}/cancel')
def cancel_source_import(sid:str,oid:str,value:Revision,request:Request):
    return write(request,value.model_dump(),lambda con:operation_view(source_imports.action(con,sid,oid,value.expected_revision)))


@router.post('/study-sets/{sid}/source-imports/{oid}/retry')
def retry_source_import(sid:str,oid:str,value:Revision,request:Request):
    return write(request,value.model_dump(),lambda con:operation_view(source_imports.action(con,sid,oid,value.expected_revision,True)))

@router.get('/study-sets/{sid}/sources')
def read_sources(sid:str,request:Request):
    with db.atomic() as con:return response(research.list_sources(con,sid),request)

@router.get('/study-sets/{sid}/sources/{source_id}')
def read_source(sid:str,source_id:str,request:Request,offset:int=Query(default=0,ge=0)):
    with db.atomic() as con:
        item=research.owned(con,sid,source_id);end=offset+20000
        return response(dict(source=research.view(item),content=item['content'][offset:end],offset=offset,next_offset=end if end<len(item['content']) else None),request)

@router.post('/study-sets/{sid}/sources',status_code=201)
def add_source(sid:str,value:research.SourceInput,request:Request):
    verify_write(request,TOKEN)
    with db.atomic() as con:storage.require_active_set(con,sid)
    fields=research.prepare_material(value) # Parse files outside the database transaction.
    return write(request,value.model_dump(),lambda con:research.view(research.save(con,sid,**fields)))


from . import personal_models
from .contracts import PersonalModelKey, ModelKeyVersion

@router.get('/personal-models')
def personal_model_catalog(request:Request):
    return response(personal_models.catalog(),request)

@router.put('/personal-models/{provider}')
async def save_personal_model(provider:str,value:PersonalModelKey,request:Request):
    verify_write(request,TOKEN)
    return response(await personal_models.update(provider,value.api_key,value.revision),request)

@router.delete('/personal-models/{provider}')
def remove_personal_model(provider:str,value:ModelKeyVersion,request:Request):
    verify_write(request,TOKEN)
    return response(personal_models.remove(provider,value.revision),request)

@router.get('/model-status')
def model_status(request:Request):
    return response(llm.configuration(), request)


@router.get('/study-sets/{sid}/routes')
def route_drafts(sid:str, request:Request, profile_id:str|None=None):
    with db.atomic() as con:
        storage.get(con, 'study_sets', sid)
        items = [routes.view(con, item) for item in storage.all_records(con, 'route_drafts')
                 if item['set_id'] == sid and (not profile_id or item['profile_id'] == profile_id)]
        return response(sorted(items, key=lambda item:item['updated_at'], reverse=True), request)


@router.post('/study-sets/{sid}/requirements/{pid}/routes', status_code=202)
def generate_route(sid:str, pid:str, value:routes.GenerateRoute, request:Request):
    return write(request, value.model_dump(), lambda con:routes.create(con, sid, pid, value))


@router.post('/study-sets/{sid}/requirements/{pid}/routes/manual', status_code=201)
def manual_route(sid:str, pid:str, value:routes.ManualRoute, request:Request):
    return write(request, value.model_dump(), lambda con:routes.create(con, sid, pid, value, True))


@router.get('/study-sets/{sid}/routes/{rid}')
def read_route(sid:str, rid:str, request:Request):
    with db.atomic() as con: return response(routes.view(con, routes.owned(con, sid, rid)), request)


@router.patch('/study-sets/{sid}/routes/{rid}')
def edit_route(sid:str, rid:str, value:routes.EditRoute, request:Request):
    return write(request, value.model_dump(), lambda con:routes.save(con, sid, rid, value))


@router.post('/study-sets/{sid}/routes/{rid}/confirm')
def confirm_route(sid:str, rid:str, value:routes.ConfirmRoute, request:Request):
    return write(request, value.model_dump(), lambda con:routes.confirm(con, sid, rid, value))


@router.post('/study-sets/{sid}/routes/{rid}/generate', status_code=202)
def retry_route(sid:str, rid:str, value:Revision, request:Request):
    return write(request, value.model_dump(), lambda con:routes.retry(con, sid, rid, value))

def response(data, request):
    envelope=dict(data=data,meta=dict(request_id=request.headers.get('x-request-id',uid()),mode=mode(),schema_version=storage.SCHEMA_VERSION,server_time=storage.now()))
    if isinstance(data,mutation_receipts.JSONDocument) or isinstance(data,mutation_receipts.JSONLedger) and hasattr(data,'raw'):
        from pydantic_core import to_json
        if any(token in data.raw for token in (b'NaN',b'Infinity')):
            import json
            envelope['data']=json.loads(data.raw)
            return JSONResponse(envelope,status_code=getattr(request.scope.get('route'),'status_code',None) or 200)
        return Response(b'{"data":'+data.raw+b',"meta":'+to_json(envelope['meta'])+b'}',status_code=getattr(request.scope.get('route'),'status_code',None) or 200,media_type='application/json')
    if isinstance(data,dict) and all(k in data for k in ('goal','tasks','checkins','versions')):
        # Full ledgers are already JSON-compatible. Avoid FastAPI recursively
        # reconstructing the same 50k-record tree before JSONResponse encodes it.
        status=getattr(request.scope.get('route'),'status_code',None) or 200
        if isinstance(data,mutation_receipts.JSONLedger):
            from pydantic_core import to_json
            try:encoded=to_json(envelope,inf_nan_mode='constants')
            except (ValueError,UnicodeError):return JSONResponse(envelope,status_code=status)
            # Preserve JSONResponse's rejection of non-finite values. A token
            # inside a string only takes the conservative original slow path.
            if not any(token in encoded for token in (b'NaN',b'Infinity')):
                return Response(encoded,status_code=status,media_type='application/json')
        return JSONResponse(envelope,status_code=status)
    return envelope


@router.get('/study-sets/{sid}/requirements')
def requirement_profiles(sid:str, request:Request):
    with db.atomic() as con:
        storage.get(con, 'study_sets', sid)
        items = [requirements.view(p) for p in storage.all_records(con, 'requirement_profiles') if p['set_id'] == sid]
        return response(sorted(items, key=lambda p:p['updated_at'], reverse=True), request)


@router.post('/study-sets/{sid}/requirements', status_code=201)
def create_requirements(sid:str, value:requirements.ProfileFields, request:Request):
    return write(request, value.model_dump(mode='json'), lambda con:requirements.create(con, sid, value))


@router.get('/study-sets/{sid}/requirements/{pid}')
def read_requirements(sid:str, pid:str, request:Request):
    with db.atomic() as con: return response(requirements.view(requirements.owned(con, sid, pid)), request)


@router.patch('/study-sets/{sid}/requirements/{pid}')
def edit_requirements(sid:str, pid:str, value:requirements.ProfileEdit, request:Request):
    return write(request, value.model_dump(mode='json'), lambda con:requirements.save(con, sid, pid, value))


@router.post('/study-sets/{sid}/requirements/{pid}/extract')
def extract_requirements(sid:str, pid:str, value:Revision, request:Request):
    return write(request, value.model_dump(), lambda con:requirements.extract(con, sid, pid, value))


@router.post('/study-sets/{sid}/requirements/{pid}/confirm')
def confirm_requirements(sid:str, pid:str, value:requirements.ProfileConfirmation, request:Request):
    return write(request, value.model_dump(), lambda con:requirements.confirm(con, sid, pid, value))

def write_key(request):
    verify_write(request,TOKEN)
    key=request.headers.get('idempotency-key')
    if not key or len(key)>120: raise HTTPException(422,'写操作需要有效 Idempotency-Key')
    return key

def write(request, body, action, *, replay=None):
    key=write_key(request)
    scope=request.url.path
    if request.method=='DELETE':scope='DELETE '+scope
    receipt_id=flow.digest([scope,key]); fingerprint=flow.digest(body)
    with db.atomic() as con:
        row=con.execute('SELECT payload FROM receipts WHERE id=?',(receipt_id,)).fetchone()
        if row:
            import json
            receipt=json.loads(row[0])
            if receipt['input_hash']!=fingerprint: raise HTTPException(409,'相同幂等键对应不同内容')
            if receipt.get('removed'):raise HTTPException(404,'记录不存在')
            return response(replay(con) if replay else mutation_receipts.result(receipt),request)
        result=action(con)
        storage.put(con,'receipts',mutation_receipts.encode(dict(id=receipt_id,input_hash=fingerprint,result=result,created_at=storage.now())))
        return response(result,request)

def public(state,*,copy=True):
    from .main import public_state
    projected=public_state(state,copy=copy)
    return projected if copy else mutation_receipts.JSONLedger(projected)

@router.get('/bootstrap')
def bootstrap(request:Request,include_state:bool=True):
    with db.atomic() as con:
        active=storage.setting(con,'active_goal_id')
        state=public(db.goal_read(con,active)) if active and include_state else None
        header=con.execute('SELECT public_id,study_set_id FROM goals WHERE public_id=?',(active,)).fetchone() if active else None
        from .accounts import csrf_token
        return response(dict(state=state,active_goal=dict(id=header[0],study_set_id=header[1]) if header else None,mode=mode(),token=csrf_token(request,TOKEN),today=today().isoformat(),daily_budget=storage.setting(con,'daily_budget'),calendar_revision=storage.setting(con,'calendar_revision')),request)


@router.get('/focus')
def active_focus(request:Request):
    with db.atomic() as con:
        at=focus.clock()
        return response(dict(session=focus.active(con,at),server_time=at.isoformat()),request)


@router.get('/reminders')
def list_reminders(request:Request):
    with db.atomic() as con: return response(reminders.listing(con),request)


@router.get('/reminder-sources')
def reminder_sources(request:Request):
    with db.atomic() as con:
        day=reminders.clock().astimezone(focus.BEIJING).date().isoformat()
        items=[s for s in reminders.sources(con) if s['date']>=day]
        return response(sorted(items,key=lambda s:(s['date'],s.get('start_time') or '',s['source_id'])),request)


@router.post('/reminders',status_code=201)
def create_reminder(value:ReminderInput,request:Request):
    return write(request,value.model_dump(),lambda con:reminders.save(con,value))


@router.patch('/reminders/{rid}')
def edit_reminder(rid:str,value:ReminderEdit,request:Request):
    return write(request,value.model_dump(),lambda con:reminders.save(con,value,rid))


@router.post('/reminders/{rid}/cancel')
def cancel_reminder(rid:str,value:Revision,request:Request):
    return write(request,value.model_dump(),lambda con:reminders.cancel(con,rid,value))


@router.patch('/reminder-settings')
def reminder_settings(value:ReminderSettings,request:Request):
    return write(request,value.model_dump(),lambda con:reminders.save_settings(con,value))


@router.post('/reminder-deliveries/claim')
def claim_reminder(value:ReminderClaim,request:Request):
    # Repeat-safe heartbeat: same owner renews the same lease. No empty polling receipts.
    verify_write(request,TOKEN)
    with db.atomic() as con: return response(reminders.claim(con,value.client_id),request)


@router.get('/reminder-deliveries/pending')
def pending_reminder(request:Request,client_id:str=Query(min_length=8,max_length=100)):
    with db.atomic() as con: return response(reminders.pending(con,client_id),request)


@router.post('/reminder-deliveries/{did}/actions')
def reminder_action(did:str,value:ReminderAction,request:Request):
    return write(request,value.model_dump(),lambda con:reminders.act(con,did,value))


@router.get('/calendar/export')
def export_calendar(start:date,end:date,set_id:str|None=None,include_tasks:bool=True,include_exams:bool=True,include_blocks:bool=True,alarm_minutes:int=Query(default=10,ge=-1,le=10080)):
    with db.atomic() as con:
        content,count=calendar_export.export(con,start,end,set_id,include_tasks,include_exams,include_blocks,alarm_minutes)
        return Response(content,media_type='text/calendar; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="zhixu-{start.isoformat()}.ics"','X-Event-Count':str(count),'Cache-Control':'no-store'})


@router.get('/learning-rhythm')
def learning_rhythm(request:Request,set_id:str|None=None):
    with db.atomic() as con:
        return response(rhythm.overview(con,set_id),request)


@router.get('/focus/preferences')
def focus_preferences(request:Request):
    with db.atomic(read_only=True) as con:
        return response(focus.preferences(con),request)


@router.patch('/focus/preferences')
def save_focus_preferences(value:TimerPreference,request:Request):
    return write(request,value.model_dump(),lambda con:focus.save_preferences(con,value))


@router.post('/focus/presets',status_code=201)
def create_focus_preset(value:TimerPreset,request:Request):
    return write(request,value.model_dump(),lambda con:focus.create_preset(con,value))


@router.post('/focus',status_code=201)
def start_focus(value:FocusStart,request:Request):
    return write(request,value.model_dump(),lambda con:focus.start(con,value))


@router.post('/focus/{sid}/actions')
def focus_action(sid:str,value:FocusAction,request:Request):
    return write(request,value.model_dump(),lambda con:focus.act(con,sid,value))


@router.post('/focus/{sid}/review')
def review_focus(sid:str,value:FocusReview,request:Request,compact:bool=False):
    body={**value.model_dump(),**({'response_view':'overview'} if compact else {})}
    return write(request,body,lambda con:focus.review(con,sid,value,compact=compact))


@router.get('/goals/{gid}/focus-summary')
def focus_summary(gid:str,request:Request):
    with db.atomic() as con:
        return response(focus.summary(con,gid),request)


@router.get('/goals/{gid}/focus-statistics')
def goal_focus_statistics(gid:str,request:Request):
    with db.atomic(read_only=True) as con:
        return response(focus_statistics.read(con,gid),request)


@router.patch('/goals/{gid}/focus-statistics')
def save_focus_statistics_start(gid:str,value:focus_statistics.StartDate,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:focus_statistics.save_start(con,gid,value))

@router.get('/study-sets')
def study_sets(request:Request, http_response:Response, q:str='', sort:Literal['recent','created','name']='recent', archived:bool|None=None):
    with db.atomic() as con:
        http_response.headers['X-Directory-Revision']=plan_directory.revision(con)
        summaries=plan_queries.goal_summaries(con)
        groups=storage.all_records(con,'study_sets')
        if archived is not False:groups.extend(study_set_deletion.pending_sets(con))
        items=[plan_queries.set_view(s,summaries) for s in groups if archived is None or s['archived']==archived]
        query=q.strip().casefold()
        items=[s for s in items if query in f"{s['name']} {s.get('description','')} {s['subject']}".casefold()]
        if sort=='name': items.sort(key=lambda s:(s['name'].casefold(),s['id']))
        else: items.sort(key=lambda s:((s.get('last_visited_at') or s['created_at']) if sort=='recent' else s['created_at'],s['id']),reverse=True)
        return response(items,request)

@router.get('/study-sets/{sid}')
def study_set(sid:str,request:Request):
    with db.atomic() as con: return response(plan_queries.set_view(storage.get(con,'study_sets',sid),plan_queries.goal_summaries(con,sid)),request)

@router.get('/study-sets/{sid}/revision')
def set_revision(sid:str,request:Request):
    with db.atomic(read_only=True) as con:
        return response(plan_directory.set_revision(con,sid),request)

@router.post('/study-sets',status_code=201)
def create_set(value:SetInput,request:Request):
    def action(con):
        item=dict(id=uid(),**value.model_dump(),archived=False,color='#4161eb',revision=1,created_at=storage.now(),updated_at=storage.now(),last_visited_at=None,archived_at=None,primary_goal_id=None)
        storage.put(con,'study_sets',item); return sets_service.view(con,item)
    return write(request,value.model_dump(),action)

@router.patch('/study-sets/{sid}')
def edit_set(sid:str,value:SetEdit,request:Request):
    return write(request,value.model_dump(exclude_unset=True),lambda con:sets_service.edit(con,sid,value))

@router.delete('/study-sets/{sid}')
def delete_set(sid:str,value:Revision,request:Request):
    result=write(request,value.model_dump(),lambda con:study_set_deletion.begin(con,sid,value.expected_revision))
    study_set_deletion.finish(sid)
    return result

@router.post('/study-sets/{sid}/visit')
def visit_set(sid:str,request:Request,compact:bool=False):
    def action(con):
        item=storage.require_active_set(con,sid)
        item['last_visited_at']=storage.now()
        storage.put(con,'study_sets',item)
        if compact:return dict(id=sid,last_visited_at=item['last_visited_at'])
        return plan_queries.set_view(item,plan_queries.goal_summaries(con,sid))
    return write(request,{'compact':True} if compact else {},action)

@router.get('/goals')
def list_goals(request:Request,http_response:Response,set_id:str|None=None):
    with db.atomic() as con:
        http_response.headers['X-Directory-Revision']=plan_directory.revision(con)
        return response([{k:v for k,v in g.items() if k!='last_studied_at'} for g in plan_queries.goal_summaries(con,set_id)],request)

@router.get('/study-sets/{sid}/plan-link')
def resolve_plan_link(sid:str,request:Request,goal_id:str|None=None,task_id:str|None=None):
    with db.atomic(read_only=True) as con:
        return response(plan_directory.plan_link(con,sid,goal_id,task_id),request)

@router.get('/goals/{gid}/revision')
def goal_revision(gid:str,request:Request,set_id:str|None=None):
    with db.atomic(read_only=True) as con:
        return response(plan_directory.goal_revision(con,gid,set_id),request)

@router.get('/goals/{gid}/overview')
def goal_overview(gid:str,request:Request,set_id:str|None=None):
    with db.atomic() as con:
        stamp=plan_directory.goal_revision(con,gid,set_id,require_active=True) if set_id is not None else None
        result=plan_queries.public_overview(con,gid)
        if stamp:result['directory_revision']=stamp['directory_revision']
        return response(result,request)

@router.get('/goals/{gid}/tasks')
def goal_tasks(gid:str,request:Request,start:date|None=None,end:date|None=None,module_id:str|None=None,stage:str|None=None,status:str='all',q:str=Query(default='',max_length=200),offset:int=Query(default=0,ge=0),limit:int=Query(default=100,ge=1,le=200),task_id:str|None=None,expected_revision:int|None=None,set_id:str|None=None):
    with db.atomic() as con:
        if set_id is not None:plan_directory.goal_revision(con,gid,set_id,require_active=True)
        page=plan_queries.tasks(con,gid,start=str(start) if start else None,end=str(end) if end else None,module_id=module_id,stage=stage,status=status,q=q,offset=offset,limit=limit,task_id=task_id,expected_revision=expected_revision)
        if set_id is not None:page.update(goal_id=gid,study_set_id=set_id)
        return response(page,request)

@router.get('/goals/{gid}/tasks/{tid}')
def goal_task(gid:str,tid:str,request:Request,history:bool=False):
    with db.atomic() as con:return response(plan_queries.task_detail(con,gid,tid,history=history),request)

@router.get('/goals/{gid}/stages/{stage_id}')
def goal_stage(gid:str,stage_id:str,request:Request):
    with db.atomic() as con:return response(plan_queries.stage_detail(con,gid,stage_id),request)

@router.get('/goals/{gid}/state')
def goal_state(gid:str,request:Request,set_id:str|None=None):
    with db.atomic(read_only=True) as con:
        stamp=plan_directory.goal_revision(con,gid,set_id,require_active=True) if set_id is not None else None
        state=db.goal_read(con,gid)
        result=public(state,copy=False)
        if stamp:result.update(directory_revision=stamp['directory_revision'],plan_coverage=plan_queries.plan_coverage(state))
        return response(result,request)

@router.post('/goals/{gid}/course-draft',status_code=201)
def course_draft(gid:str,value:Revision,request:Request):
    def action(con):
        state=db.goal_read(con,gid);flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        fields=deepcopy(state['goal'].get('summary'))
        if not fields:
            fields=dict(subject=state['goal']['subject'],outcome=state['goal']['title'],baseline=state['goal']['level'],start_date=today().isoformat(),deadline=state['goal']['end_date'],daily_budget=state['goal']['daily_minutes'],buffer_percent=10,available_weekdays=list(range(1,8)),preferred_method='学习、练习与复习')
        fields['start_date']=max(fields['start_date'],today().isoformat());fields['deadline']=max(fields['deadline'],fields['start_date'])
        session=flow.new_session(state['goal']['study_set_id'])
        target=(state.get('outline_ref') or {}).get('target_context',{})
        facts={k:dict(value=target[k],source='user',evidence='从原计划保留') for k in ('exam_year','enrollment_year','exam_subjects') if target.get(k)}
        session.update(summary=fields,sources={k:'user' for k in fields},memory=dict(facts=facts),replacement_goal_id=gid,replacement_goal_revision=state['revision'])
        session['messages']=[dict(role='assistant',content='已沿用学习目的和可用时间。请核对日期、资料及课程任务。确认后将更新本学习集的正式计划，并保留原任务、打卡和已安排的时段。')]
        storage.put(con,'sessions',session)
        return session
    return write(request,value.model_dump(),action)

@router.get('/goals/{gid}/versions/{vid}')
def version_diff(gid:str,vid:str,request:Request,compact:bool=False,against:str|None=None):
    with db.atomic(read_only=True) as con:
        state=db.goal_read(con,gid)
        index=next((i for i,v in enumerate(state['versions']) if v['id']==vid),None)
        if index is None: raise HTTPException(404,'版本不属于该目标')
        version=state['versions'][index]; previous=state['versions'][index-1] if index else None
        baseline = against or version.get('parent_version_id')
        if baseline:
            previous = next((v for v in state['versions'] if v['id']==baseline), None)
            if previous is None: raise HTTPException(404,'对照版本不属于该目标')
        if compact:
            from .version_comparison import comparison
            return response(comparison(previous,version),request)
        old={t['id']:t for t in previous['tasks']} if previous else {}
        new={t['id']:t for t in version['tasks']}
        changes=[]
        for tid in dict.fromkeys([*old,*new]):
            before,after=old.get(tid),new.get(tid)
            if before!=after: changes.append(dict(before=before,after=after))
        old_alloc={a['id']:a for a in previous.get('allocations',[])} if previous else {}
        new_alloc={a['id']:a for a in version.get('allocations',[])}
        allocation_changes=[dict(before=old_alloc.get(key),after=new_alloc.get(key)) for key in dict.fromkeys([*old_alloc,*new_alloc]) if old_alloc.get(key)!=new_alloc.get(key)]
        return response(dict(version=version,previous=previous,changes=changes,allocation_changes=allocation_changes),request)

@router.get('/goals/{gid}/versions/{vid}/schedule')
def version_schedule(gid:str,vid:str,request:Request):
    with db.atomic(read_only=True) as con:
        return response(version_switch.schedule(db.goal_read(con,gid),vid),request)

@router.post('/goals/{gid}/versions/{vid}/switch')
def switch_version(gid:str,vid:str,value:version_switch.Switch,request:Request):
    return write(request,value.model_dump(),lambda con:version_switch.activate(con,gid,vid,value))

@router.post('/goals/{gid}/versions/{vid}/restore-preview',status_code=201)
def restore_preview(gid:str,vid:str,value:version_restore.Prepare,request:Request):
    def action(con):
        state=db.goal_read(con,gid);flow.revision(state,value.expected_revision)
        if state['goal']['study_set_id']!=value.set_id:raise HTTPException(404,'目标不属于当前学习集')
        return version_restore.prepare(con,state,vid,value)
    return write(request,value.model_dump(mode='json',exclude_unset=True),action)


@router.post('/goals/{gid}/activate')
def activate(gid:str,value:Revision,request:Request):
    def action(con):
        state=db.goal_read(con,gid); flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        storage.set_setting(con,'active_goal_id',gid); return public(state)
    return write(request,value.model_dump(),action)

@router.patch('/goals/{gid}/participation')
def participate(gid:str,value:Participation,request:Request,compact:bool=False):
    def action(con):
        state=db.goal_read(con,gid); flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        state['goal']['participates']=value.participates
        if value.participates: scheduling.validate(con,state,allow_overdue=True)
        state['revision']+=1; db.goal_save(con,state)
        storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision')+1)
        if compact:
            return dict(id=gid,participates=value.participates,revision=state['revision'])
        return public(state)
    return write(request,{**value.model_dump(),**({'compact':True} if compact else {})},action)

@router.get('/onboarding')
def sessions(request:Request,set_id:str|None=None,view:Literal['history']|None=None):
    if view and not set_id:raise HTTPException(422,'历史会话需要指定学习集')
    with db.atomic() as con:return response(conversation_history.listing(con,set_id,view=='history'),request)

@router.post('/study-sets/{set_id}/conversations/{sid}/delete')
def delete_conversation(set_id:str,sid:str,value:conversation_history.Deletion,request:Request):
    return write(request,value.model_dump(),lambda con:conversation_history.change(con,set_id,sid,value.deletion_id,True),
                 replay=lambda con:conversation_history.visibility(con,set_id,sid))

@router.post('/study-sets/{set_id}/conversations/{sid}/restore')
def restore_conversation(set_id:str,sid:str,value:conversation_history.Deletion,request:Request):
    return write(request,value.model_dump(),lambda con:conversation_history.change(con,set_id,sid,value.deletion_id,False),
                 replay=lambda con:conversation_history.visibility(con,set_id,sid))

@router.get('/study-sets/{set_id}/conversations/{sid}/visibility')
def conversation_visibility(set_id:str,sid:str,request:Request):
    with db.atomic() as con:return response(conversation_history.visibility(con,set_id,sid),request)

def create_session(con,value:SessionInput|ConversationInput,sid=None):
    group=storage.require_active_set(con,value.set_id)
    session=flow.new_session(value.set_id)
    if sid is not None:
        if not re.fullmatch(r'[0-9a-f]{32}',sid):
            raise HTTPException(422,'新会话编号无效')
        if con.execute('SELECT 1 FROM sessions WHERE id=?',(sid,)).fetchone():
            raise HTTPException(409,'这条会话已经创建，请刷新后继续')
        session['id']=sid
    if isinstance(value,ConversationInput):
        from . import chat_context
        gid=plan_directory.plan_link(con,value.set_id,value.goal_id)['goal_id'] if value.goal_id else plan_directory.official(con,value.set_id)
        if value.reuse_existing:
            if sid is not None:raise HTTPException(422,'新对话需要独立的会话编号')
            if gid:return chat_context.for_goal(con,db.goal_read(con,gid))
        session.update(assistant_protocol=1,context_goal_id=gid,messages=[dict(role='assistant',content='有什么可以帮您的吗？可以直接提问，或聊聊你想实现的学习目标。')])
        if gid:chat_context.attach(con,session,gid)
    else:
        if value.intent=='adjust_plan':
            state=db.goal_read(con,value.goal_id)
            if state['goal']['study_set_id']!=value.set_id:
                raise HTTPException(404,'目标不属于当前学习集')
            session.update(intent='adjust_plan',target_goal_id=value.goal_id,status='active',messages=[dict(role='assistant',content='说说当前学习进度、遇到的困难或可用时间变化。我会生成调整草案，只有你确认后才会修改计划。')])
        if group['subject']:
            session['summary']['subject']=group['subject'];session['sources']['subject']='user'
    storage.put(con,'sessions',session)
    return session

@router.post('/onboarding',status_code=201)
def start_session(value:SessionInput,request:Request):
    return write(request,value.model_dump(),lambda con:create_session(con,value))

@router.get('/onboarding/{sid}')
def get_session(sid:str,request:Request,set_id:str|None=None):
    with db.atomic() as con:
        item=storage.get(con,'sessions',sid)
        if set_id and item['set_id']!=set_id: raise HTTPException(404,'会话不属于当前学习集')
        conversation_history.require_visible(con,item)
        if item.get('parent_session_id'):item['history_root_id']=conversation_history.root(con,item)['id']
        return response(question_options.session_view(learning_proposals.with_linked(con,item)),request)

@router.post('/conversations',status_code=201)
def start_conversation(value:ConversationInput,request:Request):
    return write(request,value.model_dump(),lambda con:create_session(con,value))

def session_edit(con,sid,expected,allow_published=False):
    session=storage.get(con,'sessions',sid);conversation_history.require_visible(con,session);flow.revision(session,expected)
    storage.require_active_set(con,session['set_id'])
    if session['status']=='cancelled' or session['status']=='completed' and not (allow_published and session.get('goal_id')):
        raise HTTPException(409,'该会话已结束，请新建规划')
    return session

def message_session(con,sid,value):
    if value.start is None:
        return session_edit(con,sid,value.expected_revision,allow_published=True)
    if not value.content.strip():raise HTTPException(422,'请输入首条消息')
    session=create_session(con,value.start,sid)
    flow.revision(session,value.expected_revision)
    return session

@router.patch('/conversations/{sid}/goal')
def select_conversation_goal(sid:str,value:ConversationGoal,request:Request):
    def action(con):
        from . import chat_context
        session=session_edit(con,sid,value.expected_revision,allow_published=True)
        if any(o['entity']==sid and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
            raise HTTPException(409,'请先完成或停止当前回复再切换目标')
        gid=plan_directory.plan_link(con,session['set_id'],value.goal_id)['goal_id'] if value.goal_id else plan_directory.official(con,session['set_id'])
        chat_context.select(con,session,gid)
        title=db.goal_read(con,gid)['goal']['title'] if gid else '自由讨论'
        session['messages'].append(dict(role='assistant',content='当前讨论：'+title+'。',goal_id=gid,created_at=storage.now()))
        session['revision']+=1;storage.put(con,'sessions',session);return session
    return write(request,value.model_dump(),action)

@router.post('/study-sets/{set_id}/shared-budget/preview')
def shared_budget_preview(set_id:str,value:shared_budgets.Request,request:Request):
    with db.atomic() as con:return response(shared_budgets.preview(con,set_id,value),request)

@router.post('/study-sets/{set_id}/shared-budget')
def shared_budget_save(set_id:str,value:shared_budgets.Request,request:Request):
    return write(request,value.model_dump(mode='json'),lambda con:shared_budgets.save(con,set_id,value))

def chat_operation(con,session,value,images):
    from . import assistant,chat_context
    content,mid,source_ids=value.content,value.client_message_id,value.source_ids
    answer=value.answer.model_dump() if value.answer else None
    answers=[a.model_dump() for a in value.answers] if value.answers is not None else None
    search=research.search_mode(value.model_dump(include={'search_mode','web_enabled'}))
    operations=storage.all_records(con,'operations');sid=session['id']
    for op in reversed(operations):
        if op['kind']=='conversation' and op['entity']==sid and op['inputs']['client_message_id']==mid:
            if not same_chat_message(op['inputs'],value,images) or op['inputs']['expected_revision']!=session['revision']:
                raise HTTPException(409,'消息 ID 已使用')
            return op
    if value.supersede:
        from . import operation_progress
        children={s['id'] for s in storage.all_records(con,'sessions') if s.get('parent_session_id')==sid and s['set_id']==session['set_id']}
        for previous in operations:
            if previous['kind'] not in ('conversation','outline','generate'):continue
            if previous['entity'] not in {sid,*children} and previous['inputs'].get('conversation_id')!=sid:continue
            if previous['status'] not in ('queued','running'):continue
            previous.update(status='cancelled',revision=previous['revision']+1,finished_at=storage.now(),superseded_by_message_id=mid,
                            error='已收到新的补充，原生成暂停；已有进度保留，接下来依据最新条件回答。')
            operation_progress.finish(previous,'cancelled');storage.put(con,'operations',previous)
            flow.message_delivery(con,previous,'cancelled');operation_progress.attach(con,previous)
        session=storage.get(con,'sessions',sid)
    if any((o['entity']==sid or o['inputs'].get('conversation_id')==sid) and o['status'] in ('queued','running') for o in operations):
        raise HTTPException(409,'当前对话仍有任务在处理，可以等待或停止生成')
    gid=plan_directory.official(con,session['set_id'])
    state=db.goal_read(con,gid) if gid else None
    if state and state['goal']['study_set_id']!=session['set_id']: raise HTTPException(409,'目标不属于当前学习集')
    if gid:
        chat_context.attach(con,session,gid)
        storage.put(con,'sessions',session)
    inputs=dict(expected_revision=session['revision'],content=content,client_message_id=mid,goal_revision=state['revision'] if state else None,calendar_revision=storage.setting(con,'calendar_revision'))
    if gid:
        from . import chat_context
        inputs['goal_memory_revision']=chat_context.memory(con,gid).get('revision',0)
    for source_id in source_ids or []:research.owned(con,session['set_id'],source_id)
    inputs.update(web_enabled=search=='web',search_mode=search,source_ids=source_ids)
    if answer or answers is not None:
        _,canonical=dialogue.resolve_card_answers(session,[answer] if answer else answers)
        if canonical!=content:raise HTTPException(422,'回答与所选选项或填写内容不一致')
        if answer:inputs['answer']=answer
        else:inputs['answers']=answers
    if images:inputs['images']=images
    if value.flash_qa:inputs['flash_qa']=True
    if value.model_selection:inputs['model_selection']=value.model_selection.model_dump()
    job=flow.enqueue(con,'conversation',sid,inputs)
    # A new accepted message supersedes the only attempt still eligible for retry.
    for previous in operations:
        if previous['kind']=='conversation' and previous['entity']==sid and (previous.get('checkpoint') or {}).pop('image_files',None):
            storage.put(con,'operations',previous)
    if images:
        job['checkpoint']={'image_files':[image.data for image in value.images]}
        storage.put(con,'operations',job)
    return job


def same_chat_message(original,value,images):
    submitted=value.model_dump(include={'content','answer','answers','source_ids','search_mode','web_enabled'})
    return (original['content']==submitted['content'] and original.get('answer')==submitted['answer']
            and original.get('answers')==submitted['answers']
            and original.get('source_ids',[])==submitted['source_ids']
            and research.search_mode(original)==research.search_mode(submitted)
            and original.get('model_selection')==(value.model_selection.model_dump() if value.model_selection else None)
            and bool(original.get('flash_qa'))==value.flash_qa
            and original.get('images',[])==images)

def saved_chat_receipt(con,sid,mid):
    session=storage.get(con,'sessions',sid)
    conversation_history.require_visible(con,session)
    for msg in reversed(session['messages']):
        if msg.get('client_message_id')==mid and msg.get('operation_id'):
            job=storage.get(con,'operations',msg['operation_id'])
            result=job.get('result') or {}
            if job['entity']==sid and job['status']=='succeeded' and ('answers' in job['inputs'] or result.get('proposal_id') or result.get('created_plan') or result.get('added_study_days') or result.get('existing_plan')):
                return job


@router.websocket('/study-sets/{set_id}/voice')
async def conversation_voice(set_id:str, websocket:WebSocket):
    await voice.connect(websocket,set_id,TOKEN)


@router.post('/onboarding/{sid}/chat',status_code=202)
def conversational_message(sid:str,value:ChatMessage,request:Request):
    verify_write(request,TOKEN)
    images=chat_images.validate(value.images)
    def action(con):
        saved=None if value.start else saved_chat_receipt(con,sid,value.client_message_id)
        if saved:
            if not same_chat_message(saved['inputs'],value,images):
                raise HTTPException(409,'消息 ID 已用于另一份请求')
            return operation_view(saved)
        session=message_session(con,sid,value)
        return operation_view(chat_operation(con,session,value,images))
    body=value.model_dump(exclude_none=True,exclude={'images'})
    if images:body['images']=images
    return write(request,body,action)

@router.post('/onboarding/{sid}/chat/{mid}/retry',status_code=202)
def retry_conversational_message(sid:str,mid:str,value:ChatRetry,request:Request):
    from . import operation_progress
    def action(con):
        saved=saved_chat_receipt(con,sid,mid)
        if saved:return operation_view(saved)
        session=session_edit(con,sid,value.expected_revision,allow_published=True)
        item=next((m for m in reversed(session['messages']) if m['role']=='user'),None)
        if not item or item.get('client_message_id')!=mid or not item.get('operation_id'): raise HTTPException(409,'消息已有后续内容，请在当前对话继续')
        old=storage.get(con,'operations',item['operation_id'])
        if old['status'] not in ('failed','cancelled') or item.get('expected_revision')!=session['revision']:
            raise HTTPException(409,'消息已处理或对话已变化，请刷新核对')
        if old['entity']!=sid or old['inputs']['client_message_id']!=mid:
            raise HTTPException(409,'原操作不属于当前对话消息')
        if value.repair_task_id and not any(a['id']==value.repair_task_id for a in operation_progress.pending_repairs(old)):
            raise HTTPException(409,'该任务已补写或不在当前待补列表，请刷新核对')
        if any((o['entity']==sid or o['inputs'].get('conversation_id')==sid) and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
            raise HTTPException(409,'当前对话仍在处理上一条消息')
        from . import assistant
        gid=assistant.goal_id(session);state=db.goal_read(con,gid) if gid else None
        if state and state['goal']['study_set_id']!=session['set_id']: raise HTTPException(409,'目标不属于当前学习集')
        if old['inputs'].get('next_window') and not calendar_times.goal_matches(state,old['inputs']['goal_revision']):
            raise HTTPException(409,'学习进度已变化，请按最新进度重新制定安排')
        if old['inputs'].get('window_origin')=='chat' and not calendar_times.calendar_matches(con,old['inputs']['calendar_revision']):
            raise HTTPException(409,'日历已变化，请在当前聊天按最新日期重新制定安排')
        search=research.search_mode(item)
        original_images=item.get('images',[])
        image_files=(old.get('checkpoint') or {}).get('image_files') if original_images else None
        if original_images and (not image_files or old.get('scope_set_id')!=session['set_id'] or original_images!=old['inputs'].get('images')):
            raise HTTPException(409,'原消息的图片附件无法恢复，请重新选择后发送')
        original_model=old.get('model_profile')
        choice={'model_selection':{k:original_model[k] for k in ('model','depth')}} if original_model else {}
        job=flow.enqueue(con,'conversation',sid,dict(**choice,expected_revision=session['revision'],content=item['content'],client_message_id=mid,goal_revision=state['revision'] if state else None,calendar_revision=storage.setting(con,'calendar_revision'),web_enabled=search=='web',search_mode=search,source_ids=item.get('source_ids',[]),**({'flash_qa':True} if old['inputs'].get('flash_qa') else {}),**({'images':original_images} if original_images else {}),**({'next_window':old['inputs']['next_window']} if old['inputs'].get('next_window') else {}),**({'answer':item['answer']} if item.get('answer') else {}),**({'answers':item['answers']} if 'answers' in item else {})))
        if old['inputs'].get('content_request') or old.get('content_protocol') and old['inputs'].get('next_window') or (old.get('checkpoint') or {}).get('content_version'):
            if old.get('content_protocol'):job['content_protocol']=old['content_protocol']
            for key in ('content_request','window_origin','goal_memory_revision'):
                if key in old['inputs']:job['inputs'][key]=deepcopy(old['inputs'][key])
            if value.repair_task_id:job['inputs']['repair_task_id']=value.repair_task_id
            if old.get('checkpoint'):
                job['checkpoint']=deepcopy(old['checkpoint']);job['checkpoint']['stalls']=0
                from .planning_markdown import retry
                retry(job['checkpoint'],value.repair_task_id)
            if old.get('progress'):job['progress']=deepcopy(old['progress'])
            storage.put(con,'operations',job)
        elif old['inputs'].get('next_window'):
            from . import proposal_batches
            if proposal_batches.resumable(old,job):
                job.update(checkpoint=proposal_batches.resumed_checkpoint(old,job),progress=deepcopy(old['progress']))
                storage.put(con,'operations',job)
        if image_files:
            job.setdefault('checkpoint',{})['image_files']=image_files
            storage.put(con,'operations',job)
            old['checkpoint'].pop('image_files')
            storage.put(con,'operations',old)
        return operation_view(job)
    return write(request,value.model_dump(exclude_none=True),action)

@router.post('/onboarding/{sid}/messages',status_code=202)
def message(sid:str,value:Message,request:Request):
    body=value.model_dump(exclude_none=True,exclude={'start'})
    def action(con):
        session=message_session(con,sid,value)
        gid=flow.conversation_goal_id(session)
        if gid:
            if value.answer: raise HTTPException(422,'调整对话请直接输入调整建议')
            state=db.goal_read(con,gid)
            if state['goal']['study_set_id']!=session['set_id']: raise HTTPException(409,'调整目标与会话归属不一致')
            for op in storage.all_records(con,'operations'):
                if op['inputs'].get('conversation_id')==sid and op['inputs'].get('client_message_id')==value.client_message_id:
                    if op['inputs']['message']!=value.content or op['inputs']['conversation_revision']!=value.expected_revision: raise HTTPException(409,'消息 ID 已使用')
                    return op
            if any(op['inputs'].get('conversation_id')==sid and op['status'] in ('queued','running') for op in storage.all_records(con,'operations')):
                raise HTTPException(409,'上一条消息仍在处理中，请等待或停止生成')
            if not any(t['status']!='done' for t in state['tasks']): raise ValueError('任务已全部完成，无需调整')
            return flow.enqueue(con,'proposal',state['goal']['id'],dict(expected_revision=state['revision'],calendar_revision=storage.setting(con,'calendar_revision'),message=value.content,conversation_id=sid,conversation_revision=session['revision'],client_message_id=value.client_message_id))
        for op in storage.all_records(con,'operations'):
            if op['entity']==sid and op['kind']=='message' and op['inputs']['client_message_id']==value.client_message_id:
                if op['inputs']!=body: raise HTTPException(409,'消息 ID 已使用')
                return op
        if any(op['entity']==sid and op['kind']=='message' and op['status'] in ('queued','running') for op in storage.all_records(con,'operations')):
            raise HTTPException(409,'上一条消息仍在处理中，请等待或停止生成')
        if value.answer:
            _,_,content=dialogue.resolve_answer(session,body['answer'])
            if content!=value.content: raise HTTPException(422,'回答与所选选项不一致，请刷新后重试')
        return flow.enqueue(con,'message',sid,body)
    return write(request,value.model_dump(exclude_none=True),action)

@router.post('/onboarding/{sid}/messages/{mid}/retry',status_code=202)
def retry_message(sid:str,mid:str,value:Revision,request:Request):
    def action(con):
        session=session_edit(con,sid,value.expected_revision,allow_published=True)
        item=next((m for m in session['messages'] if m.get('client_message_id')==mid),None)
        if item is None or not item.get('operation_id'): raise HTTPException(404,'未找到待重试消息')
        if item is not next((m for m in reversed(session['messages']) if m['role']=='user'),None):
            raise HTTPException(409,'已有后续消息，请在当前对话继续补充')
        op=storage.get(con,'operations',item['operation_id'])
        proposal=op['kind']=='proposal' and op['inputs'].get('conversation_id')==sid
        if not (proposal and op['inputs']['conversation_revision']==session['revision'] or op['kind']=='message' and op['entity']==sid and op['inputs']['expected_revision']==session['revision']):
            raise HTTPException(409,'对话内容已变化，请核对后重新发送')
        if op['status'] not in ('failed','cancelled'): raise HTTPException(409,'消息已处理或正在处理中')
        if any((o['entity']==sid and o['kind']=='message' or o['inputs'].get('conversation_id')==sid) and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
            raise HTTPException(409,'上一条消息仍在处理中')
        if proposal:
            gid=flow.conversation_goal_id(session)
            if gid!=op['entity']: raise HTTPException(409,'调整目标与会话归属不一致')
            state=db.goal_read(con,gid)
            if state['goal']['study_set_id']!=session['set_id']: raise HTTPException(409,'调整目标与会话归属不一致')
            if not any(t['status']!='done' for t in state['tasks']): raise HTTPException(409,'任务已全部完成，无需调整')
            inputs={**op['inputs'],'expected_revision':state['revision'],'calendar_revision':storage.setting(con,'calendar_revision')}
            return flow.enqueue(con,'proposal',gid,inputs)
        return flow.enqueue(con,'message',sid,op['inputs'])
    return write(request,value.model_dump(),action)

@router.patch('/onboarding/{sid}/summary')
def summary(sid:str,value:SummaryUpdate,request:Request):
    def action(con):
        session=session_edit(con,sid,value.expected_revision)
        if session.get('intent')=='adjust_plan': raise HTTPException(409,'调整对话通过草案修改原计划，不能改为新建规划')
        session.update(summary=value.fields.model_dump(mode='json'),summary_revision=session['summary_revision']+1,revision=session['revision']+1,summary_confirmed=True,status='summary_ready',outline=None,confirmation=None)
        session['sources']={k:'user' for k in session['summary']}
        dialogue.sync_summary(session)
        storage.put(con,'sessions',session); return session
    return write(request,value.model_dump(mode='json'),action)

@router.post('/onboarding/{sid}/outlines',status_code=202)
def outline(sid:str,value:OutlineRequest,request:Request):
    def action(con):
        session=session_edit(con,sid,value.expected_revision)
        if not session['summary_confirmed']: raise ValueError('请先确认摘要')
        for op in storage.all_records(con,'operations'):
            if op['entity']==sid and op['kind']=='outline' and op['status'] in ('queued','running'):
                if {k:v for k,v in op['inputs'].items() if k!='proposal_flow'}==value.model_dump(): return operation_view(op)
                raise HTTPException(409,'已有大纲正在生成，请等待或停止后再重新生成')
        return flow.enqueue(con,'outline',sid,{**value.model_dump(),'proposal_flow':True})
    return write(request,value.model_dump(),action)

@router.patch('/onboarding/{sid}/outline')
def edit_outline(sid:str,value:OutlineEdit,request:Request):
    def action(con):
        session=session_edit(con,sid,value.expected_revision)
        if not session['summary_confirmed']: raise ValueError('请先确认摘要')
        outline=flow.outline_for(session,[s.model_dump() for s in value.stages],[m.model_dump() for m in value.modules] if value.modules is not None else None,value.planning_scope.model_dump(mode='json') if value.planning_scope is not None else None,value.course_catalog.model_dump(mode='json') if value.course_catalog is not None else None)
        session['outlines'].append(outline); session.update(outline=outline,confirmation=None,status='awaiting_confirmation',revision=session['revision']+1)
        storage.put(con,'sessions',session); return session
    return write(request,value.model_dump(mode='json'),action)

@router.get('/onboarding/{sid}/preview')
def preview_outline(sid:str,request:Request):
    from .curriculum import preview
    with db.atomic() as con:
        session=storage.get(con,'sessions',sid)
        storage.require_active_set(con,session['set_id'])
        return response(preview(con,session),request)

@router.get('/onboarding/{sid}/scope-preview')
def preview_scope(sid:str,request:Request,set_id:str|None=None):
    with db.atomic() as con:
        session=storage.get(con,'sessions',sid)
        if set_id and session['set_id']!=set_id: raise HTTPException(404,'会话不属于当前学习集')
        storage.get(con,'study_sets',session['set_id'])
        return response(planning_scope.preview(con,session),request)

@router.get('/onboarding/{sid}/semantic-review-context')
def semantic_context(sid:str,request:Request,set_id:str):
    with db.atomic() as con:
        session=storage.get(con,'sessions',sid)
        if session['set_id']!=set_id:raise HTTPException(404,'会话不属于当前学习集')
        storage.get(con,'study_sets',set_id)
        return response(dict(context=semantic_review.context(session),schema=semantic_review.Assessment.model_json_schema(),
                             instruction=semantic_review.INSTRUCTION,enabled_origin='simulation'),request)


@router.post('/onboarding/{sid}/semantic-reviews',status_code=201)
def import_semantic_simulation(sid:str,value:semantic_review.SimulatedImport,request:Request):
    def action(con):
        session=storage.get(con,'sessions',sid)
        if session['set_id']!=value.set_id:raise HTTPException(404,'会话不属于当前学习集')
        storage.require_active_set(con,value.set_id)
        flow.revision(session,value.expected_revision)
        return semantic_review.save_simulation(con,session,value)
    return write(request,value.model_dump(mode='json'),action)


def revision_session(con,sid,set_id,expected=None):
    session=storage.get(con,'sessions',sid)
    if session['set_id']!=set_id:raise HTTPException(404,'会话不属于当前学习集')
    storage.require_active_set(con,set_id)
    if expected is not None:flow.revision(session,expected)
    return session


@router.get('/onboarding/{sid}/revision-context')
def local_revision_context(sid:str,set_id:str,request:Request):
    with db.atomic() as con:
        session=revision_session(con,sid,set_id);local_revisions.editable(con,session)
        data,_=local_revisions.current(con,session)
        return response(dict(context=data,schema=local_revisions.Patch.model_json_schema(),entity_schemas={kind:model.model_json_schema() for kind,model in local_revisions.MODELS.items()},instruction=local_revisions.INSTRUCTION,enabled_origins=['simulation','manual']),request)


@router.get('/onboarding/{sid}/local-revisions')
def list_local_revisions(sid:str,set_id:str,request:Request):
    with db.atomic() as con:
        session=revision_session(con,sid,set_id);records=session.get('local_revisions',[]);data=dict(snapshot_id=None)
        if session.get('outline') and any(r['status']=='pending' for r in records):data,_=local_revisions.current(con,session)
        return response([local_revisions.view(r,data,session) for r in records],request)


@router.post('/onboarding/{sid}/local-revisions',status_code=201)
def import_local_revision(sid:str,value:local_revisions.Import,request:Request):
    def action(con):
        session=revision_session(con,sid,value.set_id,value.expected_revision)
        return local_revisions.create(con,session,value)
    return write(request,value.model_dump(mode='json'),action)


@router.post('/onboarding/{sid}/local-revisions/{rid}/{action}')
def resolve_local_revision(sid:str,rid:str,action:Literal['apply','reject'],value:local_revisions.Action,request:Request):
    def update(con):
        session=revision_session(con,sid,value.set_id,value.expected_revision)
        return local_revisions.resolve(con,session,rid,value,action=='apply')
    return write(request,value.model_dump(mode='json'),update)


@router.post('/outlines/{oid}/confirm')
def confirm(oid:str,value:Confirmation,request:Request):
    def action(con):
        session=next((s for s in storage.all_records(con,'sessions') if s['outline'] and s['outline']['id']==oid),None)
        if session is None: raise HTTPException(404,'大纲不存在或已失效')
        flow.revision(session,value.expected_revision); outline=session['outline']
        if any(o['entity']==session['id'] and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
            raise HTTPException(409,'当前会话已有生成任务，请先等待或停止')
        if session['status'] in ('cancelled','completed') or not session['summary_confirmed'] or (value.outline_version,value.summary_revision,value.content_hash)!=(outline['version'],session['summary_revision'],outline['content_hash']): raise HTTPException(409,'确认内容已失效')
        if value.calendar_revision is not None and value.calendar_revision!=storage.setting(con,'calendar_revision'):
            raise HTTPException(409,'日历或预算已变化，请重新预览排期')
        start=max(session['summary']['start_date'],today().isoformat())
        if value.schedule_start and value.schedule_start.isoformat()!=start:
            raise HTTPException(409,'日期已变化，请重新预览排期')
        if start!=session['summary']['start_date'] and not value.schedule_start:
            raise HTTPException(409,'草案开始日期已过，请刷新预览并确认从今天起安排')
        if outline.get('planning_scope') and not value.acknowledge_period:
            raise HTTPException(422,'请确认只将本期具体任务加入计划；长期路线和剩余工作尚未排期')
        session['confirmation']=dict(id=uid(),hash=outline['content_hash'])
        session['confirmation']['schedule_start']=start
        session['confirmation']['allow_overload']=value.allow_overload
        if outline.get('planning_scope'): session['confirmation']['period_only']=True
        if value.calendar_revision is not None: session['confirmation']['calendar_revision']=value.calendar_revision
        session['revision']+=1
        storage.put(con,'sessions',session)
        return dict(confirmation_id=session['confirmation']['id'],session_id=session['id'],revision=session['revision'])
    return write(request,value.model_dump(mode='json'),action)

@router.post('/confirmations/{cid}/generate',status_code=202)
def generate(cid:str,value:Revision,request:Request):
    def action(con):
        session=next((s for s in storage.all_records(con,'sessions') if s['confirmation'] and s['confirmation']['id']==cid),None)
        if session is None: raise HTTPException(409,'确认已失效')
        if session['goal_id']: return dict(status='succeeded',result={'goal_id':session['goal_id']})
        flow.revision(session,value.expected_revision)
        for op in storage.all_records(con,'operations'):
            if op['kind']=='generate' and op['inputs']['confirmation_id']==cid and op['status'] in ('queued','running','succeeded'): return op
        return flow.enqueue(con,'generate',session['id'],dict(expected_revision=value.expected_revision,confirmation_id=cid))
    return write(request,value.model_dump(),action)

@router.post('/onboarding/{sid}/cancel')
def cancel_session(sid:str,value:Revision,request:Request):
    def action(con):
        session=session_edit(con,sid,value.expected_revision); session.update(status='cancelled',revision=session['revision']+1)
        storage.put(con,'sessions',session); return session
    return write(request,value.model_dump(),action)

@router.get('/operations/{oid}')
def operation(oid:str,request:Request,set_id:str|None=None):
    with db.atomic() as con:
        op=storage.get(con,'operations',oid)
        if set_id and op.get('scope_set_id')!=set_id:raise HTTPException(404,'操作不属于当前学习集')
        return response(operation_view(op),request)

@router.get('/operations/{oid}/events')
async def operation_events(oid:str,request:Request,set_id:str|None=None,after_seq:str=''):
    import asyncio,json,time
    from contextlib import nullcontext
    from fastapi.responses import StreamingResponse
    from . import accounts,data_paths,operation_progress
    identity=getattr(request.state,'identity',None)
    user_id=identity['user']['id'] if identity else None
    def read():
        with db.atomic() as con:
            op=storage.get(con,'operations',oid)
            if op['kind'] not in ('conversation','message','outline','generate'):
                raise HTTPException(404,'此操作没有聊天过程')
            session=storage.get(con,'sessions',op['entity'])
            storage.require_active_set(con,session['set_id'])
            if set_id and session['set_id']!=set_id:raise HTTPException(404,'操作不属于当前学习集')
            return op
    read() # Resolve access errors before starting the response.
    async def stream():
        cursor=request.headers.get('last-event-id') or after_seq;heartbeat=0
        while not await request.is_disconnected():
            if user_id:
                current=accounts.session(request,touch=False)
                if not current or current['user']['id']!=user_id:
                    yield 'event: unauthorized\ndata: {}\n\n';return
            with data_paths.tenant(user_id) if user_id else nullcontext():
                try:op=read()
                except HTTPException:
                    yield 'event: unavailable\ndata: {}\n\n';return
                version=f"{op.get('processing_seq',0)}.{op.get('partial_seq',0)}.{op['revision']}"
                if cursor!=version or op['status'] in operation_progress.TERMINAL:
                    payload=operation_progress.public(op)
                    usage=operation_view(op).get('model_usage')
                    if usage:payload['model_usage']=usage
                    yield 'id: '+version+'\nevent: operation\ndata: '+json.dumps(payload,ensure_ascii=False)+'\n\n'
                    cursor=version
            if op['status'] in operation_progress.TERMINAL:return
            if time.monotonic()-heartbeat>15:
                yield ': keepalive\n\n';heartbeat=time.monotonic()
            await asyncio.sleep(.3)
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no','X-Content-Type-Options':'nosniff'})

def operation_view(op):
    from . import model_usage,operation_progress
    value={k:v for k,v in op.items() if k not in ('checkpoint','model_trace','model_profile')}
    if 'content_request' in value.get('inputs',{}):
        value['inputs']={k:v for k,v in value['inputs'].items() if k!='content_request'}
    from . import partial_plans
    if route:=operation_progress.planning_route(op):value['planning_route']=route
    if prefix:=partial_plans.available(op):value['partial_plan']=prefix
    if pending:=operation_progress.pending_repairs(op):value['pending_task_repairs']=pending
    if (op.get('checkpoint') or {}).get('ai_schedule') and (op.get('checkpoint') or {}).get('content_version'):value['generated_plan']=True
    usage=model_usage.summary(op['id'],op)
    if usage:value['model_usage']=usage
    return value

@router.get('/onboarding/{sid}/operations')
def planning_operations(sid:str,request:Request):
    with db.atomic() as con:
        session=storage.get(con,'sessions',sid)
        return response([operation_view(o) for o in storage.all_records(con,'operations') if o['entity']==sid and o['kind'] in ('outline','generate') and o['inputs']['expected_revision']==session['revision']],request)

@router.post('/operations/{oid}/partial-plan')
def partial_plan(oid:str,value:Revision,request:Request):
    from . import partial_plans
    return write(request,value.model_dump(),lambda con:partial_plans.open_prefix(con,oid,value))


@router.get('/operations/{oid}/generated-days')
def generated_days(oid:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(7,ge=1,le=14)):
    from . import planning_schedule
    with db.atomic() as con:
        op=storage.get(con,'operations',oid)
        if op['kind'] not in ('conversation','outline'):raise HTTPException(404,'此操作没有逐日草稿')
        session=storage.get(con,'sessions',op['entity']);conversation_history.require_visible(con,session)
        storage.require_active_set(con,session['set_id'])
        cp=op.get('checkpoint') or {}
        if not cp.get('ai_schedule') or not cp.get('content_version'):raise HTTPException(404,'暂无已生成的逐日内容')
        return response(planning_schedule.generated_days(cp,offset,limit),request)

@router.post('/operations/{oid}/retry')
def retry_planning_operation(oid:str,value:Revision,request:Request):
    def action(con):
        op=storage.get(con,'operations',oid);flow.revision(op,value.expected_revision)
        if op['kind'] not in ('outline','generate') or op['status'] not in ('failed','cancelled'):
            raise HTTPException(409,'此操作不能重试')
        session=session_edit(con,op['entity'],op['inputs']['expected_revision'])
        from .chat_consistency import check_parent
        check_parent(con,session)
        if any(o['entity']==session['id'] and o['status'] in ('queued','running') for o in storage.all_records(con,'operations')):
            raise HTTPException(409,'当前会话已有生成任务，请先处理')
        op.update(status='queued',error=None,lease_until=0,revision=op['revision']+1,proposal_review_epoch=uid(),proposal_review_started_at=storage.now())
        if op.get('planner_protocol')==3 and op.get('checkpoint'):
            op['checkpoint'].update(failures={},transport_failures=0)
        storage.put(con,'operations',op)
        return operation_view(op)
    return write(request,value.model_dump(),action)

@router.post('/operations/{oid}/cancel')
def cancel_operation(oid:str,value:Revision,request:Request):
    def action(con):
        op=storage.get(con,'operations',oid); flow.revision(op,value.expected_revision)
        if op['status'] not in ('queued','running'): raise HTTPException(409,'操作已经结束')
        from . import operation_progress
        op.update(status='cancelled',revision=op['revision']+1,finished_at=storage.now())
        operation_progress.finish(op,'cancelled');storage.put(con,'operations',op)
        flow.message_delivery(con,op,'cancelled')
        operation_progress.attach(con,op)
        return operation_view(op)
    return write(request,value.model_dump(),action)

def calendar_versions(con, set_id):
    # A goal can gain its first allocation in a previously empty date range.
    # Read the small navigation projection, including goals outside the last result.
    query = 'SELECT goal_id,revision FROM navigation_goals'
    rows = con.execute(query + (' WHERE set_id=?' if set_id else '') + ' ORDER BY goal_id',
                       (set_id,) if set_id else ()).fetchall()
    return dict(revision=storage.setting(con, 'calendar_revision'),
                directory_revision=plan_directory.revision(con), plan_revision=flow.digest(rows))


@router.get('/calendar/revision')
def calendar_revision(request:Request, set_id:str|None=None):
    with db.atomic(read_only=True) as con:
        return response(dict(**calendar_versions(con, set_id), today=today().isoformat()), request)


@router.get('/calendar')
def calendar(request:Request,start:str,end:str,set_id:str|None=None,events_only:bool=False,include_paused:bool=False):
    from datetime import date,timedelta
    if date.fromisoformat(end)<date.fromisoformat(start): raise ValueError('日历结束日期不能早于开始日期')
    with db.atomic() as con:
        items=[]
        archived={s['id'] for s in storage.all_records(con,'study_sets') if s['archived']}
        # Visibility is independent of capacity participation. This read never
        # re-enables, reschedules or regenerates a paused plan.
        for state in ([] if events_only else scheduling.calendar_states(con,set_id=set_id,include_paused=include_paused)):
            if state['goal']['study_set_id'] in archived or (not include_paused and not state['goal'].get('participates',True)) or (set_id and state['goal']['study_set_id']!=set_id): continue
            tasks={t['id']:t for t in state['tasks']}
            items.extend(dict(a,goal_id=state['goal']['id'],goal_title=state['goal']['title'],title=tasks[a['task_id']]['title'],estimate_known=tasks[a['task_id']].get('estimate_known',True),description=tasks[a['task_id']].get('description',''),**{k:tasks[a['task_id']][k] for k in ('learning_topic','proposal_block','steps','subject') if k in tasks[a['task_id']]},participates=state['goal'].get('participates',True),status=tasks[a['task_id']]['status'],forecast=a['date']>str(today()+timedelta(days=6)) and tasks[a['task_id']]['status']!='done',revision=state['revision']) for a in state['allocations'] if start<=a['date']<=end)
        events=[e for e in storage.all_records(con,'events') if not e.get('deleted') and start<=e['date']<=end and (not set_id or e.get('set_id')==set_id)]
        return response(dict(allocations=items,events=events,daily_budget=storage.setting(con,'daily_budget'),
                             **calendar_versions(con,set_id)),request)

def event_action(con,value,eid=None):
    if value.expected_revision!=storage.setting(con,'calendar_revision'): raise HTTPException(409,'日历已变化，请刷新')
    item=value.model_dump(mode='json'); item.pop('expected_revision'); item['id']=eid or uid()
    previous=storage.get(con,'events',eid) if eid else None
    if item['goal_id']: item['set_id']=db.goal_read(con,item['goal_id'])['goal']['study_set_id']
    if item['start_time']:
        for e in storage.all_records(con,'events'):
            if e['id']!=item['id'] and not e.get('deleted') and e['date']==item['date'] and e.get('start_time') and item['start_time']<e['end_time'] and e['start_time']<item['end_time']: scheduling.conflict('事件时间段重叠')
    storage.put(con,'events',item)
    for state in scheduling.goals(con):
        if not state['goal'].get('participates'): continue
        for a in state['allocations']:
            if a['date']!=item['date']: continue
            if item['type']=='unavailable' and not item['start_time']: scheduling.conflict('当天已有学习安排，请先移动安排')
            if item['start_time'] and a.get('start_time') and a.get('time_origin')!='estimated' and item['start_time']<a['end_time'] and a['start_time']<item['end_time']: scheduling.conflict('事件与学习时段冲突')
    if item.get('start_time') and (not previous or previous.get('start_time')):
        calendar_times.advance_calendar(con)
    else:storage.set_setting(con,'calendar_revision',value.expected_revision+1)
    return item

@router.post('/calendar/events',status_code=201)
def create_event(value:EventInput,request:Request): return write(request,value.model_dump(mode='json'),lambda con:event_action(con,value))

@router.patch('/calendar/events/{eid}')
def edit_event(eid:str,value:EventInput,request:Request): return write(request,value.model_dump(mode='json'),lambda con:event_action(con,value,eid))

@router.post('/calendar/events/{eid}/cancel')
def cancel_event(eid:str,value:Revision,request:Request):
    def action(con):
        if value.expected_revision!=storage.setting(con,'calendar_revision'): raise HTTPException(409,'日历已变化')
        e=storage.get(con,'events',eid); e['deleted']=True; storage.put(con,'events',e)
        if e.get('start_time'):calendar_times.advance_calendar(con)
        else:storage.set_setting(con,'calendar_revision',value.expected_revision+1)
        return e
    return write(request,value.model_dump(),action)

@router.patch('/allocations/{aid}')
def move_allocation(aid:str,value:AllocationEdit,request:Request):
    def action(con):
        state=db.goal_read(con,value.goal_id); flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        a=next((a for a in state['allocations'] if a['id']==aid),None)
        if a is None: raise HTTPException(404,'安排不存在')
        t=next(t for t in state['tasks'] if t['id']==a['task_id'])
        if t['status']=='done': raise HTTPException(409,'已完成安排只读')
        if value.date<today(): raise ValueError('不能移动到过去的日期')
        moved=a['date']!=value.date.isoformat()
        if moved:
            a.setdefault('original_study_date',a['date'])
            a['date_origin']='user'
            t.setdefault('original_study_date',t.get('date') or a['original_study_date'])
            t.pop('rollover_conflict',None)
        a.update(date=value.date.isoformat(),start_time=value.start_time,end_time=value.end_time,time_origin='explicit',manual_time=True)
        a.pop('time_pending_reason',None)
        if t.get('estimate_known') is False:
            if value.start_time and value.end_time:a['reserved_minutes']=calendar_times.minute(value.end_time)-calendar_times.minute(value.start_time)
            else:a.pop('reserved_minutes',None)
        state['goal']['end_date']=max(state['goal']['end_date'],a['date'])
        scheduling.validate(con,state,allow_overdue=True)
        t['date']=min(x['date'] for x in state['allocations'] if x['task_id']==t['id'])
        if moved:
            state['revision']+=1
            storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision')+1)
        else:
            calendar_times.advance_goal(state)
            calendar_times.advance_calendar(con)
        state['versions'].append({**snapshot(state,'移动学习安排'),'allocations':deepcopy(state['allocations'])})
        db.goal_save(con,state)
        warnings=scheduling.load_warnings(con,state)
        return {**public(state),**({'schedule_warnings':warnings} if warnings else {})}
    return write(request,value.model_dump(mode='json'),action)

@router.patch('/settings/budget')
def budget(value:Budget,request:Request):
    def action(con):
        if value.calendar_revision!=storage.setting(con,'calendar_revision'): raise HTTPException(409,'预算已变化')
        storage.set_setting(con,'daily_budget',value.daily_budget); storage.set_setting(con,'calendar_revision',value.calendar_revision+1)
        return dict(daily_budget=value.daily_budget,calendar_revision=value.calendar_revision+1)
    return write(request,value.model_dump(),action)

@router.post('/goals/{gid}/checkins')
def checkin(gid:str,value:Checkin,request:Request,compact:bool=False):
    def action(con):
        header=plan_queries.overview(con,gid);flow.revision(header,value.expected_revision)
        storage.require_active_set(con,header['goal']['study_set_id'])
        detail=plan_queries.task_detail(con,gid,value.task_id);t=detail['task']
        item=value.model_dump(exclude={'expected_revision'});item.update(id=uid(),date=today().isoformat(),recorded_on=today().isoformat(),task_scheduled_dates=sorted({a['date'] for a in detail['allocations']}) or ([t['date']] if t.get('date') else []),before_minutes=t['actual_minutes'],source='manual')
        updated_task,updated=plan_queries.append_checkin(con,gid,value.task_id,value.expected_revision,value.status,value.actual_minutes,item,public_fields=None if compact else dict(mode=mode(),today=today().isoformat()))
        if compact:
            import json
            result=dict(plan_queries.public_overview(con,gid),last_checkin=item)
            try:json.dumps(updated_task,allow_nan=False)
            except (ValueError,TypeError):pass # Legacy extras must not break the old compact response.
            else:result['updated_task']=updated_task
            return result
        return mutation_receipts.JSONDocument(updated['_public_json']) if '_public_json' in updated else public(db.goal_read(con,gid),copy=False)
    return write(request,{**value.model_dump(),**({'response_view':'overview'} if compact else {})},action)

from . import task_records, task_reschedule, batch_reschedule


@router.get('/study-sets/{sid}/daily-tasks')
def daily_task_list(sid:str,request:Request,day:date|None=None,unscheduled:bool=False,include_paused:bool=False,offset:int=Query(default=0,ge=0),limit:int=Query(default=60,ge=1,le=100),overdue_offset:int=Query(default=0,ge=0)):
    from . import daily_tasks
    with db.atomic() as con:return response(daily_tasks.listing(con,sid,day or today(),unscheduled=unscheduled,include_paused=include_paused,offset=offset,limit=limit,overdue_offset=overdue_offset),request)


@router.get('/goals/{gid}/tasks/{tid}/reschedule')
def preview_task_reschedule(gid:str,tid:str,request:Request,set_id:str,start:date,mode:Literal['single','course'],
                            count:int|None=Query(default=None,ge=1),remaining_minutes:int|None=Query(default=None,ge=1,le=1440),
                            additional_set_ids:list[str]=Query(default=[])):
    value=task_reschedule.Selection(set_id=set_id,start=start,mode=mode,count=count,remaining_minutes=remaining_minutes,additional_set_ids=additional_set_ids)
    with db.atomic(read_only=True) as con:
        preview,_=task_reschedule.calculate(con,gid,tid,value)
        return response(preview,request)


@router.post('/goals/{gid}/tasks/{tid}/reschedule')
def confirm_task_reschedule(gid:str,tid:str,value:task_reschedule.Confirm,request:Request):
    return write(request,value.receipt_payload(),lambda con:task_reschedule.apply(con,gid,tid,value))


@router.post('/goals/{gid}/reschedule/preview')
def preview_batch_reschedule(gid:str,value:batch_reschedule.Selection,request:Request):
    with db.atomic(read_only=True) as con:
        preview,_=batch_reschedule.calculate(con,gid,value)
        return response(preview,request)


@router.post('/goals/{gid}/reschedule')
def confirm_batch_reschedule(gid:str,value:batch_reschedule.Confirm,request:Request):
    return write(request,value.receipt_payload(),lambda con:batch_reschedule.apply(con,gid,value))


@router.get('/goals/{gid}/reschedule/receipts/{operation_id}')
@router.get('/goals/{gid}/tasks/{tid}/reschedule/receipts/{operation_id}')
def batch_reschedule_receipt(gid:str,operation_id:str,request:Request):
    scope = request.url.path.rsplit('/receipts/', 1)[0]
    with db.atomic(read_only=True) as con:
        row = con.execute('SELECT payload FROM receipts WHERE id=?', (flow.digest([scope, operation_id]),)).fetchone()
        return response(dict(result=mutation_receipts.result(json.loads(row[0])) if row else None),request)


@router.post('/goals/{gid}/tasks/{tid}/completion')
def task_completion(gid:str,tid:str,value:task_records.Completion,request:Request):
    return write(request,value.model_dump(),lambda con:task_records.complete(con,gid,tid,value))


@router.post('/goals/{gid}/tasks',status_code=201)
def task_create(gid:str,value:task_records.Create,request:Request,compact:bool=False):
    def action(con):
        state,task=task_records.create(con,gid,value)
        return dict(state=plan_queries.public_overview(con,gid) if compact else public(state),task=task,warnings=scheduling.load_warnings(con,state))
    return write(request,{**value.model_dump(mode='json'),**({'response_view':'overview'} if compact else {})},action)


@router.patch('/goals/{gid}/tasks/{tid}')
def task_edit(gid:str,tid:str,value:TaskEdit,request:Request,compact:bool=False):
    def action(con):
        state=db.goal_read(con,gid); flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        t=next((t for t in state['tasks'] if t['id']==tid),None)
        if t is None: raise HTTPException(404,'任务不属于该目标')
        if t['status']=='done': raise HTTPException(409,'已完成任务不可修改')
        if value.completion_standard is not None:
            if not value.completion_standard.strip():raise ValueError('请填写完成标准')
            t['completion_standard']=value.completion_standard.strip()
        if value.description!=t.get('description'):t.pop('steps',None)
        t.update(title=value.title,description=value.description); state['revision']+=1
        state['versions'].append({**snapshot(state,'编辑任务内容'),'allocations':deepcopy(state['allocations'])})
        db.goal_save(con,state); return plan_queries.public_overview(con,gid) if compact else public(state)
    return write(request,{**value.model_dump(exclude_unset=True),**({'response_view':'overview'} if compact else {})},action)

@router.post('/goals/{gid}/proposals',status_code=202)
def proposal(gid:str,value:ProposalInput,request:Request):
    def action(con):
        state=db.goal_read(con,gid); flow.revision(state,value.expected_revision)
        storage.require_active_set(con,state['goal']['study_set_id'])
        if not any(t['status']!='done' for t in state['tasks']): raise ValueError('任务已全部完成')
        return flow.enqueue(con,'proposal',gid,dict(**value.model_dump(),calendar_revision=storage.setting(con,'calendar_revision')))
    return write(request,value.model_dump(),action)

@router.get('/goals/{gid}/proposals')
def proposals(gid:str,request:Request):
    with db.atomic() as con:return response(feedback_adjustments.views(con,db.goal_read(con,gid)),request)


@router.get('/goals/{gid}/feedback-context')
def feedback_context(gid:str,set_id:str,request:Request):
    with db.atomic() as con:
        state=db.goal_read(con,gid)
        if state['goal']['study_set_id']!=set_id:raise HTTPException(404,'目标不属于当前学习集')
        storage.require_active_set(con,set_id)
        return response(dict(context=feedback_adjustments.context(con,state),schema=feedback_adjustments.Suggestion.model_json_schema(),instruction=feedback_adjustments.INSTRUCTION,enabled_origins=['manual','simulation']),request)


@router.post('/goals/{gid}/feedback-adjustments',status_code=201)
def prepare_feedback_adjustment(gid:str,value:feedback_adjustments.Prepare,request:Request):
    def action(con):
        state=db.goal_read(con,gid);flow.revision(state,value.expected_revision)
        if state['goal']['study_set_id']!=value.set_id:raise HTTPException(404,'目标不属于当前学习集')
        session=storage.get(con,'sessions',value.session_id);flow.revision(session,value.session_revision)
        return feedback_adjustments.prepare(con,state,session,value)
    return write(request,value.model_dump(mode='json',exclude_unset=True),action)

def draft_action(con,gid,did,expected,apply,preview_hash=None):
    state=db.goal_read(con,gid)
    draft=next((d for d in state['drafts'] if d['id']==did),None)
    if not draft: raise HTTPException(404,'草案不存在')
    if apply and draft['status']=='applied' and preview_hash and preview_hash==draft.get('preview_hash') and expected==draft['base_revision']:
        storage.require_active_set(con,state['goal']['study_set_id'])
        return public(state)
    flow.revision(state,expected)
    if draft['status']!='pending': raise HTTPException(409,'草案已结束')
    retain_dates=False
    if apply:
        storage.require_active_set(con,state['goal']['study_set_id'])
        if feedback_adjustments.carry_preview(draft) and draft.get('date_policy')!=feedback_adjustments.rollover.POLICY:
            raise HTTPException(409,'请重新打开草案，核对按项顺延的最新差异')
        if draft['base_revision']!=state['revision'] or draft['calendar_revision']!=storage.setting(con,'calendar_revision'): raise HTTPException(409,'草案已失效，请重新生成')
        if draft.get('kind')=='feedback_adjustment':
            if preview_hash!=draft['preview_hash']:raise HTTPException(409,'请先读取并核对当前调整预览')
            retain_dates=feedback_adjustments.validate_apply(con,state,draft)
            state['stages']=deepcopy(draft['stages']);state['modules']=deepcopy(draft['modules'])
            if draft.get('learning_proposal'):state['learning_proposal']=deepcopy(draft['learning_proposal'])
            if 'allow_overload' in state['goal'] or draft['allow_overload'] or draft.get('allow_overload_explicit'):
                state['goal']['allow_overload']=draft['allow_overload']
        state['tasks']=deepcopy(draft['tasks']); state['allocations']=deepcopy(draft['allocations'])
        state['planning_version']=2
        if draft.get('kind')!='feedback_adjustment' or draft['daily_minutes']!=state['goal']['daily_minutes']:
            effective=draft.get('daily_budget_effective_from') or draft['goal_summary'].get('start_date') or state['goal']['start_date']
            scheduling.set_daily_budget(state,draft['daily_minutes'],effective)
        state['goal'].update(end_date=draft['end_date'],summary=draft['goal_summary'])
        scheduling.validate(con,state,allow_overdue=retain_dates,validate_dates=set() if draft.get('date_policy')==feedback_adjustments.rollover.POLICY else None)
        state['versions'].append({**snapshot(state,draft['summary']),'allocations':deepcopy(state['allocations'])})
        state['revision']+=1; draft['status']='applied'
        storage.set_setting(con,'calendar_revision',storage.setting(con,'calendar_revision')+1)
    else: draft['status']='cancelled'
    db.goal_save(con,state); return public(state)

@router.post('/goals/{gid}/proposals/{did}/apply')
def apply_proposal(gid:str,did:str,value:feedback_adjustments.Action,request:Request):return write(request,value.model_dump(exclude_none=True),lambda con:draft_action(con,gid,did,value.expected_revision,True,value.preview_hash))

@router.post('/goals/{gid}/proposals/{did}/cancel')
def cancel_proposal(gid:str,did:str,value:Revision,request:Request): return write(request,value.model_dump(),lambda con:draft_action(con,gid,did,value.expected_revision,False))
