# Advanced finance guide

Open `/finance/reports` for the report catalogue. Analytics, Cash Planning,
Invoices & Bills, Statement Review, Financial Review, and Financial Findings
are also available from the navigation.

## Keep personal and project money separate

Choose **Personal** for household income and spending, or **Project** and an
owned project when recording a project transaction. Analytics defaults to
Personal and remembers your selection. Projects shows linked project activity;
Combined adds classified personal and project activity. Transfers, borrowing,
capital contributions, repayments, and distributions do not become operating
income or expenses.

Old project-category records without a project appear in **Unclassified**.
Use Financial Review to assign a project or explicitly confirm Personal.
Classification changes reporting without changing wallet balances. Historical
summary-only records cannot be divided into scopes without detailed records.

Click monthly, annual, category, chart, or net-flow values to inspect the
transactions and calculation. The drill-down lists included income, expenses,
and excluded financing or transfers. Reports use GHS; original amounts,
currencies, captured rates, and reconciliation status remain available in
exports. Date ranges include the start and exclude the end.

## Plan personal cash

Cash Planning shows eligible wallet balances less bucket reservations,
remaining project-owned cash, personal commitments, personal debt minimums,
and personal supplier bills due within 30 days. Unclassified receipts are
conservatively held out of personal availability until reviewed, before any
uncertain expense offsets. Review every component before
relying on the estimate. Project bills are handled against project funding,
rather than deducted again from personal available cash.

Select eligible wallets and essential expense categories in Planning
Preferences. Essential spending uses the latest 90 days divided by three;
emergency coverage compares that amount with personal emergency allocations.

Create a bucket for savings, emergencies, tax, a sinking fund, or a project.
Funding and releasing buckets reserve or release existing wallet money;
they do not create income, expense, or a bank transfer. Enter a reason for
each movement. Personal buckets cannot consume another project's protected
money. Release the allocation before archiving a bucket.

Targets support weekly, monthly, and yearly contribution frequencies. Target
dates determine required contributions; funded, on-track, behind, and overdue
indicators show progress against the target timeline.

## Compare decisions

Forecasts show 30, 60, or 90 days of combined wallet cash. Recurring entries,
commitments, debt minimums, open invoices, and bills supply dated events.
Receipts remain estimates until received. Goal and bucket contribution plans
are shown separately because internal reservations do not move physical cash.
Overlapping goals and buckets must share the same available capacity.

Scenarios are temporary calculations. Change income, payment delays, a
purchase, retained equipment value, a new loan and its repayments, hiring
costs, or savings transferred outside the tracked wallets. Compare closing
cash, shortfalls, remaining loan principal, and relative net-worth change.
Projected personal availability keeps project receipts separate and retains
current reservations. It includes scheduled personal flows in eligible
wallets; commitments and document settlements without a wallet assignment
are assumed to use eligible cash. Scheduled payments replace current holds
in this projection, so the same obligation is not deducted twice.
Retained equipment value cannot exceed its cost. Future currency changes,
investment returns, and unrecorded obligations are not predicted.

The debt planner compares avalanche, snowball, and creditor-priority ordering,
including extra monthly payments. It displays the estimated payoff date,
interest, and interest saved, with a CSV repayment schedule. The model uses
monthly interest and recorded principal/minimums; include contractual fees in
the debt balance. Non-amortizing plans are identified.

Planning Insights compares goal funding scenarios, six explainable financial
health components, monthly spending, the prior month/year, and current budget
limits. A minimum-change filter hides immaterial category variances. Missing score components are excluded. This is a personal planning
indicator, not a credit score. Historical budget comparisons use current
limits, with weekly/yearly limits prorated for the selected month.

## Manage projects and funding

Project Finance separates item-based quoted/expected revenue and costs from
invoicing, actual wallet receipts, direct costs, overheads, and realized cash
profit. It shows margins, return on recorded capital, and category budgets.
Bills distinguish incurred costs, paid costs, and unpaid commitments.
Legacy item-payment records are displayed separately for reconciliation;
they are never guessed into the wallet ledger.

Use the Funding Ledger for owner/partner contributions, loans, reimbursements,
withdrawals, distributions, and loan repayments. Choose whether money arrives
externally, transfers between tracked wallets, or changes ownership of money
already in a wallet. Ownership changes do not change the physical balance.
Project loans and repayments use external settlement and update the linked
creditor principal. Contributions/distributions integrate with the equity
ledger without applying the wallet effect twice. Correction uses a dated,
audited reversal. Repeated submission references do not create duplicate cash.

