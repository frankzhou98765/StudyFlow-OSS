"""Private originals and immutable, addressable excerpts for learning notes."""
import asyncio
import base64
import json
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit, quote
from typing import Literal
from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import Field
from . import conversation_history, research, source_uploads, storage
from .contracts import StrictModel

MEDIA_TYPES={'.mp4':('video','video/mp4'),'.mov':('video','video/quicktime'),'.webm':('video','video/webm'),
            '.m4a':('audio','audio/mp4'),'.mp3':('audio','audio/mpeg'),'.wav':('audio','audio/wav'),
            '.ogg':('audio','audio/ogg'),'.weba':('audio','audio/webm')}
DOCUMENT_TYPES={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
                '.webp':'image/webp','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                '.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation'}

def prepare_file(value,file,upload):
    ext=Path(value.filename).suffix.lower()
    if ext in MEDIA_TYPES:
        kind,mime=MEDIA_TYPES[ext];head=file.read(16)
        valid=(head[4:8]==b'ftyp' if ext in ('.mov','.mp4','.m4a') else
               head.startswith(b'\x1aE\xdf\xa3') if ext in ('.webm','.weba') else
               head.startswith(b'RIFF') and head[8:12]==b'WAVE' if ext=='.wav' else
               head.startswith(b'OggS') if ext=='.ogg' else head.startswith(b'ID3') or len(head)>1 and head[0]==255 and head[1]&224==224)
        if not valid:raise ValueError('媒体内容与扩展名不符，请选择原始音视频文件')
        fields=dict(title=value.title.strip(),filename=Path(value.filename.replace('\\','/')).name,
                    origin='media',kind=kind,status='provided',content='',url='')
    else:
        mime=DOCUMENT_TYPES.get(ext,'text/plain')
        try:fields=research.prepare_material(value,upload=file)
        except ValueError as exc:
            if 'OCR' not in str(exc):raise
            file.seek(0)
            if mime.startswith('image/'):
                from . import chat_images
                chat_images.inspect(file.read(),expected=mime)
                pages=[]
            elif value.chat_document and mime=='application/pdf':
                from pypdf import PdfReader
                reader=PdfReader(file)
                if reader.is_encrypted or len(reader.pages)>300:raise ValueError('请提供已解密且不超过 300 页的 PDF。')
                pages=[dict(page=i+1,start=0,end=0) for i in range(len(reader.pages))]
            else:raise
            fields=dict(title=value.title.strip(),filename=Path(value.filename).name,origin='file',status='provided',content='',pages=pages,url='')
    return dict(**fields,has_original=True,mime=mime,sha256=upload['sha256'])

def retain(con,source_id,upload):
    # The blob travels with the account's SQLite backup. Removing its immutable owner also removes the blob.
    con.execute('CREATE TABLE IF NOT EXISTS note_originals(source_id TEXT PRIMARY KEY, data BLOB NOT NULL)')
    con.execute('CREATE TRIGGER IF NOT EXISTS remove_note_original AFTER DELETE ON research_sources BEGIN DELETE FROM note_originals WHERE source_id=old.id; END')
    if not con.execute('SELECT 1 FROM note_originals WHERE source_id=?',(source_id,)).fetchone():
        with source_uploads.verified_file(upload) as file:
            con.execute('INSERT INTO note_originals VALUES (?,?)',(source_id,file.read()))

def original(con,set_id,source_id,range_header):
    source=research.owned(con,set_id,source_id)
    if source.get('original_id'):source=research.owned(con,set_id,source['original_id'])
    if not source.get('has_original'):raise HTTPException(404,'这份资料仅保留提取的原文')
    row=con.execute('SELECT length(data) FROM note_originals WHERE source_id=?',(source['id'],)).fetchone()
    if not row:raise HTTPException(404,'未找到原文件')
    size=row[0];start,end=0,size-1;status=200
    if range_header:
        m=re.fullmatch(r'bytes=(\d*)-(\d*)',range_header)
        if not m or not any(m.groups()) or max(map(len,m.groups()))>16:raise HTTPException(416,'无效的文件范围',headers={'Content-Range':f'bytes */{size}'})
        if not m[1]:start=max(0,size-int(m[2]))
        else:start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
        if start>end:raise HTTPException(416,'文件范围超界',headers={'Content-Range':f'bytes */{size}'})
        status=206
    mime=source['mime'];inline=mime.startswith(('audio/','video/','image/')) or mime=='application/pdf'
    headers={'Accept-Ranges':'bytes','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"sandbox; default-src 'none'",'Content-Disposition':("inline" if inline else "attachment")+"; filename*=UTF-8''"+quote(source['filename'],safe='')}
    if status==206:headers['Content-Range']=f'bytes {start}-{end}/{size}'
    body=con.execute('SELECT substr(data,?,?) FROM note_originals WHERE source_id=?',(start+1,end-start+1,source['id'])).fetchone()[0]
    return Response(body,status_code=status,media_type=mime,headers=headers)

class Cue(StrictModel):
    second:int=Field(ge=0,le=604800,strict=True)
    text:str=Field(min_length=1,max_length=5000)


class SpeechChunk(StrictModel):
    pcm:str=Field(min_length=4,max_length=854000)


_speech_slots=asyncio.Semaphore(2)

async def transcribe_chunk(value):
    from . import voice
    try:pcm=base64.b64decode(value.pcm,validate=True)
    except ValueError as exc:raise ValueError('无效的录音数据') from exc
    if len(pcm)%2 or not 2<=len(pcm)<=voice.MAX_FRAMES*2:raise ValueError('每段录音最长 20 秒')
    async with _speech_slots:
        raw=await voice.native_speech('note_listen',pcm)
    return [Cue.model_validate(x).model_dump() for x in json.loads(raw)]

class Media(StrictModel):
    title:str=Field(min_length=1,max_length=200)
    kind:Literal['video','audio']
    url:str=Field(default='',max_length=2000)
    part:int=Field(default=1,ge=1,le=10000)
    original_id:str|None=None
    cues:list[Cue]=Field(default_factory=list,max_length=5000)

def bili_url(url,part):
    url=research.safe_url(url);p=urlsplit(url);host=p.hostname
    if host=='b23.tv' and re.fullmatch(r'/[A-Za-z0-9_-]+/?',p.path):return 'https://b23.tv'+p.path
    if host not in ('www.bilibili.com','m.bilibili.com','bilibili.com') or not re.fullmatch(r'/video/(BV[A-Za-z0-9]+|av[0-9]+)/?',p.path):
        raise ValueError('请使用哔哩哔哩视频的分享链接或 BV 播放页')
    return 'https://www.bilibili.com'+p.path.rstrip('/')+'/?'+urlencode({'p':part})

def from_media(con,set_id,value):
    storage.require_active_set(con,set_id)
    base=research.owned(con,set_id,value.original_id) if value.original_id else None
    if base and (base.get('kind')!=value.kind or not base.get('has_original')):raise ValueError('请选择相应类型的原文件')
    if not value.title.strip() or not (base or value.url):raise ValueError('请先选择原文件或填写视频链接')
    if value.url and value.kind!='video':raise ValueError('录音请使用本地原文件')
    url=bili_url(value.url,value.part) if value.url else ''
    text=[];cues=[];pos=0;last=-1
    for cue in value.cues:
        line=cue.text.strip()
        if not line or cue.second<=last:raise ValueError('字幕时间应递增，同一秒的文字请合并')
        cues.append(dict(second=cue.second,start=pos,end=pos+len(line)));text.append(line);pos+=len(line)+1;last=cue.second
    return research.view(research.save(con,set_id,title=value.title.strip(),kind=value.kind,origin='media',url=url,part=value.part,
        content='\n'.join(text),cues=cues,original_id=base['id'] if base else None,status='provided' if cues else 'linked'))

class Messages(StrictModel):
    session_id:str
    indexes:list[int]=Field(min_length=1,max_length=30)

def from_chat(con,set_id,value):
    storage.require_active_set(con,set_id)
    session=storage.get(con,'sessions',value.session_id)
    if session['set_id']!=set_id:raise HTTPException(404,'对话不属于当前学习集')
    conversation_history.require_visible(con,session)
    pieces=[];anchors=[];at=0
    for i in sorted(set(value.indexes)):
        if not 0<=i<len(session['messages']):raise ValueError('消息位置无效')
        message=session['messages'][i];role=message.get('role')
        text=message.get('display_content') or message.get('content','')
        if role not in ('user','assistant') or message.get('delivery_status','sent')!='sent' or not isinstance(text,str) or not text.strip():raise ValueError('只能引用已送达的文字消息')
        line=('我' if role=='user' else '知序 AI')+'：'+text.strip()
        pieces.append(line);anchors.append(dict(message=i+1,start=at,end=at+len(line)));at+=len(line)+2
    title=conversation_history.summary(con,session,{})['title']
    return research.view(research.save(con,set_id,title=title or '对话摘录',kind='chat',origin='chat',status='provided',content='\n\n'.join(pieces),messages=anchors,session_id=session['id']))

def excerpt(con,set_id,source_id):
    source=research.owned(con,set_id,source_id)
    return dict(source=research.view(source),content=source['content'],cues=source.get('cues',[]),messages=source.get('messages',[]))
