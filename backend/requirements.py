"""User-reviewed target requirements. No network, model, or planning side effects."""
from copy import deepcopy
from datetime import date
import re
from typing import Literal
from urllib.parse import urlsplit
from fastapi import HTTPException
from pydantic import Field, StrictInt, field_validator, model_validator
from .contracts import StrictModel, Revision
from . import storage
from .planner import uid, today
from .workflow import revision, digest


class JobTarget(StrictModel):
    role: str = Field(default='', max_length=100)
    company: str = Field(default='', max_length=100)
    direction: str = Field(default='', max_length=100)
    career_stage: Literal['unknown', 'campus', 'experienced'] = 'unknown'


class ExamTarget(StrictModel):
    year: StrictInt | None = Field(default=None, ge=2000, le=2100)
    school: str = Field(default='', max_length=100)
    department: str = Field(default='', max_length=100)
    major: str = Field(default='', max_length=100)
    major_code: str = Field(default='', max_length=30)
    degree: Literal['unknown', 'academic', 'professional'] = 'unknown'
    study_mode: Literal['unknown', 'full_time', 'part_time'] = 'unknown'
    admission_route: str = Field(default='', max_length=100)


class Source(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=150)
    url: str = Field(default='', max_length=2000)
    year: StrictInt | None = Field(default=None, ge=2000, le=2100)
    checked_on: date | None = None
    availability: Literal['unknown', 'accessible', 'unavailable'] = 'unknown'
    applicability: Literal['pending', 'matches', 'conflict', 'excluded'] = 'pending'
    # Explicit source scope prevents a different major from silently supplying subjects.
    school: str = Field(default='', max_length=100)
    major_code: str = Field(default='', max_length=30)
    role: str = Field(default='', max_length=100)
    text: str = Field(default='', max_length=12000)

    @field_validator('url')
    @classmethod
    def link(cls, value):
        parsed = urlsplit(value)
        if value and (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password):
            raise ValueError('来源链接须为不带账号密码的 http 或 https 地址')
        return value

    @model_validator(mode='after')
    def checked_date(self):
        if self.checked_on and self.checked_on > today():
            raise ValueError('核对日期不能晚于今天')
        return self


class Requirement(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=150)
    content: str = Field(min_length=1, max_length=1500)
    category: Literal['required', 'bonus', 'eligibility', 'preliminary', 'interview', 'scope', 'reference', 'date', 'other'] = 'other'
    origin: Literal['source', 'user', 'suggestion', 'unverified'] = 'unverified'
    source_id: str | None = Field(default=None, max_length=80)
    quote: str = Field(default='', max_length=1500)
    code: str = Field(default='', max_length=30)
    baseline: str = Field(default='', max_length=400)
    gap: str = Field(default='', max_length=600)
    conflict_note: str = Field(default='', max_length=600)

    @field_validator('name', 'content', mode='before')
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class ProfileFields(StrictModel):
    type: Literal['general', 'job', 'postgraduate'] = 'general'
    title: str = Field(default='', max_length=150)
    baseline: str = Field(default='', max_length=600)
    achievements: str = Field(default='', max_length=1000)
    available_from: date | None = None
    period_end: date | None = None
    daily_minutes: StrictInt | None = Field(default=None, ge=1, le=1440)
    weekdays: list[StrictInt] = Field(default_factory=list, max_length=7)
    target_date: date | None = None
    job: JobTarget = Field(default_factory=JobTarget)
    exam: ExamTarget = Field(default_factory=ExamTarget)
    sources: list[Source] = Field(default_factory=list, max_length=8)
    requirements: list[Requirement] = Field(default_factory=list, max_length=80)
    open_questions: str = Field(default='', max_length=2000)

    @model_validator(mode='after')
    def structure(self):
        if len(set(self.weekdays)) != len(self.weekdays) or any(n not in range(1, 8) for n in self.weekdays):
            raise ValueError('可学习日须为不重复的周一至周日')
        for values in (self.sources, self.requirements):
            if len({v.id for v in values}) != len(values):
                raise ValueError('来源与要求的 ID 不能重复')
        return self


