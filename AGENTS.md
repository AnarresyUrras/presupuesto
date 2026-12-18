# Development instructions

- Use English for source code, comments, documentation, issues and pull requests.
- Start each ticket from an updated main in a clean worktree. Present a short implementation plan.
- Never commit financial records, credentials, or personal fixtures.
- Use synthetic test data and isolated databases. Check command exit codes and stop on failure.
- Do not commit, push, merge, delete branches or modify production data without explicit authorization.
- Require passing CI and review before merging. Preserve existing behavior unless a ticket explicitly changes it.

## Environment isolation and financial data safety

- The original desktop application is outside this repository.
- Never modify the original application or its database.
- The original application uses port 8765.
- Local development uses port 8766.
- Development and automated tests must use synthetic data.
- Supabase test and production must use separate projects.
- Never commit financial records, database backups, spreadsheets,
  personal financial defaults or credentials.
- Create and verify a database backup before any data migration.
- Verify the target environment before executing database operations.
- Never modify production data without explicit authorization.
- Stop on failed commands, patches or tests.
