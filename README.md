# Presupuesto

Personal and shared finance management application. The initial version runs locally with Python and SQLite. Shared budgets and mobile deployment are planned, not implemented.

## Local development

Install Python 3 and run `python -m pip install -r requirements.txt`, then `python app.py`. Open http://127.0.0.1:8765 if the browser does not open automatically.

Keep financial data outside version control. To reuse an existing database, stop the original app, back up its database, and copy it into this directory as `presupuesto.db`. Never expose this unauthenticated local server to the internet.

## Validation

Run `python -m unittest discover -s tests -v`.
