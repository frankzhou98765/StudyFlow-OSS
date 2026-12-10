"""A worker belongs to one real store and, when managed, one API process."""
import asyncio
from contextlib import contextmanager
import hashlib
import json
import marshal
import os
from pathlib import Path
import time
import signal

from . import data_paths

_identity=None


def identity():
    global _identity
    if _identity is None or _identity['pid']!=os.getpid():
        from . import llm,model_evaluation_budget
        root=Path(__file__).resolve().parent
        source=hashlib.sha256()
        for path in sorted(root.glob('*.py')):
            source.update(path.name.encode());source.update(path.read_bytes().replace(b'\r\n',b'\n'))
        adapter=hashlib.sha256()
        for function in (llm._completion,llm._send_completion,llm._stream_chat,llm._send_stream,
                         model_evaluation_budget.reserve,model_evaluation_budget.finish,model_evaluation_budget.valid_usage):
            adapter.update(marshal.dumps(function.__code__))
        manifest_path=root.parent/'release-manifest.json'
        manifest_bytes=manifest_path.read_bytes() if manifest_path.is_file() else None
        manifest=json.loads(manifest_bytes) if manifest_bytes else {}
        _identity=dict(pid=os.getpid(),parent_pid=os.getppid(),started=time.time(),
                       owner_pid=int(os.getenv('PLANNER_WORKER_PARENT_PID','0')),
                       code_sha256=source.hexdigest(),adapter_sha256=adapter.hexdigest(),
                       source_kind='snapshot' if manifest_bytes else 'working_tree',source_commit=manifest.get('commit'),
                       source_manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest() if manifest_bytes else None)
    return dict(_identity)


def lock_path():
    if data_paths.account_mode():return data_paths.account_root()/'.worker.lock'
    return Path(str(data_paths.database().resolve())+'.worker.lock')


def receipt_path():return Path(str(lock_path())+'.runtime.json')


def record_started():
    value=identity();path=receipt_path();temp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    temp.write_text(json.dumps(value),encoding='utf-8');temp.replace(path)
    return value


def owned_worker(owner_pid):
    try:
        value=json.loads(receipt_path().read_text(encoding='utf-8'))
        return value if value['owner_pid']==owner_pid and process_alive(value['pid']) else None
    except (OSError,ValueError,KeyError,TypeError):return None


async def wait_started(worker,owner_pid,timeout=10):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        value=owned_worker(owner_pid)
        if value:return value
        if worker.poll() is not None:break
        await asyncio.sleep(.05)
    raise RuntimeError('Learning worker failed startup or another worker owns this store')


def stop_owned_worker(worker,owner_pid):
    value=owned_worker(owner_pid)
    if value:
        try:os.kill(value['pid'],signal.SIGTERM)
        except ProcessLookupError:pass
    if worker.poll() is None:worker.terminate()
    worker.wait(timeout=10)


@contextmanager
def store_lock():
    path=lock_path();path.parent.mkdir(parents=True,exist_ok=True)
    stream=path.open('a+b')
    try:
        if path.stat().st_size==0:stream.write(b'0');stream.flush()
        stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise RuntimeError('Another worker already owns this learning store; stop it before starting a replacement') from None
        yield
    finally:
        # Closing the handle releases the OS lock even after process termination.
        stream.close()


def process_alive(pid):
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x100000,False,pid)
        if not handle:return False
        try:return kernel.WaitForSingleObject(handle,0)==258
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False


async def watch_parent():
    pid=int(os.environ['PLANNER_WORKER_PARENT_PID'])
    if os.name=='nt':
        # Keep the original process handle: later PID reuse cannot adopt a worker.
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x100000,False,pid)
        try:
            while handle and kernel.WaitForSingleObject(handle,0)==258:await asyncio.sleep(.25)
        finally:
            if handle:kernel.CloseHandle(handle)
    else:
        while process_alive(pid):await asyncio.sleep(.25)
    raise RuntimeError('Owning API process exited; worker stopped')
