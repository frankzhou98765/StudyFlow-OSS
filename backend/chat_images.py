"""Validate originals and bind them to the accepting conversation operation."""
import base64
import hashlib
import io

from PIL import Image

FORMATS = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}
MAX_BYTES = 4 * 1024 * 1024
FLASH_MODELS = {'deepseek-flash','deepseek-v4-flash','deepseek-v4-flash-vision-exp'}


def inspect(raw, expected=None):
    try:
        with Image.open(io.BytesIO(raw), formats=list(FORMATS)) as image:
            if expected and FORMATS[image.format] != expected:
                raise ValueError('图片内容与所选文件类型不匹配')
            if image.width * image.height > 20_000_000:
                raise ValueError('单张图片最多 2000 万像素')
            image.load()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError('请使用有效的 PNG、JPEG 或 WebP 图片') from exc


def validate(images):
    files = []
    for image in images:
        try:
            raw = base64.b64decode(image.data, validate=True)
        except ValueError as exc:
            raise ValueError('图片内容无法解码，请重新选择') from exc
        if not raw or len(raw) > MAX_BYTES:
            raise ValueError('单张图片最多 4 MB')
        inspect(raw, image.mime_type)
        name = image.filename.replace('\\','/').split('/')[-1].strip() or '图片'
        files.append(dict(filename=name,mime_type=image.mime_type,sha256=hashlib.sha256(raw).hexdigest()))
    return files


def parts(op, session):
    inputs = op['inputs']
    files = (op.get('checkpoint') or {}).get('image_files') or []
    if (op['entity'] != session['id'] or op.get('scope_set_id') != session['set_id']
        or not files or len(files) != len(inputs['images'])):
        raise ValueError('图片附件与当前消息不匹配，请重新选择')
    return [dict(type='text',text=inputs['content']), *[
        dict(type='image_url',image_url=dict(url=f"data:{image['mime_type']};base64,{data}"))
        for image, data in zip(inputs['images'], files, strict=True)
    ]]
