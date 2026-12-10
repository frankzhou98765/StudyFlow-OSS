"""A conversation-scoped audio connection with local speech I/O."""
import asyncio
from contextlib import nullcontext, suppress
import hmac
import io
import logging
import os
from pathlib import Path
import subprocess
from typing import Literal
import wave

import httpx
from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import Field, ValidationError

from . import accounts, conversation_history, data_paths, db, deployment, llm, model_usage, personal_models, storage
from .contracts import ModelSelection, StrictModel

SAMPLE_RATE = 16000
MAX_FRAMES = 20 * SAMPLE_RATE
active: set[str] = set()


class Hello(StrictModel):
    csrf: str = Field(min_length=1, max_length=128)
    mode: Literal['dictation', 'call']
    speech: Literal['local','deepseek'] = 'local'
    source_ids: list[str] = Field(default_factory=list,max_length=8)
    model_selection: ModelSelection | None = None
    session_id: str | None = Field(default=None, max_length=64)


async def native_speech(action, data=b''):
    script = Path(__file__).with_suffix('.ps1')
    if os.name != 'nt' or not script.is_file():
        raise ValueError('当前服务器没有可用的 Windows 语音服务。')
    process = await asyncio.create_subprocess_exec(
        'powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
        '-File', str(script), action, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        output, _ = await asyncio.wait_for(process.communicate(data), 22)
        if process.returncode:
            raise ValueError('本机普通话语音服务暂不可用，请检查 Windows 语音语言包。')
        return output
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


def pcm_wav(audio):
    if not 44 < len(audio) <= MAX_FRAMES * 2 + 44:
        raise ValueError('单轮语音须为有效录音，最长 20 秒。')
    try:
        with wave.open(io.BytesIO(audio)) as stream:
            frames = stream.getnframes()
            if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, SAMPLE_RATE):
                raise ValueError('语音录音格式不正确。')
            pcm = stream.readframes(frames)
            if not 0 < frames <= MAX_FRAMES or len(pcm) != frames * 2:
                raise ValueError('语音录音不完整。')
    except (wave.Error, EOFError) as exc:
        raise ValueError('语音录音格式不正确。') from exc
    return pcm


def conversation(set_id, sid):
    with db.atomic() as con:
        storage.require_active_set(con, set_id)
        if not sid:
            return []
        session = storage.get(con, 'sessions', sid)
        if session['set_id'] != set_id:
            raise HTTPException(404, '会话不属于当前学习集。')
        conversation_history.require_visible(con, session)
        return [dict(role=m['role'], content=m['content'][:800]) for m in session['messages'][-10:]
                if m.get('role') in ('user', 'assistant') and m.get('delivery_status', 'sent') == 'sent']


async def voice_turn(ws, mode, audio, history, *, cloud_set=None, material=None):
    from . import deepseek_chat
    try:
        text = await deepseek_chat.recognize(cloud_set,audio) if cloud_set else (await native_speech('listen', pcm_wav(audio))).decode('utf-8').strip()
        if not text:
            await ws.send_json(dict(type='empty'))
            return
        await ws.send_json(dict(type='heard', text=text))
        if mode == 'dictation':
            return

        async def ignore_delta(_):
            pass

        messages = [dict(role='system', content='你是知序学习助手，正在和用户语音通话。用口语简短回答当前问题，适合直接朗读，最多三四句话。'),
                    *history[-10:], dict(role='user', content=text)]
        with model_usage.context(reasoning_task='fast', purpose='voice_chat'):
            if cloud_set:
                if material:
                    messages[-1]['content']=[*material,dict(type='text',text=text)]
                reply,_=await deepseek_chat.complete(cloud_set,messages,max_tokens=320)
                if not reply['approved']:
                    await ws.send_json(dict(type='error',message=reply['content']))
                    return
            else:
                reply, _ = await llm.stream_chat(messages, [], ignore_delta, max_tokens=320)
        answer = (reply.get('content') or '').strip()
        if not answer:
            raise ValueError('AI 本轮没有可朗读的回复，请再说一次。')
        speech = await deepseek_chat.speak(cloud_set,answer) if cloud_set else await native_speech('speak', answer.encode('utf-8'))
        if not speech.startswith(b'RIFF'):
            raise ValueError('语音回复生成失败，请重试。')
        history.extend((dict(role='user', content=text), dict(role='assistant', content=answer)))
        del history[:-10]
        await ws.send_json(dict(type='reply', text=answer))
        await ws.send_bytes(speech)
    except (TimeoutError, OSError, httpx.HTTPError):
        await ws.send_json(dict(type='error', message='本轮语音服务超时或连接失败，请再试一次。'))
    except ValueError as exc:
        await ws.send_json(dict(type='error', message=str(exc)))