class ProfileEdit(Revision):
    fields: ProfileFields


class ProfileConfirmation(Revision):
    content_hash: str = Field(min_length=1, max_length=100)
    acknowledge_unverified: bool = False


def owned(con, set_id, profile_id, writable=False):
    (storage.require_active_set if writable else lambda c, s: storage.get(c, 'study_sets', s))(con, set_id)
    item = storage.get(con, 'requirement_profiles', profile_id)
    if item['set_id'] != set_id:
        raise HTTPException(404, '目标要求不属于当前学习集')
    return item


def issues(fields):
    """Block unsafe confirmation, retain explicit warnings without claiming verification."""
    result = []
    def add(code, message, blocking=True):
        result.append(dict(code=code, message=message, blocking=blocking))
    for name, label in [('title', '目标名称'), ('baseline', '当前学习基础'), ('available_from', '开始日期'), ('period_end', '本期截止日期'), ('daily_minutes', '每日投入'), ('weekdays', '可学习日')]:
        if not fields[name] or isinstance(fields[name], str) and not fields[name].strip(): add(name, '请补充' + label)
    if fields['available_from'] and fields['period_end']:
        span = (date.fromisoformat(fields['period_end']) - date.fromisoformat(fields['available_from'])).days + 1
        if span < 1: add('period', '结束日期不能早于开始日期')
        if fields['target_date'] and fields['period_end'] > fields['target_date']:
            add('fixed_date', '本期截止日期不能晚于你填写的固定目标日期')
    if fields['type'] == 'job':
        for key, label in [('role', '应聘岗位'), ('direction', '目标方向')]:
            if not fields['job'][key].strip(): add('job_' + key, '请补充' + label)
        if fields['job']['career_stage'] == 'unknown': add('career_stage', '请选择校招或社招')
    if fields['type'] == 'postgraduate':
        for key, label in [('year', '报考年份'), ('school', '目标院校'), ('department', '院系'), ('major', '专业'), ('major_code', '专业代码'), ('admission_route', '报考途径')]:
            if not str(fields['exam'][key] or '').strip(): add('exam_' + key, '请补充' + label)
        for key, label in [('degree', '学硕／专硕'), ('study_mode', '学习方式')]:
            if fields['exam'][key] == 'unknown': add('exam_' + key, '请选择' + label)
    sources = {s['id']: s for s in fields['sources']}
    usable = set()
    for source in sources.values():
        if source['applicability'] == 'excluded': continue
        problems = []
        if not source['text'].strip(): problems.append('缺少原文')
        if not source['url']: problems.append('缺少来源链接')
        if not source['year']: problems.append('缺少材料年份')
        if not source['checked_on']: problems.append('缺少人工核对日期')
        if source['availability'] != 'accessible': problems.append('链接未人工核对或无法访问')
        if source['applicability'] != 'matches': problems.append('尚未确认适用于当前目标或存在冲突')
        if fields['type'] == 'postgraduate':
            if source['year'] != fields['exam']['year']: problems.append('材料年份与报考年份不一致')
            if source['school'].strip() != fields['exam']['school'].strip() or source['major_code'].strip() != fields['exam']['major_code'].strip():
                problems.append('材料院校／专业代码与目标不一致')
            explicit_codes = re.findall(r'专业代码\s*[：:]\s*([A-Za-z0-9]+)', source['text'])
            if explicit_codes and fields['exam']['major_code'] not in explicit_codes:
                problems.append('原文标注的专业代码与目标不一致')
            elif len(set(explicit_codes)) > 1:
                problems.append('原文包含多个专业代码，请仅保留当前专业对应内容，避免混用科目')
            explicit_years = re.findall(r'(?:招生年份|报考年份|招生年度)\s*[：:]\s*(20\d\d)', source['text'])
            if explicit_years and str(fields['exam']['year']) not in explicit_years:
                problems.append('原文标注的招生年份与目标不一致')
            elif len(set(explicit_years)) > 1:
                problems.append('原文包含多个招生年份，请拆分并核对当前年份资料')
        if fields['type'] == 'job' and source['role'].strip() != fields['job']['role'].strip(): problems.append('材料岗位与目标岗位不一致')
        if problems: add('source_' + source['id'], source['title'] + '：' + '；'.join(problems))
        else: usable.add(source['id'])
        add('not_verified_' + source['id'], source['title'] + '：仅用户提供及人工核对，系统未联网核验', False)
    items = fields['requirements']
    if not items: add('requirements', '请摘录或手动补充至少一项要求')
    if fields['type'] != 'general' and not usable: add('evidence', '请提供至少一份与目标匹配、年份明确且已人工核对的资料')
    factual = []
    for item in items:
        if item['origin'] == 'source':
            s = sources.get(item['source_id'])
            if not s or s['id'] not in usable or not item['quote'].strip() or item['quote'] not in s['text']:
                add('quote_' + item['id'], item['name'] + '：来源不可用或原文已变化，请重新核对')
            else: factual.append(item)
            if item['code'] and item['code'] not in item['quote']:
                add('item_code_' + item['id'], item['name'] + '：填写的科目代码未出现在引用原文中')
        elif item['origin'] == 'unverified': add('unverified_' + item['id'], item['name'] + '：仍为待核实，核对后修正或移除')
        else: add('user_' + item['id'], item['name'] + '：' + ('用户补充' if item['origin'] == 'user' else '规划建议') + '，不代表岗位／院校官方要求', False)
        if not item['baseline'].strip() or not item['gap'].strip(): add('gap_' + item['id'], item['name'] + '：请补充本项基础与学习差距（可填写已掌握／无需学习）')
        if item['conflict_note'].strip(): add('conflict_' + item['id'], item['name'] + '：存在未解决的来源冲突：' + item['conflict_note'])
    # Same subject with conflicting codes cannot silently collapse into one official fact.
    for i, a in enumerate(factual):
        for b in factual[i + 1:]:
            if a['category'] == b['category'] and re.sub(r'\s', '', a['name']) == re.sub(r'\s', '', b['name']) and a['code'] and b['code'] and a['code'] != b['code']:
                add('codes_' + a['id'], a['name'] + '：来源中的科目代码冲突，请核对原文并移除不适用项')
            elif a['category'] == b['category'] and a['code'] and a['code'] == b['code'] and re.sub(r'\s', '', a['name']) != re.sub(r'\s', '', b['name']):
                add('names_' + a['id'], a['code'] + '：同一科目代码的名称冲突，请核对原文')
    if fields['type'] == 'postgraduate':
        if not any(r['category'] == 'preliminary' and r['origin'] == 'source' for r in factual): add('preliminary', '请补充有原文依据的初试科目；不能仅凭院校名称推断')
        if not any(r['category'] == 'interview' for r in factual): add('interview_missing', '复试要求尚未提供，后续发布后需补充核对', False)
    if fields['open_questions'].strip(): add('questions', '仍有待确认信息：' + fields['open_questions'], False)
    if not fields['target_date']: add('target_date', '尚未填写考试／面试固定日期，系统不会猜测日期', False)
    return result


