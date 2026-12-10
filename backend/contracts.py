from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator, field_validator,model_serializer
from .planner import today
from urllib.parse import urlsplit
from .availability import BudgetPeriod
from .question_options import MAX_OPTION_IDS

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Summary(StrictModel):
    subject: str = Field(min_length=2, max_length=80)
    outcome: str = Field(min_length=2, max_length=300)
    baseline: str = Field(min_length=1, max_length=100)
    start_date: date
    deadline: date
    available_weekdays: list[StrictInt] = Field(min_length=1, max_length=7)
    daily_budget: StrictInt = Field(ge=1, le=1440)
    weekday_minutes: dict[str,StrictInt] | None = None
    weekday_minutes_from: date | None = None
    availability_history:list[BudgetPeriod]=Field(default_factory=list,max_length=256)
    buffer_percent: StrictInt = Field(default=10, ge=0, le=30)
    preferred_method: str = Field(default='练习与项目', max_length=200)
    fixed_deadline: date | None = None
    fixed_deadline_label: str = Field(default='', max_length=80)

    @model_serializer(mode='wrap')
    def sparse_availability(self,handler):
        from .availability import sparse_dump
        return sparse_dump(self,handler)

    @field_validator('weekday_minutes')
    @classmethod
    def weekday_budget(cls,value):
        from .availability import normalize
        return normalize(value)

    @model_validator(mode='after')
    def constraints(self):
        if self.start_date < today() or self.deadline < self.start_date:
            raise ValueError('开始日期不能早于今天，结束日期不能早于开始日期')
        if len(set(self.available_weekdays)) != len(self.available_weekdays) or any(n not in range(1,8) for n in self.available_weekdays):
            raise ValueError('可学习日必须为不重复的周一至周日')
        if self.fixed_deadline and self.deadline > self.fixed_deadline:
            raise ValueError('本期学习期限不能晚于已确认的考试／面试日期')
        return self

