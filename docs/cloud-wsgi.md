# Cloud deployment and operational validation

Tracking issues: [DEPLOY-01 #32](https://github.com/AnarresyUrras/presupuesto/issues/32), [TEST-03 #33](https://github.com/AnarresyUrras/presupuesto/issues/33), [DATA-02 #34](https://github.com/AnarresyUrras/presupuesto/issues/34) and [PWA-02 #35](https://github.com/AnarresyUrras/presupuesto/issues/35).

## Deployment boundary

PythonAnywhere uses Python 3.12 and imports application from wsgi.py. Local development remains isolated on loopback port 8766. The original desktop database is never accessed by the cloud deployment. The WSGI import does not initialize financial databases or start the development server.

The private deployment was activated after the security and backup gates; it is not an approval for unrestricted public registration or a multi-tenant production service.

## Configuration

1. Check out the reviewed, passing main revision. Create a dedicated Python 3.12 virtual environment, install requirements.txt, and run pip check.
2. Configure the matching source code, working directory and virtual environment on the web app. Force HTTPS. Do not configure static-file mappings to the repository, database or credentials directories; WSGI exposes only its explicit public asset allowlist.
3. Create distinct private persistent directories for the synthetic pilot and real data, both outside the source tree. Use an absolute SQLite filename and restrict directory access (0700 on POSIX); create sensitive files with mode 0600. The sibling authentication and per-space files are detailed in [financial-spaces.md](financial-spaces.md).
4. In the host's WSGI configuration, set these environment variables before importing application. Use the actual host's lowercase HTTPS origin without a trailing slash. The paths below are placeholders.

| Variable | Private deployment value |
| --- | --- |
| PRESUPUESTO_CLOUD_DB | /private/data/financial.sqlite |
| PRESUPUESTO_ORIGIN | https://example.invalid |
| PRESUPUESTO_FINANCIAL_ENABLED | true |
| PRESUPUESTO_UI_ENABLED | true |
| PRESUPUESTO_REGISTRATION_ENABLED | false |

Financial access and UI must remain disabled until authorized. The health endpoint is a flag check, not a database or authentication readiness check. Back up the WSGI configuration outside Git before a change. Reload the selected web app and wait for worker restart. If a configuration change is not applied, verify the WSGI file, source and worker reload before retrying; PythonAnywhere also supports touching the WSGI file to request reload ([host documentation](https://help.pythonanywhere.com/pages/ReloadWebApp/)).

Before switching between pilot and real paths, stop writes, verify the candidate database and maintain the previous untouched path. Confirm the new environment with authentication and a non-destructive data check. Never overwrite the previous database or rerun a failed cutover blindly.

### Private accounts and email

Public registration stays disabled. A private operator may provision an explicitly approved account through AccountTokenStore.register, issue and consume a verification token locally, and confirm authentication. This is administrative enrollment, not proof of email ownership; use an address controlled by the account owner. Enter passwords interactively without echo. Create and provision the personal space only in the intended environment.

The mail adapter uses the Brevo HTTPS API. Configure PRESUPUESTO_MAIL_API_KEY and PRESUPUESTO_MAIL_FROM from a private file outside source control, with directory and file permissions restricted as above; do not print the key, include it in WSGI diagnostics, or put it in a repository or database backup. Use a distinct, least-privilege transactional-email API key and a verified sender. Follow the provider's rotation and inactivity-expiry policy. Never paste keys into support conversations or screenshots.

The operator confirmed outbound connectivity, receipt of a test email and the account recovery email from the deployed application. The operator also reported completing the recovery flow. The automated tests cover single-use tokens, expiry and session revocation. Live shared-space invitation delivery and third-party registration have not been independently validated after deployment.

## Private migration and reconciliation

See [sqlite-backup-restore.md](sqlite-backup-restore.md) for verified, offline backup and non-destructive restore.

- Preserve the original workbook and an independent private copy. Do not upload it to development, issue trackers or Git.
- Run the same decode_workbook and parse_import functions locally to validate the input and obtain counts without writing a database.
- The parser recognizes annual worksheets named with four-digit years in the 2000s, using the expected category/month template. Nonzero category-month values become aggregate movements. Recognized annual sheets without usable movements cause rejection. An optional worksheet named Saldo total supplies balance snapshots. Other sheets are ignored. Formula values must be saved in the workbook; compare parsed totals against the source rather than relying on counts alone.
- SAVINGS values become transfers (ahorro), not spending. Consequently the dashboard income-minus-expenses total can differ from a spreadsheet balance that deducts savings transfers. Imports without account information are unassigned and excluded from net worth. Establish actual balance or investment valuation snapshots if historical account-level data are unavailable; do not fabricate historical balances.
- Provision a separate empty real database and approved account; make and verify a pre-import backup while the candidate is not being served. Rehearse restore to a fresh directory, retain the pilot unchanged, and activate only with explicit approval.
- Import the workbook via the authorized personal space over HTTPS. Confirm expected record counts. To reconcile independently, select date, kind, category, concept, amount and source from imported transactions (source prefix resumen:), sort both the parsed and persisted record lists, serialize with the same JSON settings and compare SHA-256 digests privately. Record any intentionally changed or deleted rows and reconcile those differences; do not publish hashes, records, balances or account identifiers. The operator confirmed record-level reconciliation after an intentional deletion.
- Do not reimport casually: the import replaces imported records for the years present and can therefore restore an intentionally deleted entry. Manual transactions are not included in that replacement.
- Stop the web app and all other writers and verify the site is unavailable; use the backup utility with the offline confirmation, then verify the completed post-import backup before re-enabling the app. A successful per-file backup is not a cloud-wide atomic snapshot while writers are active.

If validation fails, stop and retain the original workbook, pilot and verified backup. Restore only to a new private directory. Reconcile accounts and data and revoke stale sessions/tokens before an approved cutover to a restored database; an older authentication snapshot may revive credentials or sessions. Never replace the live database in place or discard new writes without explicit approval.

## PWA operation

On Android with Chrome, open the HTTPS application and use Install or Add to Home Screen when offered. Launch the installed standalone application and authenticate. A connection is required to consult or write financial data. The service worker caches only the offline fallback page; financial API responses are not cached by it, and there is no offline write queue. Existing rendered information in an already-open document is not a substitute for reloading the application; close and reopen while offline to verify the fallback. Reconnect and use Retry to resume normal use.

## Validation record (2026-12-20)

The operator performed live checks with synthetic data before the private migration:
- HTTPS health endpoint and login, explicit-space requirement, private account creation, and own-space access (HTTP 200) versus a foreign-space request (HTTP 400).
- Persistence and propagation of changes between desktop and Android after refresh, standalone PWA installation, offline fallback and recovery after reconnect, logout and return to login.
- The login icon regression was fixed in PR #51; its eight WSGI tests passed in isolation and CI passed before and after the merge. The operator confirmed the corrected icon in the deployed login.
- Existing automated backend and browser regression coverage includes concurrent recurring generation, bulk assignment, membership/session authorization, PWA cache isolation and mobile workflows. See the [security audit](security-audit-sec01.md). Live multi-process or load testing was not performed on the single-worker deployment.

The operator reported a verified pre-import backup and restore rehearsal, private data reconciliation, verified post-import backup and real account access. No personal data, file contents, credentials or private hashes are recorded here. Cloud checks were operator-driven, not an independent penetration test.

## Remaining operational risks

- Keep registration closed until public abuse, proxy address handling, invitation delivery, resource limits and multi-worker behavior have been evaluated. The deployed service is intended for private use.
- Authentication serializes financial operations; load testing and multi-process behavior remain unverified in the deployed host.
- Backups are manual. Maintain independently protected off-host copies and periodically rehearse restore; an on-host backup alone cannot protect against loss of the hosting account. Reconcile snapshots after account changes, including password changes. Automated scheduling, retention and monitoring remain follow-up work.
- Free-hosting web app renewal and quota limitations require operator attention. Review the host's current plan and renewal date. Verify email delivery periodically, including after key rotation.
- Keep the original desktop app and source workbook intact. No financial or credential data belong in Git, CI artifacts, screenshots or issue comments.
