# Advanced finance release — 2026-11-04

## Delivered behavior

Personal/project separation now governs analytics, dashboard cards, API
summaries, budgets, and exports. Every reported net flow can be inspected
against its contributing transactions. Legacy project-category activity
without a project requires classification rather than entering personal totals.

The six roadmap phases add audit and period controls; personal cash planning,
buckets, sinking/emergency funds, goals and debt planning; forecasts,
scenarios, health and variance; project budgets/funding, invoices, bills and
cash/accrual views; staged reconciliation, classification automation and FX
evidence; and a report centre, household reporting, exports and reminders.

Entry point: `/finance/reports`. Usage and calculation boundaries are in
`FINANCE_USER_GUIDE.md`. Implementation progress and verification evidence
are maintained in `ADVANCED_FINANCIAL_FEATURES_CHECKOUT.md`.

## Database and recovery

Baseline revision: `e7a3c5d9f2b4`. Release head: `d1e2f3a4b5c6`.
The local configured database has been upgraded to the release head.
Migrations add evidence and planning tables without rewriting legacy amounts.

Before deployment, stop application writers and make a consistent backup:

```powershell
$env:PYTHONPATH='.venv_deps'
python scripts/backup_mysql.py
python -m flask --app run:create_app db upgrade
```

Use your installed environment instead of `.venv_deps` where appropriate.
`run` loads `.env` before the configuration class is imported. The backup
command prints paths and SHA256 hashes, without printing record contents.
Keep both `.sql.gz` and `.assets.zip` files in protected storage. The latter
contains private financial documents and existing static uploads. Do not
place either file in a public web directory or commit it to source control.

The initial pre-migration backup is
`instance/backups/before_financial_controls_20261104T144959400815.sql.gz`
with SHA256
`442146c3df7a0f80068c2330909589c647a2831ee370384f834c038c9cb72079`.
Use the actual file's hash when validating recovery; the authoritative
verification record is recorded below in the checkout.

The post-migration backup is
`instance/backups/before_financial_controls_20261104T171842495348.sql.gz`
with SHA256
`9084b3377de2fd1d6916306ac662591cc292112f54acfdf0620d169fad98f539`.
Its matching assets archive has SHA256
`8739c76e681f900923b900c9df0ef75cf421d39cabb54650c4b9ad19b6a76d85`.
It contains 73 tables and 2,011 rows, including the Alembic revision row.

Rehearse recovery in an isolated local staging database:

```powershell
python scripts/verify_finance_migrations.py instance/backups/before_financial_controls_20261104T144959400815.sql.gz
```

This creates a unique database and leaves it available for inspection. It
restores the SQL, fingerprints every legacy row/column, upgrades, downgrades
to the baseline, and upgrades again. The successful full rehearsal used
`fintracker_finance_stage_cf8618a45bf9`, preserving 56 legacy tables and
2,010 legacy rows. The source database was untouched.

For actual recovery, stop writers, restore a verified SQL dump into a
separate empty MySQL database, restore assets to `instance/financial_documents`
and `app/static/uploads` respectively, point the application at that restored
database, and run its matching application version. Verify ownership,
balances, payment/funding links, and a sample attachment download before
switching traffic. The assets zip uses `financial_documents/` and `uploads/`
prefixes; extract each into its corresponding directory after checking paths.

Schema downgrade is for the rehearsal only after new financial data exists:
it removes the new evidence tables. Recover the full matching backup to roll
back a live release without discarding those records. The legacy JSON restore
is deliberately blocked for linked/classified financial records; JSON is an
inspection archive, not a complete recovery format for this release.

## Verification commands

```powershell
python -m pytest -q --tb=short --disable-warnings
python scripts/verify_finance_local.py
python scripts/verify_finance_ui.py
```

Pytest discovers `tests/`, using an isolated SQLite database. Root-level
historical diagnostic scripts access real databases and are not collected
as regression tests. Browser checks require the optional `playwright` package
and installed Chrome, and create their own synthetic in-memory account.

Local smoke checks read the configured database without creating transactions.
Browser JSON evidence and desktop/mobile screenshots are in ignored
`instance/verification/`. The browser checks cover status codes, responsive
page overflow, and field labels; they are a baseline accessibility check,
not a certification of full WCAG conformance.

## Operating checks

Review Financial Findings and incomplete statements after imports. Resolve
Unclassified records deliberately; migration never guesses their project.
Use Monthly Close to record review evidence and lock finished periods.
Review cached quote dates, legacy provisional FX entries, and unexplained
wallet valuation changes before relying on currency gains. Back up SQL and
document assets together after significant imports or financial closes.

Existing application deprecation warnings remain visible in test summaries.
They do not indicate failed financial checks. This release was applied to the
user's local application/database; no external hosting deployment is implied.
