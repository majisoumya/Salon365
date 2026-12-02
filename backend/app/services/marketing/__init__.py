"""Customer Segmentation, Automated Retention & Campaign Engine (Steps 22-23)."""

from app.services.marketing.campaign_service import CampaignService
from app.services.marketing.retention_service import RetentionService
from app.services.marketing.segment_service import SegmentService

__all__ = ["SegmentService", "RetentionService", "CampaignService"]
