"""Bounded, versioned encoding of large replay results; hashes stay unchanged."""
import base64
import json
import zlib
from pydantic_core import to_json

THRESHOLD=1024*1024
MAX_BYTES=256*1024*1024
ENCODING='zlib-base64-v1'


class JSONLedger(dict):
    """Owned projection read back from canonical JSON, never arbitrary objects."""


class JSONDocument:
    """Complete public JSON produced by a trusted SQLite projection."""
    def __init__(self,raw):self.raw=raw.encode('utf-8') if isinstance(raw,str) else raw


def encode(receipt):
    value=receipt['result']
    encoded=value.raw if isinstance(value,JSONDocument) else to_json(value,inf_nan_mode='constants') if isinstance(value,JSONLedger) else json.dumps(value,ensure_ascii=False).encode('utf-8')
    if len(encoded)<=THRESHOLD or len(encoded)>MAX_BYTES:
        return {**receipt,'result':json.loads(encoded)} if isinstance(value,JSONDocument) else receipt
    return {k:v for k,v in receipt.items() if k!='result'} | dict(
        result_encoding=ENCODING,result_bytes=len(encoded),
        result_z=base64.b64encode(zlib.compress(encoded,1)).decode('ascii'))


def result(receipt):
    if 'result_encoding' not in receipt:
        if 'result' not in receipt:raise ValueError('写入回执缺少结果')
        return receipt['result']
    if receipt.get('result_encoding')!=ENCODING or 'result' in receipt:raise ValueError('写入回执编码不受支持')
    size=receipt.get('result_bytes')
    if type(size) is not int or not THRESHOLD<size<=MAX_BYTES:raise ValueError('写入回执长度无效')
    text=receipt.get('result_z')
    if not isinstance(text,str) or len(text)>MAX_BYTES*2:raise ValueError('写入回执内容无效')
    packed=base64.b64decode(text,validate=True);decoder=zlib.decompressobj()
    raw=decoder.decompress(packed,size+1)
    if len(raw)!=size or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:raise ValueError('写入回执损坏或截断')
    value=json.loads(raw)
    if isinstance(value,dict) and all(k in value for k in ('goal','tasks','checkins','versions')):
        ledger=JSONLedger(value);ledger.raw=raw
        return ledger
    return value
