"""Durable local material extraction with cancellation and scoped recovery."""
import asyncio
from fastapi import HTTPException
from . import db,storage,research,source_uploads,workflow


def create(con,set_id,value,upload=None):
    storage.require_active_set(con,set_id)
    if upload is None:
        if not value.title.strip() or not (value.content.strip() or value.file_base64):raise ValueError('请填写资料名称并选择文件或粘贴原文')
        if value.file_base64 and not value.filename.lower().endswith(research.FILE_TYPES):raise ValueError(research.FILE_TYPE_ERROR)
    op=workflow.enqueue(con,'source_import',set_id,dict(set_id=set_id,title=value.title.strip(),filename=value.filename.replace('\\','/').split('/')[-1]))
    op.update(checkpoint=dict(material=value.model_dump()),progress=dict(done=0,total=3,label='资料已接收，等待本地提取'))
    if upload is not None:
        op['checkpoint']['upload']=upload
        op['inputs']['bytes']=upload['bytes']
    storage.put(con,'operations',op);return op


def owned(con,set_id,operation_id):
    storage.get(con,'study_sets',set_id);op=storage.get(con,'operations',operation_id)
    if op['kind']!='source_import' or op['entity']!=set_id:raise HTTPException(404,'导入任务不属于当前学习集')
    return op


def action(con,set_id,operation_id,expected,retry=False):
    op=owned(con,set_id,operation_id);workflow.revision(op,expected)
    if retry:
        storage.require_active_set(con,set_id)
        if op['status'] not in ('failed','cancelled') or not op.get('checkpoint',{}).get('material'):raise HTTPException(409,'此导入任务不能重试，请重新选择文件')
        if (upload:=op['checkpoint'].get('upload')) and not source_uploads.path_for(upload['id']).is_file():
            raise HTTPException(409,'暂存文件缺失，请重新选择文件')
        op.update(status='queued',error=None,lease_until=0,progress=dict(done=0,total=3,label='等待重新提取'))
    else:
        if op['status'] not in ('queued','running'):raise HTTPException(409,'导入任务已经结束')
        op.update(status='cancelled',finished_at=storage.now())
    op['revision']+=1;storage.put(con,'operations',op);return op


async def compute(op):
    with db.atomic() as con:
        storage.require_active_set(con,op['entity']);current=owned(con,op['entity'],op['id'])
        if current['status']!='running' or current.get('owner')!=op['owner']:raise HTTPException(409,'导入已停止或转交其他处理进程')
        current.update(progress=dict(done=1,total=3,label='正在本地提取并检查资料文字'),revision=current['revision']+1)
        storage.put(con,'operations',current)
    value=research.SourceInput.model_validate(op['checkpoint']['material'])
    if upload:=op['checkpoint'].get('upload'):
        return await asyncio.to_thread(prepare_upload,value,upload)
    # PDF subprocess limits are retained; it never holds a DB transaction or blocks chat.
    return await asyncio.to_thread(research.prepare_material,value)


def prepare_upload(value,upload):
    with source_uploads.verified_file(upload) as file:
        if value.keep_original:
            from . import note_materials
            return note_materials.prepare_file(value,file,upload)
        return research.prepare_material(value,upload=file)


def release_upload(op):
    if (upload:=op.get('checkpoint',{}).get('upload')):
        source_uploads.discard(source_uploads.path_for(upload['id']))


def apply_result(con,op,result):
    storage.require_active_set(con,op['entity'])
    source=research.save(con,op['entity'],**result)
    if result.get('has_original'):
        from . import note_materials
        note_materials.retain(con,source['id'],op['checkpoint']['upload'])
    return dict(set_id=op['entity'],source=research.view(source),source_id=source['id'],page_count=len(source.get('pages',[])))
