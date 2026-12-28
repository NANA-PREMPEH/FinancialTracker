# Portable account backup checkout

The release target is a signed-in user downloading one account from hosted PostgreSQL and restoring it into local MySQL through `/backup`, including its evidence and attachments. Last checked on December 28, 2026.

| Check | Status | Evidence |
| --- | --- | --- |
| Export a versioned ZIP | Passed | The ZIP contains a manifest, JSON records keyed by their source table and ID, and checksum-addressed attachments. Decimal values and dates have portable representations. |
| Identify incomplete archives | Passed | A missing source receipt or document stops export and identifies the record. Import checks the member list, size, counts, checksums, schema, ownership and references. |
| Preview a replacement | Passed | A temporary SQLite database exercises insertion and constraints. The preview displays current and incoming counts per table and the file count. |
| Save a rollback copy | Passed | The browser downloads a separately verified ZIP of the destination account. Replacement rechecks both the uploaded file and destination snapshot. |
| Restore one account | Passed | The destination allocates IDs and reconnects dependent records. Changes commit together. Failed replacements roll back rows and remove newly created files. |
| Verify the full Flask entry point | Passed | An authenticated GET of the Backup page returned HTTP 200 and included the ZIP download control. |
| Exercise PostgreSQL to MySQL | Passed | All four acceptance tests passed with colliding source and destination IDs. They cover project payments, receipts, private documents, original audit evidence, another account, rollback, stale previews, corrupt files, broken links and failure after inserts. |
| Rehearse the December 27 recovery | Passed | Restored the original Neon dump into isolated PostgreSQL, downloaded the ZIP through Flask, and replaced a disposable MySQL account through preview and rollback download. Verified all 1,735 transaction amounts and descriptions, 203 reconnected classifications, and all 714 audit actions and source details. |
| Preserve numerical and timestamp precision | Passed | The rehearsal identified rounding in MySQL FLOAT. Migration `b83f10c7a629` uses double precision and microsecond timestamps. Restore also compares financial float and timestamp fields after reading them back. |
| Upgrade existing local MySQL | Passed | Tested the upgrade on a full schema copy and verified all 3,755 rows across 73 tables. Backed up local `fintrackdb`, applied the migration, and compared every field in all 3,754 non-migration rows before and after. |
| Verify hosted deployment | Partially verified | On December 28, 2026 the public Vercel backup script matched the local script at revision `86f970d`. The hosted Backup route redirected to sign-in. A signed-in hosted ZIP download remains unverified. |

## Using the feature

1. Open **Backup → Full account backup** and choose **Download restorable backup (.zip)**.
2. On the destination, choose the ZIP and select **Preview replacement**. Review current and incoming counts.
3. Select **Download rollback copy**. Confirm that the ZIP finished downloading.
4. Select **Replace my account data**. To undo a completed replacement, use the rollback ZIP in the same workflow.

## Coverage and limits

- The format captures financial records, the account currency, financial audit history, receipts and private trade documents. Restored attachments receive new filenames. The archive contains sensitive, unencrypted account data.
- Login credentials, API keys, verification tokens, wallet access grants, webhook endpoints, push subscriptions, security events, backup history and deployment-wide exchange rates stay with their installation. Restoring over outgoing shared wallets is blocked to protect other users’ access.
- Supported attachment formats are PDF, JPEG, PNG, GIF and WebP. Files must be readable at export time, and the destination needs writable, persistent attachment storage. The application ZIP limit is 128 MiB. Hosting upload or download limits can be lower.
- Version 1 validates the application’s financial table and column set. If that schema changes, add a format migration and compatibility fixture before release. Legacy JSON and account SQL exports still use the legacy compatibility check.

## Local migration recovery point

The pre-upgrade database and asset copies are in `instance/backups/before_financial_controls_20261228T065657146658.sql.gz` and `instance/backups/before_financial_controls_20261228T065657146658.assets.zip`. Other MySQL installations should run `flask db upgrade` before importing a ZIP. PostgreSQL uses its existing precision.

## Regression result

The final archive and financial-evidence test run passed all 11 tests. The four archive tests also passed with PostgreSQL as source and MySQL as destination. The December 27 rehearsal used disposable databases. The live local database received only the verified schema migration.

## Repeat verification

Run `python tests/test_account_archive.py` with the project dependencies installed. The default uses temporary SQLite databases. For the cross-engine run, set `ACCOUNT_ARCHIVE_TEST_SOURCE_URL` and `ACCOUNT_ARCHIVE_TEST_TARGET_URL` to **empty, disposable databases** with names starting with `fintracker_archive_test_`. The tests create and remove their tables. Use PostgreSQL for the source and MySQL for the destination. Keep credentials outside this file.

## Replacement visibility follow-up

- [x] Replayed the selected December 28 account ZIP on a disposable copy of local MySQL. A new connection counted 1,734 transactions after commit.
- [x] Changed the rollback ZIP to a native browser download and the final confirmation to a multipart form submission. Success redirects to fresh account counts and restore history. Failed submissions display the server message.
- [x] Recorded the selected archive filename in restore history and invalidated the service worker’s dynamic cache on a successful ZIP replacement.
- [x] Passed all five archive regression tests, including an intact rollback download, blocked submission, success redirect and refreshed history. Both changed JavaScript files passed syntax checks.
- [x] Verified the full click sequence in Edge with a disposable account. Reproduced an attachment response that Flask sent with HTTP 200 but Edge received as HTTP 204 with no bytes. The UI now receives the ZIP inline, then presents a download link. Edge saved a valid ZIP, posted the replacement, followed the HTTP 303 redirect and showed the restored data.
- [x] Verified that the preview and rollback confirmations survive loss of the transient restore session state. Signed confirmations bind the signed-in account, selected ZIP and destination snapshot. Preview alone cannot authorize replacement.