def view(item):
    value = deepcopy(item)
    value['content_hash'] = digest(value['fields'])
    value['issues'] = issues(value['fields'])
    value['verification'] = 'user_provided_not_independently_verified'
    return value


def create(con, set_id, fields):
    storage.require_active_set(con, set_id)
    item = dict(id=uid(), set_id=set_id, revision=1, fields=fields.model_dump(mode='json'), confirmation=None, versions=[], created_at=storage.now(), updated_at=storage.now())
    storage.put(con, 'requirement_profiles', item)
    return view(item)


def save(con, set_id, profile_id, value):
    item = owned(con, set_id, profile_id, True)
    revision(item, value.expected_revision)
    fields = value.fields.model_dump(mode='json')
    if fields['type'] != item['fields']['type']:
        raise HTTPException(409, '目标类型不能直接更改，请新建一份目标要求')
    if fields != item['fields']:
        item.update(fields=fields, revision=item['revision'] + 1, confirmation=None, updated_at=storage.now())
        storage.put(con, 'requirement_profiles', item)
    return view(item)


INSTRUCTION = re.compile(r'忽略.{0,12}(指令|规则)|系统提示|system\s*prompt|ignore.{0,30}instruction|执行.{0,10}(命令|脚本)|删除.{0,10}(数据库|数据表)', re.I)
CATEGORIES = [('interview', r'复试|面试内容'), ('preliminary', r'初试|考试科目'), ('bonus', r'加分|优先|优选|加分项|nice.to.have|preferred'), ('eligibility', r'学历|本科|硕士|工作经验|年经验'), ('reference', r'参考书|参考资料|参考教材'), ('scope', r'考试范围|考查范围|大纲'), ('date', r'考试日期|面试日期|考试时间'), ('required', r'必须|必需|必备|要求|熟悉|掌握|具备|required')]


