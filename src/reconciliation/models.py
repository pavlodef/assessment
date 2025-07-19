from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class ProviderPost(BaseModel):
    """Model for raw post data from external providers (Provider A/B)"""

    id: Optional[str] = None
    url: str
    views: int
    likes: int
    comments: int
    caption: str
    posted_at: datetime
    account: str
    provider_name: str = "unknown"


class SnapshotPost(BaseModel):
    """Model for historical data from the local database"""

    platform_id: str
    views: int
    likes: int
    scraped_at: datetime
    source: str


class AccountAssignment(BaseModel):
    """Model for tracking account ownership between clients over time"""

    model_config = ConfigDict(populate_by_name=True)

    account: str
    client: str
    from_date: datetime = Field(alias="from")
    to_date: Optional[datetime] = Field(alias="to", default=None)
