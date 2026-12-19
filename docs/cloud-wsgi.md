# Cloud WSGI entry point

PythonAnywhere uses Python 3.12 and imports `application` from `wsgi.py`. Local development continues to use `python app.py` on loopback port 8766.

## Current deployment boundary

The WSGI entry point exposes only GET /health and an explicit allowlist of public PWA assets. All other requests return 503 without accessing SQLite. Importing the module does not initialize a database or start a local server.

Do not deploy the financial application until authentication, security review and backup/restore tickets are complete. The current PythonAnywhere welcome page should remain unchanged.

## Database isolation

The existing local database path remains unchanged. A future authenticated cloud entry point must explicitly configure an absolute persistent database path outside the repository and public static directories, fail if configuration is absent, and initialize only an explicitly selected environment. Never upload the original database during development.

## Validation

Run Python compilation, the unit suite and the mobile E2E suite. WSGI protocol tests verify health, manifest and denied financial requests without database access. Full authenticated WSGI financial route parity and concurrency tests remain required before deployment.
