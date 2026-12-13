# Personal and Project Finance Separation

## Status

Implemented in the local application on 2026-11-04, including the six advanced
finance phases below. This document retains the approved design; delivery
evidence and task checkout are in `ADVANCED_FINANCIAL_FEATURES_CHECKOUT.md`.
Usage is documented in `FINANCE_USER_GUIDE.md`, and database/recovery details
are in `FINANCE_RELEASE_NOTES.md`.

## Problem

The analytics page currently combines personal transactions and project transactions. This can make the displayed personal financial position misleading because project receipts may appear to be disposable personal income, while project costs may appear to be personal spending.

For example, the November 2026 result includes project-related receipts in the same calculation as food, church, transport, and other personal expenses. The combined result is mathematically correct, but it does not clearly answer either of these questions:

1. How much did I personally earn, spend, and retain?
2. How much did my projects earn, cost, and profit?

## Goal

Allow users to view personal finances separately from project finances while retaining an optional combined view.

The feature must make the source and ownership of money clear without duplicating transactions or changing wallet balances.

## Proposed Analytics Views

Add a **Financial View** selector to the analytics page with three options:

### Personal

Shows only transactions that are not linked to a project.

Summary figures:

- Personal income
- Personal expenses
- Personal surplus or deficit
- Personal expense categories
- Personal income and expense trends

### Projects

Shows only transactions linked to projects.

Summary figures:

- Project income received
- Direct project expenses
- Project overheads, where applicable
- Realized project profit or loss
- Results by project
- Combined project trend

The user should be able to select **All Projects** or one specific project.

### Combined

Preserves the current whole-account view. Personal and project transactions are included, but the page should display a clear breakdown so users can see how much came from each side.

## Transaction Classification

The `Expense.project_id` relationship should be the authoritative source for deciding whether an ordinary transaction is personal or project-related.

| Transaction | Classification |
| --- | --- |
| `project_id` is empty | Personal |
| `project_id` references a project | Project |
| Transfer between wallets | Neither income nor expense |
| Loan received | Liability, not income |
| Debt principal repayment | Financing activity, not personal spending |
| Money lent | Asset movement, not personal spending |
| Owner contribution to a project | Project funding transfer, not income |
| Owner withdrawal from a project | Project distribution/withdrawal, not personal income |

Category names such as `Project` may help identify old records, but must not be the long-term source of truth. Categories describe the purpose of a transaction; `project_id` describes which financial scope owns it.

## Recording and Editing Transactions

Add a **Financial Scope** control to transaction forms:

- Personal
- Project

Personal should be the default for normal income and expense entry.

When **Project** is selected:

- A project selection becomes required.
- The saved transaction receives the selected `project_id`.
- The transaction appears in both the project record and the Projects analytics view.

When editing an existing transaction, changing its scope must update `project_id` and immediately update analytics totals. The transaction amount must not be duplicated or applied to the wallet twice.

## Project Funding and Withdrawals

Money moving between personal and project ownership needs an explicit classification so that it does not inflate income or expenses.

Recommended flow types:

- Owner contribution
- Owner withdrawal
- Project reimbursement

These flows may still move money between wallets, but analytics should treat them as internal funding movements. A contribution is not project revenue, and a withdrawal is not a personal salary unless the user explicitly records it as such.

## Analytics Calculations

### Personal view

```text
Personal surplus = personal operating income - personal operating expenses
```

Exclude:

- Project-linked transactions
- Wallet transfers
- Loan proceeds
- Money lent
- Debt principal repayments
- Owner contributions and withdrawals
- Other non-operating financing movements already excluded by analytics

### Projects view

```text
Realized project profit = project income received - project expenses paid - project overheads paid
```

Only transactions linked to the selected project or projects should be included. Expected or unpaid project values must be labelled separately and must not be mixed into realized totals.

### Combined view

```text
Combined operating result = personal surplus + realized project profit
```

Internal movements between the personal and project scopes must be excluded to prevent double counting.

