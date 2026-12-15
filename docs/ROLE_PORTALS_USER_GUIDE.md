# Salon360 Role Portals — Owner & Staff User Guide

## 1. Four Role Portals Overview

| Portal | Who Uses It | Primary Capabilities |
| :--- | :--- | :--- |
| **Owner Portal** (`frontend-owner`) | Salon Owner | Org-wide analytics, branches, global catalog, Role Permission Matrix, Branch Manager accounts, individual permission overrides, audit logs. |
| **Branch Manager Portal** (`frontend-branch-manager`) | Branch Manager | Assigned branch profile/hours/closures, branch service pricing, staff schedules & leave, inventory, reports, creating **Receptionist & Stylist** logins. |
| **Receptionist Portal** (`frontend-receptionist`) | Front-Desk Receptionist | Live availability lookup, booking/rescheduling/cancelling appointments, check-ins, customer registration, counter payments (when permitted). |
| **Stylist Portal** (`frontend-stylist`) | Salon Stylist | Viewing own assigned schedule, updating service progress (`Start Service` / `Mark Completed`), viewing own commissions. |

---

## 2. How the Owner Manages Staff, Roles & Permissions

### A. Create a Branch Manager Account
1. Sign in to the **Owner Portal** and open **Roles & Permissions** (`/roles`).
2. Switch to the **Users & Access** tab.
3. Click **Add Branch Manager**.
4. Enter Full Name, Email (Login ID), Phone, Initial Password (minimum 8 characters), and select the **Assigned Branch**.
5. Click **Create Branch Manager**. Immediately copy the displayed Login ID and Password to share securely with the Branch Manager.
   *(Receptionist and Stylist logins are created by the Branch Manager inside the Branch Manager Portal under **Staff Logins** (`/team-access`).)*

### B. Assign or Remove a Role & Branch
1. In **Users & Access**, select the employee from the directory.
2. Under **Branch & Role Assignments**, choose the Role and Branch (or All Branches) and click **Assign Role**.
3. To remove an assignment, click the **×** button next to the role badge and confirm.

### C. Grant or Revoke Permissions
- **Role-wide permissions (Role Matrix tab)**:
  1. Select `branch_manager`, `receptionist`, `stylist`, or a custom role (the `owner` role is locked and cannot be altered).
  2. Check or uncheck permissions and click **Save Changes**, then confirm in the dialog.
- **Individual user overrides (Users & Access tab → Individual Permission Overrides)**:
  1. Select the employee, choose a permission key, select **Allow (Grant extra access)** or **Deny (Explicitly block)**, optionally scope to a branch, and click **Save** + confirm.
  2. Explicit **Deny** overrides always take precedence over role grants.
  3. Active staff portals refresh automatically within seconds without requiring logout.

### D. Suspend / Disable or Reset Password
1. In **Users & Access**, select the employee.
2. Click **Suspend Account** (and confirm) to immediately revoke refresh tokens and sign out active sessions; click **Activate Account** to re-enable.
3. Click **Set / Reset Password** to issue a new password (revokes old sessions and displays the new password once for copying).

---

## 3. How the Branch Manager Creates Receptionist & Stylist Logins

1. Sign in to the **Branch Manager Portal** (`frontend-branch-manager`).
2. Open **Staff Logins** (`/team-access`) from the sidebar.
3. Choose **Receptionist** or **Stylist**, confirm the branch, enter Full Name, Email, Phone, and Initial Password, and submit.
4. Copy the issued credentials or use **Reset Password** / **Suspend** on any Receptionist or Stylist in your branch.
