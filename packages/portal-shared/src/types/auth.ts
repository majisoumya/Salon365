export type PortalRole = "owner" | "branch_manager" | "receptionist" | "stylist";

export interface RoleBranchAssignment {
  role: string;
  branch_id?: string | null;
  permissions?: string[];
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  organization_id: string;
  is_active: boolean;
  roles: RoleBranchAssignment[];
  permissions: string[];
  permission_version?: string;
}

export interface BranchSummary {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  timezone: string;
  is_active: boolean;
  public_slug: string;
}

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
  detail?: string | Array<{ msg?: string }>;
  message?: string;
}

export interface NavItemConfig {
  name: string;
  href: string;
  permission?: string;
  badge?: string;
}