## Historical Data Migration

Existing records may use the `Project` category without a `project_id`. They should not be silently assigned because the correct project may be unknown.

Recommended migration process:

1. Find transactions with the `Project` category and no `project_id`.
2. Suggest possible projects using description, date, and linked payment information.
3. Present unresolved transactions in a review screen.
4. Let the user assign a project or mark each transaction as personal.
5. Record the decision without changing the transaction amount, date, or wallet effect.

Until reviewed, these records should be labelled **Unclassified** in analytics rather than automatically treated as personal.

## User Interface

### Analytics page

- Add a visible segmented selector: **Personal | Projects | Combined**.
- Default to the user's last selected view; use Personal for users with no saved preference.
- Show the active scope in headings and chart titles.
- In Projects view, add an **All Projects** dropdown.
- Add an Unclassified warning and review link when historical records need attention.
- Preserve the existing date-period controls.

### Dashboard

Provide separate cards for:

- Personal surplus
- Project profit
- Combined operating result

The cards should be clearly labelled and must not imply that all project cash is personally available.

### Transaction list

- Display a Personal or Project badge.
- For project transactions, display the project name.
- Allow filtering by financial scope and project.

## Data and Backend Considerations

- Reuse the existing `Expense.project_id` field for project ownership.
- Add a dedicated flow classification only if existing transaction types cannot safely represent contributions, withdrawals, and reimbursements.
- Centralize scope filters and calculation rules so the dashboard, analytics, exports, and API return consistent totals.
- Continue converting currencies to the selected reporting currency before aggregation.
- Ensure all queries remain restricted to `current_user.id`.
- Historical summaries must either store personal and project subtotals separately or defer to detailed transactions when scope filtering is requested.

## Exports and Reports

CSV, PDF, and Excel exports should support the selected financial view and include:

- Financial scope
- Project name, when applicable
- Transaction type
- Amount and reporting currency

The export title should state whether it contains Personal, Projects, or Combined data.

## Acceptance Criteria

1. The user can switch between Personal, Projects, and Combined analytics.
2. Personal totals exclude every transaction with a valid `project_id`.
3. Projects totals include only transactions linked to the selected project scope.
4. Wallet transfers and personal-to-project funding movements do not inflate income or expenses.
5. The Combined result does not double-count internal movements.
6. Creating or editing a project transaction requires a project selection.
7. Changing a transaction's scope updates analytics without changing its wallet impact.
8. Old Project-category transactions without a project link are shown as Unclassified.
9. Charts, category totals, dashboard cards, exports, and API totals follow the same scope rules.
10. Automated tests cover personal-only, project-only, combined, transfer, debt, foreign-currency, and unclassified scenarios.

## Suggested Implementation Phases

### Phase 1: Classification foundation

- Create shared personal/project/unclassified query helpers.
- Audit existing project transaction creation flows.
- Add scope and project controls to transaction forms.
- Add tests for classification and totals.

### Phase 2: Analytics and dashboard

- Add the Financial View selector.
- Update monthly and yearly calculations.
- Add project filtering and separate summary cards.
- Add clear labels for realized and expected amounts.

### Phase 3: Historical review

- Detect unclassified project-category transactions.
- Build the review and assignment workflow.
- Update or rebuild historical summaries safely.

### Phase 4: Reports and consistency

- Apply scope filters to exports and reports.
- Align API responses and other dashboards.
- Add regression tests for all financial views.

## Out of Scope for the Initial Release

- Full double-entry accounting
- Tax reporting by project
- Multi-company consolidation
- Automatic profit distribution to personal wallets
- Automatic classification without user review

## Key Product Decision

Project money should remain visible in Combined analytics, but it must never be presented as personal disposable income. Personal should be the default decision-making view, while Projects should focus on realized project performance.

---

# Advanced Financial Features Roadmap

The personal/project separation is the accounting foundation for the following advanced features. Implementation progress is tracked separately in `ADVANCED_FINANCIAL_FEATURES_CHECKOUT.md`.

