# Mobile browser tests

Run from the repository root:

```sh
python -m pip install -r requirements.txt -r requirements-e2e.txt
python -m playwright install chromium
python -m unittest discover -s e2e -v
```

Each test starts a loopback server on an OS-assigned port and uses a temporary SQLite database. The regular application server is not started. Tests use synthetic records only.

Chromium mobile emulation covers 360, 390 and 430 pixel widths. Real-device installation, manifest and service worker update checks are deferred until PWA infrastructure exists. Budget, valuation and goal workflows will receive coverage as their redesigns land.
