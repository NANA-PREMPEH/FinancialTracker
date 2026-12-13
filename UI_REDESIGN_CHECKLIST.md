# FinancialTracker UI Redesign Checklist (Carbon + Gemini-Inspired System)

## Purpose

Track the end-to-end redesign of FinancialTracker's Flask/Jinja2 interface from its current mixed Tailwind + legacy `app/static/style.css` styling into a cohesive **custom Carbon-dark / Gemini-inspired component system** built with **Tailwind CSS** and **Jinja2 macros**, supporting both **Carbon Light (`White` / `g10`)** and **Carbon Dark (`g90` / `g100`)** themes via `[data-theme="light"]` and `[data-theme="dark"]`.

## Status Legend

- `[ ]` Not started
- `[~]` In progress
- `[x]` Completed and verified
- `[!]` Blocked or requires a design decision

Do not mark an item complete until the template/component is migrated, responsive on desktop (`1440x1000`) and mobile (`390x844`), verified in both light and dark themes, and passing automated UI/regression checks.

---

## Implementation and verification

The application serves compiled Tailwind utilities, Lucide, Chart.js, ApexCharts, and IBM Plex fonts from `app/static/vendor/`. The Tailwind source configuration and rebuild command are in `tailwind.config.cjs`.

The browser audit uses a synthetic SQLite account with seeded financial records and administrative access. It exercises navigation destinations and record-specific routes in Chrome at both target sizes and in both themes. `python scripts/verify_finance_ui.py --interactions-only` also checks quick search, notifications, privacy, live filters, selected CSV export, chart retheming, and keyboard dismissal of dialogs.

Chrome passed all 364 route checks across 91 route and query combinations in light and dark at `1440x1000` and `390x844`. The route audit checked headings, main landmarks, field names, focus indicators, and viewport overflow. Running the same routes with axe-core reported zero WCAG 2.0/2.1 A or AA violations in the states scanned.

The conditional-state audit passed 96 checks, including the calculator tabs, populated goal dialogs, project category creation, cash-flow drawers, classification selection, generated newsletter, offline fallback, and conditional auth and email templates. The interaction suite passed in all four theme and viewport combinations. The full regression suite passed all 218 tests.

To reproduce the accessibility checks, pass `--axe <path-to-axe.min.js>` to `python scripts/verify_finance_ui.py` and repeat with `--states-only`. Run with `--interactions-only` for the interaction suite. Reports and screenshots are written to `instance/verification/`.

Both transactional emails rendered in Thunderbird using synthetic local messages with no mail account or delivery. Each showed the recipient greeting and a visible action link with the expected destination. Classic Outlook independently rejected automated preview creation, so Outlook compatibility remains unverified.

## Overall Progress

- [x] Phase 0: Design tokens, dual-theme palette & CSS consolidation
- [x] Phase 1: Reusable Jinja2 Carbon/Gemini component macros & JS updates
- [x] Phase 2: App shell, navigation IA & Auth/Email templates
- [x] Phase 3: Core Dashboard, Transactions & Analytics views
- [x] Phase 4: Finance & Planning suite (`finance_*.html`)
- [x] Phase 5: Wallets, Budgets, Goals, Investments & Net Worth
- [x] Phase 6: Management, Accounting, Banking & Domain views
- [x] Phase 7: AI, Automation, Notifications, System & Admin
- [x] Phase 8: Chart.js dual-theme Carbon adapter
- [x] Phase 9: Accessibility, Playwright UI audit & `pytest` regression sign-off

---

## Design Direction & Guardrails

- **Visual Language**: IBM Carbon structural rigor (layered surfaces, 1px hairline borders, crisp 2px–8px radii, dense readable data tables, strict 4px/8px spacing grid) blended with subtle Gemini-inspired accents (cool indigo/blue interactive states, clean luminous AI callout surfaces, subtle focus rings).
- **Financial Typography**: Enforce `font-variant-numeric: tabular-nums` on all currency figures, table amounts, KPI tiles, and running balances; use clean sans-serif UI typography (`IBM Plex Sans` / `Inter`) + monospace (`IBM Plex Mono` / `JetBrains Mono`) for account codes, FX rates, and audit IDs.
- **No Unstyled Bolted-On Blocks**: Replace raw utility fragments (e.g., top unstyled summary strips in `app/templates/dashboard.html` and bare forms in `app/templates/finance_*.html`) with unified component macros.
- **DOM & Test Compatibility**:
  - Preserve `<main>`, single `<h1>` per page, `<label for="...">` / `aria-label` on every visible input/select/textarea (required by `scripts/verify_finance_ui.py`).
  - Preserve JS hooks used by `app/static/js/live-search.js` (`#filterForm`, `#expenseTableBody`, `#resultCount`, `#filteredTotal`), privacy toggle (`.amount-value`, `data-amount`), and `lucide.createIcons()`.
  - Keep `tests/` assertions (text labels, route links, status codes) passing throughout incremental migration.

