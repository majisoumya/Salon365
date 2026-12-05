export interface BranchSummary {
  id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  timezone: string;
  public_slug?: string;
}

export interface CatalogService {
  id: string;
  name: string;
  description?: string | null;
  category_id?: string | null;
  category_name?: string | null;
  duration_min: number;
  base_price: string;
  advance_type: string;
  advance_value: string;
}

export interface CatalogCategory {
  id: string;
  name: string;
  description?: string | null;
  sort_order: number;
  services: CatalogService[];
}

export interface StaffProfile {
  staff_id: string;
  display_name: string;
  designation: string;
  photo_url?: string | null;
}

export interface LandingOffer {
  id: string;
  code: string;
  title: string;
  description?: string | null;
  badgeText: string;
}

export function formatInr(value: string | number): string {
  const num = Number(value);
  if (Number.isNaN(num)) return "₹0";
  return `₹${num.toLocaleString("en-IN")}`;
}

export function buildBookingUrl(
  branch: BranchSummary | undefined,
  options?: { serviceId?: string; promo?: string }
): string {
  const basePath = branch?.public_slug
    ? `/b/${branch.public_slug}/book`
    : "/book";
  const params = new URLSearchParams();
  if (branch?.id && !branch.public_slug) {
    params.set("branchId", branch.id);
  }
  if (options?.serviceId) {
    params.set("serviceId", options.serviceId);
  }
  if (options?.promo) {
    params.set("promo", options.promo);
  }
  const qs = params.toString();
  return qs ? `${basePath}?${qs}` : basePath;
}
