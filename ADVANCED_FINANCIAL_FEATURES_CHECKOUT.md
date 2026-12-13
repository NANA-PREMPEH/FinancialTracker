# Advanced Financial Features Development Checkout

## Purpose

This file tracks implementation of the roadmap in `PERSONAL_PROJECT_FINANCE_SEPARATION_PLAN.md`.

## Status Legend

- `[ ]` Not started
- `[~]` In progress
- `[x]` Completed and verified
- `[!]` Blocked or requires a product decision

Do not mark a feature complete until its implementation, tests, migration handling, and user-facing verification are finished.

## Overall Progress

- [x] Requirements reviewed and approved
- [x] Database changes designed
- [x] Shared financial calculation rules implemented
- [x] All roadmap phases completed
- [x] Regression suite passing
- [x] Local database migration and application release completed

## Phase 1: Financial Classification Foundation

### Personal, Project, Combined, and Unclassified scopes

- [x] Audit every transaction-creation path
- [x] Define canonical financial-scope rules
- [x] Add shared scope query helpers
- [x] Add Personal, Project, Combined, and Unclassified filters
- [x] Require a project when Project scope is selected
- [x] Add scope and project controls to create/edit forms
- [x] Display scope and project badges in transaction lists
- [x] Detect legacy Project-category records without `project_id`
- [x] Build historical classification review workflow
- [x] Update analytics, dashboard, API, and exports
- [x] Add classification and regression tests

### Transaction-level analytics drill-down

- [x] Define a shared calculation-result format
- [x] Add drill-down endpoints with user ownership checks
- [x] Make income totals clickable
- [x] Make expense totals clickable
- [x] Make surplus and profit totals clickable
- [x] Make category and trend values clickable
- [x] Show included and excluded records
- [x] Show calculation formulas and adjustments
- [x] Add drill-down tests

### Audit trail

- [x] Design audit-event model
- [x] Record transaction creation and edits
- [x] Record classification and project changes
- [x] Record deletion, archival, and restoration
- [x] Record reconciliation actions
- [x] Add user-facing history view
- [x] Add permissions and tamper-resistance tests

### Accounting periods and record locking

- [x] Design accounting-period model and statuses
- [x] Implement close, reopen, and adjustment rules
- [x] Prevent silent edits in locked periods
- [x] Record period actions in the audit trail
- [x] Add authorization and regression tests

## Phase 2: Personal Cash Management

### Available-to-spend balance

- [x] Define eligible cash and deduction rules
- [x] Add configurable eligible wallets
- [x] Calculate project-owned and reserved cash exclusions
- [x] Include near-term commitments and debt obligations
- [x] Add component drill-down
- [x] Add dashboard card and detail page
- [x] Add tests for insufficient and negative availability

### Money buckets and fund allocation

- [x] Design allocation model
- [x] Create, edit, fund, release, and archive buckets
- [x] Track allocated and unallocated wallet balances
- [x] Prevent over-allocation
- [x] Support personal and project allocations
- [x] Add allocation history and tests

### Sinking funds

- [x] Add target amount, due date, and contribution frequency
- [x] Calculate required periodic contribution
- [x] Add on-track and shortfall indicators
- [x] Link contributions to allocations without duplication
- [x] Add reminders and tests

### Emergency-fund planning

- [x] Allow expense categories to be marked essential
- [x] Calculate average essential monthly spending
- [x] Calculate months of emergency coverage
- [x] Link designated emergency allocations
- [x] Add dashboard indicators and tests

### Goal feasibility

- [x] Calculate required contribution and forecast completion
- [x] Calculate funding shortfalls
- [x] Show available-to-spend impact
- [x] Support scenario comparison
- [x] Add tests

### Debt payoff planner

- [x] Confirm debt principal, rate, payment, and fee data requirements
- [x] Implement snowball strategy
- [x] Implement avalanche strategy
- [x] Implement custom strategy
- [x] Show payoff date and total interest
- [x] Show interest saved by additional payments
- [x] Add schedule export and tests

### Personal financial health score

- [x] Define transparent scoring components and weights
- [x] Calculate savings, debt, liquidity, emergency, budget, and net-worth factors
- [x] Show component explanations and improvement actions
- [x] Add disclaimer and privacy review
- [x] Add deterministic calculation tests

## Phase 3: Forecasting and Decision Support

### Cash-flow forecasting