---

## Phase 0: Design Tokens, Dual-Theme Palette & CSS Foundation

### Dual-Theme Token Architecture (`app/static/style.css` & `app/templates/base.html`)

- [x] Define **Light Theme (`[data-theme="light"]` — Carbon White / g10)** CSS custom properties:
  - [x] Canvas & layers: `--cds-background` (`#ffffff` / `#f4f4f4`), `--cds-layer-01` (`#f4f4f4` / `#ffffff`), `--cds-layer-02` (`#e8e8e8` / `#f4f4f4`), `--cds-layer-hover`, `--cds-layer-active`
  - [x] Text hierarchy: `--cds-text-primary` (`#161616`), `--cds-text-secondary` (`#525252`), `--cds-text-helper` (`#626262`), `--cds-text-on-color` (`#ffffff`)
  - [x] Hairline borders: `--cds-border-subtle` (`#e0e0e0`), `--cds-border-strong` (`#8d8d8d`), `--cds-border-interactive`
- [x] Define **Dark Theme (`[data-theme="dark"]` — Carbon g90 / g100)** CSS custom properties:
  - [x] Canvas & layers: `--cds-background` (`#161616`), `--cds-layer-01` (`#262626`), `--cds-layer-02` (`#393939`), `--cds-layer-hover` (`#353535`), `--cds-layer-active` (`#4c4c4c`)
  - [x] Text hierarchy: `--cds-text-primary` (`#f4f4f4`), `--cds-text-secondary` (`#c6c6c6`), `--cds-text-helper` (`#a8a8a8`)
  - [x] Hairline borders: `--cds-border-subtle` (`#393939`), `--cds-border-strong` (`#6f6f6f`)
- [x] Define **Gemini-Inspired Interactive & Semantic Tokens** (both themes):
  - [x] Primary interactive accent (`--cds-interactive`, hover, active, subtle tint)
  - [x] Gemini AI / insight gradient accent token (reserved strictly for AI Insights / smart summary banners, not general cards)
  - [x] Semantic status tokens: `--cds-support-success`, `--cds-support-warning`, `--cds-support-error`, `--cds-support-info` + high-contrast tinted badge backgrounds
  - [x] Focus ring token (`--cds-focus`: 2px solid high-contrast outline, zero ambiguity on keyboard Tab)
- [x] Configure the locally compiled Tailwind bundle in `tailwind.config.cjs` to map `canvas`, `layer-1`, `layer-2`, `border-subtle`, `border-strong`, `text-primary`, `text-secondary`, `interactive`, and status colors directly to the new CSS variables
- [x] Audit and prune conflicting/bloated legacy rules in `app/static/style.css` (1,212 lines):
  - [x] Remove legacy `rounded-3xl` glassmorphism overrides and unused animation/blob styles (or move login-specific styles cleanly)
  - [x] Verify no missing CSS variables (note existing references like `--font-body` / `--transition-normal`)
  - [x] Add `.tabular-nums` utility and standard Carbon elevation/layer utility classes
- [x] Update `<meta name="theme-color">` and `app/static/manifest.json` theme color to match the Carbon shell header

---

## Phase 1: Reusable Jinja2 Component Macros & Static JS

Create a shared macro directory (e.g., `app/templates/_components/`) so every page renders identical structure, spacing, and interactions.

### Component Macro Library (`app/templates/_components/`)

- [x] `page_header.html`: Breadcrumbs, `<h1>` title, subtitle/period badge, primary CTA button, secondary action menu
- [x] `kpi_tile.html`: Compact Carbon metric tile (eyebrow label, `tabular-nums` primary value, sub-metric/delta, optional drilldown link, semantic left/top accent bar — no oversized decorative corner circles)
- [x] `card.html`: Layered container (`layer-01` on `background`, `1px` `--cds-border-subtle`, header slot with title + action, body slot)
- [x] `data_table.html`: Carbon DataTable wrapper:
  - [x] Top toolbar (search input, filter toggle, batch selection bar, density toggle `compact` / `normal`, export dropdown)
  - [x] Sticky `<thead>` with uppercase `12px` Carbon column headers and right-aligned numeric columns
  - [x] Mobile responsive card/row stacking without horizontal page overflow
  - [x] Pagination bar and consistent empty-state row
