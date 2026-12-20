# DATA-01 — Private SQLite backup and restore

Issue [#31](https://github.com/AnarresyUrras/presupuesto/issues/31).

## Scope

The command-line utility `sqlite_backup.py` backs up the cloud layout:
the authentication database, each provisioned financial space database,
and the optional base database. It does not initialize databases, import
Excel, change the WSGI configuration, or overwrite any existing data.
It uses only the Python standard library.

The authentication file contains password hashes, session metadata and
private identity information. Space files contain financial records.
Treat the entire backup as sensitive. Do not put it in Git, public static
directories, a shared folder or an unapproved cloud service.

## Backup procedure

1. Confirm the intended environment and absolute `PRESUPUESTO_CLOUD_DB`
   path. Keep the application and all writers stopped for the entire
   operation, including account, membership and financial requests.
2. Choose a new backup directory outside the repository and public paths.
   Its parent must already exist and be accessible only to the operator.
   On POSIX, the utility creates backup directories with mode 0700 and
   files with mode 0600. On Windows, use an appropriately restricted ACL.
3. Run the following with the actual private paths.

```bash
python sqlite_backup.py backup /private/data/cloud.sqlite /private/backups/snapshot-001 --offline-confirmed
python sqlite_backup.py verify /private/backups/snapshot-001
```

The backup uses SQLite's native backup API, not a filesystem copy of an
open database. Each snapshot is self-contained, including committed WAL
transactions, and is normalized to DELETE journal mode. Before reporting
success the tool checks SQLite integrity, size, SHA-256 and manifest
coverage. If anything fails, stop and investigate; do not switch to a
partial backup. The offline flag records an operator confirmation; it
does not stop workers or prove that no writers are active.

## Restore rehearsal

Run against an isolated environment first, with all workers stopped.
Choose a new private directory, not the live data directory.

```bash
python sqlite_backup.py verify /private/backups/snapshot-001
python sqlite_backup.py restore /private/backups/snapshot-001 /private/recovery/rehearsal-001 --offline-confirmed
```

The tool checks the original bundle, creates new files, verifies their
checksums and SQLite integrity again, and prints the new candidate
`PRESUPUESTO_CLOUD_DB` path. It does not activate that path. The current
data and the backup remain untouched. Existing directories are rejected.

Before a production cutover, reconcile authorized space IDs, verify
account access and financial totals with the owner, and establish a
rollback plan using the untouched original path. Restoring an old
authentication database can revive previously revoked sessions, tokens
or memberships; resolve those changes and invalidate old sessions and
outstanding authentication/invitation tokens before reopening access.
Do not start a restored copy on a publicly accessible host until these
checks are complete. Production cutover requires explicit approval.

## Limits

- A cloud-wide consistent point in time requires all workers to be
  stopped: SQLite's backup API guarantees consistency per file, not
  across separate database files.
- SHA-256 detects accidental corruption, not malicious replacement of
  both the manifest and files. Use independently protected storage;
  encryption and remote copy/retention scheduling are not implemented.
- The utility includes existing provisioned spaces; absence of a space
  file is not proof of data loss because provision is lazy. Reconcile
  expected financial records separately.
- A backup is not a substitute for a verified restore rehearsal. Restore
  to a new directory and keep the original until acceptance.
- The original desktop application and its database are outside scope.
  No real financial data or production environment was accessed in tests.

## Validation

```bash
python -m unittest discover -s tests -p test_sqlite_backup.py -v
python -m unittest discover -s tests -v
```

Local validation: 12 backup/restore tests and 141 complete backend tests passed.

Tests cover round-trip byte verification, a real application authentication
and space schema with synthetic users, isolation after restore, committed
WAL data, duplicate destinations, corrupt or missing databases, manifest
path traversal and confirmation gates.
