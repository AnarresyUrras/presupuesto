# Mobile browser tests

Run from the repository root:

```sh
python -m pip install -r requirements.txt -r requirements-e2e.txt
python -m playwright install chromium
python -m unittest discover -s e2e -v
```

CI runs the Chromium suite alongside the Python and frontend unit suites.
Each local financial test starts a loopback server on an OS-assigned port and
uses a temporary SQLite database. Cloud authentication tests also use isolated,
disposable databases. The regular application server is not started. Tests use
synthetic records only; never point them at a personal or production database.

## Automated coverage

- Mobile Chromium at 360, 390 and 430 pixel widths: navigation, closed forms,
  horizontal overflow and form interactions.
- Dashboard, movements, recurring budgets and monthly overrides.
- Investment account creation, valuations, transfer reconciliation, market
  changes, same-day corrections and persistence after reload.
- Goal creation, preferred account, contributions, rejection above the
  remaining target, withdrawal and persistence without changing financial totals.
- Manifest link, scope, standalone display, icon assets and secure context;
  offline fallback, recovery, and prevention of financial API caching.
- Service worker installation and update: the isolated test server serves the
  real worker with a test-only cache version, checks that the update waits for
  old clients, and verifies stale offline caches are removed while unrelated
  caches survive. No application deployment or on-disk worker change is needed.
- Cloud session and space-selection flows, and frontend asset and rendering
  regression checks.

## Device-only checks

Browser emulation is not a physical-device installation test. On a real device,
verify the install or Add to Home Screen flow, standalone launch, offline fallback
and reconnect, and session/logout behavior. Repeat on each supported platform
when changing the PWA or authentication shell.

The operator's Android/Chrome installation and offline/reconnect checks from
2026-12-20 are documented in [cloud deployment validation](../docs/cloud-wsgi.md).
No iOS installation or physical-device service worker upgrade is claimed by this
suite.