- [x] `form_fields.html`: Accessible Carbon-style inputs (`text`, `number`, `currency`, `date`, `select`, `textarea`, `checkbox`, `toggle`):
  - [x] Explicit `<label for="...">` bound to `id`, helper text slot, inline validation error state
  - [x] Consistent height (`40px`), `layer-02` fill + bottom border (`border-strong`) with crisp focus outline
- [x] `button.html` / button classes: Primary, Secondary, Tertiary, Ghost, Danger, Danger-Ghost, Icon-only (`sm` `32px`, `md` `40px`, `lg` `48px`)
- [x] `tag.html`: Carbon status & scope tags (`Personal`, `Projects`, `Combined`, `Unclassified`, `Paid`, `Overdue`, `Closed`, `Draft`, etc.)
- [x] `notification.html`: Inline Carbon notification banners (info, success, warning, error) with icon, title, message, dismiss button (replacing inline `style="..."` alerts in `base.html`)
- [x] `modal.html`: Reusable accessible modal & slide-over drawer (Escape to close, backdrop click, focus trap)
- [x] `empty_state.html`: Standardized empty state with Lucide icon, short explanation, and primary action button
- [x] `tabs.html`: Carbon line/contained tabs for multi-view pages (e.g., Reports, Accounting, Banking, Settings)

### Static JS & Interaction Polish (`app/static/js/`)

- [x] Update `app/static/js/live-search.js` loading/empty-state markup to use Carbon skeleton/empty-state styling and correct `colspan`
- [x] Update `app/static/js/lightbox.js` overlay to match Carbon modal/lightbox surface, theme tokens, and accessible close button
- [x] Replace any emoji icons in interactive UI controls (e.g., `👁️` privacy toggle in `app/templates/dashboard.html`) with Lucide icons (`eye` / `eye-off`)
- [x] Add lightweight global Command Palette / Quick Search (`Ctrl+K` / `Cmd+K`) triggered by `#searchToggle` in `base.html` header
- [x] Add notification popover / slide-over triggered by `#notificationToggle` in `base.html` header
- [x] Review `app/static/js/transitions.js` with View Transitions API to ensure smooth theme/sidebar persistence without flicker

---

## Phase 2: App Shell, Navigation IA & Auth/Email Views

### Global Shell (`app/templates/base.html`)

- [x] Redesign top header into a compact `48px` Carbon UI Shell Header:
  - [x] Left: Sidebar toggle (`menu`), brand mark (`FinTracker`), optional breadcrumb/active workspace context
  - [x] Right: Quick Add (`+ Transaction`), Global Search (`#searchToggle`), Notifications (`#notificationToggle` with unread badge), Theme Toggle (`light` / `dark`), User Profile dropdown (Profile, Settings, Security, Sign out)
- [x] Restructure the ~40-item flat sidebar into collapsible Carbon `SideNav` groups with clear active state (`3px` left indicator + `layer-hover`):
  - [x] **Core**: Dashboard, Transactions, Add Transaction, Calendar, Notifications
  - [x] **Finance & Cash**: Wallets, Budgets, Budget Planning, Goals, Investments, Net Worth, Recurring, Commitments
  - [x] **Insights & Planning**: Analytics, Reports, Financial Report Centre, Cash Planning, Cash Flow, AI Insights, Calculator
  - [x] **Controls & Trade**: Invoices & Bills, Project Finance, Project Funding, Statement Review, Financial Findings, Currency Effects, Financial Review
  - [x] **Management & Banking**: Projects, Categories, Creditors, Debtors, Fixed Assets, Banking, Accounting, Equity Capital
  - [x] **Domain (Ghana)**: SMC Contracts, Construction, Global Finance
  - [x] **Workspace & System**: Historical Data, Wishlist, Automation, Newsletter, Settings, Security, Backup, API Keys, ML Training, Real-Time Metrics, Admin
  - [x] Persist collapsed/expanded group state and desktop rail state in `localStorage`
- [x] Redesign `#offlineBanner` and `#pwaInstallBanner` using Carbon toast/inline notification styling (no inline `style="..."` blocks)
- [x] Redesign `<footer>` cleanly with minimal Carbon spacing

### Auth & Email Templates (`app/templates/auth/` & `app/templates/email/`)

