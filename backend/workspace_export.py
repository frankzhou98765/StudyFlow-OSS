"""Readable complete learning export; operational recovery uses maintenance backups."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile,ZIP_DEFLATED
from . import db,storage,observability

TABLES=('study_sets','sessions','events','learning_notes','focus_sessions','reminders','reminder_deliveries','requirement_profiles','route_drafts','research_sources')

def without_internals(value):
    if isinstance(value,dict):return {key:without_internals(item) for key,item in value.items() if key.lower() not in ('api_key','access_token','authorization','password','csrf','token','model_trace','checkpoint','owner','lease_until')}
    if isinstance(value,list):return [without_internals(item) for item in value]
    return value

def export():
    stream=BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as archive:
        with db.atomic(read_only=True) as con:
            records={name:[json.loads(r[0]) for r in con.execute('SELECT payload FROM '+name+' ORDER BY rowid')] for name in TABLES}
            records['goals']=[json.loads(r[0]) for r in con.execute('SELECT payload FROM goals ORDER BY id')]
            records['settings']={key:json.loads(value) for key,value in con.execute('SELECT key,value FROM app_settings ORDER BY key')}
            # Recovery internals and raw vendor traces are not learning records.
            records['operations']=[json.loads(r[0]) for r in con.execute("SELECT json_remove(payload,'$.checkpoint','$.model_trace','$.owner','$.lease_until','$.error') FROM operations ORDER BY rowid")]
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='note_originals'").fetchone():
                for sid,original in con.execute('SELECT source_id,data FROM note_originals'):
                    archive.writestr('originals/'+sid,original)
        for table in TABLES:
            for row in records[table]:
                for key in ('model_trace','checkpoint','owner','lease_until'):row.pop(key,None)
        records['model_usage']=observability.usage_records()
        value=dict(format='zhixu-learning-data',version=1,schema_version=storage.SCHEMA_VERSION,exported_at=storage.now(),records=without_internals(records))
        content=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')
        manifest=dict(format='zhixu-learning-export',version=1,sha256=sha256(content).hexdigest(),file='learning-data.json',bytes=len(content),counts={key:len(rows) for key,rows in records.items() if isinstance(rows,list)},includes_credentials=False)
        archive.writestr('learning-data.json',content);archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    return stream.getvalue()
