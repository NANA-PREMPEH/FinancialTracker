# Navigation System & Page Action Buttons Checkout

> **Created:** 2026-12-20
> **Goal:** Establish a complete, Carbon Light/Dark + Gemini-accented navigation system across desktop and mobile, ensure every navigable Flask GET route is discoverable from the UI shell, standardize page headers, breadcrumbs, module cross-navigation tabs, and `.cds-btn` action buttons across all templates.

## Status Legend

- `[ ]` Not started
- `[~]` In progress / partially implemented
- `[x]` Implemented and verified
- `[!]` Blocked / needs attention

---

## Design Guidelines (Carbon + Gemini Navigation & Button System)

1. **Zero Orphan Pages:** Every user-facing GET route (excluding `/api/`, `/export/`, `/auth/`, `/sw.js`) must be reachable from `#sidebar` and `Ctrl+K` Command Search, or via clear parent/sibling module navigation tabs and action buttons.
2. **Unified Shell & Fast Discovery:**
   - Sticky 48px Carbon top header (`.cds-header`) with Menu toggle, Brand link, Quick Search trigger (`Ctrl+K`), Quick Create (`+ Add Transaction`), Notifications popover, Theme toggle (`Light`/`Dark`), and Profile menu.
   - Collapsible 256px SideNav (`.cds-sidenav`) with a live filter input (`#sidebarNavFilter`), grouped disclosures (`aria-expanded`), active `aria-current="page"`, and persistent scroll/group state.
   - Responsive mobile quick-navigation bar (`.mobile-shortcuts`) with top destinations + explicit `Menu` drawer button at `< 1024px`.
3. **Consistent Wayfinding & Breadcrumbs:**
   - Global route-hierarchy registry automatically renders `.cds-breadcrumb` (`Dashboard / Section / Page`) and contextual Back/Up links for child, detail, edit, settings, and finance subpages.
   - Sibling pages within multi-page domains share `.cds-view-tabs` (Planning, Trade & Basis, Controls, Wallets, Investments/Retirement, Notifications/Push, Settings/System).
4. **Standardized Page Headers & Button Hierarchy:**
   - Every page renders a single `<h1>` inside `.cds-page-header` via `page_header(...)` (with optional breadcrumbs, subtitle, status badge, and right-aligned action button cluster `.cds-header-actions`).
   - All buttons/link-actions use `.cds-btn` variants consistently: `.cds-btn-primary` (primary CTA, max 1-2 per group), `.cds-btn-secondary` (sibling/export actions), `.cds-btn-ghost` (back/cancel/utility), `.cds-btn-danger` (destructive), `.cds-btn-sm` / `.cds-btn-icon` (table/card inline actions).
   - No ad-hoc `btn-primary` or unstyled action links; every interactive control preserves `<label>`/`aria-label`, visible keyboard focus rings, and 44px minimum touch target on mobile.

---

## Overall Progress

- [x] Phase 0: Audit missing routes, shell gaps, and 39 non-standardized templates
- [x] Phase 1: Inspect secondary route templates & CSS utility build setup
- [x] Phase 2: Global Navigation Shell, Sidebar Filter, Route Hierarchy Registry & Mobile Nav (`base.html`, `_components/layout.html`, `style.css`)
- [x] Phase 3: Batch A — Core, Projects, Categories, Payables/Receivables & Recurring Templates
- [x] Phase 4: Batch B — Goals, Investments, Retirement/Insurance, Tax, Banking, Accounting, Equity & Domain Templates
- [x] Phase 5: Batch C — AI, Automation, Notifications, Push, Settings, Security, Backup, API Keys & Admin Templates
- [x] Phase 6: Final Route Coverage, `pytest`, and Playwright UI Verification (Desktop + Mobile, Light + Dark)

---

## Phase 1: Secondary Routes & Build Verification

- [x] Inspect `tailwind.config.cjs` and confirm `.cds-*` CSS strategy vs. utility rebuild
- [x] Inspect route handlers/templates for unlinked GET routes (`pensions_list`, `ssnit_contributions`, `insurance_policies`, `backup_history`, `add_*` routes)

---

## Phase 2: Global Navigation Shell & Shared Components