async def duplex(ws, set_id, hello, identity):
    history = conversation(set_id, hello.session_id)
    if hello.mode == 'call' and not llm.configuration()['ready']:
        raise ValueError('语音通话需要已配置的 AI 服务。')
    material=[]
    if hello.speech=='deepseek':
        from . import chat_documents, deepseek_chat, research
        deepseek_chat.allow_tool()
        key=deepseek_chat.credential()
        if hello.mode=='call' and hello.source_ids:
            with db.atomic() as con:
                sources=[research.owned(con,set_id,sid) for sid in dict.fromkeys(hello.source_ids)]
            material,_=await chat_documents.context(set_id,sources,key)
    else:
        await native_speech('check_call' if hello.mode == 'call' else 'check_dictation')
    await ws.send_json(dict(type='ready'))
    queued = None
    while True:
        frame = queued or await ws.receive()
        queued = None
        if frame['type'] == 'websocket.disconnect':
            return
        audio = frame.get('bytes')
        if audio is None:
            raise ValueError('语音连接只接受音频帧。')
        if identity:
            latest = accounts.session(ws, touch=False)
            if not latest or latest['token_hash'] != identity['token_hash']:
                raise ValueError('登录会话已失效，请重新登录。')
        conversation(set_id, hello.session_id)
        turn = asyncio.create_task(voice_turn(ws, hello.mode, audio, history,cloud_set=set_id,material=material) if hello.speech=='deepseek' else voice_turn(ws,hello.mode,audio,history))
        incoming = asyncio.create_task(ws.receive())
        try:
            done, _ = await asyncio.wait((turn, incoming), return_when=asyncio.FIRST_COMPLETED)
            if incoming in done:
                queued = incoming.result()
                if queued['type'] == 'websocket.disconnect' or turn not in done:
                    return
            await turn
        finally:
            for task in (incoming, turn):
                if not task.done():
                    task.cancel()
            await asyncio.gather(incoming, turn, return_exceptions=True)
        if hello.mode == 'dictation':
            return


async def connect(ws: WebSocket, set_id: str, local_token: str):
    encrypted = ws.url.scheme == 'wss'
    scheme = 'https' if encrypted else 'http'
    origins = {f'{scheme}://{ws.url.netloc}', *filter(None, os.getenv('PLANNER_ORIGINS', '').split(','))}
    if ws.headers.get('origin') not in origins or deployment.production() and not encrypted:
        await ws.close(code=1008)
        return
    if data_paths.account_mode():
        identity = accounts.session(ws, touch=False)
        if not identity or not encrypted and not deployment.loopback(ws.url.hostname):
            await ws.close(code=1008)
            return
    else:
        identity = None
        if not ws.client or not deployment.loopback(ws.client.host):
            await ws.close(code=1008)
            return

    await ws.accept()
    owner = identity['user']['id'] if identity else 'local'
    try:
        packet = await asyncio.wait_for(ws.receive_text(), 8)
        if len(packet) > 2048:
            raise ValueError('语音连接参数无效。')
        hello = Hello.model_validate_json(packet)
        expected = identity['csrf'] if identity else local_token
        if not hmac.compare_digest(hello.csrf.encode(), expected.encode()):
            raise ValueError('语音连接校验失败，请刷新页面后重试。')
        if owner in active:
            raise ValueError('当前账号已有语音连接，请先结束上一场。')
        active.add(owner)
        try:
            tenant = data_paths.tenant(owner, kind=identity['user']['kind']) if identity else nullcontext()
            with tenant:
                profile=personal_models.bind(hello.model_selection.model_dump()) if (hello.mode=='call' or hello.speech=='deepseek') and hello.model_selection else None
                with model_usage.context(model_profile=profile):
                    await duplex(ws, set_id, hello, identity)
        finally:
            active.discard(owner)
    except WebSocketDisconnect:
        return
    except ValidationError:
        await ws.send_json(dict(type='error', fatal=True, message='语音连接参数无效。'))
    except (ValueError, HTTPException) as exc:
        await ws.send_json(dict(type='error', fatal=True, message=str(exc.detail if isinstance(exc, HTTPException) else exc)))
    except (TimeoutError, OSError, KeyError):
        await ws.send_json(dict(type='error', fatal=True, message='语音服务暂时无法连接，请重试。'))
    except Exception:
        logging.exception('Voice connection failed')
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.send_json(dict(type='error', fatal=True, message='语音连接中断，请重新连接。'))
    finally:
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.close()
