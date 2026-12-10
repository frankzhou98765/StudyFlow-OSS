"""DeepSeek request policy and private, attributable conversation protocol."""
from copy import deepcopy
import json
import os
import re
from urllib.parse import urlsplit
from . import model_usage, personal_models


def official():
    return urlsplit(personal_models.base_url()).hostname == 'api.deepseek.com'


def mode():
    value = os.getenv('DEEPSEEK_THINKING', 'auto').strip().lower()
    if value not in ('auto', 'enabled', 'disabled'):
        raise ValueError('DEEPSEEK_THINKING 应为 auto、enabled 或 disabled')
    return value


def chat_task(content, *, has_materials=False, has_answers=False):
    """Only unambiguous small talk/short definitions take the fast path."""
    text = content.strip()
    if has_materials or has_answers:
        return 'complex'
    if re.fullmatch(r'(?:你好|您好|嗨|谢谢|谢谢你|早上好|晚上好|hi|hello|thanks)[！!。.?？\s]*', text, re.I):
        return 'fast'
    refers_back = re.search(r'我|刚才|之前|上次|接下来|计划|安排|修改|错误|不对|为什么|my |previous|earlier', text, re.I)
    if not refers_back and len(text) <= 48 and re.fullmatch(r'(?:什么是|解释一下|请解释一下|what is )[^，,；;。\n]{1,40}[？?。]?', text, re.I):
        return 'fast'
    return 'complex'


def enabled(messages, tools=None, json_mode=False):
    if not official():
        return False
    context=model_usage.current.get()
    profile=personal_models.active()
    if profile and profile['depth']!='auto':return profile['depth']!='off'
    if context.get('purpose')=='method_review':
        # Ordinary teaching verdicts have repeatedly exhausted their reasoning
        # allowance before emitting JSON. Keep SQL, plan and legacy reviews separate.
        return context.get('review_scope')!='ordinary_teaching'
    setting = mode()
    if setting != 'auto':
        return setting == 'enabled'
    return task_needs_reasoning(messages,tools,json_mode)


def task_needs_reasoning(messages, tools=None, json_mode=False):
    context=model_usage.current.get()
    task = context.get('reasoning_task')
    if task:
        return task not in ('fast', 'daily_arrangement')
    if tools or json_mode:
        return True
    content = next((m.get('content', '') for m in reversed(messages) if m.get('role') == 'user'), '')
    return not isinstance(content, str) or chat_task(content) != 'fast'


def automatic_level(model,messages,tools,json_mode):
    context=model_usage.current.get()
    levels=personal_models.MODELS[model].levels
    if not task_needs_reasoning(messages,tools,json_mode) or context.get('review_scope')=='ordinary_teaching':
        return 'off' if 'off' in levels else levels[0]
    if 'on' in levels:return 'on'
    if context.get('reasoning_task')=='weekly_arrangement' or context.get('purpose')=='method_review':return 'low'
    return 'high'


def effort():
    profile=personal_models.active()
    if profile and profile['depth']!='auto':return profile['depth']
    context = model_usage.current.get()
    if context.get('purpose')=='method_review' or context.get('retry_reason')=='preview_capacity' or context.get('reasoning_task') in ('daily_arrangement','weekly_arrangement'):return 'low'
    value = os.getenv('DEEPSEEK_REASONING_EFFORT', 'high').strip().lower()
    if value not in ('low', 'high', 'max'):
        raise ValueError('DEEPSEEK_REASONING_EFFORT 应为 low、high 或 max')
    return value


def fingerprint():
    from . import llm
    return dict(provider=personal_models.base_url(), model=llm.provider_model())


def protocol_record(session, message_id, messages):
    if not (official() or personal_models.active()) or not any(m.get('reasoning_content') or m.get('encrypted_content') for m in messages):
        return None
    return dict(version=1, **fingerprint(), session_id=session['id'], set_id=session['set_id'],
                message_id=message_id, messages=deepcopy(messages))


def protocol_history(session, message):
    """Read only the successful operation attached to this exact conversation."""
    if message.get('role') != 'assistant' or not message.get('operation_id') or not (official() or personal_models.active()):
        return None
    from . import db
    with db.atomic() as con:
        row = con.execute('SELECT payload FROM operations WHERE id=?', (message['operation_id'],)).fetchone()
    if not row:
        return None
    op = json.loads(row[0])
    if op.get('status') != 'succeeded' or op.get('entity') != session['id'] or op.get('scope_set_id') != session['set_id']:
        return None
    record = (op.get('checkpoint') or {}).get('chat_protocol')
    if not record or record.get('version') != 1:
        return None
    # Keep the exact provider protocol privately, but continue from the final
    # visible answer when method review corrected a provider inference.
    if record.get('public_answer_revised'):return None
    expected = dict(**fingerprint(), session_id=session['id'], set_id=session['set_id'],
                    message_id=op.get('inputs', {}).get('client_message_id'))
    if any(record.get(key) != value for key, value in expected.items()):
        return None
    return deepcopy(record['messages'])


def operation_timeout(op):
    if op.get('planner_protocol') == 3:
        return 900
    if op.get('model_profile') and op.get('mode')=='llm':return 600
    if op.get('mode') != 'llm' or not official() or mode() == 'disabled':
        return 180
    # A fast first response may request a tool and upgrade within the same
    # operation. Its HTTP timeout remains short; the outer budget allows repair.
    return 600 if op['kind'] in ('conversation', 'message', 'outline', 'proposal', 'route') else 180
