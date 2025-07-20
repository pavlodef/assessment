from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class ScrapeMetrics(BaseModel):
    views: Optional[int] = Field(default=0, ge=0)
    likes: Optional[int] = Field(default=0, ge=0)
    comments: Optional[int] = Field(default=0, ge=0)
    interactions: Optional[int] = Field(default=None, ge=0)
    errors: Optional[int] = Field(default=None, ge=0)
    posts_uploaded: Optional[int] = Field(default=None, ge=0)
    steps_completed: Optional[int] = Field(default=None, ge=0)


class ScrapeJob(BaseModel):
    platform: str
    account_id: str
    post_id: str
    metrics: ScrapeMetrics
    scraped_at: datetime