## Development Principles

- Every displayed total must support transaction-level drill-down.
- Wallet balances and financial reports must use shared calculation rules.
- Internal transfers, project funding, loans, and other financing flows must not inflate operating income or expenses.
- Expected, accrued, invoiced, paid, and received amounts must be clearly distinguished.
- Features must work with personal, project, and combined financial scopes.
- Multi-currency amounts must retain their original value, currency, and applied exchange rate.
- Historical changes must be auditable.
- Automated suggestions must be reviewable and reversible.

## Roadmap Phase 1: Financial Classification Foundation

### 1. Personal, Project, Combined, and Unclassified scopes

Implement the scope rules defined earlier in this document across transactions, analytics, dashboards, exports, and APIs.

### 2. Transaction-level analytics drill-down

Make every analytics total clickable. The detail view must show the transactions, exclusions, adjustments, and calculation formula responsible for the total.

Examples include income, expenses, surplus, category totals, project profit, budget variance, and net-worth changes.

### 3. Complete audit trail

Record transaction creation, edits, deletion or archival, classification changes, reconciliation changes, and period adjustments. Store the actor, timestamp, previous value, new value, and reason where appropriate.

### 4. Accounting periods and locked records

Allow a completed financial period to be closed and locked. Changes after closing should require an authorized adjustment entry or an explicit reopen operation recorded in the audit trail.

## Roadmap Phase 2: Personal Cash Management

### 5. Available-to-spend balance

Calculate spendable cash after excluding project-owned funds, upcoming commitments, reserved funds, debt obligations, and tax reserves.

```text
Available to spend =
eligible cash balances
- reserved funds
- project-owned cash
- near-term commitments
- required debt payments
```

The calculation must expose its components and allow users to configure which wallets are eligible.

### 6. Fund allocation and money buckets

Allow portions of wallet balances to be reserved without moving the money into a different wallet. Support emergency funds, rent, taxes, education, project materials, and custom purposes.

The application must distinguish total balance, allocated balance, and unallocated balance.

### 7. Sinking funds

Support a target amount and due date for predictable future expenses. Calculate the required periodic contribution and show whether the fund is on track.

### 8. Emergency-fund planning

Calculate essential average monthly spending and express emergency savings as months of coverage. Allow users to identify which expense categories are essential.

### 9. Goal feasibility analysis

For each financial goal, calculate the required contribution, forecast completion date, expected shortfall, and effect on available-to-spend cash.

### 10. Debt payoff planner

Provide snowball, avalanche, and custom repayment strategies. Show projected payoff dates, interest cost, interest saved, and the effect of additional payments.

### 11. Personal financial health score

Calculate an explainable score using savings rate, debt burden, liquidity, emergency coverage, budget performance, and net-worth trend. The application must show the components and must not present the score as professional financial advice.

## Roadmap Phase 3: Forecasting and Decision Support

### 12. Cash-flow forecasting

Forecast balances for at least 30, 60, and 90 days using recurring transactions, expected income, bills, project commitments, debt payments, and planned allocations.

Include low-balance and predicted-negative-balance warnings. Users must be able to distinguish confirmed items from estimates.

### 13. Scenario planning

Allow users to model decisions without changing live financial records. Initial scenarios should include loans, equipment purchases, delayed customer payments, reduced income, new hires or contractors, and increased savings.

Each scenario should show its effect on cash flow, available-to-spend balance, debt, and net worth.

### 14. Variance analysis

Compare actual results against budgets, previous periods, the same period in the prior year, and expected project performance. Each variance must support drill-down to its contributing transactions.

### 15. Anomaly and duplicate detection

Identify likely duplicates, unusual amounts, spending spikes, unexpected recurring-payment increases, and improbable categories or financial scopes.

Flags must not automatically alter transactions. Users should be able to confirm, dismiss, or correct each finding.

## Roadmap Phase 4: Project and Business Finance

### 16. Project profitability analysis

