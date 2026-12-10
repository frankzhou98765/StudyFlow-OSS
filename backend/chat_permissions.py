"""Recognize an explicit, current request to keep planning actions off this turn."""
import re

from .chat_prompts import NEGATED_ACTION, request_clauses


PREVIEW_TOOLS = frozenset({
    'request_plan', 'request_schedule', 'present_learning_proposal', 'present_followup_window',
    'repair_learning_proposal_dates', 'revise_learning_proposal', 'propose_feedback_adjustment',
    'propose_adjustment',
})
DISCUSS = re.compile(r'(?:先|只|仅)(?:是|想|要|需要|跟我|和我|帮我)?(?:讨论|聊|讲讲|谈谈|问问|问|了解|解释)')
PLAN = re.compile(r'(?:生成|制定|创建|建立|做|排|安排).{0,7}?(?:计划|任务|日程|学习日)|排期|预览')
CONDITIONAL = re.compile(r'(?:等|如果|假如|以后|将来|下次|之前|如何|怎么|怎样)')
DECLINED_ARRANGEMENT = re.compile(r'(?:先别|别|暂不|不要|不用|不必)(?:再|替我|帮我|给我|现在|做)*安排')
DEFERRED = re.compile(r'留到|留待|等到|以后再|下次再|暂缓|先放一放')


def discussion_only(message):
    """A later explicit request for a preview can replace an earlier opt-out."""
    declined = False
    for clause in request_clauses(message):
        for part in re.split(r'然后|但(?:是)?|改为|改成|现在请', clause):
            if DISCUSS.search(part) or DECLINED_ARRANGEMENT.search(part):
                declined = True
                continue
            for action in PLAN.finditer(part):
                prefix = part[:action.start()]
                if NEGATED_ACTION.search(prefix) or DEFERRED.search(part[action.end():]):
                    declined = True
                elif not CONDITIONAL.search(prefix):
                    declined = False
    return declined
