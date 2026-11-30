"""Dashboard Summary and Operational Status Schemas."""

import uuid
from typing import List, Optional
from pydantic import BaseModel, ConfigDict


class ModuleStatusItem(BaseModel):
  model_config = ConfigDict(from_attributes=True)

  name: str
  path: str
  status: str  # "live" | "scheduled"
  step: str
  description: str


class DashboardSummaryResponse(BaseModel):
  model_config = ConfigDict(from_attributes=True)

  organization_name: str
  organization_id: uuid.UUID
  active_branch_id: Optional[uuid.UUID] = None
  active_branch_name: Optional[str] = None
  active_branch_city: Optional[str] = None
  active_branch_timezone: Optional[str] = None
  active_branch_is_open_today: bool = True
  active_branch_today_hours: Optional[str] = None
  total_branches_count: int
  active_staff_count: int
  scheduled_closures_count: int
  audit_events_count: int
  active_services_count: int = 0
  categories_count: int = 0
  total_customers_count: int = 0
  modules: List[ModuleStatusItem]
