# Salon360 AI Business Assistant — Analytics Tools

All tools live in `backend/app/services/ai/owner_tools.py`, enforce `extra="forbid"`, and execute within server-verified `OwnerToolScope`.

| Tool | Purpose | Backing Service / Models | Permission Required |
| --- | --- | --- | --- |
| `get_dashboard_metrics` | Today snapshot & directory counts | `Branch`, `Appointment`, `Payment`, `Customer`, `Staff` | `reports.view` |
| `get_revenue_reports` | Recognized revenue, booked pipeline, collections, refunds, AR, wallet liability | `ReportingService.get_overview_report`, `get_finance_report`, `get_cancellation_report`, `get_service_analytics`, `get_wallet_liability_report` | `reports.view` (+ `reports.finance` for tender/wallet) |
| `get_branch_performance` | Side-by-side revenue, appointments, completion/cancellation rates across authorized branches | `ReportingService.get_overview_report`, `Branch` | `reports.view` |
| `get_service_analytics` | Most booked, least booked, highest-revenue services & cancellations | `ReportingService.get_service_analytics` | `reports.view` |
| `get_staff_performance` | Stylist ranking, completed appointments, attributed revenue, net commission | `ReportingService.get_overview_report` | `reports.staff` or `reports.finance` or owner |
| `get_appointment_analytics` | Status breakdown, completion/cancellation/no-show rates, peak hours, popular days, daily trend | `ReportingService.get_overview_report`, `Appointment` | `reports.view` |
| `get_payment_analytics` | Payment methods, paid/pending/failed/refunded counts & amounts, average transaction value | `ReportingService.get_finance_report`, `Payment` | `reports.finance` or owner |
| `compare_business_periods` | Period-over-period revenue, collections, appointments, and ticket deltas + % growth | `ReportingService.get_overview_report` | `reports.view` |
| `get_customer_insights` | New vs returning clients, repeat share, opt-in rates, inactive 60+ day count, top spenders | `ReportingService.get_customer_trends` | `reports.view` |
| `get_inventory_status` | Stock levels, low-stock alerts, out-of-stock SKUs, stock cost value | `InventoryService` | `inventory.manage` or `reports.view` |
| `get_available_slots` | Live unconflicted booking slots | `AvailabilityService` | `reports.view` |
| `prepare_campaign_offer` / `confirm_campaign_offer` | Two-step validated promotional offer creation | `CampaignService`, `SettingsService`, `SegmentService` | `marketing.manage` or owner |
