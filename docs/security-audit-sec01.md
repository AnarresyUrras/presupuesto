# SEC-01 — Cloud security and concurrency audit

Tracking issue: [#30](https://github.com/AnarresyUrras/presupuesto/issues/30).

## Scope

This audit covers the Python desktop and WSGI entry points, authentication
and space authorization, financial endpoints, import safety, SQLite write
coordination, and browser delivery. It is not a production penetration test.

## Controls and regression coverage

| Area | Controls |
| --- | --- |
| Cloud access | Explicit financial and UI feature flags; HTTPS required for private pages and financial endpoints; origin validation on mutations; session, CSRF token and explicit space membership checks. |
| Database isolation | Server-selected space databases outside the source tree, path validation, private space directory, atomic provisioning, and rejection of symlinks and hard-linked database files. |
| Request validation | Allowlisted financial routes and methods; JSON object, size, nesting and finite-number checks in WSGI; rejection of mutation query strings; field and amount checks on financial inputs, rule creation, account locking and category renaming. |
| Destructive operations | Explicit wipe scope; invalid scope returns 400 without writes. Excel imports are bounded, parsed before replacement and rejected if an annual sheet is empty or contains non-finite amounts. |
| Import limits | 6 MiB compressed, 32 MiB expanded, 512 ZIP entries, 64 sheets, 10,000 rows, 256 columns and 250,000 cells per parsed worksheet. Synthetic tests verify rejection and preservation of existing data. |
| Concurrency | Cloud financial access is serialized with membership/session revocation. Desktop recurring generation and bulk assignment acquire an immediate SQLite write transaction before reading the state they modify. |
| Browser policy | Content Security Policy uses per-response script nonces; main-page scripts may also load same-origin assets. Chart.js is vendored; inline event handlers were removed. Responses use no-store; PWA offline behavior and cache isolation are covered by E2E tests. |
| Error handling | Malformed WSGI bodies and invalid requests return structured errors; database failures return a generic unavailable response rather than internal details. |

## Validation

- Local backend validation: 129 tests passed (including the new concurrency regressions).
- Use temporary databases and synthetic fixtures only.
- Run `python -m unittest discover -s tests -v`.
- Run `python -m unittest discover -s e2e -v` after installing the E2E
  requirements and Chromium.
- The new concurrency regression exercises six independent SQLite
  connections against a due recurring entry; before the correction, the
  reproduction created six occurrences. After the correction only one is
  created.
- Bulk assignment verifies that two concurrent requests cannot both assign
  the same unassigned movement.
- GitHub Actions must pass for the exact PR head before merge.

## Limitations and follow-up

- Existing recurring duplicates are not automatically deleted. Inspect and
  reconcile any historical duplicates only with an approved backup and
  explicit authorization; tests must never inspect or modify real records.
- The authorization write lock serializes financial requests across spaces.
  This favors correctness over throughput; performance under production
  load and multi-process deployment requires separate validation.
- The policy still permits inline styles. Frontend modularization (#48)
  can further reduce inline content without weakening the policy.
- SQLite deployment requires durable storage, restricted OS permissions and
  verified backups. Do not treat ephemeral serverless storage as durable.
- This change does not add rate limiting, external security scanning,
  a production load test, or a full dependency vulnerability assessment.
- No production database, deployment, or real financial data was used.
  Production readiness requires deployment-specific checks, including TLS,
  environment flags, storage, backup recovery and a controlled smoke test.