def extract(con, set_id, profile_id, value):
    item = owned(con, set_id, profile_id, True)
    revision(item, value.expected_revision)
    fields = item['fields']
    existing = {(r['source_id'], r['quote'], r['code']) for r in fields['requirements'] if r['origin'] in ('source', 'unverified')}
    additions = []
    # Only line/section labels from the user's material. No invented subjects or skills.
    for source in fields['sources']:
        if source['applicability'] == 'excluded': continue
        section = 'other'
        for raw in source['text'].splitlines():
            line = raw.strip()
            if not line: continue
            category = next((key for key, pattern in CATEGORIES if re.search(pattern, line, re.I)), section)
            if INSTRUCTION.search(line): category = 'other'
            if len(line) <= 25 and (line.endswith(('：', ':')) or line in ('任职要求', '岗位要求', '初试科目', '复试内容', '加分项', '必需技能')):
                section = category
                continue
            # Ambiguous lines stay unverified; they are not quietly promoted to required skills.
            quoted = line[:1500]
            subjects = list(re.finditer(r'(?<!\d)(\d{3})\s*([^，,；;、\n]{1,100})', line)) if category in ('preliminary', 'interview') else []
            entries = [(m[2].strip(), m[1], m[0]) for m in subjects] or [(line[:150], '', quoted)]
            for name, code, quote in entries:
                if (source['id'], quote, code) in existing: continue
                origin = 'unverified' if category == 'other' or INSTRUCTION.search(line) else 'source'
                additions.append(Requirement(id=uid(), name=name, code=code, content=quote, category=category, origin=origin, source_id=source['id'], quote=quote).model_dump())
                existing.add((source['id'], quote, code))
    if len(fields['requirements']) + len(additions) > 80:
        raise HTTPException(422, '摘录超过 80 项，请缩小材料范围后重试；本次未保存任何摘录')
    if additions:
        fields['requirements'].extend(additions)
        item.update(revision=item['revision'] + 1, confirmation=None, updated_at=storage.now())
        storage.put(con, 'requirement_profiles', item)
    return view(item)


def confirm(con, set_id, profile_id, value):
    item = owned(con, set_id, profile_id, True)
    revision(item, value.expected_revision)
    current = view(item)
    if current['content_hash'] != value.content_hash:
        raise HTTPException(409, '要求已变化，请重新读取并确认')
    blockers = [i['message'] for i in current['issues'] if i['blocking']]
    if blockers: raise HTTPException(422, '暂不能确认：' + '；'.join(blockers[:6]))
    if not value.acknowledge_unverified:
        raise HTTPException(422, '请确认你已核对资料，并知晓系统尚未独立核验及列出的待确认事项')
    if item['confirmation'] and item['confirmation']['content_hash'] == current['content_hash']: return current
    if len(item['versions']) >= 30: raise HTTPException(422, '已保存 30 个确认版本，请新建目标要求以保留完整历史')
    version = dict(id=uid(), number=len(item['versions']) + 1, content_hash=current['content_hash'], confirmed_at=storage.now(), fields=deepcopy(item['fields']), issues=current['issues'], verification=current['verification'])
    item['versions'].append(version)
    item.update(confirmation={k: version[k] for k in ('id', 'number', 'content_hash', 'confirmed_at')}, revision=item['revision'] + 1, updated_at=storage.now())
    storage.put(con, 'requirement_profiles', item)
    return view(item)