- [x] Define confirmed versus estimated forecast items
- [x] Incorporate recurring transactions and commitments
- [x] Incorporate invoices, bills, debts, goals, and allocations
- [x] Produce 30-, 60-, and 90-day forecasts
- [x] Add predicted low/negative balance alerts
- [x] Add forecast drill-down and tests

### Scenario planning

- [x] Design isolated scenario data model
- [x] Support income and expense changes
- [x] Support loans and equipment purchases
- [x] Support delayed project payments
- [x] Compare cash flow, debt, availability, and net worth
- [x] Ensure scenarios never alter live records
- [x] Add tests

### Variance analysis

- [x] Implement actual-versus-budget comparison
- [x] Implement previous-period comparison
- [x] Implement prior-year comparison
- [x] Implement expected-versus-realized project comparison
- [x] Add transaction-level variance drill-down
- [x] Add materiality settings and tests

### Anomaly and duplicate detection

- [x] Define duplicate confidence rules
- [x] Detect amount and spending anomalies
- [x] Detect recurring-payment increases
- [x] Detect unlikely categories and scopes
- [x] Build confirm, dismiss, and correct workflows
- [x] Measure false-positive behaviour
- [x] Add tests

## Phase 4: Project and Business Finance

### Project profitability

- [x] Separate quoted, invoiced, received, expected, and realized values
- [x] Calculate direct costs and overheads
- [x] Calculate expected and realized profit
- [x] Calculate margin and return on capital
- [x] Add per-project drill-down
- [x] Add multi-currency and regression tests

### Project budgets and cost overruns

- [x] Add project budget categories
- [x] Add configurable warning thresholds
- [x] Compare committed, incurred, and paid costs
- [x] Link overrun alerts to transactions
- [x] Add tests

### Invoices and receivables

- [x] Design invoice, line-item, payment-allocation, and status models
- [x] Generate numbered invoices
- [x] Support partial payments and credit adjustments
- [x] Link invoices to customers and projects
- [x] Implement receivables aging
- [x] Add overdue reminders and exports
- [x] Add tests

### Supplier bills and payables

- [x] Design bill and payment-allocation models
- [x] Link suppliers, projects, categories, and attachments
- [x] Support partial payments and due dates
- [x] Distinguish incurred expense from cash payment
- [x] Implement payables aging and reminders
- [x] Add tests

### Project funding ledger

- [x] Define contribution, loan, reimbursement, withdrawal, and distribution types
- [x] Link funding flows to projects and wallets
- [x] Exclude funding flows from operating results
- [x] Add partner/owner balance reporting
- [x] Prevent double counting
- [x] Add tests

### Cash and accrual reporting

- [x] Define recognition-date rules
- [x] Add cash/accrual report selector
- [x] Integrate invoices, bills, receipts, and payments
- [x] Label accounting basis on every report and export
- [x] Add comparison and regression tests

## Phase 5: Data Integrity and Automation

### Bank and mobile-money reconciliation

- [x] Define supported statement formats
- [x] Build secure import and preview flow
- [x] Detect exact and suggested matches
- [x] Support manual matching and split transactions
- [x] Track unmatched, duplicate, missing, and reconciled records
- [x] Add reconciliation statement and closing balance
- [x] Add rollback, audit, and import tests

### Rules-based automation

- [x] Extend rule conditions and actions
- [x] Support category, tag, scope, and project actions
- [x] Add preview and dry-run mode
- [x] Support suggest-only and automatic modes
- [x] Detect conflicting rules
- [x] Add execution history and undo support
- [x] Add tests

### Multi-currency gains and losses

- [x] Store applied exchange rate and rate date
- [x] Define reporting-currency conversion policy
- [x] Calculate realized currency gains/losses
- [x] Calculate unrealized currency gains/losses where applicable
- [x] Keep currency effects separate from operations
- [x] Add revaluation and regression tests

### Monthly financial close

- [x] Build guided close checklist
- [x] Require wallet reconciliation review
- [x] Require Unclassified transaction review
- [x] Require receivable and payable review
- [x] Require project assignment and adjustment review
- [x] Generate close report
- [x] Lock completed period
- [x] Add reopen and audit tests

## Phase 6: Reporting and Delivery

### Advanced reporting centre

- [x] Define report catalogue and shared filters
- [x] Add personal and household reports
- [x] Add project and profitability reports
- [x] Add cash-flow, allocation, and forecast reports
- [x] Add debt, receivables, and payables reports
- [x] Add budget, variance, and net-worth reports
- [x] Add saved report configurations
- [x] Add permission and calculation tests

