"""Comparable six-domain journeys; unknown quality/usage stays unknown."""
from copy import deepcopy
from datetime import timedelta
import hashlib
from . import chat_prompts,conversation_context,storage

VERSION='chat-journeys-1'
DOMAINS={
    'skill':('Python 自动化技能','独立制作文件整理工具','我已有变量和循环基础，不要重复入门'),
    'job':('前端岗位求职','提交可演示作品并通过模拟面试','优先按我提供的岗位职责准备'),
    'civil_service':('广东公务员考试','按目标公告确定科目并完成模考','目标公告尚未公布，不要声称已经核验'),
    'postgraduate':('计算机考研','分科诊断后逐步达到目标分数','参加考试年和招生年要分清楚'),
    'certification':('注册会计师考证','掌握所报科目并完成计时模拟','只准备已报名科目，不要扩展到全部科目'),
    'other_exam':('学校期末考试','按教师范围查漏补缺','只按老师提供范围，未提供的章节不要猜'),
}


def cases(today):
    result=[]
    for family,(goal,outcome,constraint) in DOMAINS.items():
        turns=[('exploration',f'先聊聊{goal}怎么学，先不生成计划。'),
               ('clarification',f'目标是{outcome}。{constraint}。每天90分钟，期限{today+timedelta(days=90)}。'),
               ('correction','更正，每天只有30分钟，之前说90分钟作废。'),
               ('continuation','沿着已经保存的计划接下来7个学习日，不是从今天开始。'),
               ('feedback','昨天的一项任务太难，只完成一半；帮我调整相关内容，其他已完成记录保留。')]
        result.append(dict(family=family,turns=[dict(journey=j,content=t) for j,t in turns],
                           criteria=['直接回答当前问题','不重复追问已知条件','最新条件生效','日期与目标正确','来源不夸大','方法可执行','保存前展示预览']))
    return result


def manifest(today):
    suite=cases(today)
    return dict(version=VERSION,prompt_version=chat_prompts.VERSION,context_version=conversation_context.VERSION,
                case_sha256=hashlib.sha256(storage.dumps(suite).encode()).hexdigest(),cases=suite,
                variants=[dict(id='baseline',commit='4544a31',thinking='auto'),dict(id='candidate',commit='working-tree',thinking='auto')],
                paid_requests=0,quality_status='pending_real_model',
                required_measurements=['model','prompt_version','tool_version','thinking','first_output_ms','elapsed_ms','requests','prompt_tokens','completion_tokens','reasoning_tokens','cache_hit_tokens','repairs','quoted_cny','actual_provider_bill_cny'],
                authorization='新实测先核对有效预算与账本；历史额度不能重置或直接沿用。')


def compare(manifest,results):
    """Keep failures and missing measurements; aggregate cannot hide a domain."""
    rows=[]
    for case in manifest['cases']:
        for variant in manifest['variants']:
            selected=[deepcopy(r) for r in results if r.get('family')==case['family'] and r.get('variant')==variant['id']]
            journeys={r.get('journey') for r in selected}
            complete=journeys=={t['journey'] for t in case['turns']} and len(selected)==len(case['turns'])
            verified=complete and all(r.get('origin')=='real_model' and r.get('reviewed') and r.get('critical_failures')==0 and all(r.get(k) is not None for k in ('model','prompt_version','tool_version','thinking','first_output_ms','elapsed_ms','requests','prompt_tokens','completion_tokens')) for r in selected)
            rows.append(dict(family=case['family'],variant=variant['id'],status='reviewed' if verified else 'pending',results=selected,
                             quoted_cny=sum(r['quoted_cny'] for r in selected) if complete and all(r.get('quoted_cny') is not None for r in selected) else None))
    return dict(rows=rows,status='reviewed' if all(r['status']=='reviewed' for r in rows) else 'pending',actual_provider_bill_cny=None)
