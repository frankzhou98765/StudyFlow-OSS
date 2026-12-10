"""Extract text from Office Open XML packages without opening Office or macros."""
from io import BytesIO
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
PRESENTATION = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
DRAWING = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
RELATION = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def extract(raw, extension):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            remaining=12*1024*1024

            def xml(name):
                nonlocal remaining
                info=archive.getinfo(name)
                remaining-=info.file_size
                if remaining<0:raise ValueError('Office 文档解压后过大，请拆分文件')
                data=archive.read(info)
                if re.search(br'<!\s*(DOCTYPE|ENTITY)',data.replace(b'\0',b''),re.I):
                    raise ValueError('Office 文档包含不受支持的 XML 声明')
                return ElementTree.fromstring(data)

            def paragraphs(root, namespace):
                return '\n'.join(''.join(t.text or '' for t in p.iter(namespace+'t')) for p in root.iter(namespace+'p'))

            if extension=='.docx':
                return paragraphs(xml('word/document.xml'),WORD),[]
            slides=xml('ppt/presentation.xml').findall(f'{PRESENTATION}sldIdLst/{PRESENTATION}sldId')
            relationships={r.get('Id'):r.get('Target','') for r in xml('ppt/_rels/presentation.xml.rels') if r.get('TargetMode')!='External'}
            if len(slides)>300:raise ValueError('单个 PPT 最多 300 张幻灯片，请拆分后导入')
            parts=[];pages=[];offset=0
            for number,slide in enumerate(slides,1):
                target=relationships[slide.attrib[RELATION+'id']]
                path=PurePosixPath(target.lstrip('/')) if target.startswith('/') else PurePosixPath('ppt',target)
                if not re.fullmatch(r'ppt/slides/[^/]+\.xml',path.as_posix()):raise ValueError('PPT 幻灯片路径无效')
                text=paragraphs(xml(path.as_posix()),DRAWING)
                parts.append(text);pages.append(dict(page=number,start=offset,end=offset+len(text)))
                offset+=len(text)+2
            return '\n\n'.join(parts),pages
    except (BadZipFile,KeyError,ElementTree.ParseError,RuntimeError) as exc:
        raise ValueError('无法提取 Office 文档，请检查文件或另存为 DOCX / PPTX') from exc