## Invoice customers and record supplier bills

Create numbered invoices or bills with line items, counterparty, project,
payment category, currency, issue date, and due date. Upload a PDF, PNG, or
JPEG up to 10 MB as private evidence. Downloads require ownership; documents
are not stored at public static URLs. Print a document or save it as PDF.

Record a partial payment into/from an owned wallet, or match an existing
transaction with the exact amount, scope, type, and date. Matching preserves
the existing wallet balance. Payments are idempotent; linked transactions
cannot be edited independently. Reverse a mistaken payment, then record the
correct one. Credit adjustments reduce unpaid balances. Unpaid documents
can be cancelled with a reason.

Aging separates current, 1–30, 31–60, 61–90, and over-90-day amounts. Export
aging as CSV. Cash reporting recognizes linked receipts/payments on their
transaction dates; accrual reporting recognizes issued documents on their
issue dates and removes allocated cash entries to prevent double counting.
Credits reduce the original issued document; this release does not provide
an independent statutory credit-note ledger.

## Reconcile and close

Statement Review stages UTF-8 CSV files with `Date,Description,Amount` headers.
Dates use `YYYY-MM-DD`; amounts are signed wallet-currency values, positive
for receipts and negative for payments. Limits are 5 MB and 5,000 lines.
Provide the statement date range and opening/closing balances. Staging never
changes cash. The older direct bank-import tool also supports XLSX, but does
not replace this staged reconciliation workflow.

Review exact suggestions, manually match one or several transactions to a
line, exclude a genuine duplicate with a reason, or explicitly create a
missing transaction with a category and scope. A transaction can be matched
only once. Completing a statement requires all lines resolved, the statement
arithmetic to balance, and the ledger balance to agree. Reopen a completed
statement before unmatching; unmatch before changing a linked transaction.

Monthly Close requires reconciled wallet activity, zero unclassified rows,
and explicit review of documents, projects, and adjustments. It generates an
audit record and locks the month. Reopening requires a reason. An adjustment
can be recorded in an open month; correcting a closed transaction requires
reopening its original month. Deleting an ordinary transaction can be undone
once through Financial Review. Linked funding, debt, and invoice records use
their dedicated correction workflows.

## Review findings and automation

Financial Findings explains possible duplicates, unusual amounts/categories,
recurring increases, missing classification, overruns, overdue documents,
shortfalls, and unreconciled statements. Inspect the evidence, confirm or
dismiss with a reason, then use the linked correction screen. Detection does
not delete or change transactions. Thresholds and notification preferences
control reminders. Synthetic stable-spending tests check false positives;
real-world findings still need your review.

Classification rules support categories, tags, scope, and projects, with
dry-run preview, suggest-only/automatic modes, conflicting suggestions,
review history, and undo. Explicit scope choices are preserved. Invoice
payments, reversals, and funding flows retain their authoritative linkage.
In-app reminders can be refreshed manually or by scheduling:

```powershell
python -m flask --app run:create_app finance-reminders --user-id ACCOUNT_ID
```

Set the account ID and load the normal application environment. Reminders
are deduplicated per finding per day. This command sends no email/webhooks.

## Currency, sharing, and recovery

New transactions capture the available quote or transaction-conversion rate
with its source/date. Older rows retain their original evidence and use a
clearly identified legacy conversion path. Missing quotes produce an
explicit error instead of silently using 1. Currency Reports separate verified
realized effects, provisional legacy amounts, and wallet revaluations. Changes
in units between snapshots require reconciliation before a pure revaluation
gain can be claimed. Reporting currency is GHS independently of display
preferences.

Household Reports include owned wallets and explicitly accepted view,
contribute, or manage shares. Pending/revoked shares expose no data. This view
is read-only and does not disclose another owner's project identifiers or
project details. Its combined wallet balance includes protected project money
and is not a personal spending allowance.

Save report filters in the Report Centre. CSV, Excel, and PDF exports use the
same scoped calculations as analytics and the API. Cash-report filters include
date range, scope, project, category, owned wallet, and wallet currency. Saved
filters and export links retain these choices. The separate cash/accrual
comparison uses date, scope, and project because unpaid documents have no
settlement wallet. Protect exports as
financial records.

Use the full SQL backup and matching private-document archive for complete
recovery. JSON exports now archive linked financial evidence for inspection;
the legacy natural-key JSON importer cannot reconstruct immutable financial
links and is blocked when it would lose them. See `FINANCE_RELEASE_NOTES.md`
for backup, migration, and recovery commands.
