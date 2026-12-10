"""Short-lived text extraction subprocess; no uploaded file paths are executed."""
import io
import json
import sys
from pypdf import PdfReader
from . import extract_ocr, source_uploads

def extract(raw):
    if len(raw)>source_uploads.MAX_BYTES:raise ValueError(source_uploads.SIZE_ERROR)
    reader=PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:raise ValueError('加密PDF请先解密后上传')
    if len(reader.pages)>300:raise ValueError('单个PDF最多300页，请按章节拆分')
    parts=[];pages=[];offset=0;scanned=[]
    for index,page in enumerate(reader.pages):
        text=page.extract_text() or '';parts.append(text);offset+=len(text)+2
        if offset>500002:raise ValueError('PDF文字超过50万字符，请按章节拆分')
        if not text.strip() and len(page.images):scanned.append(index)
    if scanned:
        for index,text in zip(scanned,extract_ocr.extract(raw,scanned),strict=True):parts[index]=text
    offset=0
    for number,text in enumerate(parts,1):
        pages.append(dict(page=number,start=offset,end=offset+len(text),**({'ocr':True} if number-1 in scanned else {})))
        offset+=len(text)+2
    content='\n\n'.join(parts)
    if not content.strip():raise ValueError('PDF没有可提取文字，OCR 未识别到内容，请上传清晰扫描件')
    return dict(content=content,pages=pages)

if __name__=='__main__':
    try:result=extract(sys.stdin.buffer.read(source_uploads.MAX_BYTES+1))
    except ValueError as exc:result=dict(error=str(exc))
    except Exception:result=dict(error='PDF未能解析，请检查文件或粘贴相关原文')
    sys.stdout.buffer.write(json.dumps(result,ensure_ascii=False).encode('utf-8'))
