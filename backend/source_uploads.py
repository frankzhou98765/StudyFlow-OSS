"""Account-private staging for streamed material uploads."""
import asyncio
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import logging
import os
import re
import sqlite3
import time
from typing import TYPE_CHECKING
from uuid import uuid4

from anyio import open_file
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from . import data_paths

if TYPE_CHECKING:
    from .research import SourceMetadata

MAX_BYTES = 30 * 1024 * 1024
MAX_METADATA = 16 * 1024
UPLOAD_TIMEOUT = 180
SIZE_ERROR = '单个文件最多 30 MB，请拆分后上传'
FILE_ID = re.compile(r'[a-f0-9]{32}')
REFERENCES = """SELECT json_extract(payload,'$.checkpoint.upload') FROM operations
                WHERE json_extract(payload,'$.kind')='source_import'
                AND json_extract(payload,'$.checkpoint.upload') IS NOT NULL"""


def directory(database=None):
    root = (database or data_paths.database()).resolve().parent / 'source-uploads'
    if root.resolve() != root:
        raise ValueError('资料暂存目录无效')
    return root


def path_for(file_id, database=None):
    if not isinstance(file_id, str) or not FILE_ID.fullmatch(file_id):
        raise ValueError('资料暂存编号无效')
    path = directory(database) / (file_id + '.bin')
    if path.resolve() != path:
        raise ValueError('资料暂存路径无效')
    return path


def discard(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logging.warning('Source upload cleanup deferred', exc_info=True)


@contextmanager
def verified_file(upload):
    try:
        with path_for(upload['id']).open('rb', buffering=0) as file:
            size = os.fstat(file.fileno()).st_size
            if size != upload['bytes'] or not 0 < size <= MAX_BYTES or file_digest(file, 'sha256').hexdigest() != upload['sha256']:
                raise ValueError('暂存文件校验失败，请重新选择文件')
            file.seek(0)
            yield file
    except FileNotFoundError as exc:
        raise ValueError('暂存文件缺失，请重新选择文件') from exc


@dataclass
class Staged:
    fields: 'SourceMetadata'
    record: dict
    registered: bool = False


def declared_lengths(request):
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/octet-stream':
        raise HTTPException(415, '请选择文件上传')
    metadata = request.headers.get('x-source-metadata-bytes', '')
    if not metadata.isascii() or not metadata.isdecimal() or len(metadata) > 5 or not 0 < int(metadata) <= MAX_METADATA:
        raise HTTPException(422, '资料信息长度无效')
    prefix = int(metadata)
    length = request.headers.get('content-length')
    if length is not None:
        if not length.isascii() or not length.isdecimal() or len(length) > 12:
            raise HTTPException(400, '请求长度无效')
        length = int(length)
        if length <= prefix:
            raise HTTPException(422, '文件为空，请选择有内容的文件')
        if length - prefix > MAX_BYTES:
            raise HTTPException(413, SIZE_ERROR)
    return prefix, length


async def read_metadata(stream, size):
    from .research import FILE_TYPE_ERROR, FILE_TYPES, SourceMetadata, safe_url

    raw = bytearray()
    async for chunk in stream:
        remaining = size - len(raw)
        raw.extend(chunk[:remaining])
        if len(raw) != size:
            continue
        try:
            fields = SourceMetadata.model_validate_json(raw)
        except ValidationError as exc:
            raise HTTPException(422, '资料信息不完整或格式有误') from exc
        if not fields.title.strip():
            raise HTTPException(422, '资料名称不能为空')
        from .note_materials import MEDIA_TYPES
        if not fields.filename.lower().endswith(FILE_TYPES) and not (fields.keep_original and fields.filename.lower().endswith(tuple(MEDIA_TYPES))):
            raise HTTPException(422, FILE_TYPE_ERROR)
        if fields.url:
            safe_url(fields.url)
        return fields, chunk[remaining:]
    raise HTTPException(422, '未收到完整的资料信息')


@asynccontextmanager
async def receive(request):
    """The body starts with length-delimited UTF-8 metadata, followed by unchanged file bytes."""
    metadata_size, declared = declared_lengths(request)
    part = final = staged = None
    try:
        async with asyncio.timeout(UPLOAD_TIMEOUT):
            stream = request.stream()
            fields, first = await read_metadata(stream, metadata_size)
            file_id = uuid4().hex
            target = path_for(file_id)
            target.parent.mkdir(exist_ok=True)
            part = target.with_suffix('.part')
            digest = sha256()
            size = len(first)
            if size > MAX_BYTES:
                raise HTTPException(413, SIZE_ERROR)
            async with await open_file(part, 'xb') as file:
                digest.update(first)
                await file.write(first)
                async for chunk in stream:
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise HTTPException(413, SIZE_ERROR)
                    digest.update(chunk)
                    await file.write(chunk)
                if not size:
                    raise HTTPException(422, '文件为空，请选择有内容的文件')
                if declared is not None and size + metadata_size != declared:
                    raise HTTPException(400, '文件接收不完整，请重新上传')
                await file.flush()
                await asyncio.to_thread(os.fsync, file.fileno())
            part.replace(target)
            final = target
            staged = Staged(fields, dict(id=file_id, bytes=size, sha256=digest.hexdigest()))
        yield staged
    except ClientDisconnect as exc:
        raise HTTPException(400, '文件上传已中断，请重新上传') from exc
    except TimeoutError as exc:
        raise HTTPException(408, '文件上传超时，请重新上传') from exc
    finally:
        if part is not None:
            discard(part)
        if final is not None and (staged is None or not staged.registered):
            discard(final)


def prune(database):
    """Recover files left behind by a process exit between disk and SQLite writes."""
    try:
        location = directory(database)
        if not location.is_dir() or not database.is_file():
            return
        cutoff = time.time() - UPLOAD_TIMEOUT * 3
        candidates = [path for path in location.iterdir() if FILE_ID.fullmatch(path.stem)
                      and path.suffix in ('.part', '.bin') and path.resolve() == path
                      and path.is_file() and path.stat().st_mtime < cutoff]
        if not candidates:
            return
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as con:
            referenced = {json.loads(record)['id'] for record, in con.execute(REFERENCES)}
        for path in candidates:
            if path.stem not in referenced:
                discard(path)
    except (OSError, sqlite3.DatabaseError, ValueError, KeyError):
        logging.warning('Source upload cleanup deferred', exc_info=True)