class CurriculumSource(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(default='', max_length=2000)
    excerpt: str = Field(default='', max_length=2000)

    @field_validator('url')
    @classmethod
    def safe_link(cls, value):
        if value and (urlsplit(value).scheme not in ('https','http') or not urlsplit(value).netloc):
            raise ValueError('来源链接应为 http 或 https 地址')
        return value

class CurriculumModule(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    kind: Literal['subject','technology'] = 'subject'
    requirements: str = Field(min_length=1, max_length=1000)
    baseline: str = Field(min_length=1, max_length=300)
    priority: Literal['high','normal','low'] = 'normal'
    estimated_minutes: StrictInt = Field(default=0, ge=0)
    sources: list[CurriculumSource] = Field(default_factory=list, max_length=10)

    @field_validator('name', 'requirements', 'baseline', mode='before')
    @classmethod
    def trim_required(cls, value):
        return value.strip() if isinstance(value,str) else value

class CourseMaterial(StrictModel):
    kind: Literal['book','syllabus','notes'] = 'book'
    title: str = Field(min_length=1, max_length=200)
    edition: str = Field(default='', max_length=100)
    url: str = Field(default='', max_length=2000)
    content: str = Field(default='', max_length=30000)

    @field_validator('title','edition','url',mode='before')
    @classmethod
    def trim(cls,value): return value.strip() if isinstance(value,str) else value

    @field_validator('url')
    @classmethod
    def safe_url(cls,value):
        if value and (urlsplit(value).scheme not in ('http','https') or not urlsplit(value).hostname): raise ValueError('资料链接须使用完整的http或https地址')
        return value

class CourseSource(CourseMaterial):
    id: str = Field(min_length=1, max_length=80)

class CourseNode(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    parent_id: str | None = None
    kind: Literal['subject','branch','book','chapter']
    name: str = Field(min_length=1, max_length=200)
    outcome: str = Field(default='', max_length=1000)
    source_id: str | None = None
    edition: str = Field(default='', max_length=100)

class CourseRequirement(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    node_id: str
    title: str = Field(min_length=1, max_length=500)
    source_id: str | None = None
    quote: str = Field(default='', max_length=1000)

class CourseCatalog(StrictModel):
    nodes: list[CourseNode] = Field(min_length=1)
    sources: list[CourseSource] = Field(default_factory=list)
    requirements: list[CourseRequirement] = Field(default_factory=list)
    planning_method: Literal['model'] | None = None
    design: dict[str, str | list[str]] | None = None

class Stage(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    outcome: str = Field(min_length=1, max_length=500)
    acceptance: str = Field(min_length=1, max_length=1000)
    minutes: StrictInt = Field(ge=1)
    dependencies: list[str] = Field(default_factory=list)
    dependency_gap_days: StrictInt | None = Field(default=None, ge=0)
    kind: Literal['learn','practice','review'] = 'learn'
    module_id: str | None = Field(default=None, min_length=1, max_length=80)
    not_before: date | None = None
    due_date: date | None = None
    course_node_id: str | None = None
    requirement_ids: list[str] = Field(default_factory=list)

class OutlineInput(StrictModel):
    stages: list[Stage] = Field(min_length=1)
    modules: list[CurriculumModule] = Field(default_factory=list)
    course_catalog: CourseCatalog | None = None

class RouteMilestone(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    outcome: str = Field(min_length=1, max_length=600)
    topics: list[str] = Field(min_length=1)
    estimated_minutes: StrictInt | None = Field(default=None, ge=1)
    current_stage_ids: list[str] = Field(default_factory=list)
    start_date: date | None = None
    end_date: date | None = None

    @field_validator('id','name','outcome',mode='before')
    @classmethod
    def trim(cls,value): return value.strip() if isinstance(value,str) else value

    @field_validator('topics')
    @classmethod
    def topics_valid(cls, values):
        if any(not v.strip() or len(v)>100 for v in values): raise ValueError('路线知识范围须为1–100字')
        return values

class PlanningScope(StrictModel):
    period_focus: str = Field(min_length=1, max_length=300)
    period_acceptance: str = Field(min_length=1, max_length=1000)
    milestones: list[RouteMilestone] = Field(min_length=1)
    remaining_work: list[str] = Field(default_factory=list)
    full_plan: bool = False

    @field_validator('period_focus','period_acceptance',mode='before')
    @classmethod
    def trim(cls,value): return value.strip() if isinstance(value,str) else value

    @field_validator('remaining_work')
    @classmethod
    def bounded_work(cls,values):
        if any(not v.strip() or len(v)>600 for v in values): raise ValueError('后续工作须为1–600字')
        return values

class Revision(StrictModel):
    expected_revision: StrictInt = Field(ge=1)

class ChatRetry(Revision):
    repair_task_id: str | None = Field(default=None,min_length=1,max_length=100)

class QuestionAnswer(StrictModel):
    question_id: str = Field(min_length=1,max_length=100)
    option_ids: list[str] = Field(min_length=1,max_length=MAX_OPTION_IDS)

class CardAnswer(StrictModel):
    question_id: str = Field(min_length=1,max_length=100)
    option_ids: list[str] = Field(default_factory=list,max_length=MAX_OPTION_IDS)
    custom_text: str = Field(default='',max_length=2000)

class SessionInput(StrictModel):
    set_id: str
    intent: Literal['create_plan','adjust_plan'] = 'create_plan'
    goal_id: str | None = None

    @model_validator(mode='after')
    def target(self):
        if (self.intent=='adjust_plan') != bool(self.goal_id):
            raise ValueError('调整对话需要明确目标；新建规划不绑定已有目标')
        return self

class ConversationInput(StrictModel):
    set_id:str
    goal_id:str | None = None
    reuse_existing:bool=False

class Message(Revision):
    content: str = Field(min_length=1,max_length=2000)
    client_message_id: str = Field(min_length=1,max_length=100)
    answer: QuestionAnswer | None = None
    start: SessionInput | None = None

SearchMode = Literal['off', 'web', 'academic']

class ChatImage(StrictModel):
    filename: str = Field(min_length=1,max_length=250)
    mime_type: Literal['image/png','image/jpeg','image/webp']
    data: str = Field(min_length=1,max_length=5592408)

class ModelSelection(StrictModel):
    model: str = Field(min_length=1,max_length=100)
    depth: Literal['auto','off','on','low','medium','high','max'] = 'auto'

class ModelKeyVersion(StrictModel):
    revision: str | None = Field(default=None,max_length=64)

class PersonalModelKey(ModelKeyVersion):
    api_key: str = Field(min_length=8,max_length=2048,repr=False)

class ChatMessage(Revision):
    flash_qa: bool = Field(default=False,exclude_if=lambda enabled:not enabled)
    model_selection: ModelSelection | None = None
    content: str = Field(min_length=1)
    client_message_id: str = Field(min_length=1,max_length=100)
    answer: QuestionAnswer | None = None
    answers: list[CardAnswer] | None = Field(default=None,max_length=64)
    web_enabled: bool = True
    search_mode: SearchMode | None = None
    source_ids: list[str] = Field(default_factory=list)
    images: list[ChatImage] = Field(default_factory=list,max_length=3)
    supersede: bool = False
    start: ConversationInput | None = None

    @model_validator(mode='after')
    def one_answer_format(self):
        if self.answer is not None and self.answers is not None:
            raise ValueError('请使用一种答案格式提交')
        return self

class ConversationGoal(Revision):
    goal_id:str|None=None

class SummaryUpdate(Revision):
    fields: Summary

class OutlineRequest(Revision):
    instruction: str = Field(default='',max_length=2000)
    complete_plan: bool = False
    organize_courses: bool = False
    materials: list[CourseMaterial] = Field(default_factory=list)

class OutlineEdit(Revision):
    stages: list[Stage] = Field(min_length=1)
    modules: list[CurriculumModule] | None = None
    planning_scope: PlanningScope | None = None
    course_catalog: CourseCatalog | None = None

class Confirmation(Revision):
    outline_version: StrictInt
    summary_revision: StrictInt
    content_hash: str = Field(min_length=1,max_length=100)
    calendar_revision: StrictInt | None = Field(default=None, ge=1)
    acknowledge_period: bool = False
    schedule_start: date | None = None
    allow_overload: bool = False

class SetInput(StrictModel):
    name: str = Field(min_length=1,max_length=100)
    subject: str = Field(default='',max_length=80)
    description: str = Field(default='',max_length=500)

    @field_validator('name', 'subject', 'description', mode='before')
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

class SetEdit(Revision):
    name: str | None = Field(default=None,min_length=1,max_length=100)
    subject: str | None = Field(default=None,max_length=80)
    description: str | None = Field(default=None,max_length=500)
    archived: bool | None = None
    primary_goal_id: str | None = None

    @field_validator('name', 'subject', 'description', mode='before')
    @classmethod
    def trim(cls, value):
        if value is None: raise ValueError('名称、方向和描述不能为 null')
        return value.strip() if isinstance(value, str) else value

class EventInput(StrictModel):
    title: str = Field(min_length=1,max_length=100)
    type: Literal['exam','study_block','unavailable']
    date: date
    goal_id: str | None = None
    start_time: str | None = Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    end_time: str | None = Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    minutes: StrictInt = Field(default=0,ge=0,le=1440)
    review_deadline: date | None = None
    expected_revision: StrictInt = Field(ge=1)

    @model_validator(mode='after')
    def times(self):
        if bool(self.start_time) != bool(self.end_time) or (self.start_time and self.start_time >= self.end_time):
            raise ValueError('开始与结束时间须成对填写，结束晚于开始')
        if self.review_deadline and self.review_deadline > self.date:
            raise ValueError('复习截止日不能晚于考试日期')
        return self

class AllocationEdit(Revision):
    goal_id: str
    date: date
    start_time: str | None = Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    end_time: str | None = Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    time_origin: Literal['explicit','estimated'] = 'explicit'

class ProposalInput(Revision):
    message: str = Field(min_length=2,max_length=2000)

class Checkin(Revision):
    task_id: str
    status: Literal['done','partial','pending']
    actual_minutes: StrictInt = Field(ge=0)
    difficulty: StrictInt | None = Field(default=None,ge=1,le=5)
    note: str = Field(default='',max_length=1000)

class TaskEdit(Revision):
    title: str = Field(min_length=1,max_length=120)
    description: str = Field(min_length=1,max_length=2000)
    completion_standard: str | None = Field(default=None,min_length=1)

class Budget(StrictModel):
    daily_budget: StrictInt = Field(ge=1,le=1440)
    calendar_revision: StrictInt = Field(ge=1)

class Participation(Revision):
    participates: bool


class TimerConfig(StrictModel):
    mode: Literal['timer', 'pomodoro'] = 'pomodoro'
    color: Literal['ice','peach','orchid','cream','leaf','lilac','wheat','ivory','charcoal'] = 'lilac'
    focus_minutes: StrictInt = Field(default=25, ge=1, le=120)
    break_minutes: StrictInt = Field(default=5, ge=1, le=30)


class TimerPreference(TimerConfig):
    preset_id: str | None = Field(default=None, min_length=1, max_length=100)


class TimerPreset(TimerConfig):
    name: str = Field(min_length=1, max_length=80)

    @field_validator('name')
    @classmethod
    def named(cls, name):
        if not name.strip():
            raise ValueError('请输入计时器名称')
        return name.strip()


class FocusStart(TimerConfig):
    goal_id: str = Field(min_length=1, max_length=100)
    set_id: str | None = Field(default=None,min_length=1,max_length=100)
    task_id: str | None = Field(default=None,min_length=1,max_length=100)
    module_id: str | None = Field(default=None,min_length=1,max_length=100)
    course_node_id: str | None = Field(default=None,min_length=1,max_length=100)


class FocusAction(Revision):
    action: Literal['pause', 'resume', 'finish', 'break', 'dismiss', 'discard']


class FocusReview(Revision):
    goal_revision: StrictInt | None = Field(default=None,ge=1)
    status: Literal['pending', 'partial', 'done'] | None = None
    actual_minutes: StrictInt | None = Field(default=None,ge=0)
    difficulty: StrictInt | None = Field(default=None,ge=1,le=5)
    note: str = Field(default='', max_length=1000)


class ReminderInput(StrictModel):
    kind: Literal['allocation', 'event', 'weekly']
    source_id: str | None = Field(default=None, max_length=100)
    goal_id: str | None = Field(default=None, max_length=100)
    set_id: str | None = Field(default=None, max_length=100)
    title: str = Field(default='', max_length=100)
    weekdays: list[StrictInt] = Field(default_factory=list, max_length=7)
    at_time: str = Field(default='09:00', pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    advance_minutes: StrictInt = Field(default=10, ge=0, le=10080)
    enabled: bool = True

    @model_validator(mode='after')
    def shape(self):
        if self.kind == 'weekly':
            if not self.title.strip() or not self.weekdays or any(d < 1 or d > 7 for d in self.weekdays) or len(set(self.weekdays)) != len(self.weekdays):
                raise ValueError('请填写名称并选择有效且不重复的星期')
            if self.source_id or self.goal_id or self.advance_minutes:
                raise ValueError('每周提醒使用指定时刻，不绑定单条安排')
        elif not self.source_id or (self.kind == 'allocation' and not self.goal_id):
            raise ValueError('请选择有效的日历安排')
        return self


class ReminderEdit(ReminderInput, Revision):
    pass


class ReminderClaim(StrictModel):
    client_id: str = Field(min_length=8, max_length=100)


class ReminderAction(ReminderClaim, Revision):
    action: Literal['start', 'dismiss', 'snooze']
    minutes: Literal[5, 10, 30] = 10


class ReminderSettings(Revision):
    enabled: bool
    sound: bool