- [x] `app/templates/auth/login.html` (split Carbon/Gemini dark-canvas layout, theme-aware or crisp `g100` surface, accessible labels, Google OAuth button)
- [x] `app/templates/auth/register.html`
- [x] `app/templates/auth/request_reset.html`
- [x] `app/templates/auth/reset_password.html`
- [x] `app/templates/auth/reset_with_token.html`
- [x] `app/templates/auth/setup_2fa.html`
- [x] `app/templates/auth/verify_2fa.html`
- [x] `app/templates/auth/verify_email.html`
- [x] `app/templates/email/reset.html` (clean transactional email layout aligned with new brand palette)
- [x] `app/templates/email/verify.html`

---

## Phase 3: Core Dashboard, Transactions & Analytics

- [x] `app/templates/dashboard.html`:
  - [x] Replace raw unstyled top scope strip & `<details>` available-to-spend block with Carbon KPI tiles and an interactive Wallet Liquidity strip
  - [x] Redesign primary summary cards (Net Worth, Total Income, Total Expenses, Net Income) using `kpi_tile` macro
  - [x] Unify toolbar (Admin/Settings quick links, Export segmented control, Privacy toggle with Lucide `eye`/`eye-off`)
  - [x] Redesign Recent Transactions, Wallet Balances, Budget Progress, and Charts sections into a 16-column Carbon CSS grid
- [x] `app/templates/all_expenses.html`:
  - [x] Replace filter panel with collapsible Carbon Filter Toolbar + Tag chips for active filters
  - [x] Upgrade transaction table to `data_table` macro with preserved `#filterForm`, `#expenseTableBody`, `#resultCount`, `#filteredTotal`
- [x] `app/templates/_partials/expense_rows.html`:
  - [x] Replace emoji category fallback alignment, inline pills, and cramped metadata with clean Carbon tags (`scope`, `capital_allocation`, `tags`), `tabular-nums` currency formatting, and compact action buttons
- [x] `app/templates/add_expense.html` & `app/templates/edit_expense.html`:
  - [x] Structured 2-column form layout (Core details left, Scope/Project/Receipt/Tags right) using `form_fields` macro
- [x] `app/templates/analytics.html`
- [x] `app/templates/reports.html`
- [x] `app/templates/cash_flow.html`
- [x] `app/templates/calendar.html`

---

## Phase 4: Finance & Planning Suite (`finance_*.html`)

Most templates in this group currently use minimal raw Tailwind (`rounded p-2`, bare `<form>`, unstyled `<a>` lists). Standardize all 20 files onto the Carbon/Gemini macro system:

- [x] `app/templates/finance_report_centre.html` (filter bar card, KPI result strip, report catalogue link-tiles, saved reports data list)
- [x] `app/templates/finance_planning.html` (available-to-spend breakdown, allocation buckets table, sinking funds & emergency coverage tiles)
- [x] `app/templates/finance_forecast.html` (scenario tabs, projection cards, cash-flow table)
- [x] `app/templates/finance_debt_plan.html` (snowball vs avalanche comparison tiles & repayment schedule table)
- [x] `app/templates/finance_insights.html` (goal feasibility, financial health score, variance table)
- [x] `app/templates/finance_projects.html` (project P&L and budget variance table)
- [x] `app/templates/finance_funding.html` (project funding ledger & capital source tags)
- [x] `app/templates/finance_documents.html` (invoices & bills aging tabs + `data_table`)
- [x] `app/templates/finance_document_detail.html` (structured document header, line-items table, payment history & status actions)
- [x] `app/templates/finance_basis_report.html` (cash vs accrual side-by-side comparison table)
- [x] `app/templates/finance_reconciliation.html` (statement matching workspace, clear match/unmatch status tags)
- [x] `app/templates/finance_review.html` (financial controls review checklist & action panel)
- [x] `app/templates/finance_monthly_close.html` (accounting period status table, lock/reopen confirmation modal)
- [x] `app/templates/finance_rule_review.html` (historical classification review queue & bulk-apply controls)
- [x] `app/templates/finance_findings.html` (severity-coded Carbon notifications/findings table)
- [x] `app/templates/finance_currency.html` (FX gain/loss & multi-currency valuation tables)
- [x] `app/templates/finance_household.html` (shared wallet household breakdown)
- [x] `app/templates/finance_drilldown.html` (included/excluded records tabs, formula breakdown card, transaction table)
- [x] `app/templates/finance_statement.html`
- [x] `app/templates/finance_rate_error.html` (Carbon structured error/recovery state)

---

## Phase 5: Wallets, Budgets, Goals, Investments & Net Worth

