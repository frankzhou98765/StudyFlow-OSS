"""Run the host OCR engine locally with bounded input, pages and execution time."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from . import chat_images


def extract(raw, pages=None):
    if pages is not None and len(pages)>30:raise ValueError('单个 PDF 最多识别 30 个扫描页，请拆分后导入')
    with TemporaryDirectory(prefix='studyflow-ocr-') as folder:
        path=Path(folder)/('source.pdf' if pages is not None else 'source.png')
        if pages is None:
            chat_images.inspect(raw)
            with Image.open(io.BytesIO(raw),formats=list(chat_images.FORMATS)) as image:
                image.thumbnail((3000,3000))
                image.convert('RGB').save(path)
        else:path.write_bytes(raw)
        try:
            if os.name=='nt':
                script=Path(__file__).with_suffix('.ps1')
                result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                    '-File',str(script),str(path),','.join(map(str,pages)) if pages is not None else 'image'],
                    capture_output=True,check=True,timeout=70,creationflags=subprocess.CREATE_NO_WINDOW)
                text=json.loads(result.stdout)
                if not isinstance(text,list) or len(text)!=(len(pages) if pages is not None else 1):raise ValueError('OCR 返回的页数不符')
                return text
            tesseract=shutil.which('tesseract');renderer=shutil.which('pdftoppm')
            if not tesseract or pages is not None and not renderer:raise ValueError('本机缺少 OCR 工具。请安装 Tesseract 和 Poppler，或上传带文字层的资料。')
            languages=subprocess.check_output([tesseract,'--list-langs'],timeout=5,text=True).splitlines()
            language='+'.join(lang for lang in ('chi_sim','eng') if lang in languages)
            if not language:raise ValueError('本机尚未安装 OCR 中文或英文语言包')
            results=[]
            for page in pages if pages is not None else [None]:
                image_path=path
                if page is not None:
                    prefix=Path(folder)/'page'
                    subprocess.run([renderer,'-f',str(page+1),'-l',str(page+1),'-scale-to','3000','-singlefile','-png',str(path),str(prefix)],
                                   capture_output=True,check=True,timeout=8)
                    image_path=prefix.with_suffix('.png')
                results.append(subprocess.check_output([tesseract,str(image_path),'stdout','-l',language],stderr=subprocess.PIPE,timeout=12).decode('utf-8').strip())
            return results
        except (OSError,subprocess.SubprocessError,json.JSONDecodeError) as exc:
            raise ValueError('扫描件或图片 OCR 未完成，请检查本机识别语言包、拆分文件或换一张清晰图片') from exc
