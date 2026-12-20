# REF-01 — Frontend architecture

Tracking issue: [#48](https://github.com/AnarresyUrras/presupuesto/issues/48).

## Module boundaries

The financial application uses native ES modules and a same-origin stylesheet;
there is no framework, bundler, dependency installation or build step. Both
the desktop HTTP server and WSGI serve the same markup and module graph.

| File / directory | Responsibility |
| --- | --- |
| `index.html` | Spanish page structure, forms, dialogs, static handler identifiers and asset references. |
| `frontend/styles.css` | The existing mobile-first styling, extracted in cascade order. |
| `frontend/app.js` | Composition root: initialize controls, register views, bind events, validate cloud session and register the service worker. |
| `frontend/events.js` | Explicit static and delegated event bindings. The action and ID allowlists remain in place. |
| `frontend/core/session.js` | Server-selected, immutable space context; cloud initialization, invalidation and back/forward-cache handling. |
| `frontend/core/api.js` | Financial and management requests, CSRF and space headers, pending-request counters, request failure handling. |
| `frontend/core/navigation.js` | Registered screen renderers and navigation state. Features do not import the composition root. |
| `frontend/core/catalog.js` | Shared category, account and tag option loaders. |
| `frontend/core/dom.js`, `format.js` | DOM selection, HTML escaping, dates, currency and chart constants. |
| `frontend/core/finance.js` | Pure month navigation, monthly and budget totals, account validation and cent-based goal limits. |
| `frontend/features/dashboard.js` | Dashboard summary, analytics and chart instances. |
| `frontend/features/movements.js` | Movement filtering, creation, editing, deletion and goal allocations. |
| `frontend/features/budgets.js` | Budget overview, monthly exceptions and recurring budget actions. |
| `frontend/features/net-worth.js` | Net worth, account setup, balance/valuation records and unassigned movements. |
| `frontend/features/goals.js` | Goal rendering, editing and delegation to the movement allocation flow. |
| `frontend/features/recurring.js` | Recurring transaction forms and list. |
| `frontend/features/settings.js`, `settings-ui.js` | Settings panels, import, rules, category management and confirmation UI. |
| `frontend/features/spaces.js` | Space selector, switching, membership, invitations and logout. |
| `frontend_assets.py` | Explicit path-to-MIME allowlist shared by both server entry points. |

Feature state (rows, selected item, outstanding request token and chart
instances) stays inside its owning module. Imports expose only the operations
needed by other modules and tests. The navigation registry avoids circular
dependencies between feature renderers. No application functions or mutable
financial arrays are assigned to `window`.

The first migration commit moves the existing stylesheet, preserving the
cascade. The second removes the financial page's embedded JavaScript, moves
behavior into feature modules and extracts small pure calculation functions.
The obsolete, unreachable goal-adjust dialog and its undefined handler were
removed; the existing goal adjustment UI continues through Movements.

## Security and offline boundaries

- Main financial page CSP now permits only same-origin scripts
  (`script-src 'self'`); it no longer needs inline script nonces. The external
  stylesheet requires `style-src 'self'`; existing inline styles remain
  allowed for dynamic presentation as before. No inline event handlers or
  dynamic code evaluation are introduced.
- Authentication/account-action/invitation pages retain their existing
  per-response nonce policies and are outside this migration.
- Only explicitly listed static public assets are served, with the appropriate
  JavaScript or CSS MIME type and `Cache-Control: no-store`. There is no
  catch-all directory serving. The frontend imports do not carry any private
  financial data.
- The server remains the authority for sessions, membership and space access.
  Cloud request pins, pending-request guards, reloads on space change,
  fail-closed invalidation and escaping are preserved.
- The service worker is unchanged: it caches only `/offline.html`, never
  private pages, API responses or application data.

## Validation

From a clean worktree with synthetic test data:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
npm test
python -m pip install -r requirements-e2e.txt
python -m playwright install chromium
python -m unittest discover -s e2e -v
```

Node.js 24 is used only for the dependency-free frontend unit tests. Python
tests cover static asset bytes, MIME types, deny-by-default paths and CSP.
Frontend tests cover financial computations, escaping, explicit module imports,
static handler coverage and cloud request context/counters. The existing browser
tests exercise the same mobile, cloud-space and PWA flows; mock HTTPS responses
serve the actual module graph. Added browser coverage checks that bootstrap
loads without global financial functions or inline script/style blocks.

All required GitHub Actions checks must pass on the final PR head before merge.

## Remaining limitations

Existing feature renderers still use escaped HTML templates and some dynamic
inline styles. A complete template rewrite or stricter style policy is
outside this behavior-preserving refactor. The account pages have not been
modularized. No data migration, production deployment or production financial
record changes are part of REF-01.