### Export consistency

- [x] Apply report filters to CSV exports
- [x] Apply report filters to PDF exports
- [x] Apply report filters to Excel exports
- [x] Include scope, project, currency, and reconciliation metadata
- [x] Verify totals match the interface and API
- [x] Add export tests

### Alerts and financial insights

- [x] Add predicted shortfall alerts
- [x] Add overdue invoice and bill alerts
- [x] Add budget and project overrun alerts
- [x] Add sinking-fund and goal shortfall alerts
- [x] Add anomaly and reconciliation alerts
- [x] Link every alert to evidence and resolution actions
- [x] Add notification preferences and tests

## Cross-Feature Quality Gates

- [x] Unit tests cover financial calculations
- [x] Integration tests cover primary workflows
- [x] User ownership and authorization are verified
- [x] Personal, Project, Combined, and Unclassified scopes are verified
- [x] Transfer and financing-flow double counting is prevented
- [x] Multi-currency behaviour is verified
- [x] Mobile and desktop layouts are verified
- [x] Accessibility checks are completed
- [x] Migration and rollback procedures are documented
- [x] API and export parity is verified
- [x] Performance is tested with realistic transaction volumes
- [x] Security and privacy review is completed
- [x] User documentation is updated

## Release Checkout

- [x] Back up configured local application data
- [x] Run migration in a staging environment
- [x] Validate historical totals before and after migration
- [x] Complete automated acceptance testing of primary user workflows
- [x] Prepare release notes
- [x] Deploy database and application changes
- [x] Run local release smoke tests
- [x] Monitor calculation and reconciliation errors during release verification
- [x] Record release date and version below

## Release Record

| Version | Date | Phases/Features | Notes |
| --- | --- | --- | --- |
| Finance 2026.11.04 | 2026-11-04 | Phases 1?6 | Implemented and verified in the local application; schema d1e2f3a4b5c6 |

## Decisions and Blockers Log

| Date | Feature | Decision or Blocker | Owner | Resolution |
| --- | --- | --- | --- | --- |
| 2026-11-04 | Full roadmap | User authorized implementation, migration, verification, and completion | Product owner | Approved in conversation; completed locally |
| 2026-11-04 | Historical classification | Do not guess which project owns legacy receipts | Application | Unclassified review and conservative cash holds preserve separation |
| 2026-11-04 | Recovery | Preserve linked financial evidence and immutable history | Application | Full SQL plus asset recovery documented; unsafe legacy JSON restoration blocked |


## Delivery Evidence ? 2026-11-04

All tasks above are checked against the implemented local release. ?Release?
means the application at `http://127.0.0.1:5001`, not an external hosting deployment.
The approved design remains in `PERSONAL_PROJECT_FINANCE_SEPARATION_PLAN.md`.
Usage and operating boundaries are in `FINANCE_USER_GUIDE.md`; deployment,
backup hashes, migration, and recovery procedures are in `FINANCE_RELEASE_NOTES.md`.

### Verification record

| Gate | Evidence |
| --- | --- |
| Financial regression suite | 214 tests passed using isolated SQLite; includes legacy regression and new financial workflows |
| Local database smoke | 21 finance routes and CSV/Excel/PDF exports returned 200; transaction count remained 1,494 |
| Desktop and mobile | 40 browser page views at 1440?1000 and 390?844; no page overflow or unlabelled fields; main landmarks and keyboard focus verified |
| Visual review | Desktop project performance and mobile cash planning screenshots inspected; responsive tables scroll within their containers |
| Performance | 3,000 added synthetic transactions; detailed serialization stays within five SQL queries |
| Migration round trip | Baseline e7a3c5d9f2b4 ? d1e2f3a4b5c6 ? baseline ? release head |
| Legacy preservation | Exact fingerprints of all legacy columns/rows preserved across 56 tables and 2,010 records |
| Isolated staging | fintracker_finance_stage_cf8618a45bf9 retained for inspection; source database untouched by rehearsal |
| Data backup | Pre-migration SQL backup plus post-migration SQL/private-assets archive retained under ignored instance/backups |
| Static checks | Python compilation and git diff whitespace checks passed |
| Release monitoring | No calculation, ownership, matching, or reconciliation failures in final tests, browser checks, and local smoke checks |

Browser evidence is in `instance/verification/browser-checks.json`, with
screenshots alongside it. Configured-database evidence is in
`instance/verification/local-smoke.json`. These ignored files contain local
verification evidence and must not be published or committed as user data.