For each project, show quoted revenue, invoiced revenue, income received, direct costs, overheads, outstanding customer balances, expected profit, realized profit, profit margin, and return on capital.

Expected and realized figures must remain separate.

### 17. Project budgets and cost-overrun alerts

Allow budgets for labour, materials, transport, subcontractors, overheads, and custom categories. Warn at configurable thresholds and explain which transactions caused an overrun.

### 18. Invoices and receivables

Generate invoices, record partial payments, track due dates, and link receipts to invoices and projects. Provide receivables aging groups for current, 1–30, 31–60, 61–90, and more than 90 days overdue.

### 19. Supplier bills and payables

Record supplier obligations before payment, including due date, amount paid, amount outstanding, supplier, project, and attachments. Distinguish an incurred expense from its cash payment.

### 20. Project funding ledger

Track owner contributions, partner contributions, project loans, reimbursements, withdrawals, and profit distributions separately from project revenue and operating expenses.

### 21. Accrual and cash reporting

Provide cash-basis reporting based on money movement and accrual reporting based on when revenue is earned or an expense is incurred. Reports must clearly state the accounting basis in use.

## Roadmap Phase 5: Data Integrity and Automation

### 22. Bank and mobile-money reconciliation

Import statements and classify records as matched, unmatched, duplicated, missing, or reconciled. Support manual matching, suggested matching, split transactions, and reconciliation balances.

### 23. Rules-based transaction automation

Allow user-defined rules based on description, wallet, amount, counterparty, category, and other transaction properties. Rules may suggest or apply categories, tags, financial scopes, and projects according to user-selected automation levels.

### 24. Multi-currency gains and losses

Store the exchange rate used for each transaction and distinguish operational income or expense from realized and unrealized currency gains or losses.

### 25. Monthly financial close

Provide a guided workflow to reconcile wallets, review unclassified transactions, confirm receivables and liabilities, verify project assignments, record adjustments, generate reports, and lock the period.

## Roadmap Phase 6: Reporting and Delivery

### 26. Advanced reporting centre

Provide consistent reports for personal finances, projects, cash flow, budget variance, debt, receivables, payables, allocations, and net worth. Reports should support date ranges, financial scopes, projects, wallets, categories, currencies, and cash/accrual basis where applicable.

### 27. Export consistency

Apply the active filters and accounting rules to CSV, PDF, and Excel exports. Include scope, project, original currency, reporting currency, reconciliation state, and relevant audit references.

### 28. Alerts and financial insights

Provide actionable alerts for predicted shortfalls, overdue invoices, upcoming bills, budget overruns, insufficient sinking-fund contributions, unusual transactions, and reconciliation differences.

Alerts must link to the underlying records and offer a clear resolution path.

## Revised Implementation Order

1. Personal, Project, Combined, and Unclassified classification
2. Shared calculation service and analytics drill-down
3. Audit trail, accounting periods, and record locking
4. Available-to-spend balance and money buckets
5. Project profitability, project budgets, and funding ledger
6. Cash-flow forecasting, sinking funds, and goal feasibility
7. Invoices, receivables, supplier bills, and payables
8. Bank and mobile-money reconciliation
9. Monthly close and cash/accrual reporting
10. Debt planning, emergency planning, and financial health score
11. Variance analysis, scenarios, anomalies, and automation rules
12. Multi-currency gains/losses, reporting centre, exports, and alerts

## Cross-Feature Acceptance Requirements

Every roadmap feature must meet these requirements before being marked complete:

1. Calculations have automated unit tests.
2. Access is restricted to the owning user and authorized collaborators.
3. Personal, Project, Combined, and Unclassified behaviour is tested where relevant.
4. Transfers and financing movements are protected against double counting.
5. Multi-currency behaviour is tested where relevant.
6. Every important total supports drill-down or a transparent calculation explanation.
7. Mobile and desktop interfaces are usable.
8. Existing data is migrated or handled safely.
9. Exports and APIs remain consistent with the interface.
10. Documentation and the development checkout file are updated.