- [x] **`app/static/style.css`**: Add styles for sidebar nav filter (`#sidebarNavFilter`), `.cds-header-actions` / action button wrapping, mobile shortcut menu button, module cross-nav bar alignment, and responsive button focus/touch states
- [x] **`app/templates/_components/layout.html`**: Enhance `page_header` macro to support `actions` / `back_url` / `back_label` and keep `breadcrumb` + `tabs` clean and accessible
- [x] **`app/templates/base.html`**:
  - [x] Add live sidebar filter input (`#sidebarNavFilter`) with clear button and empty-state feedback
  - [x] Add all missing navigable GET routes to clean SideNav groups (Core, Planning & Insights, Wealth & Trade, Operations & Projects, Reports & Controls, System & Account)
  - [x] Add quick-create `+ New` / `Add Expense` header CTA and ensure `Ctrl+K` Command Palette indexes every sidebar link + action shortcuts
  - [x] Replace `project_children`-only breadcrumb check with global parent/module breadcrumb + sibling tab resolution covering all subpages
  - [x] Upgrade `.mobile-shortcuts` with a `Menu` toggle button alongside primary mobile links

---

## Phase 3: Batch A — Core & Management Templates

Standardize `page_header`, breadcrumbs/back buttons, sibling navigation, and `.cds-btn` hierarchy on:
- [x] `projects.html`, `add_project.html`, `edit_project.html`, `project_details.html`, `edit_project_item.html`, `category_projects.html`
- [x] `categories.html`
- [x] `creditors.html`, `debtors.html`, `commitments.html`
- [x] `recurring.html`, `add_recurring.html`, `edit_recurring.html`
- [x] `wishlist.html`, `historical_data.html`

---

## Phase 4: Batch B — Goals, Wealth, Tax, Banking & Accounting Templates

Standardize `page_header`, breadcrumbs/back buttons, module tabs, and `.cds-btn` hierarchy on:
- [x] `goals.html` (and verify add/edit flows)
- [x] `investments.html` (+ insurance, pensions, SSNIT pages/tabs)
- [x] `tax_center.html` (use Carbon `.cds-view-tabs` + `.cds-btn` actions including PDF export)
- [x] `banking.html` (+ reconciliation CSV export button & back links)
- [x] `accounting.html` (add navigation links/cards to Basis Report, Monthly Close, Rule Review, Financial Reports, Trial Balance/Exports)
- [x] `equity_capital.html`, `fixed_assets.html`, `smc.html`, `construction.html`, `global_finance.html`

---

## Phase 5: Batch C — AI, Automation, Notifications, Settings & Admin Templates

Standardize `page_header`, breadcrumbs/back buttons, module tabs, and `.cds-btn` hierarchy on:
- [x] `ai_insights.html`, `ml_training.html`, `metrics.html`
- [x] `automation.html`, `newsletter.html`
- [x] `notifications.html`, `notification_preferences.html`, `push_preferences.html`
- [x] `settings.html`, `exchange_rates.html`, `security.html`, `backup.html`, `api_keys.html`, `admin.html`

---

## Phase 6: Verification & Sign-Off

- [x] Verify 0 navigable GET routes missing from SideNav / UI navigation
- [x] Verify 0 templates missing `page_header` or using legacy unstyled `btn-primary` / non-`.cds-btn` buttons where page actions exist
- [x] Run full `pytest` suite (`PYTHONPATH=.venv_deps`) — 100% pass
- [x] Run `scripts/verify_finance_ui.py` (desktop `1440x1000` + mobile `390x844`, Light + Dark) — 100% pass, 0 console/page errors, 0 overflow

The route-map audit covers HTML destinations, including record-specific actions. Creditor edit/payment GET aliases redirect to the creditor list. Backup history serves JSON and the Backup page displays the history. Python 3.11 matches the bundled Windows dependencies. The full suite passed 219 tests with 151 warnings.

Playwright passed all 376 checks across 94 URL cases at 1440?1000 and 390?844 in light and dark themes. No console errors, page errors, or horizontal overflow were recorded over the local HTTPS fixture. The sidebar filter, drawer, command search, and other interaction checks passed in all four configurations. On this workstation, the HTTP fixture also receives console errors from Kaspersky-injected scripts.