- [x] `app/templates/wallets.html`, `app/templates/add_wallet.html`, `app/templates/edit_wallet.html`
- [x] `app/templates/wallet_activity.html`
- [x] `app/templates/shared_wallets.html`
- [x] `app/templates/budgets.html`, `app/templates/add_budget.html`, `app/templates/edit_budget.html`
- [x] `app/templates/budget_planning.html`
- [x] `app/templates/goals.html`, `app/templates/add_goal.html`, `app/templates/edit_goal.html`
- [x] `app/templates/investments.html`, `app/templates/add_investment.html`, `app/templates/edit_investment.html`
- [x] `app/templates/insurance_policies.html`
- [x] `app/templates/net_worth.html`
- [x] `app/templates/calculator.html`

---

## Phase 6: Management, Accounting, Banking & Domain Modules

- [x] `app/templates/projects.html`, `app/templates/add_project.html`, `app/templates/edit_project.html`
- [x] `app/templates/project_details.html`, `app/templates/edit_project_item.html`, `app/templates/category_projects.html`
- [x] `app/templates/categories.html`
- [x] `app/templates/creditors.html` & `app/templates/debtors.html`
- [x] `app/templates/commitments.html`
- [x] `app/templates/recurring.html`, `app/templates/add_recurring.html`, `app/templates/edit_recurring.html`
- [x] `app/templates/fixed_assets.html`
- [x] `app/templates/banking.html`
- [x] `app/templates/accounting.html`
- [x] `app/templates/equity_capital.html`
- [x] `app/templates/exchange_rates.html`
- [x] `app/templates/tax_center.html`
- [x] Domain views: `app/templates/smc.html`, `app/templates/construction.html`, `app/templates/global_finance.html`

---

## Phase 7: AI, Automation, Notifications, System & Admin

- [x] `app/templates/ai_insights.html` (use subtle Gemini-inspired accent border/surface for AI-generated insights & recommendations)
- [x] `app/templates/ml_training.html`
- [x] `app/templates/metrics.html`
- [x] `app/templates/historical_data.html`
- [x] `app/templates/wishlist.html`
- [x] `app/templates/automation.html`
- [x] `app/templates/newsletter.html` & `app/templates/newsletter_report.html`
- [x] `app/templates/notifications.html`, `app/templates/notification_preferences.html`, `app/templates/push_preferences.html`
- [x] `app/templates/settings.html`
- [x] `app/templates/security.html`
- [x] `app/templates/backup.html`
- [x] `app/templates/api_keys.html`
- [x] `app/templates/admin.html`
- [x] `app/static/offline.html` (align offline fallback page with Carbon Light/Dark tokens)

---

## Phase 8: Chart.js Dual-Theme Carbon Adapter

Update Chart.js configurations across all 5 chart-enabled templates so charts dynamically read `--cds-*` CSS variables and re-theme cleanly when toggling Light/Dark mode:

- [x] Create shared `app/static/js/carbon-charts.js` helper reading `getComputedStyle(document.documentElement)` tokens (gridlines, tick text, tooltip surface, categorical Carbon data-viz palette) and listening for `data-theme` changes
- [x] `app/templates/dashboard.html`
- [x] `app/templates/analytics.html`
- [x] `app/templates/banking.html`
- [x] `app/templates/cash_flow.html`
- [x] `app/templates/metrics.html`

---

## Phase 9: Accessibility, Responsive & Automated Verification

- [x] **Contrast & Accessibility (WCAG 2.1 AA)**:
  - [x] Verify text/background contrast >= 4.5:1 in both Light (`White`/`g10`) and Dark (`g90`/`g100`) themes
  - [x] Verify visible focus indicators on all links, buttons, tabs, and inputs
  - [x] Verify every form control across the template library has an explicit `<label for="...">` or `aria-label`
  - [x] Verify single `<h1>` and `<main>` landmark per rendered page
- [x] **Responsive Checks**:
  - [x] Zero horizontal overflow (`scrollWidth <= innerWidth`) on desktop (`1440x1000`) and mobile (`390x844`) across all views
  - [x] Tables scroll horizontally inside their container or stack cleanly on mobile without breaking the shell
- [x] **Automated Test & Browser Suites**:
  - [x] Run `python scripts/verify_finance_ui.py` and confirm 0 failures on desktop & mobile (expand path list to cover `dashboard`, `all_expenses`, `wallets`, `budgets`, `settings`, `auth/login`)
  - [x] Visually inspect screenshots generated in `instance/verification/` in both Light and Dark themes
  - [x] Run full `pytest` suite (`tests/test_dashboard.py`, `tests/test_expenses.py`, `tests/test_finance_*.py`, etc.) and confirm all tests pass