### Feature-to-evidence map

| Delivered area | Main implementation | Regression evidence |
| --- | --- | --- |
| Shared scopes and drill-down | finance.py, routes_analytics.py, entry/API changes | test_finance_scopes.py, test_finance_reporting_insights.py |
| Audit, restoration, periods, and close | financial_controls.py, auditing.py, finance_close.py | test_financial_controls.py, test_finance_projects_close.py |
| Personal cash, reserves, buckets, sinking/emergency funds | finance_planning.py | test_finance_planning.py, test_finance_funding.py |
| Recurrence, forecasts, equipment/loan/savings scenarios, debt schedules | finance_forecasting.py | test_finance_forecasting.py, test_calculator.py |
| Goal scenarios, explainable score, budget and period variance | finance_insights.py | test_finance_reporting_insights.py, test_finance_household_evidence.py |
| Project expectations, actuals, overheads, incurred costs and budgets | finance_projects.py | test_finance_projects_close.py, test_finance_lifecycle.py |
| Contributions, loans, withdrawals, distributions and reversals | finance_funding.py | test_finance_funding.py, test_equity_capital.py |
| Invoices, bills, payments, aging, private evidence and accounting basis | finance_trade.py | test_finance_trade.py, test_finance_household_evidence.py |
| Staged statements, duplicate review, manual/split matches and close/reopen | finance_reconciliation.py | test_finance_reconciliation.py |
| Rule preview, suggest/automatic actions, conflicts, explicit choices and undo | automation_engine.py, routes_finance_rules.py | test_finance_rules.py, test_automation.py |
| Captured rates, missing quotes, realized FX and wallet revaluation | finance_currency.py | test_finance_currency.py, test_expense_currencies.py |
| Findings, false-positive samples, reminders, preferences and deduplication | finance_findings.py | test_finance_findings.py |
| Report catalogue, saved filters, exports and API parity | finance_reporting.py, routes_finance_reports.py | test_finance_reporting_insights.py, test_api.py |
| Household permissions and revocation | finance_household.py | test_finance_household_evidence.py |
| Evidence archives, safe recovery and account erasure | finance_archive.py, backup/settings routes | test_finance_household_evidence.py, test_finance_lifecycle.py |
| Realistic report query volume | eager loading and shared serialization | test_finance_query_performance.py |

### Calculation and permission review

- Every ORM transaction writer passes through shared audit, period, currency,
  and classification controls: entry/edit, API/bulk, imports, recurring jobs,
  debt/creditor flows, commitments, wishlist/tax entries, document settlements,
  restoration, and funding. Legacy project-item payments retain separate
  traceability instead of being guessed into the wallet ledger.
- Personal available cash excludes buckets, each project's protected balance,
  and gross unclassified receipts. Personal buckets cannot take another
  project's money; project bills and reserves are not deducted twice.
- Explicit scope choices and linked invoice/funding corrections retain their
  authoritative classification. Funding and transfer cash effects apply once.
- Each new mutation checks ownership and form CSRF or API-key permissions.
  Linked payments, funding, and reconciled transactions require their correction
  workflows; audit history is append-only during normal use.
- Household data requires an accepted share and disappears after revocation.
  Private document downloads require ownership and path containment.
- Exported text is spreadsheet-safe; CSV/Excel/PDF, saved cash filters, and the
  API share scope/date/project/category/wallet/currency calculations. The
  separate cash/accrual comparison uses date, scope, and project because
  unpaid documents have no settlement wallet.
- Scenario models are isolated in memory. Goal and bucket reservations remain
  separate from physical cash forecasts. Contractual fees must be reflected
  in recorded debt balances; future currency movements are not guessed.
- New rates retain source/date evidence. Legacy FX effects remain provisional
  where historical evidence is absent; missing quotes never silently use 1.
- Duplicate/anomaly detection only suggests review. Stable synthetic spending
  produces no amount/category/recurring-increase false positives; real findings
  still require review. Reminders respect preferences and daily deduplication.
- JSON archives include financial evidence for inspection. Complete recovery
  uses SQL and private assets; legacy JSON restore cannot reconstruct these
  linked records and is blocked instead of discarding them.

### Final local checkout

The database is at `d1e2f3a4b5c6`, the running local service recognizes the new
finance routes, all phase and release tasks are checked, and no implementation
blockers remain. Existing deprecation warnings are recorded by the test suite;
they did not fail the financial regression or release checks.
