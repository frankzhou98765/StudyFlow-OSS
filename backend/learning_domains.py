"""Open-ended learning guidance, selected from the current goal only."""
import re

DOMAINS={
 'skill':dict(pattern=r'技能|Python|编程|摄影|绘画|自动化',key_conditions=['用途','已有能力','可展示成果'],diagnostic='用一个小任务确认已掌握与卡住的环节',practice='逐步完成真实作品，练习与概念配套',acceptance='独立完成、解释选择并处理一个新情况'),
 'job':dict(pattern=r'求职|应聘|岗位|面试',key_conditions=['岗位职责原文','经验差距','面试时间'],diagnostic='对照岗位要求检查项目和能力证据',practice='作品、岗位情境练习和模拟面试',acceptance='作品可演示，回答有实际经历和依据'),
 'civil_service':dict(pattern=r'考公|公务员|事业编',key_conditions=['地区','公告适用范围','笔试或面试阶段'],diagnostic='按确认适用的模块做短测',practice='分模块训练、计时综合和错因复盘',acceptance='按目标考试规则检查准确率与用时，公告缺失标待核实'),
 'postgraduate':dict(pattern=r'考研|研究生|11408',key_conditions=['参加考试年','目标专业与科目','各科基础'],diagnostic='各科分别诊断，不能用总分替代薄弱模块',practice='知识与题目配套，分科复习、模拟和回顾',acceptance='依据目标科目评分与限时标准，招生年和考试年分别记录',decision_boundary='初试年份与科目未确认时，先解释通用方法和条件分支。不能默认用户处于早期、默认完整统考科目，或建议政治先放着、无需诊断；临近初试与远期备考的取舍不同。数学和专业课也不是必然比其他科目更影响结果，取决于起点、单科要求与差距。排除或延后任何科目须有用户确认的范围、阶段及诊断依据。'),
 'certification':dict(pattern=r'考证|资格证|注册会计|软考|认证',key_conditions=['证书与等级','报考科目','适用考纲版本'],diagnostic='检查所报模块及相关先修能力',practice='概念、情境应用和适用题型配套',acceptance='按确认版本与报考模块检验，不扩展成全部科目'),
 'other_exam':dict(pattern=r'期末|期中|考试|测验',key_conditions=['考试范围','考试形式','薄弱内容'],diagnostic='用教师范围或资料中的代表题定位缺口',practice='查漏、错因归类与限时练习',acceptance='按已知评分标准验收，未知章节或页码不编造'),
}


def context(subject,content=''):
    text=subject+' '+content
    selected=[dict(family=key,**{k:v for k,v in value.items() if k!='pattern'}) for key,value in DOMAINS.items() if re.search(value['pattern'],text,re.I)]
    if any(x['family'] in ('civil_service','postgraduate','certification') for x in selected):selected=[x for x in selected if x['family']!='other_exam']
    return dict(domains=selected,open_ended=True,recommendation_role='optional_methods_and_observations',
                recommended_order_is_technical_prerequisite=False,
                guidance='这些是方法参考，不是固定问卷，也不是必须依次完成的教学流程。diagnostic、practice和acceptance提供可选练习与观察依据，不是唯一学法或强制验收动作；教学推荐顺序不等于技术必需先修。根据当前用户偏好和表现选择、组合或调整，不能因用户借助讲解或示范而诊断其不肯动手。只问影响建议的缺失条件，已有能力可跳过重复入门。其他目标依据真实目标与反馈设计，多个目标分别归属，不能混用条件。')
