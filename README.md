# Presupuesto

Personal and shared finance management application built with Python, SQLite and a progressive web app (PWA). The authenticated cloud deployment supports private financial spaces. Public registration remains opt-in.

## Local development

Use a clean worktree and synthetic fixtures only. Install Python and run:

```bash
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8766 if the browser does not open automatically. Never expose the unauthenticated local server to the internet. The original desktop application and its database (port 8765) are outside this repository; do not modify or copy them into the development environment.

## Cloud operation

- [Deployment, validation and private data migration](docs/cloud-wsgi.md)
- [Financial spaces and authorization](docs/financial-spaces.md)
- [Private SQLite backup and restore](docs/sqlite-backup-restore.md)
- [Security and concurrency audit](docs/security-audit-sec01.md)

Keep financial records, backups and credentials outside version control.

## Frontend architecture

See [module boundaries and security considerations](docs/frontend-architecture.md).
The application uses native ES modules and requires no frontend build.

## Validation

```bash
python -m unittest discover -s tests -v
npm test  # Node.js 24, no dependencies
python -m pip install -r requirements-e2e.txt
python -m playwright install chromium
python -m unittest discover -s e2e -v
```

CI must pass for the reviewed change before merging.
