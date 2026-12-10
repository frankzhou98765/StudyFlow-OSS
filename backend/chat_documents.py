"""Immutable, page-addressable chat material and provider file handles scoped to the paying key."""
import asyncio
from io import BytesIO
import re
import time
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from . import db, deepseek_chat as cloud, note_materials, research, storage


def pages(source):
    return source.get('pages') or [dict(page=1,start=0,end=len(source['content']))]


def page_text(source, number):
    page = next((p for p in pages(source) if p['page']==number),None)
    if page is None:
        raise ValueError('这份资料没有所选页。')
    return source['content'][page['start']:page['end']]


def citation_page(con,set_id,source,number):
    """Use the page as it was when the excerpt was selected, including an OCR correction."""
    if source.get('selection'):
        parent_id=source.get('page_source_id') or source.get('original_id')
        if parent_id:
            parent=research.owned(con,set_id,parent_id)
            if source['content'] in page_text(parent,number):
                return parent
    return source


def section(con,set_id,source,number,text,*,quote='',recognized=False):
    if quote:
        if quote not in text:
            raise ValueError('选段与这一页的原文不匹配，请重新选择。')
        text = quote
    if not text.strip():
        raise ValueError('这一页暂无可引用文字。')
    return research.save(con,set_id,title=source.get('document_title',source['title'])+f' · 第 {number} 页',
                         document_title=source.get('document_title',source['title']),filename=source.get('filename',''),
                         origin='file',status='provided',original_id=source.get('original_id') or source['id'],
                         has_original=bool(source.get('has_original')),mime=source.get('mime',''),content=text,
                         **({'page_source_id':source['id']} if quote else {}),
                         original_page=number,selection=bool(quote),recognition='DeepSeek OCR' if recognized else source.get('recognition',''),
                         pages=[dict(page=number,start=0,end=len(text))])


def one_page(raw,mime,page):
    if mime.startswith('image/') and page==1:
        return raw
    if mime!='application/pdf':
        raise ValueError('单页云识别支持 PDF 和图片。')
    reader=PdfReader(BytesIO(raw))
    if reader.is_encrypted or page>len(reader.pages) or page<1:
        raise ValueError('无法读取这一页。')
    writer=PdfWriter()
    writer.add_page(reader.pages[page-1])
    out=BytesIO()
    writer.write(out)
    return out.getvalue()


async def ocr(set_id,source_id,number):
    cloud.allow_tool()
    key=cloud.credential()
    with db.atomic() as con:
        storage.require_active_set(con,set_id)
        source=research.owned(con,set_id,source_id)
        page_text(source,number)
        original=note_materials.original(con,set_id,source_id,None)
    mime=original.media_type
    raw=await asyncio.to_thread(one_page,original.body,mime,number)
    data=cloud.unpack(await cloud.call(key,'/v1/tools/ocr',data={'purpose':'text_recognition'},
                                       files={'file':(source.get('filename') or 'page.pdf',raw,mime)}))
    if data.get('page_count')!=1 or len(data.get('pages',[]))!=1:
        raise ValueError('DeepSeek 没有返回单页识别结果。')
    cloud.record(set_id,'单页识别',pages=1)
    page=data['pages'][0]
    if page.get('finish_reason')!='stop' or page.get('index')!=0:
        raise ValueError('本页识别不完整，原来的引用已保留。')
    text=re.sub(r'<[|｜]box[|｜]>.*?</?[|｜]/?box[|｜]>|<[|｜]/?ref[|｜]>', '',page['text'], flags=re.S)
    with db.atomic() as con:
        return research.view(section(con,set_id,source,number,text,recognized=True))


async def file_part(set_id,source,key):
    cloud.allow_tool()
    scope=cloud.key_scope(key)
    sid=source['id']
    now=time.time()
    with db.atomic() as con:
        con.execute('CREATE TABLE IF NOT EXISTS deepseek_chat_files(source TEXT,scope TEXT,handle TEXT,started REAL,PRIMARY KEY(source,scope))')
        con.execute('CREATE TRIGGER IF NOT EXISTS deepseek_remove_file AFTER DELETE ON research_sources BEGIN DELETE FROM deepseek_chat_files WHERE source=old.id; END')
        row=con.execute('SELECT handle,started FROM deepseek_chat_files WHERE source=? AND scope=?',(sid,scope)).fetchone()
        if row and row[0] and now<row[1]+86400-240:
            return dict(type='file',file_id=row[0])
        if row and not row[0] and row[1]>now-240:
            raise ValueError('这份讲义正在解析，请稍后重试。')
        original=note_materials.original(con,set_id,sid,None)
        con.execute('INSERT OR REPLACE INTO deepseek_chat_files VALUES(?,?,NULL,?)',(sid,scope,now))
    try:
        result=cloud.unpack(await cloud.call(key,'/files',data={'purpose':'rich_layout_recognition','expires_after[anchor]':'created_at','expires_after[seconds]':'86400'},
                           files={'file':(source['filename'],original.body,original.media_type)}))
        handle=result.get('id')
        if not isinstance(handle,str) or not handle.startswith('file-'):
            raise ValueError('DeepSeek 未返回有效文件编号。')
        with db.atomic() as con:
            con.execute('UPDATE deepseek_chat_files SET handle=? WHERE source=? AND scope=? AND started=?',(handle,sid,scope,now))
        # Files API does not report parsed pages. The local count is an estimate.
        cloud.record(set_id,'文件解析',estimated_pages=len(pages(source)))
        return dict(type='file',file_id=handle)
    except Exception:
        with db.atomic() as con:
            con.execute('DELETE FROM deepseek_chat_files WHERE source=? AND scope=? AND started=? AND handle IS NULL',(sid,scope,now))
        raise


async def context(set_id,sources,key):
    parts=[]
    indexed=[]
    for i,source in enumerate(sources,1):
        rows=pages(source)
        title=source['title']
        numbered=f'资料{i}《{title}》'
        ext=Path(source.get('filename','')).suffix.lower()
        with_file=source.get('has_original') and not source.get('original_id') and ext in ('.pdf','.docx','.pptx','.png','.jpg','.jpeg','.webp')
        if with_file:
            parts.append(await file_part(set_id,source,key))
            parts.append(dict(type='text',text=f'{numbered}是上一附件，原页从第1页起，请按实际页码引用。'))
        else:
            body='\n'.join(f'第{p["page"]}页\n'+page_text(source,p['page']) for p in rows)
            if len(body)>100000:
                raise ValueError('这份文字资料较长，请选择相关页，或重新上传原文件。')
            parts.append(dict(type='text',text=numbered+'\n'+body))
        indexed.append(source)
    return parts,indexed


def citations(text,sources):
    refs=[]
    for index,page in re.findall(r'【资料\s*(\d+)\s*第\s*(\d+)\s*页】',text):
        if not 1<=int(index)<=len(sources):
            continue
        source=sources[int(index)-1]
        try:
            excerpt=page_text(source,int(page))
        except ValueError:
            continue
        if not any(r['id']==source['id'] and r['page']==int(page) for r in refs):
            refs.append(dict(id=source['id'],title=source.get('document_title') or source['title'],page=int(page),quote=excerpt[:240],original=bool(source.get('has_original'))))
    return refs
