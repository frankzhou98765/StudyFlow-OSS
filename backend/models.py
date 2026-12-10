from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, model_validator

from .contracts import ModelSelection

class GoalInput(BaseModel):
    model_selection: ModelSelection | None = None
    title: str = Field(min_length=2, max_length=100)
    subject: str = Field(min_length=2, max_length=80)
    level: str = Field(min_length=1, max_length=80)
    start_date: date
    end_date: date
    daily_minutes: int = Field(ge=1, le=1440)

    @model_validator(mode='after')
    def valid_dates(self):
        from .planner import today
        if self.start_date < today():
            raise ValueError('开始日期不能早于今天')
        if self.end_date < self.start_date:
            raise ValueError('结束日期不能早于开始日期')
        return self

class CheckinInput(BaseModel):
    status: Literal['done', 'partial', 'pending']
    actual_minutes: int = Field(ge=0)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    note: str = Field(default='', max_length=1000)

class AdjustInput(BaseModel):
    message: str = Field(min_length=2, max_length=2000)

class EditInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=2000)
    date: date
    minutes: int = Field(ge=1)

class PlanTask(BaseModel):
    id: str = Field(default='', max_length=100)
    date: date
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=2000)
    minutes: int = Field(ge=1)
    phase: int = Field(ge=1, le=4)
    kind: Literal['learn', 'practice', 'review'] = 'learn'
